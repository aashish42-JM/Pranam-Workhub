from django.contrib import admin

from .models import AttendanceCorrection, AttendanceDayFinalization, AttendanceRecord


class AttendanceCorrectionInline(admin.TabularInline):
    model = AttendanceCorrection
    extra = 0
    readonly_fields = (
        "corrected_by",
        "reason",
        "old_status",
        "new_status",
        "old_check_in",
        "new_check_in",
        "old_check_out",
        "new_check_out",
        "created_at",
    )
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ("employee", "date", "status", "check_in", "check_out", "finalized_absence")
    list_filter = ("date", "status", "finalized_absence")
    search_fields = ("employee__username", "employee__first_name", "employee__last_name")
    readonly_fields = ("created_at", "updated_at")
    inlines = (AttendanceCorrectionInline,)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AttendanceDayFinalization)
class AttendanceDayFinalizationAdmin(admin.ModelAdmin):
    list_display = ("date", "finalized_by", "finalized_at", "note")
    readonly_fields = ("date", "finalized_by", "finalized_at", "note")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AttendanceCorrection)
class AttendanceCorrectionAdmin(admin.ModelAdmin):
    list_display = ("record", "corrected_by", "reason", "created_at")
    readonly_fields = [field.name for field in AttendanceCorrection._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
