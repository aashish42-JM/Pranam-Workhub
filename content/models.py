import os

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from clients.models import Client
from projects.models import Project
from tasks.models import Task
from pranam_workhub.storage import private_media_storage


ALLOWED_FILE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ".mp4", ".mov", ".avi", ".mkv", ".webm",
    ".pdf", ".doc", ".docx", ".txt", ".rtf", ".md", ".srt",
}
MAX_FILE_SIZE = 50 * 1024 * 1024


class ManagedFile(models.Model):
    class Kind(models.TextChoices):
        REFERENCE = "REFERENCE", "Reference"
        SCRIPT = "SCRIPT", "Script"
        IMAGE = "IMAGE", "Image"
        VIDEO = "VIDEO", "Video"
        DELIVERABLE = "DELIVERABLE", "Deliverable"
        PDF = "PDF", "PDF"
        OTHER = "OTHER", "Other"

    title = models.CharField(max_length=180)
    file = models.FileField(
        upload_to="file_management/%Y/%m/",
        storage=private_media_storage,
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="managed_files")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, blank=True, null=True, related_name="managed_files")
    task = models.ForeignKey(Task, on_delete=models.CASCADE, blank=True, null=True, related_name="managed_files")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="uploaded_managed_files")
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=150, blank=True)
    size = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    version_group = models.CharField(max_length=36, blank=True)
    is_private = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "title"]

    def clean(self):
        super().clean()
        if self.project_id and self.client_id and self.project.client_id != self.client_id:
            raise ValidationError({"project": "The project must belong to the selected client."})
        if self.task_id:
            if self.task.client_id != self.client_id:
                raise ValidationError({"task": "The task must belong to the selected client."})
            if self.project_id and self.task.project_id != self.project_id:
                raise ValidationError({"task": "The task must belong to the selected project."})

    def save(self, *args, **kwargs):
        if not self.original_name and self.file:
            self.original_name = os.path.basename(self.file.name)
        super().save(*args, **kwargs)


class ManagedFileUpload(models.Model):
    managed_file = models.ForeignKey(ManagedFile, on_delete=models.CASCADE, related_name="history")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=30, default="UPLOADED")
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class ContentCalendarItem(models.Model):
    class Platform(models.TextChoices):
        FACEBOOK = "FACEBOOK", "Facebook"
        INSTAGRAM = "INSTAGRAM", "Instagram"
        TIKTOK = "TIKTOK", "TikTok"
        YOUTUBE = "YOUTUBE", "YouTube"
        LINKEDIN = "LINKEDIN", "LinkedIn"
        X = "X", "X"
        OTHER = "OTHER", "Other"

    class ContentType(models.TextChoices):
        REEL = "REEL", "Reel / Short Video"
        POST = "POST", "Static Post"
        CAROUSEL = "CAROUSEL", "Carousel"
        STORY = "STORY", "Story"
        LONG_VIDEO = "LONG_VIDEO", "Long-Form Video"
        BLOG = "BLOG", "Blog / Article"

    class ProductionStatus(models.TextChoices):
        IDEA = "IDEA", "Idea"
        SCRIPTING = "SCRIPTING", "Scripting"
        SHOOTING = "SHOOTING", "Shooting"
        EDITING = "EDITING", "Editing"
        INTERNAL_REVIEW = "INTERNAL_REVIEW", "Internal Review"
        CLIENT_REVIEW = "CLIENT_REVIEW", "Client Review"
        APPROVED = "APPROVED", "Production Approved"

    class PublishingStatus(models.TextChoices):
        NOT_SCHEDULED = "NOT_SCHEDULED", "Not Scheduled"
        SCHEDULED = "SCHEDULED", "Scheduled"
        PUBLISHED = "PUBLISHED", "Published"
        POSTPONED = "POSTPONED", "Postponed"

    client = models.ForeignKey(Client, on_delete=models.PROTECT, related_name="calendar_items")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, blank=True, null=True, related_name="calendar_items")
    platform = models.CharField(max_length=20, choices=Platform.choices)
    content_type = models.CharField(max_length=20, choices=ContentType.choices)
    title = models.CharField(max_length=180)
    caption = models.TextField(blank=True)
    script = models.TextField(blank=True)
    assigned_creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_calendar_items")
    shooting_date = models.DateField(blank=True, null=True)
    editing_deadline = models.DateField(blank=True, null=True)
    publication_date = models.DateField(blank=True, null=True)
    production_status = models.CharField(max_length=20, choices=ProductionStatus.choices, default=ProductionStatus.IDEA)
    publishing_status = models.CharField(max_length=20, choices=PublishingStatus.choices, default=PublishingStatus.NOT_SCHEDULED)
    published_url = models.URLField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="created_calendar_items")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["publication_date", "editing_deadline", "shooting_date", "title"]

    def clean(self):
        super().clean()
        if self.project_id and self.client_id and self.project.client_id != self.client_id:
            raise ValidationError({"project": "The project must belong to the selected client."})
        if self.shooting_date and self.editing_deadline and self.editing_deadline < self.shooting_date:
            raise ValidationError({"editing_deadline": "Editing deadline cannot be earlier than shooting date."})
        if self.editing_deadline and self.publication_date and self.publication_date < self.editing_deadline:
            raise ValidationError({"publication_date": "Publication date cannot be earlier than editing deadline."})
