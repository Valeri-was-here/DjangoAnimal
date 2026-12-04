from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User


@admin.register(User)
class AccountAdmin(UserAdmin):
    ordering = ['email']
    list_display = ['email', 'display_name', 'email_verified', 'is_staff', 'is_active']
    search_fields = ['email', 'display_name']
    readonly_fields = ['terms_accepted_at', 'terms_version', 'last_login', 'date_joined']
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Profile', {'fields': ('display_name', 'city', 'phone', 'email_verified')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Preferences', {'fields': ('notify_searches', 'notify_messages', 'notify_price_drops')}),
        ('History', {'fields': ('terms_accepted_at', 'terms_version', 'last_login', 'date_joined')}),
    )
    add_fieldsets = ((None, {'fields': ('email', 'display_name', 'password1', 'password2')}),)
