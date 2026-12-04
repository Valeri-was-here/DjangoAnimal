from django import forms
from django.contrib.auth.password_validation import validate_password
from .models import User


class RegistrationForm(forms.ModelForm):
    password = forms.CharField(max_length=128)
    accept_terms = forms.BooleanField()
    class Meta:
        model = User
        fields = ['email', 'display_name', 'password', 'accept_terms']

    def clean_email(self):
        value = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise forms.ValidationError('This email is already registered.')
        return value

    def clean(self):
        data = super().clean()
        if data.get('password'):
            validate_password(data['password'], User(email=data.get('email', ''), display_name=data.get('display_name', '')))
        return data


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['display_name', 'city', 'phone']


class PreferencesForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ['notify_searches', 'notify_messages', 'notify_price_drops']
