from django import forms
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
