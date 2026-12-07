from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Category(models.TextChoices):
        TASK_ASSIGNED = "TASK_ASSIGNED", "Task assigned"
        DEADLINE_REMINDER = "DEADLINE_REMINDER", "Deadline approaching"
        REVISION_REQUESTED = "REVISION_REQUESTED", "Revision requested"
        TASK_APPROVED = "TASK_APPROVED", "Task approved"
        WORK_SUBMITTED = "WORK_SUBMITTED", "Work submitted"
        LEAVE_SUBMITTED = "LEAVE_SUBMITTED", "Leave submitted"
        LEAVE_APPROVED = "LEAVE_APPROVED", "Leave approved"
        LEAVE_REJECTED = "LEAVE_REJECTED", "Leave rejected"
        TASK_OVERDUE = "TASK_OVERDUE", "Task overdue"

    class EmailStatus(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        SENT = "SENT", "Sent"
        SKIPPED = "SKIPPED", "Skipped"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    category = models.CharField(max_length=24, choices=Category.choices)
    title = models.CharField(max_length=180)
    message = models.TextField()
    target_url = models.CharField(max_length=500, blank=True)
    dedupe_key = models.CharField(max_length=200, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(blank=True, null=True)
    email_status = models.CharField(
        max_length=10,
        choices=EmailStatus.choices,
        default=EmailStatus.QUEUED,
    )
    email_attempts = models.PositiveIntegerField(default=0)
    email_last_attempt_at = models.DateTimeField(blank=True, null=True)
    email_sent_at = models.DateTimeField(blank=True, null=True)
    email_error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(
                fields=["recipient", "read_at", "-created_at"],
                name="notif_rec_read_created_idx",
            ),
            models.Index(
                fields=["email_status", "email_last_attempt_at"],
                name="notif_email_queue_idx",
            ),
        ]

    @property
    def is_read(self):
        return self.read_at is not None

    def __str__(self):
        return f"{self.recipient}: {self.title}"
