from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from .models import SellerDecision, SellerDocument, SellerProfile
from .services import invalidate_seller_listings, review_seller


@admin.register(SellerProfile)
class SellerAdmin(admin.ModelAdmin):
    list_display = ['name', 'kind', 'city', 'status', 'verified_at']
    list_filter = ['status', 'kind', 'city']
    readonly_fields = ['status', 'verified_at', 'created_at']
    actions = ['approve', 'reject', 'suspend']

    def decide(self, request, queryset, status):
        for seller in queryset:
            try:
                review_seller(seller.pk, request.user, status, f'{status} by staff through admin')
            except ValidationError as exc:
                self.message_user(request, f'{seller}: {exc}', messages.ERROR)

    @admin.action(description='Approve selected sellers', permissions=['change'])
    def approve(self, request, queryset):
        self.decide(request, queryset, 'approved')
    @admin.action(description='Reject selected sellers', permissions=['change'])
    def reject(self, request, queryset):
        self.decide(request, queryset, 'rejected')
    @admin.action(description='Suspend selected sellers', permissions=['change'])
    def suspend(self, request, queryset):
        self.decide(request, queryset, 'suspended')

    def save_model(self, request, obj, form, change):
        if change and form.changed_data and obj.status != 'suspended':
            obj.status, obj.verified_at = 'pending', None
        super().save_model(request, obj, form, change)
        if change and form.changed_data:
            invalidate_seller_listings(obj)


@admin.register(SellerDocument)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ['id', 'seller', 'created_at']
    fields = ['seller', 'created_at', 'download_link']
    readonly_fields = fields
    @admin.display(description='Evidence')
    def download_link(self, obj):
        from django.utils.html import format_html
        return format_html('<a href="{}">Download private evidence</a>', f'/api/v1/seller-documents/{obj.pk}/')
    def has_add_permission(self, request):
        return False
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SellerDecision)
class DecisionAdmin(admin.ModelAdmin):
    list_display = ['seller', 'reviewer', 'status', 'created_at']
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
