from django.utils import timezone
from sellers.views import seller_data


def health_data(record):
    return {key: getattr(record, key) for key in ['id', 'kind', 'date', 'description', 'veterinarian', 'planned']}


def parent_data(parent):
    return None if not parent else {key: getattr(parent, key) for key in ['id', 'name', 'species', 'sex', 'birth_date', 'health_summary', 'on_site']}


def litter_data(litter):
    return {key: getattr(litter, key) for key in ['id', 'seller_id', 'name', 'species', 'expected_date', 'birth_date', 'declared_size', 'mother_id', 'father_id']}


def listing_data(listing, *, detail=False, private=False):
    animal = listing.animal
    photos = [{'id': p.pk, 'url': f'/api/v1/listing-photos/{p.pk}/', 'position': p.position} for p in listing.photos.all()]
    records = list(animal.health_records.all())
    data = {
        'id': listing.pk, 'name': animal.name, 'species': animal.species, 'sex': animal.sex,
        'breed': {'id': animal.breed_id, 'name': animal.breed.name} if animal.breed_id else None,
        'birth_date': animal.birth_date, 'age_days': (timezone.localdate() - animal.birth_date).days if animal.birth_date else None,
        'city': listing.city, 'price': format(listing.price, '.2f') if listing.price is not None else None,
        'price_type': listing.price_type, 'currency': 'EUR', 'availability': listing.availability,
        'available_from': listing.available_from, 'cover_image': photos[0] if photos else None,
        'seller': seller_data(listing.seller), 'published_at': listing.published_at,
        'proof': {'microchip': bool(animal.microchip), 'passport': bool(animal.passport_number),
                  'vaccinations': sum(r.kind == 'vaccination' and not r.planned for r in records),
                  'pedigree': animal.pedigree, 'reviewed': listing.status == 'published'},
    }
    if detail or private:
        litter = animal.litter
        data.update(description=listing.description, locality=listing.locality, photos=photos,
                    visit_guidance=listing.visit_guidance, microchip=animal.microchip,
                    passport_number=animal.passport_number, health_records=[health_data(r) for r in records],
                    color=animal.color, adult_weight=animal.adult_weight, socialization=animal.socialization,
                    litter=litter_data(litter) if litter else None,
                    parents=[parent_data(p) for p in [litter.mother, litter.father] if p] if litter else [],
                    verification=[{'version': d.version, 'date': d.created_at, 'outcome': d.outcome} for d in listing.decisions.filter(outcome='published')])
    if private:
        from .forms import AnimalForm
        data.update(status=listing.status, version=listing.version,
                    animal={key: getattr(animal, key + '_id') if key in ['breed', 'litter'] else getattr(animal, key) for key in AnimalForm._meta.fields},
                    documents=[{'id': d.pk, 'kind': d.kind, 'download_url': f'/api/v1/animal-documents/{d.pk}/'} for d in animal.documents.all()])
    return data
