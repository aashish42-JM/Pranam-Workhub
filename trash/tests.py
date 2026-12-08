import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.contrib import admin
from django.core.files.base import ContentFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from attendance.models import AttendanceCorrection, AttendanceDayFinalization, AttendanceRecord
from clients.models import Client
from content.models import ManagedFile
from leave.models import LeaveRequest
from notifications.models import Notification
from projects.models import Project
from tasks.models import Task

from .models import TrashItem
from .services import move_to_trash

User = get_user_model()
TEMP_PRIVATE_MEDIA_ROOT = tempfile.mkdtemp()
PRIVATE_STORAGE = {
    "BACKEND": "django.core.files.storage.FileSystemStorage",
    "OPTIONS": {"location": TEMP_PRIVATE_MEDIA_ROOT},
}
TEST_STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": tempfile.mkdtemp()},
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
    "private_media": PRIVATE_STORAGE,
    "task_attachments": PRIVATE_STORAGE,
}


@override_settings(
    PRIVATE_MEDIA_ROOT=TEMP_PRIVATE_MEDIA_ROOT,
    STORAGES=TEST_STORAGES,
)
class TrashManagementTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_PRIVATE_MEDIA_ROOT, ignore_errors=True)
        shutil.rmtree(TEST_STORAGES["default"]["OPTIONS"]["location"], ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_user(
            username="trash_admin",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="trash_employee",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )
        self.client_record = Client.objects.create(
            name="Trash Test Client",
            contact_person="Test Contact",
            phone="9800000000",
        )
        self.file_record = ManagedFile.objects.create(
            title="Confidential working file",
            client=self.client_record,
            original_name="working.txt",
        )
        self.file_record.file.save(
            "working.txt",
            ContentFile(b"retain this file while it is in Trash"),
            save=True,
        )

    def test_only_admins_can_open_trash(self):
        self.client.login(
            username="trash_employee",
            password="EmployeePassword123!",
        )

        self.assertEqual(self.client.get(reverse("trash:list")).status_code, 403)

    def test_registered_business_admins_cannot_bypass_trash(self):
        request = RequestFactory().get("/admin/")
        request.user = self.admin
        models = (
            User,
            Client,
            Project,
            Task,
            Notification,
            AttendanceRecord,
            AttendanceDayFinalization,
            AttendanceCorrection,
            LeaveRequest,
        )

        for model in models:
            with self.subTest(model=model.__name__):
                self.assertFalse(
                    admin.site._registry[model].has_delete_permission(request)
                )

        client_asset_inline_class = admin.site._registry[Client].inlines[0]
        client_asset_inline = client_asset_inline_class(Client, admin.site)
        self.assertFalse(client_asset_inline.has_delete_permission(request))

    def test_move_restore_and_purge_file_preserve_it_until_explicit_purge(self):
        self.client.login(username="trash_admin", password="AdminPassword123!")
        file_url = reverse("content:file_detail", kwargs={"pk": self.file_record.pk})
        delete_url = reverse("content:file_delete", kwargs={"pk": self.file_record.pk})
        original_path = self.file_record.file.name
        storage = self.file_record.file.storage

        confirmation = self.client.get(delete_url)
        self.assertContains(confirmation, "I agree to move this item to Trash.")
        rejected = self.client.post(delete_url)
        self.assertEqual(rejected.status_code, 200)
        self.assertTrue(storage.exists(original_path))

        moved = self.client.post(delete_url, {"confirm_delete": "yes"})
        self.assertRedirects(moved, reverse("content:file_list"))
        trash_item = TrashItem.objects.get(object_id=str(self.file_record.pk))
        self.assertTrue(storage.exists(original_path))
        self.assertEqual(self.client.get(file_url).status_code, 404)
        self.assertContains(self.client.get(reverse("trash:list")), "Confidential working file")

        restored = self.client.post(reverse("trash:restore", args=[trash_item.pk]))
        self.assertRedirects(restored, reverse("trash:list"))
        self.assertTrue(storage.exists(original_path))
        self.assertEqual(self.client.get(file_url).status_code, 200)
        self.assertFalse(TrashItem.objects.filter(pk=trash_item.pk).exists())

        move_to_trash(self.file_record, self.admin)
        trash_item = TrashItem.objects.get(object_id=str(self.file_record.pk))
        unconfirmed = self.client.post(reverse("trash:purge", args=[trash_item.pk]))
        self.assertRedirects(unconfirmed, reverse("trash:list"))
        self.assertTrue(ManagedFile.objects.filter(pk=self.file_record.pk).exists())
        self.assertTrue(storage.exists(original_path))

        with self.captureOnCommitCallbacks(execute=True):
            purged = self.client.post(
                reverse("trash:purge", args=[trash_item.pk]),
                {"confirm_purge": "yes"},
            )
        self.assertRedirects(purged, reverse("trash:list"))
        self.assertFalse(ManagedFile.objects.filter(pk=self.file_record.pk).exists())
        self.assertFalse(TrashItem.objects.filter(pk=trash_item.pk).exists())
        self.assertFalse(storage.exists(original_path))
