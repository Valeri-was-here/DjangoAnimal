from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.core.mail import send_mail
from django.conf import settings
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.crypto import constant_time_compare
from django import forms
from core.api import APIError, api, body, patch_data, validate_form
from .forms import PreferencesForm, ProfileForm, RegistrationForm
from .models import User


def user_data(user):
    return {key: getattr(user, key) for key in ('id', 'email', 'display_name', 'city', 'phone', 'email_verified')}


def send_verification(user):
    token = signing.dumps({'id': user.pk, 'email': user.email}, salt='verify-email')
    send_mail('Verify your GavMarket email', f'{settings.FRONTEND_URL}/verify-email/?token={token}', settings.DEFAULT_FROM_EMAIL, [user.email])


@api(['GET'])
def csrf(request):
    return {'csrf_token': get_token(request)}


@api(['POST'], limit=10)
def register(request):
    form = validate_form(RegistrationForm(body(request)))
    user = form.save(commit=False)
    user.set_password(form.cleaned_data['password'])
    user.terms_accepted_at = timezone.now()
    user.terms_version = '2026-12-06'
    user.save()
    send_verification(user)
    login(request, user)
    return user_data(user)


@api(['POST'], limit=10)
def sign_in(request):
    data = body(request)
    email, password = data.get('email'), data.get('password')
    if not isinstance(email, str) or not isinstance(password, str):
        raise APIError('Email and password are required.')
    user = authenticate(request, email=email.strip().lower(), password=password)
    if user is None:
        raise APIError('Incorrect email or password.', 400, 'invalid_credentials')
    login(request, user)
    request.session.set_expiry(1209600 if data.get('remember_me') is True else 0)
    return user_data(user)


@api(['POST'], auth=True)
def sign_out(request):
    logout(request)
    return {'ok': True}


@api(['GET', 'PATCH'], auth=True)
def me(request):
    if request.method == 'PATCH':
        validate_form(ProfileForm(patch_data(request.user, body(request), ProfileForm._meta.fields), instance=request.user)).save()
    return user_data(request.user)


@api(['GET', 'PATCH'], auth=True)
def preferences(request):
    fields = PreferencesForm._meta.fields
    if request.method == 'PATCH':
        data = body(request)
        if any(type(value) is not bool for value in data.values()):
            raise APIError('Preferences must be booleans.')
        validate_form(PreferencesForm(patch_data(request.user, data, fields), instance=request.user)).save()
    return {key: getattr(request.user, key) for key in fields}


@api(['POST'], auth=True, limit=10)
def password_change(request):
    validate_form(PasswordChangeForm(request.user, body(request))).save()
    update_session_auth_hash(request, request.user)
    return {'ok': True}


@api(['POST'], limit=5)
def password_reset(request):
    email = body(request).get('email')
    if not isinstance(email, str):
        raise APIError('Email is required.')
    user = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user and user.has_usable_password():
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        send_mail('Reset your GavMarket password', f'{settings.FRONTEND_URL}/reset-password/?uid={uid}&token={token}', settings.DEFAULT_FROM_EMAIL, [user.email])
    return {'message': 'If an account exists, password reset instructions have been sent.'}


@api(['POST'], limit=10)
def password_reset_confirm(request):
    data = body(request)
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(data.get('uid', ''))), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError, UnicodeDecodeError, OverflowError):
        raise APIError('Invalid reset link.')
    if not isinstance(data.get('token'), str) or not default_token_generator.check_token(user, data['token']):
        raise APIError('Invalid or expired reset link.')
    validate_form(SetPasswordForm(user, data)).save()
    return {'ok': True}


@api(['POST'], limit=10)
def verify_email(request):
    token = body(request).get('token')
    if not isinstance(token, str):
        raise APIError('Token is required.')
    try:
        payload = signing.loads(token, salt='verify-email', max_age=86400)
        user = User.objects.get(pk=payload['id'], email=payload['email'], is_active=True)
    except (signing.BadSignature, User.DoesNotExist, KeyError):
        raise APIError('Invalid or expired verification link.')
    user.email_verified = True
    user.save(update_fields=['email_verified'])
    return {'ok': True}


@api(['POST'], auth=True, limit=2)
def resend_verification(request):
    if not request.user.email_verified:
        send_verification(request.user)
    return {'ok': True}


@api(['POST'], auth=True, limit=3)
def change_email(request):
    data = body(request)
    email = forms.EmailField().clean(data.get('email')).strip().lower()
    password = data.get('password')
    if not isinstance(password, str) or not request.user.check_password(password):
        raise APIError('Current password is required.', 403, 'reauthentication_required')
    if User.objects.filter(email__iexact=email).exists():
        raise APIError('This email is already registered.')
    token = signing.dumps({'id': request.user.pk, 'old': request.user.email, 'new': email,
                           'auth_hash': request.user.get_session_auth_hash()}, salt='change-email')
    send_mail('Confirm your new GavMarket email', f'{settings.FRONTEND_URL}/confirm-email-change/?token={token}', settings.DEFAULT_FROM_EMAIL, [email])
    return {'message': 'Confirmation instructions have been sent to the new email.'}


@api(['POST'], limit=10)
def confirm_email_change(request):
    token = body(request).get('token')
    if not isinstance(token, str):
        raise APIError('Token is required.')
    try:
        payload = signing.loads(token, salt='change-email', max_age=86400)
        user = User.objects.get(pk=payload['id'], email=payload['old'], is_active=True)
        if not constant_time_compare(payload['auth_hash'], user.get_session_auth_hash()):
            raise signing.BadSignature
    except (signing.BadSignature, User.DoesNotExist, KeyError):
        raise APIError('Invalid or expired email confirmation link.')
    user.email, user.email_verified = payload['new'], True
    user.save(update_fields=['email', 'email_verified'])
    return {'ok': True}
