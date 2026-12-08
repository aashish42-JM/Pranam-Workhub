"""Django Admin registration for Client and ClientBrandAsset."""

from django.contrib import admin

from .models import Client, ClientBrandAsset


class ClientBrandAssetInline(admin.TabularInline):
    """Inline brand asset viewer/editor inside Django Admin Client page."""

    model = ClientBrandAsset
    extra = 0
    readonly_fields = ("created_at",)
    can_delete = False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    """Admin interface for managing clients."""

    inlines = (ClientBrandAssetInline,)
    list_display = ("name", "industry", "contact_person", "phone", "email", "is_active", "updated_at")
    list_filter = ("is_active", "industry")
    search_fields = ("name", "contact_person", "email", "phone", "industry")
    ordering = ("name",)

    def has_delete_permission(self, request, obj=None):
        return False
