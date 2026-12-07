from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from .models import AttendanceCorrection, AttendanceDayFinalization, AttendanceRecord

User = get_user_model()
KATHMANDU = ZoneInfo("Asia/Kathmandu")


class AttendanceWorkflowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="attendance_admin",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="attendance_employee",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Aarav",
        )
        self.client.login(username="attendance_employee", password="EmployeePassword123!")

    def local_datetime(self, day, hour, minute):
        return datetime(2026, 12, day, hour, minute, tzinfo=KATHMANDU)

    def test_check_in_and_out_calculate_duration_and_flags_safely(self):
        check_in_time = self.local_datetime(4, 11, 12)
        check_out_time = self.local_datetime(4, 16, 30)
        with patch("django.utils.timezone.now", return_value=check_in_time):
            response = self.client.post(reverse("attendance:check_in"))
        self.assertRedirects(response, reverse("attendance:my_attendance"))

        record = AttendanceRecord.objects.get(employee=self.employee)
        self.assertEqual(timezone.localtime(record.check_in).strftime("%H:%M"), "11:12")
        self.assertTrue(record.is_late)
        self.assertIsNone(record.duration)
        self.assertEqual(record.duration_display, "Incomplete")

        # A second check-in cannot overwrite the original timestamp.
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 12, 0)):
            self.client.post(reverse("attendance:check_in"))
        record.refresh_from_db()
        self.assertEqual(timezone.localtime(record.check_in).strftime("%H:%M"), "11:12")
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.employee, date=record.date).count(), 1)

        with patch("django.utils.timezone.now", return_value=check_out_time):
            self.client.post(reverse("attendance:check_out"))
        record.refresh_from_db()
        self.assertEqual(record.duration_display, "5h 18m")
        self.assertTrue(record.is_early_departure)

        # Repeated checkout does not modify the completed attendance record.
        saved_check_out = record.check_out
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 16, 45)):
            self.client.post(reverse("attendance:check_out"))
        record.refresh_from_db()
        self.assertEqual(record.check_out, saved_check_out)

    def test_check_out_without_check_in_is_rejected_without_record(self):
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 17, 0)):
            response = self.client.post(reverse("attendance:check_out"))
        self.assertRedirects(response, reverse("attendance:my_attendance"))
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.employee).exists())

    def test_late_grace_boundary_and_kathmandu_timezone(self):
        on_boundary = AttendanceRecord.objects.create(
            employee=self.employee,
            date=date(2026, 12, 4),
            check_in=self.local_datetime(4, 11, 10),
        )
        self.assertFalse(on_boundary.is_late)
        on_boundary.check_in = self.local_datetime(4, 11, 11)
        self.assertTrue(on_boundary.is_late)

        self.client.get(reverse("attendance:my_attendance"))
        response = self.client.get(reverse("attendance:my_attendance"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Kathmandu")

    def test_daily_view_does_not_mark_absence_before_finalization(self):
        self.client.logout()
        self.client.login(username="attendance_admin", password="AdminPassword123!")
        day = "2026-12-04"
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 16, 59)):
            response = self.client.get(reverse("attendance:daily"), {"date": day})
            self.assertEqual(response.status_code, 200)
            self.assertFalse(AttendanceRecord.objects.filter(employee=self.employee, date=day).exists())
            finalize_response = self.client.post(reverse("attendance:finalize"), {"date": day})
        self.assertRedirects(finalize_response, f"{reverse('attendance:daily')}?date={day}")
        self.assertFalse(AttendanceDayFinalization.objects.filter(date=day).exists())
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.employee, date=day).exists())

    def test_admin_must_finalize_after_end_before_absent_is_created(self):
        self.client.logout()
        self.client.login(username="attendance_admin", password="AdminPassword123!")
        day = "2026-12-04"
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 17, 0)):
            response = self.client.post(reverse("attendance:finalize"), {"date": day, "note": "End of day"})
        self.assertRedirects(response, f"{reverse('attendance:daily')}?date={day}")
        finalization = AttendanceDayFinalization.objects.get(date=day)
        absent = AttendanceRecord.objects.get(employee=self.employee, date=day)
        self.assertEqual(finalization.finalized_by, self.admin)
        self.assertEqual(absent.status, AttendanceRecord.Status.ABSENT)
        self.assertTrue(absent.finalized_absence)

        # Finalization is idempotency-protected and an employee cannot check in afterward.
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 17, 1)):
            duplicate = self.client.post(reverse("attendance:finalize"), {"date": day})
        self.assertEqual(AttendanceDayFinalization.objects.filter(date=day).count(), 1)
        self.client.logout()
        self.client.login(username="attendance_employee", password="EmployeePassword123!")
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 17, 2)):
            self.client.post(reverse("attendance:check_in"))
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.employee, date=day).count(), 1)
        self.assertEqual(AttendanceRecord.objects.get(employee=self.employee, date=day).status, AttendanceRecord.Status.ABSENT)

    def test_finalization_preserves_incomplete_checkin_and_future_dates_are_rejected(self):
        day = "2026-12-04"
        self.client.logout()
        self.client.login(username="attendance_admin", password="AdminPassword123!")
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 17, 0)):
            self.client.post(
                reverse("attendance:correction_create"),
                {
                    "employee": self.employee.pk,
                    "date": day,
                    "status": AttendanceRecord.Status.PRESENT,
                    "check_in": "11:00",
                    "check_out": "",
                    "reason": "Recorded employee check-in.",
                },
            )
        original = AttendanceRecord.objects.get(employee=self.employee, date=day)
        self.assertIsNone(original.check_out)

        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 17, 1)):
            self.client.post(reverse("attendance:finalize"), {"date": day})
        original.refresh_from_db()
        self.assertEqual(original.status, AttendanceRecord.Status.PRESENT)
        self.assertFalse(original.finalized_absence)
        self.client.logout()
        self.client.login(username="attendance_employee", password="EmployeePassword123!")
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 17, 2)):
            self.client.post(reverse("attendance:check_out"))
        original.refresh_from_db()
        self.assertIsNone(original.check_out)

        self.client.logout()
        self.client.login(username="attendance_admin", password="AdminPassword123!")
        future_day = "2026-12-05"
        with patch("django.utils.timezone.now", return_value=self.local_datetime(4, 17, 2)):
            self.client.post(reverse("attendance:finalize"), {"date": future_day})
        self.assertFalse(AttendanceDayFinalization.objects.filter(date=future_day).exists())
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.employee, date=future_day).exists())

    def test_admin_cannot_correct_an_absence_before_finalization(self):
        self.client.logout()
        self.client.login(username="attendance_admin", password="AdminPassword123!")
        day = "2026-12-04"
        response = self.client.post(
            reverse("attendance:correction_create"),
            {
                "employee": self.employee.pk,
                "date": day,
                "status": AttendanceRecord.Status.ABSENT,
                "check_in": "",
                "check_out": "",
                "reason": "Absent according to manager.",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.employee, date=day).exists())

    def test_admin_correction_requires_reason_and_keeps_audit_history(self):
        day = "2026-12-04"
        record = AttendanceRecord.objects.create(
            employee=self.employee,
            date=day,
            check_in=self.local_datetime(4, 11, 5),
        )
        self.client.logout()
        self.client.login(username="attendance_admin", password="AdminPassword123!")
        response = self.client.post(
            reverse("attendance:correction", kwargs={"pk": record.pk}),
            {
                "status": AttendanceRecord.Status.PRESENT,
                "check_in": "11:00",
                "check_out": "17:00",
                "reason": "Corrected per manager-approved timesheet.",
            },
        )
        self.assertRedirects(response, reverse("attendance:daily"))
        record.refresh_from_db()
        self.assertEqual(timezone.localtime(record.check_in).strftime("%H:%M"), "11:00")
        self.assertEqual(timezone.localtime(record.check_out).strftime("%H:%M"), "17:00")
        audit = AttendanceCorrection.objects.get(record=record)
        self.assertEqual(audit.corrected_by, self.admin)
        self.assertIn("manager-approved", audit.reason)
        self.assertEqual(timezone.localtime(audit.old_check_in).strftime("%H:%M"), "11:05")

    def test_only_admins_can_open_team_dashboard_or_correct_records(self):
        self.assertEqual(self.client.get(reverse("attendance:daily")).status_code, 403)
        self.assertEqual(self.client.post(reverse("attendance:finalize"), {"date": "2026-12-04"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("attendance:monthly")).status_code, 403)

    def test_monthly_report_uses_finalized_absence_counts(self):
        AttendanceRecord.objects.create(
            employee=self.employee,
            date="2026-12-01",
            status=AttendanceRecord.Status.ABSENT,
            finalized_absence=False,
        )
        self.client.logout()
        self.client.login(username="attendance_admin", password="AdminPassword123!")
        response = self.client.get(reverse("attendance:monthly"), {"month": "2026-12"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["report_rows"][0]["absent"], 0)
