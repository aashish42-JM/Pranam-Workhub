"""Database models for Project Management."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from clients.models import Client


class Project(models.Model):
    """Represents a client project managed by Pranam IT Solutions."""

    class Status(models.TextChoices):
        PLANNING = "PLANNING", "Planning"
        ACTIVE = "ACTIVE", "Active"
        ON_HOLD = "ON_HOLD", "On Hold"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class ServiceCategory(models.TextChoices):
        SOCIAL_MEDIA = "SOCIAL_MEDIA", "Social Media Management"
        DESIGN = "DESIGN", "Social Media Post Designing"
        REELS_EDITING = "REELS_EDITING", "Reels & Short-Form Video Editing"
        VIDEO_PRODUCTION = "VIDEO_PRODUCTION", "Video Shooting & Production"
        MARKETING_VIDEO = "MARKETING_VIDEO", "Marketing Video Production"
        SCRIPTWRITING = "SCRIPTWRITING", "Scriptwriting & Content Planning"
        IT_SERVICES = "IT_SERVICES", "IT & Technical Services"
        MIXED = "MIXED", "Full-Service Retainer"

    client = models.ForeignKey(
        Client,
        on_delete=models.PROTECT,
        related_name="projects",
    )
    name = models.CharField(max_length=180)
    service_category = models.CharField(
        max_length=30,
        choices=ServiceCategory.choices,
        default=ServiceCategory.SOCIAL_MEDIA,
        db_index=True,
    )
    description = models.TextField(blank=True)
    start_date = models.DateField()
    end_date = models.DateField(blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PLANNING,
        db_index=True,
    )
    assigned_employees = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="assigned_projects",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_projects",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "name"]
        verbose_name = "Project"
        verbose_name_plural = "Projects"
        constraints = [
            models.UniqueConstraint(
                fields=["client", "name"],
                name="unique_project_name_per_client",
            )
        ]

    def clean(self):
        """Enforce date consistency at the model validation layer."""
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError(
                {"end_date": "End date cannot be earlier than the project start date."}
            )

    @property
    def status_badge_key(self) -> str:
        """Map Project.Status to standardized UI badge key."""
        mapping = {
            self.Status.PLANNING: "assigned",
            self.Status.ACTIVE: "in-progress",
            self.Status.ON_HOLD: "under-review",
            self.Status.COMPLETED: "completed",
            self.Status.CANCELLED: "revision",
        }
        return mapping.get(self.status, "assigned")

    def __str__(self) -> str:
        return f"{self.name} ({self.client.name})"
