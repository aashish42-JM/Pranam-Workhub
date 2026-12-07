import smtplib
import tempfile
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clients.models import Client
from leave.models import LeaveRequest
from notifications.models import Notification
from projects.models import Project
from tasks.models import Task, TaskAssignment

User = get_user_model()


class NotificationWorkflowTests(TestCase):
    def setUp(self):
        today = timezone.localdate()
        self.admin = User.objects.create_user(
            username="notification_admin",
            email="admin@example.test",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="notification_employee",
            email="employee@example.test",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Nima",
        )
        self.client_record = Client.objects.create(
            name="Notification Client",
            contact_person="Test Contact",
            phone="9800000022",
        )
        self.project = Project.objects.create(
            client=self.client_record,
            name="Notification Project",
            start_date=today,
            status=Project.Status.ACTIVE,
        )

    def create_task(self, *, deadline=None, status=Task.Status.ASSIGNED):
        today = timezone.localdate()
        task = Task.objects.create(
            title="Prepare notification campaign",
            description="Prepare and submit the campaign.",
            client=self.client_record,
            project=self.project,
            category=Task.Category.DESIGN,
            start_date=today,
            deadline=deadline or today + timedelta(days=5),
            creator=self.admin,
            status=status,
        )
        TaskAssignment.objects.create(task=task, employee=self.employee)
        return task

    def test_assignment_submission_revision_and_approval_notify_the_right_users(self):
        self.client.login(username="notification_admin", password="AdminPassword123!")
        response = self.client.post(
            reverse("tasks:task_create"),
            {
                "title": "New assigned task",
                "description": "Complete the campaign assets.",
                "client": self.client_record.pk,
                "project": self.project.pk,
                "category": Task.Category.DESIGN,
                "priority": Task.Priority.HIGH,
                "start_date": timezone.localdate().isoformat(),
                "deadline": (timezone.localdate() + timedelta(days=5)).isoformat(),
                "estimated_hours": "4",
                "assigned_employees": [self.employee.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        task = Task.objects.get(title="New assigned task")
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.employee,
                category=Notification.Category.TASK_ASSIGNED,
            ).exists()
        )

        with tempfile.TemporaryDirectory() as media_root:
            with tempfile.TemporaryDirectory() as private_root:
                task_storages = settings.STORAGES.copy()
                task_storages["task_attachments"] = {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                    "OPTIONS": {"location": private_root},
                }
                with override_settings(
                    MEDIA_ROOT=media_root,
                    PRIVATE_MEDIA_ROOT=private_root,
                    STORAGES=task_storages,
                ):
                    self.client.login(
                        username="notification_employee",
                        password="EmployeePassword123!",
                    )
                    submit_response = self.client.post(
                        reverse("tasks:task_submit", args=[task.pk]),
                        {
                            "deliverable": SimpleUploadedFile(
                                "first.pdf", b"%PDF-1.4\nfirst"
                            )
                        },
                    )
                    self.assertRedirects(
                        submit_response,
                        reverse("tasks:task_detail", args=[task.pk]),
                    )
                    self.assertEqual(
                        TaskAssignment.objects.get(
                            task=task, employee=self.employee
                        ).status,
                        Task.Status.SUBMITTED_FOR_REVIEW,
                    )
                    self.assertTrue(
                        Notification.objects.filter(
                            recipient=self.admin,
                            category=Notification.Category.WORK_SUBMITTED,
                        ).exists()
                    )

                    self.client.login(
                        username="notification_admin",
                        password="AdminPassword123!",
                    )
                    self.client.post(
                        reverse("tasks:task_revision", args=[task.pk]),
                        {"reason": "Please update the first frame."},
                    )
                    self.assertTrue(
                        Notification.objects.filter(
                            recipient=self.employee,
                            category=Notification.Category.REVISION_REQUESTED,
                        ).exists()
                    )

                    self.client.login(
                        username="notification_employee",
                        password="EmployeePassword123!",
                    )
                    self.client.post(
                        reverse("tasks:task_submit", args=[task.pk]),
                        {
                            "deliverable": SimpleUploadedFile(
                                "second.pdf", b"%PDF-1.4\nsecond"
                            )
                        },
                    )
                    self.client.login(
                        username="notification_admin",
                        password="AdminPassword123!",
                    )
                    self.client.post(
                        reverse("tasks:task_approve", args=[task.pk])
                    )
                    self.client.post(
                        reverse("tasks:task_approve", args=[task.pk])
                    )

        self.assertEqual(
            Notification.objects.filter(
                recipient=self.employee,
                category=Notification.Category.TASK_APPROVED,
            ).count(),
            1,
        )
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.admin,
                category=Notification.Category.WORK_SUBMITTED,
            ).count(),
            2,
        )

    def test_leave_submission_approval_and_rejection_notify_employee_and_admin(self):
        start = timezone.localdate() + timedelta(days=4)
        self.client.login(
            username="notification_employee",
            password="EmployeePassword123!",
        )
        response = self.client.post(
            reverse("leave:create"),
            {
                "leave_type": LeaveRequest.LeaveType.SICK,
                "start_date": start.isoformat(),
                "end_date": start.isoformat(),
                "reason": "Medical appointment.",
            },
        )
        self.assertEqual(response.status_code, 302)
        leave_request = LeaveRequest.objects.get(employee=self.employee)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.admin,
                category=Notification.Category.LEAVE_SUBMITTED,
            ).exists()
        )

        self.client.login(username="notification_admin", password="AdminPassword123!")
        self.client.post(
            reverse("leave:decision", args=[leave_request.pk]),
            {"decision": LeaveRequest.Status.APPROVED},
        )
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.employee,
                category=Notification.Category.LEAVE_APPROVED,
            ).exists()
        )

        rejected = LeaveRequest.objects.create(
            employee=self.employee,
            leave_type=LeaveRequest.LeaveType.UNPAID,
            start_date=start + timedelta(days=2),
            end_date=start + timedelta(days=2),
            reason="Personal leave.",
        )
        self.client.post(
            reverse("leave:decision", args=[rejected.pk]),
            {"decision": LeaveRequest.Status.REJECTED},
        )
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.employee,
                category=Notification.Category.LEAVE_REJECTED,
            ).exists()
        )

    def test_notification_history_read_unread_and_recipient_isolation(self):
        notification = Notification.objects.create(
            recipient=self.employee,
            category=Notification.Category.TASK_ASSIGNED,
            title="Task assigned",
            message="A task is ready.",
            dedupe_key="test-task-assigned",
        )
        other_notification = Notification.objects.create(
            recipient=self.admin,
            category=Notification.Category.WORK_SUBMITTED,
            title="Submitted",
            message="Work is ready.",
            dedupe_key="test-work-submitted",
        )
        self.client.login(
            username="notification_employee",
            password="EmployeePassword123!",
        )
        response = self.client.get(reverse("notifications:list"))
        self.assertContains(response, "Task assigned")
        self.assertEqual(response.context["unread_count"], 1)

        response = self.client.post(
            reverse("notifications:mark", args=[notification.pk]),
            {"action": "read"},
        )
        self.assertEqual(response.status_code, 302)
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

        response = self.client.post(
            reverse("notifications:mark", args=[notification.pk]),
            {"action": "unread"},
        )
        self.assertEqual(response.status_code, 302)
        notification.refresh_from_db()
        self.assertIsNone(notification.read_at)

        self.assertEqual(
            self.client.post(
                reverse("notifications:mark", args=[other_notification.pk]),
                {"action": "read"},
            ).status_code,
            404,
        )

        self.client.post(reverse("notifications:mark_all_read"))
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

    def test_scheduled_reminders_are_idempotent_and_email_is_not_resent(self):
        today = timezone.localdate()
        self.create_task(deadline=today + timedelta(days=1))
        self.create_task(
            deadline=today - timedelta(days=1),
            status=Task.Status.IN_PROGRESS,
        )
        with patch(
            "notifications.management.commands.process_notifications.send_mail",
            return_value=1,
        ) as send_mail:
            call_command("process_notifications")
            call_command("process_notifications")

        self.assertEqual(
            Notification.objects.filter(
                category=Notification.Category.DEADLINE_REMINDER,
                recipient=self.employee,
            ).count(),
            1,
        )
        self.assertEqual(
            Notification.objects.filter(
                category=Notification.Category.TASK_OVERDUE,
                recipient=self.admin,
            ).count(),
            1,
        )
        self.assertEqual(send_mail.call_count, 2)
        self.assertEqual(
            Notification.objects.filter(email_status=Notification.EmailStatus.SENT).count(),
            2,
        )

    def test_email_failures_are_reported_and_retried_after_backoff(self):
        notification = Notification.objects.create(
            recipient=self.employee,
            category=Notification.Category.TASK_ASSIGNED,
            title="Task assigned",
            message="A task is ready.",
            dedupe_key="email-retry-test",
        )
        with patch(
            "notifications.management.commands.process_notifications.send_mail",
            side_effect=smtplib.SMTPException("Temporary SMTP error"),
        ):
            with self.assertRaises(CommandError):
                call_command("process_notifications")
        notification.refresh_from_db()
        self.assertEqual(notification.email_attempts, 1)
        self.assertEqual(notification.email_status, Notification.EmailStatus.QUEUED)
        self.assertIn("Temporary SMTP error", notification.email_error)

        Notification.objects.filter(pk=notification.pk).update(
            email_last_attempt_at=timezone.now() - timedelta(minutes=16)
        )
        with patch(
            "notifications.management.commands.process_notifications.send_mail",
            return_value=1,
        ) as send_mail:
            call_command("process_notifications")
        notification.refresh_from_db()
        self.assertEqual(notification.email_status, Notification.EmailStatus.SENT)
        self.assertEqual(notification.email_attempts, 2)
        send_mail.assert_called_once()
