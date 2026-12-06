from django.contrib import admin
from .models import ListingEvent, ListingReport, Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['user', 'seller', 'approved', 'created_at']
    list_filter = ['approved']
    readonly_fields = ['user', 'seller', 'text', 'created_at']
    def has_add_permission(self, request):
        return False


@admin.register(ListingReport)
class ReportAdmin(admin.ModelAdmin):
    list_display = ['listing', 'user', 'resolved', 'created_at']
    readonly_fields = ['user', 'listing', 'reason', 'created_at']
    def has_add_permission(self, request):
        return False


@admin.register(ListingEvent)
class EventAdmin(admin.ModelAdmin):
    list_display = ['listing', 'kind', 'version', 'created_at']
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
