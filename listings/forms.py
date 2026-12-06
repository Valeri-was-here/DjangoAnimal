from django import forms
from django.core.files.base import ContentFile
from io import BytesIO
from PIL import Image, ImageOps
from core.storage import validate_image
from .models import Animal, AnimalDocument, HealthRecord, Listing, ListingPhoto, Litter, ParentAnimal


class AnimalForm(forms.ModelForm):
    class Meta:
        model = Animal
        fields = ['name', 'species', 'breed', 'sex', 'birth_date', 'litter', 'microchip', 'passport_number', 'chipped_on', 'vet_clinic', 'pedigree', 'color', 'adult_weight', 'socialization', 'captive_bred', 'feeding_independently', 'cites_required']

    def clean_microchip(self):
        return self.cleaned_data.get('microchip') or None


class ListingForm(forms.ModelForm):
    class Meta:
        model = Listing
        fields = ['description', 'city', 'locality', 'price', 'price_type', 'available_from', 'visit_guidance']


class PhotoForm(forms.ModelForm):
    class Meta:
        model = ListingPhoto
        fields = ['image', 'position']

    def clean_image(self):
        upload = self.cleaned_data['image']
        validate_image(upload)
        # Public photos are re-encoded to strip EXIF, including GPS coordinates.
        with Image.open(upload) as source:
            image = ImageOps.exif_transpose(source).convert('RGB')
            image.thumbnail((2400, 2400))
            output = BytesIO()
            image.save(output, 'JPEG', quality=90)
        return ContentFile(output.getvalue(), name='photo.jpg')


class DocumentForm(forms.ModelForm):
    class Meta:
        model = AnimalDocument
        fields = ['kind', 'image']


class HealthForm(forms.ModelForm):
    class Meta:
        model = HealthRecord
        fields = ['kind', 'date', 'description', 'veterinarian', 'planned']


class ParentForm(forms.ModelForm):
    class Meta:
        model = ParentAnimal
        fields = ['name', 'species', 'sex', 'birth_date', 'health_summary', 'on_site']


class LitterForm(forms.ModelForm):
    class Meta:
        model = Litter
        fields = ['name', 'species', 'expected_date', 'birth_date', 'declared_size', 'mother', 'father']
