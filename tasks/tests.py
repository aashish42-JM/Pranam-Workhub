from importlib import import_module

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import default_storage, storages
from django.test import Client as DjangoClient, TestCase
from django.urls import reverse

from clients.models import Client
from projects.models import Project

from .models import Task, TaskAssignment, TaskAttachment

User = get_user_model()


class TaskManagementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_task",
            email="admin_task@pranam.local",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.emp1 = User.objects.create_user(
            username="emp_task_1",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Aarav",
        )
        self.emp2 = User.objects.create_user(
            username="emp_task_2",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Sita",
        )
        self.client_org = Client.objects.create(
            name="Everest Mart",
            contact_person="Test Contact",
            phone="9800000001",
        )
        self.project = Project.objects.create(
            client=self.client_org,
            name="Festival Campaign",
            start_date="2026-12-01",
            status=Project.Status.ACTIVE,
        )
        self.legacy_file_names = []

    def tearDown(self):
        for attachment in TaskAttachment.objects.all():
            attachment.file.delete(save=False)
        for name in self.legacy_file_names:
            default_storage.delete(name)
        super().tearDown()

    def _create_team_task(self):
        self.client.login(username="admin_task", password="AdminPassword123!")
        response = self.client.post(
            reverse("tasks:task_create"),
            {
                "title": "Create campaign launch assets",
                "description": "Prepare the reels and final social posts.",
                "client": self.client_org.pk,
                "project": self.project.pk,
                "category": Task.Category.DESIGN,
                "priority": Task.Priority.HIGH,
                "start_date": "2026-12-01",
                "deadline": "2026-12-20",
                "estimated_hours": "12",
                "assigned_employees": [self.emp1.pk, self.emp2.pk],
            },
        )
        task = Task.objects.get(title="Create campaign launch assets")
        self.assertRedirects(response, reverse("tasks:task_detail", kwargs={"pk": task.pk}))
        self.assertEqual(task.assignment_records.count(), 2)
        return task

    def test_team_assignment_individual_progress_submit_and_admin_approval(self):
        task = self._create_team_task()

        self.client.login(username="emp_task_1", password="EmployeePassword123!")
        self.client.post(reverse("tasks:task_start", kwargs={"pk": task.pk}))
        self.client.post(reverse("tasks:task_progress", kwargs={"pk": task.pk}), {"progress": "65"})

        task.refresh_from_db()
        assignment1 = TaskAssignment.objects.get(task=task, employee=self.emp1)
        assignment2 = TaskAssignment.objects.get(task=task, employee=self.emp2)
        self.assertEqual(assignment1.progress, 65)
        self.assertEqual(assignment1.status, Task.Status.IN_PROGRESS)
        self.assertEqual(assignment2.progress, 0)

        deliverable = SimpleUploadedFile(
            "final.jpg",
            b"\xff\xd8\xff\xe0valid-jpeg",
            content_type="image/jpeg",
        )
        self.client.post(
            reverse("tasks:task_submit", kwargs={"pk": task.pk}),
            {"deliverable": deliverable},
        )
        assignment1.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(assignment1.status, Task.Status.SUBMITTED_FOR_REVIEW)
        self.assertEqual(task.status, Task.Status.SUBMITTED_FOR_REVIEW)
        self.assertTrue(task.attachments.filter(original_name="final.jpg").exists())

        self.client.post(reverse("tasks:task_approve", kwargs={"pk": task.pk}))
        self.assertEqual(
            self.client.post(reverse("tasks:task_approve", kwargs={"pk": task.pk})).status_code,
            403,
        )

        self.client.login(username="admin_task", password="AdminPassword123!")
        self.client.post(reverse("tasks:task_review", kwargs={"pk": task.pk}))
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.UNDER_REVIEW)

        self.client.post(reverse("tasks:task_approve", kwargs={"pk": task.pk}), {"note": "Approved"})
        task.refresh_from_db()
        assignment1.refresh_from_db()
        self.assertEqual(task.status, Task.Status.COMPLETED)
        self.assertEqual(assignment1.status, Task.Status.COMPLETED)
        self.assertEqual(task.status_history.filter(to_status=Task.Status.APPROVED).count(), 1)

    def test_revision_request_and_reassignment_history(self):
        task = self._create_team_task()

        self.client.login(username="emp_task_1", password="EmployeePassword123!")
        self.client.post(
            reverse("tasks:task_submit", kwargs={"pk": task.pk}),
            {
                "deliverable": SimpleUploadedFile(
                    "draft.pdf",
                    b"%PDF-1.4\nvalid pdf",
                    content_type="application/pdf",
                )
            },
        )

        self.client.login(username="admin_task", password="AdminPassword123!")
        self.client.post(reverse("tasks:task_review", kwargs={"pk": task.pk}))
        self.client.post(
            reverse("tasks:task_revision", kwargs={"pk": task.pk}),
            {"reason": "Replace the cover frame and tighten the opening."},
        )
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.REVISION_REQUESTED)

        self.client.post(
            reverse("tasks:task_update", kwargs={"pk": task.pk}),
            {
                "title": task.title,
                "description": task.description,
                "client": task.client_id,
                "project": task.project_id,
                "category": task.category,
                "priority": task.priority,
                "start_date": task.start_date,
                "deadline": task.deadline,
                "estimated_hours": task.estimated_hours,
                "assigned_employees": [self.emp2.pk],
            },
        )
        self.assertFalse(TaskAssignment.objects.filter(task=task, employee=self.emp1).exists())
        self.assertTrue(TaskAssignment.objects.filter(task=task, employee=self.emp2).exists())
        self.assertTrue(task.reassignment_history.exists())

    def test_invalid_uploads_are_rejected_without_submitting_work(self):
        task = self._create_team_task()
        self.client.login(username="emp_task_1", password="EmployeePassword123!")

        response = self.client.post(
            reverse("tasks:task_submit", kwargs={"pk": task.pk}),
            {
                "deliverable": SimpleUploadedFile(
                    "script.html",
                    b"<script>alert(1)</script>",
                    content_type="text/html",
                )
            },
        )

        self.assertRedirects(
            response,
            reverse("tasks:task_detail", kwargs={"pk": task.pk}),
        )
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.ASSIGNED)
        self.assertFalse(task.attachments.exists())

        self.client.post(
            reverse("tasks:task_submit", kwargs={"pk": task.pk}),
            {
                "deliverable": SimpleUploadedFile(
                    "fake.pdf",
                    b"<html>not a PDF</html>",
                    content_type="application/pdf",
                )
            },
        )
        self.assertFalse(task.attachments.exists())

    def test_task_attachments_are_private_and_authorized_downloads_are_attachments(self):
        task = self._create_team_task()
        self.client.login(username="emp_task_1", password="EmployeePassword123!")
        self.client.post(
            reverse("tasks:task_submit", kwargs={"pk": task.pk}),
            {
                "deliverable": SimpleUploadedFile(
                    "final.pdf",
                    b"%PDF-1.4\nprivate deliverable",
                    content_type="application/pdf",
                )
            },
        )
        attachment = TaskAttachment.objects.get(task=task)
        download_url = reverse(
            "tasks:attachment_download",
            kwargs={"attachment_pk": attachment.pk},
        )

        response = self.client.get(download_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/octet-stream")
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4\nprivate deliverable")
        with self.assertRaises(ValueError):
            _ = attachment.file.url

        outsider = User.objects.create_user(
            username="task_outsider",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(download_url).status_code, 403)

    def test_task_upload_post_requires_csrf_token(self):
        task = self._create_team_task()
        csrf_client = DjangoClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.emp1)

        response = csrf_client.post(
            reverse("tasks:task_submit", kwargs={"pk": task.pk}),
            {
                "deliverable": SimpleUploadedFile(
                    "valid.pdf",
                    b"%PDF-1.4\ncontent",
                    content_type="application/pdf",
                )
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(task.attachments.exists())

    def test_attachment_migration_moves_legacy_media_to_private_storage(self):
        task = self._create_team_task()
        old_name = default_storage.save(
            "task_attachments/legacy-migration-check.pdf",
            ContentFile(b"%PDF-1.4\nlegacy"),
        )
        self.legacy_file_names.append(old_name)
        attachment = TaskAttachment.objects.create(
            task=task,
            uploaded_by=self.admin,
            kind=TaskAttachment.Kind.REFERENCE,
            file=old_name,
            original_name="legacy-migration-check.pdf",
        )
        migration = import_module(
            "tasks.migrations.0002_alter_taskattachment_file"
        )

        migration.move_task_attachments_to_private_storage(django_apps, None)
        migration.move_task_attachments_to_private_storage(django_apps, None)

        attachment.refresh_from_db()
        private_storage = storages["task_attachments"]
        self.assertTrue(private_storage.exists(attachment.file.name))
        self.assertTrue(default_storage.exists(old_name))
        with private_storage.open(attachment.file.name, "rb") as moved_file:
            self.assertEqual(moved_file.read(), b"%PDF-1.4\nlegacy")
