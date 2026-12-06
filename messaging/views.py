from uuid import UUID
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from core.api import APIError, api, body, paginate
from engagement.services import notify
from listings.models import Listing
from sellers.models import SellerProfile
from .models import Conversation, Message


def threads(user):
    return Conversation.objects.filter(Q(buyer=user) | Q(seller__owner=user)).select_related('seller__owner', 'buyer', 'listing__animal')


def thread_data(thread, user):
    seller_view = user.pk == thread.seller.owner_id
    can_share = seller_view and thread.share_buyer_phone and thread.seller_replied_at and thread.seller.status == 'approved' and thread.buyer.is_active
    return {'id': thread.pk, 'seller': {'id': thread.seller_id, 'name': thread.seller.name},
            'buyer': {'id': thread.buyer_id, 'name': thread.buyer.display_name},
            'listing_id': thread.listing_id, 'animal_name': thread.listing.animal.name if thread.listing_id else None,
            'preferred_visit': thread.preferred_visit, 'party_description': thread.party_description,
            'share_buyer_phone': thread.share_buyer_phone, 'buyer_phone': thread.buyer.phone if can_share else None,
            'seller_replied_at': thread.seller_replied_at,
            'unread_count': thread.messages.filter(id__gt=thread.seller_read_id if seller_view else thread.buyer_read_id).exclude(sender=user).count(),
            'last_message_id': thread.last_message_id, 'updated_at': thread.updated_at}


def message_data(item):
    return {key: getattr(item, key) for key in ['id', 'sender_id', 'text', 'created_at', 'client_id']}


def validate_message(data):
    text = data.get('text')
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 5000:
        raise APIError('Message must contain 1–5000 characters.')
    try:
        client_id = UUID(str(data.get('client_id', '')))
    except (ValueError, TypeError):
        raise APIError('Supply a UUID client_id for safe retries.')
    return text.strip(), client_id


def append_message(thread, user, text, client_id):
    if not user.email_verified:
        raise APIError('Verify your email before sending messages.', 403, 'email_unverified')
    if thread.seller.status != 'approved' or not thread.seller.owner.is_active:
        raise APIError('Seller is currently unavailable.', 409, 'seller_unavailable')
    item, created = Message.objects.get_or_create(conversation=thread, sender=user, client_id=client_id, defaults={'text': text})
    if not created:
        if item.text != text:
            raise APIError('client_id was already used for a different message.', 409, 'conflict')
        return item
    seller_reply = user.pk == thread.seller.owner_id
    if seller_reply and not thread.seller_replied_at:
        thread.seller_replied_at = timezone.now()
    if seller_reply:
        thread.seller_read_id = item.pk
    else:
        thread.buyer_read_id = item.pk
    thread.last_message_id = item.pk
    thread.save()
    recipient = thread.buyer if seller_reply else thread.seller.owner
    notify(recipient, f'message:{item.pk}', 'message', 'You have a new GavMarket message.',
           conversation_id=thread.pk, email=recipient.notify_messages)
    return item


@api(['GET', 'POST'], auth=True, limit=30)
def conversations(request):
    if request.method == 'GET':
        return paginate(request, threads(request.user).order_by('-updated_at', '-pk'), lambda row: thread_data(row, request.user))
    if not request.user.email_verified:
        raise APIError('Verify your email before sending messages.', 403, 'email_unverified')
    data = body(request)
    text, client_id = validate_message(data)
    if type(data.get('share_buyer_phone', False)) is not bool:
        raise APIError('share_buyer_phone must be boolean.')
    for key, maximum in [('preferred_visit', 200), ('party_description', 100)]:
        if not isinstance(data.get(key, ''), str) or len(data.get(key, '')) > maximum:
            raise APIError(f'Invalid {key}.')
    listing = None
    if type(data.get('listing_id')) is int:
        listing = get_object_or_404(Listing.objects.public().select_related('seller'), pk=data['listing_id'])
        seller = listing.seller
    elif type(data.get('seller_id')) is int:
        seller = get_object_or_404(SellerProfile, pk=data['seller_id'], status='approved', owner__is_active=True)
    else:
        raise APIError('Supply listing_id or seller_id as an integer.')
    if seller.owner_id == request.user.pk:
        raise APIError('You cannot send yourself an inquiry.')
    with transaction.atomic():
        # Serialize first-message retries for this buyer/seller pair.
        SellerProfile.objects.select_for_update().get(pk=seller.pk)
        thread, created = Conversation.objects.get_or_create(buyer=request.user, seller=seller, listing=listing, defaults={
            'preferred_visit': data.get('preferred_visit', ''), 'party_description': data.get('party_description', ''),
            'share_buyer_phone': data.get('share_buyer_phone', False),
        })
        thread = Conversation.objects.select_for_update(of=('self',)).select_related('seller__owner', 'buyer', 'listing__animal').get(pk=thread.pk)
        item = append_message(thread, request.user, text, client_id)
    return {**thread_data(thread, request.user), 'message': message_data(item)}


@api(['GET'], auth=True)
def detail(request, pk):
    return thread_data(get_object_or_404(threads(request.user), pk=pk), request.user)


@api(['GET', 'POST'], auth=True, limit=60)
def messages(request, pk):
    with transaction.atomic():
        thread = get_object_or_404(threads(request.user).select_for_update(of=('self',)), pk=pk)
        if request.method == 'GET':
            return paginate(request, thread.messages.order_by('-id'), message_data)
        text, client_id = validate_message(body(request))
        item = append_message(thread, request.user, text, client_id)
    return message_data(item)


@api(['POST'], auth=True)
def read(request, pk):
    data = body(request)
    with transaction.atomic():
        thread = get_object_or_404(threads(request.user).select_for_update(of=('self',)), pk=pk)
        message_id = data.get('message_id', thread.last_message_id)
        if type(message_id) is not int or (message_id != 0 and not thread.messages.filter(pk=message_id).exists()):
            raise APIError('message_id must belong to this conversation.')
        field = 'seller_read_id' if request.user.pk == thread.seller.owner_id else 'buyer_read_id'
        setattr(thread, field, max(getattr(thread, field), message_id))
        thread.save(update_fields=[field])
    return {'ok': True}


@api(['PATCH'], auth=True)
def phone_consent(request, pk):
    data = body(request)
    if set(data) != {'share_buyer_phone'} or type(data['share_buyer_phone']) is not bool:
        raise APIError('Supply boolean share_buyer_phone only.')
    thread = get_object_or_404(Conversation, pk=pk, buyer=request.user)
    thread.share_buyer_phone = data['share_buyer_phone']
    thread.save(update_fields=['share_buyer_phone'])
    return {'share_buyer_phone': thread.share_buyer_phone}
