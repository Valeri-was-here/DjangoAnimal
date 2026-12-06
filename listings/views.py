from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from core.api import APIError, api, body, paginate, patch_data, validate_form
from sellers.models import SellerProfile
from .forms import AnimalForm, DocumentForm, HealthForm, ListingForm, LitterForm, ParentForm, PhotoForm
from .models import Animal, AnimalDocument, Breed, City, HealthRecord, Listing, ListingPhoto, Litter, ParentAnimal, Species
from .queries import filtered_listings
from .serializers import health_data, listing_data, litter_data, parent_data
from .services import invalidate, submit_listing


def own_listing(user, pk):
    found = get_object_or_404(Listing, pk=pk, seller__owner=user)
    SellerProfile.objects.select_for_update().get(pk=found.seller_id)
    return get_object_or_404(Listing.objects.select_for_update(of=('self',)).select_related('animal', 'seller'), pk=pk, seller__owner=user)


def draft_data(instance, data, fields):
    values = patch_data(instance, data, fields)
    for field in ['breed', 'litter', 'mother', 'father']:
        if field in values and hasattr(values[field], 'pk'):
            values[field] = values[field].pk
    return values


@api(['GET'])
def catalog(request):
    return {'species': [{'value': value, 'label': label} for value, label in Species.choices],
            'breeds': list(Breed.objects.values('id', 'species', 'name')), 'cities': list(City.objects.values('id', 'name'))}


@api(['GET'])
def public_list(request):
    qs = filtered_listings(request.GET).with_details()
    return paginate(request, qs, listing_data)


@api(['GET'])
def facets(request):
    qs = filtered_listings(request.GET).order_by()
    return {'count': qs.count(), 'species': list(qs.values('animal__species').annotate(count=Count('pk'))),
            'breeds': list(qs.values('animal__breed_id').annotate(count=Count('pk'))),
            'seller_types': list(qs.values('seller__kind').annotate(count=Count('pk')))}


@api(['GET'])
def public_detail(request, pk):
    listing = get_object_or_404(Listing.objects.public().with_details(), pk=pk)
    similar = Listing.objects.public().with_details().filter(animal__species=listing.animal.species).exclude(pk=pk).order_by('-published_at', '-pk')[:4]
    return {**listing_data(listing, detail=True), 'similar': [listing_data(item) for item in similar]}


@api(['GET'])
def home(request):
    qs = Listing.objects.public().with_details().order_by('-published_at', '-pk')
    from sellers.views import seller_data
    recently_viewed = []
    if request.user.is_authenticated:
        recently_viewed = [listing_data(item) for item in qs.filter(recentview__user=request.user).order_by('-recentview__viewed_at', '-pk')[:4]]
    return {'count': qs.count(), 'newest': [listing_data(item) for item in qs[:8]],
            'recently_viewed': recently_viewed,
            'sellers': [seller_data(seller) for seller in SellerProfile.objects.filter(status='approved', owner__is_active=True).order_by('-verified_at', '-pk')[:3]],
            'species_counts': list(qs.order_by().values('animal__species').annotate(count=Count('pk')))}


@api(['GET', 'POST'], auth=True)
def own_list(request):
    if request.method == 'GET':
        return paginate(request, Listing.objects.filter(seller__owner=request.user).with_details().order_by('-updated_at', '-pk'), lambda row: listing_data(row, private=True))
    seller = get_object_or_404(SellerProfile, owner=request.user)
    if seller.status == 'suspended':
        raise APIError('Seller account suspended.', 403, 'forbidden')
    data = body(request)
    animal_data = data.pop('animal', {})
    if not isinstance(animal_data, dict):
        raise APIError('animal must be an object.')
    with transaction.atomic():
        animal = Animal(seller=seller)
        validate_form(AnimalForm(draft_data(animal, animal_data, AnimalForm._meta.fields), instance=animal)).save()
        listing = Listing(seller=seller, animal=animal, city=seller.city, price_type='adoption_fee' if seller.kind == 'shelter' else 'sale')
        validate_form(ListingForm(draft_data(listing, data, ListingForm._meta.fields), instance=listing)).save()
    return listing_data(listing, private=True)


@api(['GET', 'PATCH', 'DELETE'], auth=True)
def own_detail(request, pk):
    with transaction.atomic():
        listing = own_listing(request.user, pk)
        if request.method == 'DELETE':
            listing.status, listing.closed_at = 'withdrawn', timezone.now()
            listing.version += 1
            listing.save()
            return {'ok': True}
        if request.method == 'PATCH':
            data = body(request)
            animal_data = data.pop('animal', None)
            if animal_data is not None:
                if not isinstance(animal_data, dict):
                    raise APIError('animal must be an object.')
                validate_form(AnimalForm(draft_data(listing.animal, animal_data, AnimalForm._meta.fields), instance=listing.animal)).save()
            validate_form(ListingForm(draft_data(listing, data, ListingForm._meta.fields), instance=listing)).save()
            invalidate(listing)
        return listing_data(listing, private=True)


@api(['POST'], auth=True)
def submit(request, pk):
    get_object_or_404(Listing, pk=pk, seller__owner=request.user)
    listing = submit_listing(pk, request.user)
    return {'id': listing.pk, 'status': listing.status}


