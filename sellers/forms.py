from django import forms
from .models import SellerDocument, SellerProfile


class SellerForm(forms.ModelForm):
    class Meta:
        model = SellerProfile
        fields = ['name', 'kind', 'city', 'locality', 'description', 'registration_number', 'visit_guidance', 'established_year']


class SellerDocumentForm(forms.ModelForm):
    class Meta:
        model = SellerDocument
        fields = ['image']
