from datetime import timedelta
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from sellers.models import SellerProfile
from .models import Listing, ListingDecision


def invalidate(listing):
    listing.status = 'draft'
    listing.version += 1
    listing.save(update_fields=['status', 'version', 'updated_at'])


def publication_errors(listing):
    animal = listing.animal
    errors = {}
    if listing.seller.status != 'approved' or not listing.seller.owner.is_active:
        errors['seller'] = ['An approved, active seller is required.']
    if not listing.seller.owner.email_verified:
        errors['seller_email'] = ['Verify the seller email first.']
    for field in ['name', 'birth_date']:
        if not getattr(animal, field):
            errors[field] = ['Required before publishing.']
    if not listing.description or not listing.city or listing.price is None or not listing.available_from:
        errors['listing'] = ['Description, city, price and availability date are required.']
    if listing.seller.kind == 'shelter' and listing.price_type == 'sale':
        errors['price_type'] = ['Shelters use adoption pricing.']
    if listing.seller.kind == 'breeder' and listing.price_type != 'sale':
        errors['price_type'] = ['Breeders use sale pricing.']
    if listing.price_type == 'free_adoption' and listing.price != 0:
        errors['price'] = ['Free adoption requires a zero fee.']
    if listing.photos.count() < settings.MIN_LISTING_PHOTOS:
        errors['photos'] = [f'At least {settings.MIN_LISTING_PHOTOS} animal photos are required.']
    kinds = set(animal.documents.values_list('kind', flat=True))
    if animal.species in ['dog', 'cat']:
        if animal.birth_date and animal.birth_date > timezone.localdate() - timedelta(days=settings.MIN_LISTING_AGE_DAYS):
            errors['birth_date'] = [f'Minimum age is {settings.MIN_LISTING_AGE_DAYS} days.']
        if not all([animal.microchip, animal.passport_number, animal.chipped_on, animal.vet_clinic]):
            errors['identification'] = ['Microchip, passport, chip date and clinic are required.']
        if not {'passport', 'vaccination'} <= kinds:
            errors['documents'] = ['Passport and vaccination evidence are required.']
        if not animal.health_records.filter(kind='vaccination', planned=False).exists():
            errors['health_records'] = ['At least one completed vaccination record is required.']
    else:
        if not animal.captive_bred or not animal.feeding_independently or 'origin' not in kinds:
            errors['origin'] = ['Captive origin evidence and independent feeding confirmation are required.']
        if animal.cites_required and 'cites' not in kinds:
            errors['cites'] = ['CITES evidence is required for this declaration.']
    if animal.pedigree and 'pedigree' not in kinds:
        errors['pedigree'] = ['Upload evidence for a pedigree claim.']
    # Revalidate related records after draft identity/birth changes.
    animal.full_clean()
    for record in animal.health_records.all():
        record.animal = animal
        record.full_clean()
    return errors


@transaction.atomic
def submit_listing(pk, user):
    seller_id = Listing.objects.values_list('seller_id', flat=True).get(pk=pk, seller__owner=user)
    seller = SellerProfile.objects.select_for_update().select_related('owner').get(pk=seller_id)
    listing = Listing.objects.select_for_update(of=('self',)).select_related('animal').get(pk=pk, seller__owner=user)
    listing.seller = seller
    if listing.status not in ['draft', 'rejected']:
        raise ValidationError('Only drafts and rejected listings can be submitted.')
    errors = publication_errors(listing)
    if errors:
        raise ValidationError(errors)
    listing.availability, listing.closed_at = 'available', None
    listing.status = 'pending_review'
    listing.save(update_fields=['status', 'availability', 'closed_at', 'updated_at'])
    return listing


@transaction.atomic
def review_listing(pk, reviewer, outcome, reason):
    if not reviewer.has_perm('listings.change_listing'):
        raise ValidationError('Reviewer permission required.')
    seller_id = Listing.objects.values_list('seller_id', flat=True).get(pk=pk)
    seller = SellerProfile.objects.select_for_update().select_related('owner').get(pk=seller_id)
    listing = Listing.objects.select_for_update(of=('self',)).select_related('animal').get(pk=pk)
    listing.seller = seller
    if reviewer.pk == listing.seller.owner_id:
        raise ValidationError('You cannot review your own listing.')
    if listing.status != 'pending_review' or outcome not in ['published', 'rejected'] or not reason.strip():
        raise ValidationError('A pending listing, outcome and reason are required.')
    previous_price = listing.published_price
    was_published = listing.published_at is not None
    if outcome == 'published':
        errors = publication_errors(listing)
        if errors:
            raise ValidationError(errors)
        listing.published_at = timezone.now()
        listing.published_price = listing.price
    listing.status = outcome
    listing.save()
    ListingDecision.objects.create(listing=listing, reviewer=reviewer, version=listing.version, outcome=outcome, reason=reason)
    if outcome == 'published':
        from engagement.services import listing_event
        listing_event(listing, 'updated' if was_published else 'published')
        if previous_price is not None and listing.price < previous_price:
            listing_event(listing, 'price_drop', {'previous': str(previous_price), 'current': str(listing.price)})
    return listing
