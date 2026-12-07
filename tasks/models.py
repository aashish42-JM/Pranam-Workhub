"""Task assignment, workflow, progress, comments, and file models."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from clients.models import Client
from projects.models import Project
from .storage import task_attachment_storage
from .validators import validate_task_attachment


class Task(models.Model):
    class Status(models.TextChoices):
        ASSIGNED = "ASSIGNED", "Assigned"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        SUBMITTED_FOR_REVIEW = "SUBMITTED_FOR_REVIEW", "Submitted for Review"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        REVISION_REQUESTED = "REVISION_REQUESTED", "Revision Requested"
        APPROVED = "APPROVED", "Approved"
        COMPLETED = "COMPLETED", "Completed"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    class Category(models.TextChoices):
        SOCIAL_MEDIA = "SOCIAL_MEDIA", "Social Media"
        DESIGN = "DESIGN", "Design"
        REELS_EDITING = "REELS_EDITING", "Reels & Video Editing"
        VIDEO_PRODUCTION = "VIDEO_PRODUCTION", "Video Production"
        SCRIPTWRITING = "SCRIPTWRITING", "Scriptwriting"
        IT_SERVICES = "IT_SERVICES", "IT Services"
        OTHER = "OTHER", "Other"

    title = models.CharField(max_length=180)
    description = models.TextField()
    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="tasks")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="tasks")
    category = models.CharField(max_length=30, choices=Category.choices)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    start_date = models.DateField()
    deadline = models.DateField()
    estimated_hours = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="created_tasks")
    assigned_employees = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through="TaskAssignment",
        through_fields=("task", "employee"),
        related_name="task_assignments",
    )
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.ASSIGNED, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "deadline", "title"]

    def clean(self):
        super().clean()
        if self.project_id and self.client_id and self.project.client_id != self.client_id:
            raise ValidationError({"project": "The project must belong to the selected client."})
        if self.start_date and self.deadline and self.deadline < self.start_date:
            raise ValidationError({"deadline": "Deadline cannot be earlier than the start date."})

    @property
    def is_overdue(self):
        return self.deadline < timezone.localdate() and self.status not in {
            self.Status.APPROVED,
            self.Status.COMPLETED,
        }

    @property
    def is_due_soon(self):
        from datetime import timedelta

        today = timezone.localdate()
        return today <= self.deadline <= today + timedelta(days=2) and not self.is_overdue

    @property
    def status_badge_key(self):
        return {
            self.Status.ASSIGNED: "assigned",
            self.Status.IN_PROGRESS: "in-progress",
            self.Status.SUBMITTED_FOR_REVIEW: "under-review",
            self.Status.UNDER_REVIEW: "under-review",
            self.Status.REVISION_REQUESTED: "revision",
            self.Status.APPROVED: "approved",
            self.Status.COMPLETED: "completed",
        }.get(self.status, "assigned")

    def __str__(self):
        return self.title


class TaskAssignment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="assignment_records")
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="task_assignment_records")
    status = models.CharField(max_length=30, choices=Task.Status.choices, default=Task.Status.ASSIGNED)
    progress = models.PositiveSmallIntegerField(default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    started_at = models.DateTimeField(blank=True, null=True)
    submitted_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("task", "employee")
        ordering = ["employee__first_name", "employee__last_name", "employee__username"]

    def __str__(self):
        return f"{self.task.title} -> {self.employee.username}"


class TaskAttachment(models.Model):
    class Kind(models.TextChoices):
        REFERENCE = "REFERENCE", "Reference"
        DELIVERABLE = "DELIVERABLE", "Deliverable"
        COMMENT = "COMMENT", "Comment"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="attachments")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.REFERENCE)
    file = models.FileField(
        upload_to="task_attachments/%Y/%m/",
        storage=task_attachment_storage,
        validators=[validate_task_attachment],
    )
    original_name = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class TaskComment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class TaskStatusHistory(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="status_history")
    from_status = models.CharField(max_length=30, blank=True)
    to_status = models.CharField(max_length=30)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class TaskReassignmentHistory(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="reassignment_history")
    from_employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    to_employee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
