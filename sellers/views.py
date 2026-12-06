from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from core.api import APIError, api, body, paginate, patch_data, validate_form
from .forms import SellerDocumentForm, SellerForm
from .models import SellerDocument, SellerProfile
from .services import invalidate_seller_listings


def seller_data(seller):
    return {key: getattr(seller, key) for key in ('id', 'name', 'kind', 'city', 'locality', 'description', 'registration_number', 'visit_guidance', 'established_year', 'verified_at')}


@api(['GET'])
def seller_list(request):
    return paginate(request, SellerProfile.objects.filter(status='approved', owner__is_active=True).order_by('name', 'pk'), seller_data)


@api(['GET'])
def seller_detail(request, pk):
    from listings.models import Listing
    from listings.serializers import listing_data, litter_data
    seller = get_object_or_404(SellerProfile, pk=pk, status='approved', owner__is_active=True)
    return {**seller_data(seller), 'listing_count': Listing.objects.public().filter(seller=seller).count(),
            'listings': [listing_data(item) for item in Listing.objects.public().with_details().filter(seller=seller).order_by('-published_at', '-pk')[:12]],
            'litters': [litter_data(item) for item in seller.litters.filter(animals__listing__in=Listing.objects.public()).distinct()],
            'following': request.user.is_authenticated and seller.follow_set.filter(user=request.user).exists()}


@api(['GET', 'POST', 'PATCH'], auth=True)
def own_seller(request):
    seller = SellerProfile.objects.filter(owner=request.user).first()
    if request.method == 'POST':
        if seller:
            raise APIError('Seller profile already exists.', 409, 'conflict')
        form = validate_form(SellerForm(body(request)))
        seller = form.save(commit=False)
        seller.owner = request.user
        seller.save()
    elif request.method == 'PATCH':
        if not seller:
            raise APIError('Apply as a seller first.', 404, 'not_found')
        with transaction.atomic():
            seller = SellerProfile.objects.select_for_update().get(pk=seller.pk)
            form = validate_form(SellerForm(patch_data(seller, body(request), SellerForm._meta.fields), instance=seller))
            if seller.status != 'suspended':
                seller.status, seller.verified_at = 'pending', None
            form.save()
            invalidate_seller_listings(seller)
    if not seller:
        raise APIError('Seller profile not found.', 404, 'not_found')
    return {**seller_data(seller), 'status': seller.status,
            'documents': [{'id': d.pk, 'download_url': f'/api/v1/seller-documents/{d.pk}/'} for d in seller.documents.all()]}


@api(['POST'], auth=True, limit=10)
def upload_document(request):
    seller = get_object_or_404(SellerProfile, owner=request.user)
    form = validate_form(SellerDocumentForm(request.POST, request.FILES))
    with transaction.atomic():
        seller = SellerProfile.objects.select_for_update().get(pk=seller.pk)
        document = form.save(commit=False)
        document.seller = seller
        document.save()
        invalidate_seller_listings(seller)
        if seller.status != 'suspended':
            seller.status, seller.verified_at = 'pending', None
            seller.save(update_fields=['status', 'verified_at'])
    return {'id': document.pk}


@api(['GET'], auth=True)
def download_document(request, pk):
    docs = SellerDocument.objects.all()
    if not request.user.has_perm('sellers.view_sellerdocument'):
        docs = docs.filter(seller__owner=request.user)
    document = get_object_or_404(docs, pk=pk)
    return FileResponse(document.image.open('rb'), as_attachment=True, filename='registration-evidence' + document.image.name[document.image.name.rfind('.'):])
