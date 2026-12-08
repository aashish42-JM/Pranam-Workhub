from django.contrib import admin

from .models import (
    Task,
    TaskAssignment,
    TaskAttachment,
    TaskComment,
    TaskReassignmentHistory,
    TaskStatusHistory,
)


class TaskAssignmentInline(admin.TabularInline):
    model = TaskAssignment
    extra = 0
    can_delete = False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "client", "project", "status", "priority", "deadline")
    list_filter = ("status", "priority", "category", "client")
    search_fields = ("title", "description", "project__name", "client__name")
    inlines = (TaskAssignmentInline,)

    def has_delete_permission(self, request, obj=None):
        return False
