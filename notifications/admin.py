from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = (
        "recipient",
        "category",
        "title",
        "read_at",
        "email_status",
        "email_attempts",
        "created_at",
    )
    list_filter = ("category", "read_at", "email_status")
    search_fields = ("recipient__username", "recipient__email", "title", "message")
    readonly_fields = [field.name for field in Notification._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
