from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from listings.queries import filtered_listings
from .models import EmailDelivery, Follow, ListingEvent, Notification, SavedSearch


def notify(user, key, kind, message, *, listing=None, conversation_id=None, email=False):
    notification, created = Notification.objects.get_or_create(user=user, key=key, defaults={
        'kind': kind, 'message': message, 'listing': listing, 'conversation_id': conversation_id,
    })
    if email and created and user.email_verified:
        EmailDelivery.objects.create(notification=notification)
    return notification


def listing_event(listing, kind, data=None):
    event, created = ListingEvent.objects.get_or_create(listing=listing, kind=kind, version=listing.version, defaults={'data': data or {}})
    if not created:
        return event
    users = set()
    for favorite in listing.favorite_set.select_related('user').filter(user__is_active=True):
        users.add(favorite.user_id)
        notify(favorite.user, f'listing-event:{event.pk}', kind, f'{listing.animal.name}: {kind}', listing=listing,
               email=kind == 'price_drop' and favorite.user.notify_price_drops)
    if kind == 'published':
        for follow in Follow.objects.select_related('user').filter(seller=listing.seller, user__is_active=True).exclude(user_id__in=users):
            notify(follow.user, f'listing-event:{event.pk}', kind, f'{listing.seller.name}: new listing', listing=listing)
    return event


@transaction.atomic
def saved_search_digests():
    now = timezone.now()
    for search in SavedSearch.objects.select_related('user').filter(alerts_enabled=True, user__notify_searches=True, user__is_active=True):
        count = filtered_listings(search.filters).filter(published_at__gte=now - timedelta(days=1)).count()
        if count:
            notify(search.user, f'digest:{search.pk}:{timezone.localdate()}', 'saved_search',
                   f'{search.name}: {count} new matching listings', email=True)
