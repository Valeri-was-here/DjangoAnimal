"""Same-origin JSON API; session auth and Django CSRF middleware apply."""
import json
from functools import wraps
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.http import Http404, JsonResponse


class APIError(Exception):
    def __init__(self, message, status=400, code='invalid', fields=None):
        self.message, self.status, self.code, self.fields = message, status, code, fields or {}


def failure(message, status=400, code='invalid', fields=None):
    response = JsonResponse({'code': code, 'message': message, 'field_errors': fields or {}}, status=status)
    response['Cache-Control'] = 'no-store'
    return response


def csrf_failure(request, reason=''):
    return failure('CSRF verification failed.', 403, 'csrf_failed')


def api(methods, *, auth=False, limit=None):
    def decorate(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method not in methods:
                response = failure('Method not allowed.', 405, 'method_not_allowed')
                response['Allow'] = ', '.join(methods)
                return response
            if auth and not request.user.is_authenticated:
                return failure('Sign in to continue.', 401, 'authentication_required')
            if limit:
                identity = str(request.user.pk) if request.user.is_authenticated else request.META.get('REMOTE_ADDR', '')
                key = f'rate:{view.__module__}.{view.__name__}:{identity}'
                cache.add(key, 0, 60)
                try:
                    count = cache.incr(key)
                except ValueError:
                    cache.set(key, 1, 60)
                    count = 1
                if count > limit:
                    response = failure('Try again later.', 429, 'rate_limited')
                    response['Retry-After'] = '60'
                    return response
            try:
                result = view(request, *args, **kwargs)
                response = result if hasattr(result, 'status_code') else JsonResponse(result, safe=not isinstance(result, list))
                response['Cache-Control'] = 'no-store'
                return response
            except APIError as exc:
                return failure(exc.message, exc.status, exc.code, exc.fields)
            except Http404:
                return failure('Not found.', 404, 'not_found')
            except ValidationError as exc:
                fields = exc.message_dict if hasattr(exc, 'message_dict') else {'__all__': exc.messages}
                return failure('Please correct the supplied data.', fields=fields)
            except IntegrityError:
                return failure('This operation conflicts with existing data.', 409, 'conflict')
        return wrapped
    return decorate


def body(request):
    if request.content_type != 'application/json':
        raise APIError('Expected application/json.', 415, 'unsupported_media_type')
    try:
        value = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        raise APIError('Invalid JSON.')
    if not isinstance(value, dict):
        raise APIError('Expected a JSON object.')
    return value


def validate_form(form):
    if not form.is_valid():
        raise APIError('Please correct the supplied data.', fields={k: [str(e) for e in v] for k, v in form.errors.items()})
    return form


def paginate(request, queryset, serialize):
    try:
        number = int(request.GET.get('page', 1))
    except ValueError:
        raise APIError('Invalid page.')
    paginator = Paginator(queryset, 12)
    if number < 1 or number > paginator.num_pages:
        raise Http404
    page = paginator.page(number)
    return {'count': paginator.count, 'next': page.next_page_number() if page.has_next() else None,
            'previous': page.previous_page_number() if page.has_previous() else None,
            'results': [serialize(item) for item in page]}


def patch_data(instance, data, fields):
    unknown = set(data) - set(fields)
    if unknown:
        raise APIError('Unknown or read-only fields.', fields={key: ['Not writable.'] for key in sorted(unknown)})
    return {field: data[field] if field in data else getattr(instance, field) for field in fields}
