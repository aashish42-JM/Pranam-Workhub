"""Django Admin registration for Project."""

from django.contrib import admin

from .models import Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    """Admin interface for managing client projects."""

    list_display = ("name", "client", "service_category", "status", "start_date", "end_date")
    list_filter = ("status", "service_category", "client")
    search_fields = ("name", "description", "client__name")
    filter_horizontal = ("assigned_employees",)
    ordering = ("-created_at",)

    def has_delete_permission(self, request, obj=None):
        return False