@api(['POST'], auth=True)
def availability(request, pk):
    value = body(request).get('availability')
    if value not in ['available', 'in_talks', 'found_home']:
        raise APIError('Invalid availability.')
    with transaction.atomic():
        listing = own_listing(request.user, pk)
        if listing.status != 'published':
            raise APIError('Only published offers have availability transitions.', 409, 'conflict')
        if value == listing.availability:
            return {'availability': listing.availability}
        if listing.availability == 'found_home' and value != 'found_home':
            raise APIError('Closed offers must be resubmitted for review.', 409, 'conflict')
        listing.availability = value
        listing.closed_at = timezone.now() if value == 'found_home' else None
        listing.save(update_fields=['availability', 'closed_at', 'updated_at'])
        if value == 'found_home':
            from engagement.services import listing_event
            listing_event(listing, 'found_home')
    return {'availability': listing.availability}


@api(['POST'], auth=True, limit=20)
def upload(request, pk, kind):
    if kind not in ['photos', 'documents']:
        raise APIError('Not found.', 404, 'not_found')
    with transaction.atomic():
        listing = own_listing(request.user, pk)
        form_class = PhotoForm if kind == 'photos' else DocumentForm
        values = request.POST.copy()
        if kind == 'photos' and 'position' not in values:
            values['position'] = listing.photos.count()
        form = validate_form(form_class(values, request.FILES))
        item = form.save(commit=False)
        if kind == 'photos':
            if listing.photos.count() >= 20:
                raise APIError('Maximum 20 photos.')
            item.listing = listing
        else:
            if listing.animal.documents.count() >= 20:
                raise APIError('Maximum 20 evidence images.')
            item.animal = listing.animal
        item.save()
        invalidate(listing)
    return {'id': item.pk}


@api(['PATCH', 'DELETE'], auth=True)
def media_item(request, pk, kind, item_id):
    if kind not in ['photos', 'documents']:
        raise APIError('Not found.', 404, 'not_found')
    with transaction.atomic():
        listing = own_listing(request.user, pk)
        qs = listing.photos.all() if kind == 'photos' else listing.animal.documents.all()
        item = get_object_or_404(qs, pk=item_id)
        if request.method == 'DELETE':
            item.delete()
        elif kind == 'photos':
            value = body(request).get('position')
            if type(value) is not int or not 0 <= value <= 100:
                raise APIError('position must be an integer between 0 and 100.')
            item.position = value
            item.save(update_fields=['position'])
        else:
            raise APIError('Documents support deletion only.', 405, 'method_not_allowed')
        invalidate(listing)
    return {'ok': True}


@api(['POST', 'PATCH', 'DELETE'], auth=True)
def health(request, pk, item_id=None):
    with transaction.atomic():
        listing = own_listing(request.user, pk)
        if item_id is None and request.method != 'POST':
            raise APIError('Record ID required.')
        item = get_object_or_404(HealthRecord, pk=item_id, animal=listing.animal) if item_id else HealthRecord(animal=listing.animal)
        if request.method == 'DELETE':
            item.delete()
        else:
            validate_form(HealthForm(draft_data(item, body(request), HealthForm._meta.fields), instance=item)).save()
        invalidate(listing)
    return {'ok': True} if request.method == 'DELETE' else health_data(item)


@api(['GET'])
def photo(request, pk):
    visible = Q(listing__in=Listing.objects.public())
    if request.user.is_authenticated:
        from engagement.views import favorite_visible
        visible |= Q(listing__in=favorite_visible(request.user))
        visible |= Q(listing__seller__owner=request.user)
        if request.user.has_perm('listings.view_listingphoto'):
            visible = Q()
    item = get_object_or_404(ListingPhoto.objects.filter(visible), pk=pk)
    return FileResponse(item.image.open('rb'))


@api(['GET'], auth=True)
def document(request, pk):
    qs = AnimalDocument.objects.all()
    if not request.user.has_perm('listings.view_animaldocument'):
        qs = qs.filter(animal__seller__owner=request.user)
    item = get_object_or_404(qs, pk=pk)
    return FileResponse(item.image.open('rb'), as_attachment=True, filename='animal-evidence' + item.image.name[item.image.name.rfind('.'):])


@api(['GET', 'POST', 'PATCH'], auth=True)
def breeding_records(request, kind, pk=None):
    if kind not in ['litters', 'parents']:
        raise APIError('Not found.', 404, 'not_found')
    seller = get_object_or_404(SellerProfile, owner=request.user)
    model, form_class, serialize = (Litter, LitterForm, litter_data) if kind == 'litters' else (ParentAnimal, ParentForm, parent_data)
    with transaction.atomic():
        if request.method == 'GET':
            return paginate(request, model.objects.filter(seller=seller).order_by('-pk'), serialize)
        if request.method == 'PATCH' and pk is None:
            raise APIError('Record ID required.')
        item = get_object_or_404(model.objects.select_for_update(), pk=pk, seller=seller) if pk else model(seller=seller)
        validate_form(form_class(draft_data(item, body(request), form_class._meta.fields), instance=item)).save()
        # A parent/litter edit can change the evidence shown by existing listings.
        affected = Listing.objects.filter(animal__litter=item) if kind == 'litters' else Listing.objects.filter(Q(animal__litter__mother=item) | Q(animal__litter__father=item))
        for listing in affected.select_for_update():
            invalidate(listing)
    return serialize(item)


@api(['GET'])
def upcoming_litters(request):
    qs = Litter.objects.filter(seller__status='approved', seller__owner__is_active=True, birth_date__isnull=True, expected_date__gte=timezone.localdate()).order_by('expected_date', 'pk')
    return paginate(request, qs, litter_data)
