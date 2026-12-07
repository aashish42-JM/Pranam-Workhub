from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def configured_time(setting_name, default):
    value = getattr(settings, setting_name, default)
    try:
        return time.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{setting_name} must be a valid HH:MM time.") from exc


class AttendanceDayFinalization(models.Model):
    date = models.DateField(unique=True)
    finalized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="finalized_attendance_days",
    )
    finalized_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"Attendance finalized for {self.date}"


class AttendanceRecord(models.Model):
    class Status(models.TextChoices):
        PRESENT = "PRESENT", "Present"
        ABSENT = "ABSENT", "Absent"
        ON_LEAVE = "ON_LEAVE", "On Leave"

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attendance_records",
    )
    date = models.DateField(default=timezone.localdate)
    check_in = models.DateTimeField(blank=True, null=True)
    check_out = models.DateTimeField(blank=True, null=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PRESENT)
    finalized_absence = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "employee__first_name", "employee__username"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "date"], name="unique_attendance_employee_date"),
        ]

    def clean(self):
        super().clean()
        if self.check_in and timezone.localtime(self.check_in).date() != self.date:
            raise ValidationError({"check_in": "Check-in must occur on the attendance date."})
        if self.check_out and timezone.localtime(self.check_out).date() != self.date:
            raise ValidationError({"check_out": "Check-out must occur on the attendance date."})
        if self.check_out and not self.check_in:
            raise ValidationError({"check_out": "A check-in is required before check-out."})
        if self.check_in and self.check_out and self.check_out < self.check_in:
            raise ValidationError({"check_out": "Check-out cannot be earlier than check-in."})
        if self.status in {self.Status.ABSENT, self.Status.ON_LEAVE} and (self.check_in or self.check_out):
            raise ValidationError("Absent and on-leave records cannot have check-in or check-out times.")
        if self.finalized_absence and self.status != self.Status.ABSENT:
            raise ValidationError("A finalized absence must have Absent status.")

    @property
    def duration(self):
        if not self.check_in or not self.check_out:
            return None
        return self.check_out - self.check_in

    @property
    def duration_display(self):
        duration = self.duration
        if duration is None:
            return "Incomplete"
        total_minutes = int(duration.total_seconds() // 60)
        return f"{total_minutes // 60}h {total_minutes % 60:02d}m"

    @property
    def is_late(self):
        if not self.check_in:
            return False
        start = configured_time("ATTENDANCE_START_TIME", "11:00")
        grace = getattr(settings, "ATTENDANCE_LATE_GRACE_MINUTES", 10)
        check_in_local = timezone.localtime(self.check_in)
        threshold = datetime.combine(self.date, start).replace(tzinfo=check_in_local.tzinfo)
        threshold += timedelta(minutes=grace)
        return check_in_local > threshold

    @property
    def is_early_departure(self):
        if not self.check_out:
            return False
        end = configured_time("ATTENDANCE_END_TIME", "17:00")
        check_out_local = timezone.localtime(self.check_out)
        expected_end = datetime.combine(self.date, end).replace(tzinfo=check_out_local.tzinfo)
        return check_out_local < expected_end

    def __str__(self):
        return f"{self.employee.username} — {self.date} ({self.get_status_display()})"


class AttendanceCorrection(models.Model):
    record = models.ForeignKey(AttendanceRecord, on_delete=models.CASCADE, related_name="corrections")
    corrected_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    reason = models.TextField()
    old_status = models.CharField(max_length=10, blank=True)
    new_status = models.CharField(max_length=10)
    old_check_in = models.DateTimeField(blank=True, null=True)
    new_check_in = models.DateTimeField(blank=True, null=True)
    old_check_out = models.DateTimeField(blank=True, null=True)
    new_check_out = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Correction for {self.record} by {self.corrected_by}"
