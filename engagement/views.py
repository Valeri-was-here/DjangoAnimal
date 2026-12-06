from datetime import timedelta
from django import forms
from django.conf import settings
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from core.api import APIError, api, body, paginate, validate_form
from listings.models import Listing
from listings.queries import FILTER_KEYS, filtered_listings
from listings.serializers import listing_data
from sellers.models import SellerProfile
from sellers.views import seller_data
from .models import Favorite, Follow, ListingReport, Notification, RecentView, Review, SavedSearch


def favorite_visible(user):
    cutoff = timezone.now() - timedelta(days=settings.FAVORITE_CLOSED_RETENTION_DAYS)
    return Listing.objects.filter(favorite__user=user, status='published', seller__status='approved', seller__owner__is_active=True).filter(
        Q(availability__in=['available', 'in_talks']) | Q(availability='found_home', closed_at__gte=cutoff))


@api(['GET'], auth=True)
def favorites(request):
    qs = favorite_visible(request.user).with_details()
    sorts = {'saved': ('-favorite__created_at', '-pk'), 'price': ('price', 'pk'), 'age': ('-animal__birth_date', '-pk')}
    sort = request.GET.get('sort', 'saved')
    if sort not in sorts:
        raise APIError('Invalid favorite sort.')
    return paginate(request, qs.order_by(*sorts[sort]), listing_data)


@api(['PUT', 'DELETE'], auth=True)
def favorite(request, pk):
    if request.method == 'DELETE':
        Favorite.objects.filter(user=request.user, listing_id=pk).delete()
        return {'saved': False}
    listing = get_object_or_404(Listing.objects.public(), pk=pk)
    Favorite.objects.get_or_create(user=request.user, listing=listing)
    return {'saved': True}


@api(['GET'], auth=True)
def follows(request):
    qs = SellerProfile.objects.filter(follow__user=request.user, status='approved', owner__is_active=True).order_by('name', 'pk')
    return paginate(request, qs, seller_data)


@api(['PUT', 'DELETE'], auth=True)
def follow(request, pk):
    if request.method == 'DELETE':
        Follow.objects.filter(user=request.user, seller_id=pk).delete()
        return {'following': False}
    seller = get_object_or_404(SellerProfile, pk=pk, status='approved', owner__is_active=True)
    Follow.objects.get_or_create(user=request.user, seller=seller)
    return {'following': True}


class SearchForm(forms.ModelForm):
    class Meta:
        model = SavedSearch
        fields = ['name', 'filters', 'alerts_enabled']
    def clean_filters(self):
        filters = self.cleaned_data.get('filters') or {}
        if not isinstance(filters, dict) or set(filters) - (FILTER_KEYS - {'page'}):
            raise forms.ValidationError('Use supported listing filters without pagination.')
        for key, value in filters.items():
            if key in ['breed', 'seller_type']:
                if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                    raise forms.ValidationError('Multi-value filters must be lists of strings.')
            elif not isinstance(value, str):
                raise forms.ValidationError('Filter values must be strings.')
        filtered_listings(filters).exists()
        return filters


def search_data(search):
    return {'id': search.pk, 'name': search.name, 'filters': search.filters, 'alerts_enabled': search.alerts_enabled,
            'new_count': filtered_listings(search.filters).filter(published_at__gte=timezone.now() - timedelta(days=1)).count()}


@api(['GET', 'POST'], auth=True)
def searches(request):
    if request.method == 'GET':
        return paginate(request, SavedSearch.objects.filter(user=request.user).order_by('-pk'), search_data)
    if SavedSearch.objects.filter(user=request.user).count() >= 30:
        raise APIError('Maximum 30 saved searches.')
    form = validate_form(SearchForm(body(request)))
    search = form.save(commit=False)
    search.user = request.user
    search.save()
    return search_data(search)


@api(['PATCH', 'DELETE'], auth=True)
def search_item(request, pk):
    search = get_object_or_404(SavedSearch, pk=pk, user=request.user)
    if request.method == 'DELETE':
        search.delete()
        return {'ok': True}
    from core.api import patch_data
    validate_form(SearchForm(patch_data(search, body(request), SearchForm._meta.fields), instance=search)).save()
    return search_data(search)


@api(['GET', 'POST'], auth=True)
def recent(request):
    if request.method == 'POST':
        pk = body(request).get('listing_id')
        if type(pk) is not int:
            raise APIError('listing_id must be an integer.')
        listing = get_object_or_404(Listing.objects.public(), pk=pk)
        RecentView.objects.update_or_create(user=request.user, listing=listing, defaults={'viewed_at': timezone.now()})
        keep = list(RecentView.objects.filter(user=request.user).order_by('-viewed_at', '-pk').values_list('pk', flat=True)[:30])
        RecentView.objects.filter(user=request.user).exclude(pk__in=keep).delete()
        return {'ok': True}
    qs = Listing.objects.public().filter(recentview__user=request.user).with_details().order_by('-recentview__viewed_at', '-pk')
    return paginate(request, qs, listing_data)


@api(['GET'], auth=True)
def notifications(request):
    def serialize(item):
        listing_id = item.listing_id if item.listing_id and Listing.objects.public().filter(pk=item.listing_id).exists() else None
        return {key: getattr(item, key) for key in ['id', 'kind', 'message', 'conversation_id', 'read_at', 'created_at']} | {'listing_id': listing_id}
    return paginate(request, Notification.objects.filter(user=request.user).order_by('-created_at', '-pk'), serialize)


@api(['POST'], auth=True)
def mark_notification(request, pk):
    item = get_object_or_404(Notification, pk=pk, user=request.user)
    item.read_at = timezone.now()
    item.save(update_fields=['read_at'])
    return {'ok': True}


@api(['GET'], auth=True)
def counts(request):
    from messaging.models import Conversation
    from django.db.models import F
    threads = Conversation.objects.filter(Q(buyer=request.user, last_message_id__gt=F('buyer_read_id')) | Q(seller__owner=request.user, last_message_id__gt=F('seller_read_id')))
    return {'favorites': favorite_visible(request.user).count(), 'unread_conversations': threads.count(),
            'unread_notifications': Notification.objects.filter(user=request.user, read_at__isnull=True).count()}


@api(['GET', 'POST'], limit=10)
def reviews(request, pk):
    seller = get_object_or_404(SellerProfile, pk=pk, status='approved', owner__is_active=True)
    if request.method == 'POST':
        if not request.user.is_authenticated:
            raise APIError('Sign in to review.', 401, 'authentication_required')
        from messaging.models import Conversation
        if seller.owner_id == request.user.pk or not Conversation.objects.filter(buyer=request.user, seller=seller, seller_replied_at__isnull=False).exists():
            raise APIError('A conversation with a seller reply is required.', 403, 'forbidden')
        text = body(request).get('text')
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 3000:
            raise APIError('Review must contain 1–3000 characters.')
        item = Review.objects.create(user=request.user, seller=seller, text=text.strip())
        return {'id': item.pk, 'approved': False}
    qs = Review.objects.filter(seller=seller, approved=True).select_related('user').order_by('-created_at', '-pk')
    return paginate(request, qs, lambda r: {'id': r.pk, 'author': r.user.display_name, 'text': r.text, 'created_at': r.created_at, 'verified_purchase': False})


@api(['POST'], auth=True, limit=5)
def report(request, pk):
    listing = get_object_or_404(Listing.objects.public(), pk=pk)
    reason = body(request).get('reason')
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 3000:
        raise APIError('Report must contain 1–3000 characters.')
    item = ListingReport.objects.create(user=request.user, listing=listing, reason=reason.strip())
    return {'id': item.pk}
