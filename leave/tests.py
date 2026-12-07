from datetime import timedelta
import shutil
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from attendance.models import (
    AttendanceCorrection,
    AttendanceDayFinalization,
    AttendanceRecord,
)

from .models import LeaveRequest, LeaveRequestHistory

User = get_user_model()
TEMP_MEDIA_ROOT = tempfile.mkdtemp()
TEMP_PRIVATE_MEDIA_ROOT = tempfile.mkdtemp()
PRIVATE_STORAGE = {
    "BACKEND": "django.core.files.storage.FileSystemStorage",
    "OPTIONS": {"location": TEMP_PRIVATE_MEDIA_ROOT},
}
TEST_STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": TEMP_MEDIA_ROOT},
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
    "private_media": PRIVATE_STORAGE,
    "task_attachments": PRIVATE_STORAGE,
}


@override_settings(
    MEDIA_ROOT=TEMP_MEDIA_ROOT,
    PRIVATE_MEDIA_ROOT=TEMP_PRIVATE_MEDIA_ROOT,
    STORAGES=TEST_STORAGES,
)
class LeaveWorkflowTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)
        shutil.rmtree(TEMP_PRIVATE_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_user(
            username="leave_admin",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="leave_employee",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Anika",
        )
        self.other_employee = User.objects.create_user(
            username="other_employee",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )
        self.client.login(username="leave_employee", password="EmployeePassword123!")

    def leave_dates(self):
        start = timezone.localdate() + timedelta(days=5)
        return start, start + timedelta(days=1)

    def create_request(self, employee=None, start=None, end=None, status=LeaveRequest.Status.PENDING):
        start = start or self.leave_dates()[0]
        end = end or start
        return LeaveRequest.objects.create(
            employee=employee or self.employee,
            leave_type=LeaveRequest.LeaveType.CASUAL,
            start_date=start,
            end_date=end,
            reason="Personal commitment.",
            status=status,
        )

    def test_employee_submits_request_with_attachment_and_sees_history(self):
        start, end = self.leave_dates()
        attachment = SimpleUploadedFile("support.pdf", b"supporting document", content_type="application/pdf")
        response = self.client.post(
            reverse("leave:create"),
            {
                "leave_type": LeaveRequest.LeaveType.SICK,
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "reason": "Please approve my medical leave.",
                "attachment": attachment,
            },
        )
        leave_request = LeaveRequest.objects.get(employee=self.employee)
        self.assertTrue(leave_request.attachment.name.endswith("support.pdf"))
        with self.assertRaises(ValueError):
            _ = leave_request.attachment.url
        self.assertEqual(
            self.client.get(f"/media/{leave_request.attachment.name}").status_code,
            404,
        )
        download = self.client.get(
            reverse("leave:attachment", args=[leave_request.pk])
        )
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["Content-Type"], "application/octet-stream")
        download.close()
        self.client.login(username="other_employee", password="EmployeePassword123!")
        self.assertEqual(
            self.client.get(
                reverse("leave:attachment", args=[leave_request.pk])
            ).status_code,
            403,
        )
        self.client.login(username="leave_admin", password="AdminPassword123!")
        admin_download = self.client.get(
            reverse("leave:attachment", args=[leave_request.pk])
        )
        self.assertEqual(admin_download.status_code, 200)
        admin_download.close()
        self.assertRedirects(response, reverse("leave:list"))
        self.assertEqual(leave_request.status, LeaveRequest.Status.PENDING)
        self.assertEqual(leave_request.history.get().to_status, LeaveRequest.Status.PENDING)

        response = self.client.get(reverse("leave:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please approve my medical leave.")
        self.assertContains(response, "Download supporting attachment")

    def test_employee_cannot_request_invalid_dates_or_view_another_employee_history(self):
        start, end = self.leave_dates()
        response = self.client.post(
            reverse("leave:create"),
            {
                "leave_type": LeaveRequest.LeaveType.CASUAL,
                "start_date": end.isoformat(),
                "end_date": start.isoformat(),
                "reason": "Invalid range",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(LeaveRequest.objects.exists())

        response = self.client.post(
            reverse("leave:create"),
            {
                "leave_type": LeaveRequest.LeaveType.CASUAL,
                "start_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
                "end_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
                "reason": "Past leave",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(LeaveRequest.objects.exists())

        other_request = self.create_request(employee=self.other_employee)
        response = self.client.get(reverse("leave:list"))
        self.assertNotContains(response, other_request.reason)
        self.assertEqual(self.client.post(reverse("leave:decision", args=[other_request.pk]), {"decision": "APPROVED"}).status_code, 403)

    def test_admin_approval_and_rejection_are_recorded_in_history(self):
        approved = self.create_request()
        rejected = self.create_request(start=approved.start_date + timedelta(days=3))
        self.client.logout()
        self.client.login(username="leave_admin", password="AdminPassword123!")
        dashboard_response = self.client.get(reverse("dashboard:admin_dashboard"))
        self.assertEqual(dashboard_response.context["pending_leave_count"], 2)
        self.assertContains(dashboard_response, "Pending Leave Requests")
        list_response = self.client.get(reverse("leave:list"))
        self.assertContains(list_response, "Approve")

        response = self.client.post(
            reverse("leave:decision", args=[approved.pk]),
            {"decision": LeaveRequest.Status.APPROVED, "note": "Coverage confirmed."},
        )
        self.assertRedirects(response, reverse("leave:list"))
        approved.refresh_from_db()
        self.assertEqual(approved.status, LeaveRequest.Status.APPROVED)
        approval = approved.history.get(to_status=LeaveRequest.Status.APPROVED)
        self.assertEqual(approval.changed_by, self.admin)
        self.assertEqual(approval.note, "Coverage confirmed.")

        self.client.post(
            reverse("leave:decision", args=[rejected.pk]),
            {"decision": LeaveRequest.Status.REJECTED, "note": "Insufficient coverage."},
        )
        rejected.refresh_from_db()
        self.assertEqual(rejected.status, LeaveRequest.Status.REJECTED)
        self.assertEqual(rejected.history.get(to_status=LeaveRequest.Status.REJECTED).note, "Insufficient coverage.")

    def test_approved_date_conflicts_are_rejected(self):
        first = self.create_request()
        overlapping = self.create_request(
            start=first.start_date,
            end=first.end_date + timedelta(days=1),
        )
        self.client.logout()
        self.client.login(username="leave_admin", password="AdminPassword123!")
        self.client.post(
            reverse("leave:decision", args=[first.pk]),
            {"decision": LeaveRequest.Status.APPROVED},
        )
        response = self.client.post(
            reverse("leave:decision", args=[overlapping.pk]),
            {"decision": LeaveRequest.Status.APPROVED},
            follow=True,
        )
        overlapping.refresh_from_db()
        self.assertEqual(overlapping.status, LeaveRequest.Status.PENDING)
        self.assertFalse(overlapping.history.filter(to_status=LeaveRequest.Status.APPROVED).exists())

    def test_approved_leave_is_recorded_instead_of_absence_at_finalization(self):
        today = timezone.localdate()
        leave_request = self.create_request(
            start=today,
            end=today,
            status=LeaveRequest.Status.APPROVED,
        )
        finalized_at = timezone.make_aware(
            timezone.datetime.combine(today, timezone.datetime.min.time()).replace(hour=17)
        )
        self.client.logout()
        self.client.login(username="leave_admin", password="AdminPassword123!")
        with patch("django.utils.timezone.now", return_value=finalized_at):
            response = self.client.post(
                reverse("attendance:finalize"),
                {"date": today.isoformat()},
            )
        self.assertRedirects(response, f"{reverse('attendance:daily')}?date={today.isoformat()}")
        record = AttendanceRecord.objects.get(employee=self.employee, date=today)
        self.assertEqual(record.status, AttendanceRecord.Status.ON_LEAVE)
        self.assertFalse(record.finalized_absence)
        self.assertEqual(AttendanceDayFinalization.objects.filter(date=today).count(), 1)
        self.assertEqual(leave_request.status, LeaveRequest.Status.APPROVED)

    def test_approval_reclassifies_generated_absence_and_audits_attendance(self):
        start, end = self.leave_dates()
        leave_request = self.create_request(start=start, end=end)
        record = AttendanceRecord.objects.create(
            employee=self.employee,
            date=start,
            status=AttendanceRecord.Status.ABSENT,
            finalized_absence=True,
        )
        self.client.logout()
        self.client.login(username="leave_admin", password="AdminPassword123!")
        self.client.post(
            reverse("leave:decision", args=[leave_request.pk]),
            {"decision": LeaveRequest.Status.APPROVED},
        )
        record.refresh_from_db()
        self.assertEqual(record.status, AttendanceRecord.Status.ON_LEAVE)
        self.assertFalse(record.finalized_absence)
        audit = AttendanceCorrection.objects.get(record=record)
        self.assertEqual(audit.old_status, AttendanceRecord.Status.ABSENT)
        self.assertEqual(audit.new_status, AttendanceRecord.Status.ON_LEAVE)

    def test_calendar_shows_only_approved_employee_leave(self):
        own = self.create_request(status=LeaveRequest.Status.APPROVED)
        other = self.create_request(
            employee=self.other_employee,
            start=own.start_date + timedelta(days=1),
            status=LeaveRequest.Status.APPROVED,
        )
        response = self.client.get(
            reverse("leave:calendar"),
            {"month": own.start_date.strftime("%Y-%m")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.employee.first_name or self.employee.username)
        self.assertNotContains(response, other.employee.username)
