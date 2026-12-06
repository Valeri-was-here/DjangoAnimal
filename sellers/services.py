from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from .models import SellerDecision, SellerProfile


def invalidate_seller_listings(seller):
    from django.db.models import F
    from listings.models import Listing
    Listing.objects.filter(seller=seller, status__in=['published', 'pending_review']).update(
        status='draft', version=F('version') + 1, updated_at=timezone.now())


@transaction.atomic
def review_seller(seller_id, reviewer, status, reason):
    if not reviewer.has_perm('sellers.change_sellerprofile'):
        raise ValidationError('Reviewer permission required.')
    seller = SellerProfile.objects.select_for_update().get(pk=seller_id)
    if status not in SellerProfile.Status.values or status == 'pending' or not reason.strip():
        raise ValidationError('Supply a review outcome and reason.')
    if seller.owner_id == reviewer.pk:
        raise ValidationError('You cannot review your own seller account.')
    if status == 'approved' and (not seller.documents.exists() or not seller.owner.email_verified):
        raise ValidationError('Verified email and registration evidence are required.')
    seller.status = status
    seller.verified_at = timezone.now() if status == 'approved' else None
    seller.save(update_fields=['status', 'verified_at'])
    SellerDecision.objects.create(seller=seller, reviewer=reviewer, status=status, reason=reason)
    return seller
