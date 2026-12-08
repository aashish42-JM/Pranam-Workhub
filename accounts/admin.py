"""Django Admin configuration for User and EmployeeProfile."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import EmployeeProfile, User


class EmployeeProfileInline(admin.StackedInline):
    """Inline HR profile editor inside Django Admin User page."""

    model = EmployeeProfile
    can_delete = False
    verbose_name_plural = "Employee Profile"


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Admin interface extending Django's UserAdmin with WorkHub role fields."""

    inlines = (EmployeeProfileInline,)
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "role",
        "designation",
        "is_active",
        "is_staff",
    )
    list_filter = ("role", "is_active", "is_staff", "is_superuser")
    search_fields = ("username", "first_name", "last_name", "email", "designation")
    ordering = ("username",)

    def has_delete_permission(self, request, obj=None):
        return False

    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "Pranam WorkHub Profile",
            {
                "fields": ("role", "designation", "phone"),
            },
        ),
    )

    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        (
            "Pranam WorkHub Profile",
            {
                "fields": ("email", "first_name", "last_name", "role", "designation", "phone"),
            },
        ),
    )
