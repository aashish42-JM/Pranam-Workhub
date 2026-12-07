import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from clients.models import Client
from projects.models import Project
from tasks.models import Task, TaskAssignment

from .models import ContentCalendarItem, ManagedFile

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
class FileAndCalendarTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)
        shutil.rmtree(TEMP_PRIVATE_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_user(
            username="phase6_admin",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="phase6_employee",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )
        self.other_employee = User.objects.create_user(
            username="phase6_other",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )
        self.client_org = Client.objects.create(
            name="Phase Six Client",
            contact_person="Test Contact",
            phone="9800000001",
        )
        self.project = Project.objects.create(
            client=self.client_org,
            name="December Campaign",
            start_date="2026-12-01",
            status=Project.Status.ACTIVE,
        )
        self.project.assigned_employees.add(self.employee)
        self.task = Task.objects.create(
            title="Edit launch reel",
            description="Edit and deliver the launch reel.",
            client=self.client_org,
            project=self.project,
            category=Task.Category.REELS_EDITING,
            priority=Task.Priority.HIGH,
            start_date="2026-12-01",
            deadline="2026-12-10",
            estimated_hours="4",
            creator=self.admin,
        )
        TaskAssignment.objects.create(task=self.task, employee=self.employee)

    def test_upload_validation_version_history_and_private_download(self):
        self.client.login(username="phase6_admin", password="AdminPassword123!")
        valid = SimpleUploadedFile("launch.mp4", b"video-data", content_type="video/mp4")
        response = self.client.post(
            reverse("content:file_upload"),
            {
                "title": "Launch reel final",
                "kind": ManagedFile.Kind.VIDEO,
                "client": self.client_org.pk,
                "project": self.project.pk,
                "task": self.task.pk,
                "file": valid,
            },
        )
        managed = ManagedFile.objects.get(title="Launch reel final")
        self.assertRedirects(response, reverse("content:file_detail", kwargs={"pk": managed.pk}))
        self.assertEqual(managed.version, 1)
        self.assertEqual(managed.history.count(), 1)
        with self.assertRaises(ValueError):
            _ = managed.file.url
        self.assertEqual(
            self.client.get(f"/media/{managed.file.name}").status_code,
            404,
        )
        private_download = self.client.get(
            reverse("content:file_download", kwargs={"pk": managed.pk})
        )
        self.assertEqual(private_download["Content-Type"], "application/octet-stream")
        private_download.close()

        response = self.client.post(
            reverse("content:file_version", kwargs={"pk": managed.pk}),
            {"file": SimpleUploadedFile("launch-v2.mp4", b"video-data-v2", content_type="video/mp4")},
        )
        self.assertEqual(response.status_code, 302)
        latest = ManagedFile.objects.filter(version_group=managed.version_group).order_by("-version").first()
        self.assertEqual(latest.version, 2)
        self.assertEqual(latest.history.filter(action="NEW_VERSION").count(), 1)

        invalid = SimpleUploadedFile("notes.exe", b"bad", content_type="application/octet-stream")
        response = self.client.post(
            reverse("content:file_upload"),
            {
                "title": "Unsupported",
                "kind": ManagedFile.Kind.OTHER,
                "client": self.client_org.pk,
                "file": invalid,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ManagedFile.objects.filter(title="Unsupported").exists())

        self.client.login(username="phase6_employee", password="EmployeePassword123!")
        download = self.client.get(reverse("content:file_download", kwargs={"pk": managed.pk}))
        self.assertEqual(download.status_code, 200)

        self.client.login(username="phase6_other", password="EmployeePassword123!")
        denied = self.client.get(reverse("content:file_download", kwargs={"pk": managed.pk}))
        self.assertEqual(denied.status_code, 403)

    def test_calendar_separates_production_and_publishing(self):
        item = ContentCalendarItem.objects.create(
            client=self.client_org,
            project=self.project,
            platform=ContentCalendarItem.Platform.INSTAGRAM,
            content_type=ContentCalendarItem.ContentType.REEL,
            title="Launch Reel",
            caption="Launching soon",
            assigned_creator=self.employee,
            shooting_date="2026-12-15",
            editing_deadline="2026-12-20",
            publication_date="2026-12-22",
            production_status=ContentCalendarItem.ProductionStatus.EDITING,
            publishing_status=ContentCalendarItem.PublishingStatus.SCHEDULED,
            created_by=self.admin,
        )

        self.client.login(username="phase6_employee", password="EmployeePassword123!")
        response = self.client.post(
            reverse("content:calendar_update", kwargs={"pk": item.pk}),
            {},
        )
        self.assertEqual(response.status_code, 403)

        month = self.client.get(reverse("content:calendar"), {"view": "month", "month": "2026-12"})
        self.assertContains(month, "Launch Reel")

        self.client.login(username="phase6_admin", password="AdminPassword123!")
        response = self.client.post(
            reverse("content:calendar_update", kwargs={"pk": item.pk}),
            {
                "client": self.client_org.pk,
                "project": self.project.pk,
                "platform": ContentCalendarItem.Platform.INSTAGRAM,
                "content_type": ContentCalendarItem.ContentType.REEL,
                "title": "Launch Reel",
                "caption": "Launching soon",
                "script": "Opening shot...",
                "assigned_creator": self.employee.pk,
                "shooting_date": "2026-12-15",
                "editing_deadline": "2026-12-20",
                "publication_date": "2026-12-22",
                "production_status": ContentCalendarItem.ProductionStatus.APPROVED,
                "publishing_status": ContentCalendarItem.PublishingStatus.PUBLISHED,
                "published_url": "https://example.com/reel",
            },
        )
        self.assertRedirects(response, reverse("content:calendar"))
        item.refresh_from_db()
        self.assertEqual(item.production_status, ContentCalendarItem.ProductionStatus.APPROVED)
        self.assertEqual(item.publishing_status, ContentCalendarItem.PublishingStatus.PUBLISHED)
        self.assertEqual(item.published_url, "https://example.com/reel")
