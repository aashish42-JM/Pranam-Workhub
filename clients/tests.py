"""Tests for Client Management, Brand Assets, validations, and RBAC."""

import shutil
import tempfile
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from projects.models import Project
from trash.models import TrashItem

from .models import Client, ClientBrandAsset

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
class ClientManagementTests(TestCase):
    """Verify client CRUD, brand assets, search/filter, and role boundaries."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)
        shutil.rmtree(TEMP_PRIVATE_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_client",
            email="admin@pranam.local",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="emp_client",
            email="emp@pranam.local",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )
        self.assigned_client = Client.objects.create(
            name="Everest Mart",
            industry="Retail",
            contact_person="Nabin Shrestha",
            email="nabin@everestmart.local",
            phone="9800000010",
            is_active=True,
        )
        self.unassigned_client = Client.objects.create(
            name="MedCare Clinic",
            industry="Healthcare",
            contact_person="Dr. Rita Karki",
            email="rita@medcare.local",
            phone="9800000020",
            is_active=True,
        )
        self.project = Project.objects.create(
            client=self.assigned_client,
            name="Holiday Reels Campaign",
            start_date="2026-12-01",
            status=Project.Status.ACTIVE,
        )
        self.project.assigned_employees.add(self.employee)

    def test_admin_can_create_edit_filter_and_toggle_client(self):
        self.client.login(username="admin_client", password="AdminPassword123!")

        create_res = self.client.post(
            reverse("clients:client_create"),
            {
                "name": "TechNova Nepal",
                "industry": "Technology",
                "contact_person": "Bikash Adhikari",
                "email": "bikash@technova.local",
                "phone": "9800000030",
                "brand_colors": "#0F2342, #2563EB",
                "is_active": True,
            },
        )
        created = Client.objects.get(name="TechNova Nepal")
        self.assertRedirects(create_res, reverse("clients:client_detail", kwargs={"pk": created.pk}))

        # Filter by search query
        search_res = self.client.get(reverse("clients:client_list"), {"q": "TechNova"})
        self.assertContains(search_res, "TechNova Nepal")
        self.assertNotContains(search_res, "MedCare Clinic")

        # Toggle inactive
        self.client.post(reverse("clients:client_toggle_active", kwargs={"pk": created.pk}))
        created.refresh_from_db()
        self.assertFalse(created.is_active)

    def test_admin_can_upload_and_delete_valid_brand_asset_and_reject_invalid_ext(self):
        self.client.login(username="admin_client", password="AdminPassword123!")

        valid_pdf = SimpleUploadedFile(
            "brand_guide.pdf", b"%PDF-1.4 sample content", content_type="application/pdf"
        )
        upload_res = self.client.post(
            reverse("clients:brand_asset_upload", kwargs={"pk": self.assigned_client.pk}),
            {
                "title": "Everest Brand Guide",
                "asset_type": ClientBrandAsset.AssetType.GUIDELINE,
                "file": valid_pdf,
            },
        )
        self.assertRedirects(
            upload_res, reverse("clients:client_detail", kwargs={"pk": self.assigned_client.pk})
        )
        asset = ClientBrandAsset.objects.get(title="Everest Brand Guide")
        self.assertRaises(ValueError, lambda: asset.file.url)
        self.assertEqual(
            self.client.get(
                f"/media/{asset.file.name}"
            ).status_code,
            404,
        )
        asset_download = self.client.get(
            reverse(
                "clients:brand_asset_download",
                kwargs={"pk": self.assigned_client.pk, "asset_pk": asset.pk},
            )
        )
        self.assertEqual(asset_download.status_code, 200)
        self.assertEqual(asset_download["Content-Type"], "application/octet-stream")
        asset_download.close()
        self.client.login(username="emp_client", password="EmployeePassword123!")
        employee_download = self.client.get(
            reverse(
                "clients:brand_asset_download",
                kwargs={"pk": self.assigned_client.pk, "asset_pk": asset.pk},
            )
        )
        self.assertEqual(employee_download.status_code, 200)
        employee_download.close()
        self.client.login(username="admin_client", password="AdminPassword123!")

        # Reject .exe upload
        bad_file = SimpleUploadedFile("malware.exe", b"MZ", content_type="application/octet-stream")
        self.client.post(
            reverse("clients:brand_asset_upload", kwargs={"pk": self.assigned_client.pk}),
            {
                "title": "Blocked Script",
                "asset_type": ClientBrandAsset.AssetType.OTHER,
                "file": bad_file,
            },
        )
        self.assertFalse(ClientBrandAsset.objects.filter(title="Blocked Script").exists())

        # Delete valid asset
        delete_url = reverse(
            "clients:brand_asset_delete",
            kwargs={"pk": self.assigned_client.pk, "asset_pk": asset.pk},
        )
        confirmation = self.client.get(delete_url)
        self.assertContains(confirmation, "I agree to move this item to Trash.")
        rejected = self.client.post(delete_url)
        self.assertEqual(rejected.status_code, 200)
        response = self.client.post(delete_url, {"confirm_delete": "yes"})
        self.assertRedirects(
            response,
            reverse("clients:client_detail", kwargs={"pk": self.assigned_client.pk}),
        )
        self.assertTrue(ClientBrandAsset.objects.filter(pk=asset.pk).exists())
        self.assertTrue(TrashItem.objects.filter(object_id=str(asset.pk)).exists())
        self.assertTrue(asset.file.storage.exists(asset.file.name))

    def test_employee_scoped_client_access_and_admin_actions_blocked(self):
        self.client.login(username="emp_client", password="EmployeePassword123!")

        list_res = self.client.get(reverse("clients:client_list"))
        self.assertEqual(list_res.status_code, 200)
        self.assertContains(list_res, "Everest Mart")
        self.assertNotContains(list_res, "MedCare Clinic")

        allowed_detail = self.client.get(
            reverse("clients:client_detail", kwargs={"pk": self.assigned_client.pk})
        )
        self.assertEqual(allowed_detail.status_code, 200)

        blocked_detail = self.client.get(
            reverse("clients:client_detail", kwargs={"pk": self.unassigned_client.pk})
        )
        self.assertEqual(blocked_detail.status_code, 403)

        self.assertEqual(self.client.get(reverse("clients:client_create")).status_code, 403)
        self.assertEqual(
            self.client.get(
                reverse("clients:client_update", kwargs={"pk": self.assigned_client.pk})
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("clients:client_toggle_active", kwargs={"pk": self.assigned_client.pk})
            ).status_code,
            403,
        )

    def test_client_logo_and_asset_downloads_follow_client_access(self):
        logo_data = BytesIO()
        Image.new("RGB", (2, 2), color="green").save(logo_data, format="PNG")
        self.assigned_client.logo.save(
            "client.png",
            ContentFile(logo_data.getvalue()),
            save=True,
        )
        asset = ClientBrandAsset.objects.create(
            client=self.unassigned_client,
            title="Restricted Asset",
            uploaded_by=self.admin,
        )
        asset.file.save("private.pdf", ContentFile(b"%PDF-1.4 private"), save=True)

        self.client.login(username="emp_client", password="EmployeePassword123!")
        allowed_logo = self.client.get(
            reverse("clients:client_logo", kwargs={"pk": self.assigned_client.pk})
        )
        self.assertEqual(allowed_logo.status_code, 200)
        self.assertEqual(allowed_logo["Content-Type"], "image/png")
        allowed_logo.close()
        self.assertEqual(
            self.client.get(
                reverse("clients:client_logo", kwargs={"pk": self.unassigned_client.pk})
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse(
                    "clients:brand_asset_download",
                    kwargs={"pk": self.unassigned_client.pk, "asset_pk": asset.pk},
                )
            ).status_code,
            403,
        )
