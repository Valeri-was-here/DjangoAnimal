import calendar
from decimal import Decimal, InvalidOperation
from django.db.models import Q
from django.utils import timezone
from core.api import APIError
from .models import Listing, Species

SORTS = {'newest': ('-published_at', '-pk'), 'price_asc': ('price', 'pk'), 'price_desc': ('-price', '-pk'), 'age_asc': ('-animal__birth_date', '-pk'), 'age_desc': ('animal__birth_date', 'pk')}
FILTER_KEYS = {'q', 'species', 'breed', 'seller_type', 'city', 'min_price', 'max_price', 'age_band', 'sex', 'pedigree', 'parents_on_site', 'sort', 'page', 'seller'}


def months_ago(months):
    today = timezone.localdate()
    value = today.year * 12 + today.month - 1 - months
    year, month = divmod(value, 12)
    month += 1
    return today.replace(year=year, month=month, day=min(today.day, calendar.monthrange(year, month)[1]))


def filtered_listings(params, queryset=None):
    qs = Listing.objects.public() if queryset is None else queryset
    unknown = set(params) - FILTER_KEYS
    if unknown:
        raise APIError('Unsupported filters.', fields={key: ['Unknown filter.'] for key in sorted(unknown)})
    def many(key):
        return params.getlist(key) if hasattr(params, 'getlist') else params.get(key, []) if isinstance(params.get(key), list) else [params[key]] if params.get(key) else []
    if params.get('q'):
        value = params['q'][:200]
        qs = qs.filter(Q(animal__name__icontains=value) | Q(animal__breed__name__icontains=value) | Q(seller__name__icontains=value))
    if params.get('species'):
        species = params['species']
        if species not in Species.values + ['exotic']:
            raise APIError('Invalid species.')
        qs = qs.filter(animal__species__in=['reptile', 'fish'] if species == 'exotic' else [species])
    for key, field in [('breed', 'animal__breed_id'), ('seller_type', 'seller__kind')]:
        values = many(key)
        if values:
            if key == 'breed' and not all(str(value).isdigit() for value in values):
                raise APIError('Invalid breed IDs.')
            if key == 'seller_type' and any(v not in ['breeder', 'shelter'] for v in values):
                raise APIError('Invalid seller type.')
            qs = qs.filter(**{field + '__in': values})
    for key, field in [('city', 'city'), ('seller', 'seller_id'), ('sex', 'animal__sex')]:
        if params.get(key):
            if key == 'seller' and not str(params[key]).isdigit():
                raise APIError('Invalid seller ID.')
            if key == 'sex' and params[key] not in ['male', 'female', 'unknown']:
                raise APIError('Invalid sex.')
            qs = qs.filter(**{field: params[key]})
    amounts = {}
    for key, lookup in [('min_price', 'gte'), ('max_price', 'lte')]:
        if params.get(key) not in [None, '']:
            try:
                amount = Decimal(str(params[key]))
                if not amount.is_finite() or amount < 0 or amount > Decimal('99999999.99'):
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                raise APIError('Invalid price range.')
            amounts[key] = amount
            qs = qs.filter(**{'price__' + lookup: amount})
    if len(amounts) == 2 and amounts['min_price'] > amounts['max_price']:
        raise APIError('Minimum price cannot exceed maximum price.')
    if params.get('age_band'):
        band = params['age_band']
        if band == 'under_6m':
            qs = qs.filter(animal__birth_date__gt=months_ago(6))
        elif band == '6_12m':
            qs = qs.filter(animal__birth_date__lte=months_ago(6), animal__birth_date__gt=months_ago(12))
        elif band == '1_3y':
            qs = qs.filter(animal__birth_date__lte=months_ago(12), animal__birth_date__gt=months_ago(36))
        elif band == '3y_plus':
            qs = qs.filter(animal__birth_date__lte=months_ago(36))
        else:
            raise APIError('Invalid age band.')
    for key in ['pedigree', 'parents_on_site']:
        if params.get(key) not in [None, '']:
            if str(params[key]).lower() not in ['true', 'false']:
                raise APIError(f'{key} must be true or false.')
            enabled = str(params[key]).lower() == 'true'
            if key == 'pedigree':
                qs = qs.filter(animal__pedigree=enabled)
            else:
                parents = Q(animal__litter__mother__on_site=True) & Q(animal__litter__father__on_site=True)
                qs = qs.filter(parents) if enabled else qs.exclude(parents)
    sort = params.get('sort', 'newest')
    if sort not in SORTS:
        raise APIError('Invalid sort.')
    return qs.order_by(*SORTS[sort])
