from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone

from pranam_workhub.storage import private_media_storage


def validate_attachment_size(file):
    if file.size > 10 * 1024 * 1024:
        raise ValidationError("Supporting attachments must be 10 MB or smaller.")


class LeaveRequest(models.Model):
    class LeaveType(models.TextChoices):
        CASUAL = "CASUAL", "Casual leave"
        SICK = "SICK", "Sick leave"
        EMERGENCY = "EMERGENCY", "Emergency leave"
        UNPAID = "UNPAID", "Unpaid leave"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="leave_requests",
    )
    leave_type = models.CharField(max_length=12, choices=LeaveType.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.TextField()
    attachment = models.FileField(
        upload_to="leave_attachments/%Y/%m/",
        storage=private_media_storage,
        blank=True,
        validators=[
            FileExtensionValidator(
                allowed_extensions=["pdf", "png", "jpg", "jpeg", "doc", "docx"]
            ),
            validate_attachment_size,
        ],
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def clean(self):
        super().clean()
        errors = {}
        if self.start_date and self.end_date and self.end_date < self.start_date:
            errors["end_date"] = "End date cannot be earlier than the start date."
        if (
            self.employee_id
            and self.start_date
            and self.end_date
            and self.status == self.Status.APPROVED
        ):
            conflicts = LeaveRequest.objects.filter(
                employee_id=self.employee_id,
                status=self.Status.APPROVED,
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            )
            if self.pk:
                conflicts = conflicts.exclude(pk=self.pk)
            if conflicts.exists():
                errors["start_date"] = "This request conflicts with approved leave."
        if errors:
            raise ValidationError(errors)

    @property
    def day_count(self):
        return (self.end_date - self.start_date).days + 1

    def __str__(self):
        return f"{self.employee} — {self.get_leave_type_display()} ({self.start_date}–{self.end_date})"


class LeaveRequestHistory(models.Model):
    request = models.ForeignKey(
        LeaveRequest,
        on_delete=models.CASCADE,
        related_name="history",
    )
    from_status = models.CharField(max_length=10, blank=True)
    to_status = models.CharField(max_length=10, choices=LeaveRequest.Status.choices)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="leave_status_changes",
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"{self.request} — {self.get_to_status_display()}"
