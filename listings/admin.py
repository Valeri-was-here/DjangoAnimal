from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from .models import Animal, AnimalDocument, Breed, City, HealthRecord, Listing, ListingDecision, ListingPhoto, Litter, ParentAnimal
from .services import review_listing


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ['id', 'animal', 'seller', 'status', 'availability', 'version']
    list_filter = ['status', 'availability']
    readonly_fields = [field.name for field in Listing._meta.fields]
    actions = ['approve', 'reject']
    def has_add_permission(self, request):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
    def decide(self, request, queryset, outcome):
        for item in queryset:
            try:
                review_listing(item.pk, request.user, outcome, f'{outcome} by staff through admin')
            except ValidationError as exc:
                self.message_user(request, f'{item}: {exc}', messages.ERROR)
    @admin.action(description='Publish reviewed listings', permissions=['change'])
    def approve(self, request, queryset):
        self.decide(request, queryset, 'published')
    @admin.action(description='Reject reviewed listings', permissions=['change'])
    def reject(self, request, queryset):
        self.decide(request, queryset, 'rejected')


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AnimalDocument)
class EvidenceAdmin(ReadOnlyAdmin):
    fields = ['animal', 'kind', 'created_at', 'download_link']
    readonly_fields = ['download_link']
    @admin.display(description='Evidence')
    def download_link(self, obj):
        from django.utils.html import format_html
        return format_html('<a href="{}">Download private evidence</a>', f'/api/v1/animal-documents/{obj.pk}/')


@admin.register(ListingPhoto)
class PhotoAdmin(ReadOnlyAdmin):
    fields = ['listing', 'position', 'photo_link']
    readonly_fields = ['photo_link']
    def photo_link(self, obj):
        from django.utils.html import format_html
        return format_html('<a href="{}">Open listing photo</a>', f'/api/v1/listing-photos/{obj.pk}/')


admin.site.register([Animal, HealthRecord, Litter, ParentAnimal, ListingDecision], ReadOnlyAdmin)
admin.site.register([Breed, City])
