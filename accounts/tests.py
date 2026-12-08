"""Tests for custom User, EmployeeProfile, authentication, and RBAC."""

import json
import re
import shutil
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.files.storage import FileSystemStorage
from django.test import Client as DjangoClient, TestCase, override_settings
from django.urls import reverse

from PIL import Image

from clients.models import Client
from projects.models import Project
from tasks.models import Task, TaskAssignment
from trash.models import TrashItem

from .models import EmployeeProfile
from .views import employee_deletion_blockers

User = get_user_model()


def build_storage_overrides(media_root, private_media_root):
    private_storage = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": str(private_media_root)},
    }
    return {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(media_root)},
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
        "private_media": private_storage,
        "task_attachments": private_storage,
    }


def png_content():
    buffer = BytesIO()
    Image.new("RGB", (2, 2), color="blue").save(buffer, format="PNG")
    return buffer.getvalue()


class CustomUserAndProfileTests(TestCase):
    """Verify User role defaults, profile creation signal, and superuser setup."""

    def test_create_user_defaults_to_employee_and_creates_profile(self):
        user = User.objects.create_user(
            username="editor1",
            email="editor1@pranam.local",
            password="StrongTestPassword123!",
            first_name="Aarav",
            last_name="Sharma",
            designation="Video Editor",
        )
        self.assertEqual(user.role, User.Role.EMPLOYEE)
        self.assertTrue(user.is_employee)
        self.assertFalse(user.is_admin)
        self.assertFalse(user.can_approve_tasks)
        self.assertTrue(EmployeeProfile.objects.filter(user=user).exists())
        self.assertEqual(user.initials, "AS")

    def test_create_superuser_defaults_to_admin_role(self):
        admin_user = User.objects.create_superuser(
            username="admin1",
            email="admin@pranam.local",
            password="StrongAdminPassword123!",
        )
        self.assertEqual(admin_user.role, User.Role.ADMIN)
        self.assertTrue(admin_user.is_admin)
        self.assertTrue(admin_user.can_approve_tasks)


class AuthenticationFlowTests(TestCase):
    """Verify login, role-based redirects, logout, password change, and reset."""

    def setUp(self):
        self.admin_password = "AdminPassword123!"
        self.employee_password = "EmployeePassword123!"
        self.admin_user = User.objects.create_user(
            username="pranam_admin",
            email="admin@pranam.local",
            password=self.admin_password,
            role=User.Role.ADMIN,
            first_name="Pranam",
            last_name="Admin",
        )
        self.employee_user = User.objects.create_user(
            username="aarav_editor",
            email="aarav@pranam.local",
            password=self.employee_password,
            role=User.Role.EMPLOYEE,
            first_name="Aarav",
            last_name="Sharma",
        )

    def test_login_page_uses_the_workhub_logo(self):
        response = self.client.get(reverse("accounts:login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "/static/images/logo.jpeg")

    def test_admin_login_redirects_to_admin_dashboard(self):
        with self.assertLogs("accounts.audit", level="INFO") as audit_logs:
            response = self.client.post(
                reverse("accounts:login"),
                {"username": "pranam_admin", "password": self.admin_password},
                follow=True,
            )
        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, reverse("dashboard:admin_dashboard"))
        self.assertIn("auth.login.success", audit_logs.output[0])

    def test_failed_login_is_audited_without_logging_the_password(self):
        with self.assertLogs("accounts.audit", level="WARNING") as audit_logs:
            self.client.post(
                reverse("accounts:login"),
                {"username": "pranam_admin", "password": "do-not-log-this"},
            )

        self.assertIn("auth.login.failure", audit_logs.output[0])
        self.assertNotIn("do-not-log-this", audit_logs.output[0])

    def test_employee_login_redirects_to_employee_dashboard(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "aarav_editor", "password": self.employee_password},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertRedirects(response, reverse("dashboard:employee_dashboard"))

    def test_inactive_employee_cannot_login(self):
        self.employee_user.is_active = False
        self.employee_user.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("accounts:login"),
            {"username": "aarav_editor", "password": self.employee_password},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_logout_clears_session_and_redirects_to_login(self):
        self.client.login(username="aarav_editor", password=self.employee_password)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_authenticated_user_can_change_password(self):
        self.client.login(username="aarav_editor", password=self.employee_password)
        new_password = "NewEmployeePassword456!"
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": self.employee_password,
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.employee_user.refresh_from_db()
        self.assertTrue(self.employee_user.check_password(new_password))

    def test_temporary_password_requires_change_before_workspace_access(self):
        self.employee_user.must_change_password = True
        self.employee_user.save(update_fields=["must_change_password"])
        self.client.login(username="aarav_editor", password=self.employee_password)

        response = self.client.get(reverse("accounts:profile"))
        self.assertRedirects(response, reverse("accounts:password_change"))

        new_password = "ChangedEmployeePassword456!"
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": self.employee_password,
                "new_password1": new_password,
                "new_password2": new_password,
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.employee_user.refresh_from_db()
        self.assertFalse(self.employee_user.must_change_password)
        self.assertTrue(self.employee_user.check_password(new_password))

    def test_demo_account_session_is_ended_when_debug_is_disabled(self):
        self.employee_user.is_demo_account = True
        self.employee_user.save(update_fields=["is_demo_account"])
        self.client.login(username="aarav_editor", password=self.employee_password)

        with override_settings(DEBUG=False):
            response = self.client.get(reverse("accounts:profile"))
            login_response = self.client.post(
                reverse("accounts:login"),
                {"username": "aarav_editor", "password": self.employee_password},
            )

        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(login_response.status_code, 200)
        self.assertFalse(login_response.wsgi_request.user.is_authenticated)

    def test_tokenized_password_reset_flow(self):
        response = self.client.post(
            reverse("accounts:password_reset"),
            {"email": "aarav@pranam.local"},
        )
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r"(/accounts/reset/[^\s]+/)", mail.outbox[0].body)
        self.assertIsNotNone(match)
        reset_url = match.group(1)

        # Follow confirm URL (Django redirects to set-password token session URL)
        confirm_get = self.client.get(reset_url, follow=True)
        self.assertEqual(confirm_get.status_code, 200)

        new_password = "ResetStrongPassword789!"
        confirm_post = self.client.post(
            confirm_get.redirect_chain[-1][0],
            {"new_password1": new_password, "new_password2": new_password},
        )
        self.assertRedirects(confirm_post, reverse("accounts:password_reset_complete"))

        self.employee_user.refresh_from_db()
        self.assertTrue(self.employee_user.check_password(new_password))


class EmployeeManagementAndRBACTests(TestCase):
    """Verify Admin-only employee CRUD, activation toggle, and strict employee isolation."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_mgr",
            email="adminmgr@pranam.local",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="sita_design",
            email="sita@pranam.local",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Sita",
            last_name="Gurung",
            designation="Social Media Designer",
        )

    def test_anonymous_redirects_to_login_on_protected_pages(self):
        protected_urls = [
            reverse("accounts:profile"),
            reverse("accounts:employee_list"),
            reverse("accounts:employee_create"),
        ]
        for url in protected_urls:
            response = self.client.get(url)
            self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")

    def test_employee_blocked_from_admin_employee_management_pages(self):
        self.client.login(username="sita_design", password="EmployeePassword123!")

        admin_only_urls = [
            reverse("accounts:employee_list"),
            reverse("accounts:employee_create"),
            reverse("accounts:employee_detail", kwargs={"pk": self.employee.pk}),
            reverse("accounts:employee_update", kwargs={"pk": self.employee.pk}),
            reverse("accounts:employee_delete", kwargs={"pk": self.employee.pk}),
        ]
        for url in admin_only_urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 403, f"Expected 403 for {url}")

        toggle_res = self.client.post(
            reverse("accounts:employee_toggle_active", kwargs={"pk": self.employee.pk})
        )
        self.assertEqual(toggle_res.status_code, 403)
        delete_res = self.client.post(
            reverse("accounts:employee_delete", kwargs={"pk": self.employee.pk})
        )
        self.assertEqual(delete_res.status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.employee.pk).exists())

    def test_admin_can_delete_employee_without_business_history(self):
        self.client.login(username="admin_mgr", password="AdminPassword123!")
        delete_url = reverse("accounts:employee_delete", kwargs={"pk": self.employee.pk})

        confirmation = self.client.get(delete_url)
        self.assertEqual(confirmation.status_code, 200)
        self.assertContains(confirmation, "Sita Gurung")
        self.assertContains(confirmation, "sita_design")
        self.assertContains(confirmation, "sita@pranam.local")
        self.assertContains(confirmation, "I agree to move this employee account to Trash.")
        self.assertTrue(User.objects.filter(pk=self.employee.pk).exists())

        unconfirmed = self.client.post(delete_url)
        self.assertEqual(unconfirmed.status_code, 200)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.is_active)

        response = self.client.post(delete_url, {"confirm_delete": "yes"})
        self.assertRedirects(response, reverse("accounts:employee_list"))
        self.employee.refresh_from_db()
        self.assertFalse(self.employee.is_active)
        self.assertTrue(EmployeeProfile.objects.filter(user_id=self.employee.pk).exists())
        self.assertTrue(TrashItem.objects.filter(object_id=str(self.employee.pk)).exists())
        self.assertEqual(
            self.client.get(
                reverse("accounts:employee_update", kwargs={"pk": self.employee.pk})
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse(
                    "accounts:employee_toggle_active",
                    kwargs={"pk": self.employee.pk},
                )
            ).status_code,
            404,
        )

    def test_employee_deletion_requires_csrf_on_post(self):
        csrf_client = DjangoClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        delete_url = reverse("accounts:employee_delete", kwargs={"pk": self.employee.pk})
        csrf_client.get(delete_url)
        csrf_response = csrf_client.post(delete_url)

        self.assertEqual(csrf_response.status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.employee.pk).exists())

        csrf_token = csrf_client.cookies["csrftoken"].value
        response = csrf_client.post(
            delete_url,
            {"confirm_delete": "yes", "csrfmiddlewaretoken": csrf_token},
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertRedirects(response, reverse("accounts:employee_list"))
        self.employee.refresh_from_db()
        self.assertFalse(self.employee.is_active)

    def test_employee_trash_preserves_linked_business_history_as_a_bundle(self):
        client_org = Client.objects.create(
            name="Retention Test Client",
            contact_person="Test Contact",
            phone="9800000000",
        )
        project = Project.objects.create(
            client=client_org,
            name="Retention Test Project",
            start_date="2026-12-01",
        )
        task = Task.objects.create(
            title="Retained task",
            description="Business history must remain.",
            client=client_org,
            project=project,
            category=Task.Category.OTHER,
            start_date="2026-12-01",
            deadline="2026-12-10",
            status=Task.Status.COMPLETED,
            creator=self.admin,
        )
        assignment = TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
            status=Task.Status.COMPLETED,
        )
        self.client.login(username="admin_mgr", password="AdminPassword123!")
        delete_url = reverse("accounts:employee_delete", kwargs={"pk": self.employee.pk})

        get_response = self.client.get(delete_url)
        self.assertContains(get_response, "Linked records will be preserved")
        self.assertContains(get_response, "1 task assignments")
        self.assertTrue(User.objects.filter(pk=self.employee.pk).exists())
        self.assertTrue(TaskAssignment.objects.filter(pk=assignment.pk).exists())
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())

        post_response = self.client.post(delete_url, {"confirm_delete": "yes"})
        self.assertRedirects(post_response, reverse("accounts:employee_list"))
        self.employee.refresh_from_db()
        self.assertFalse(self.employee.is_active)
        self.assertTrue(User.objects.filter(pk=self.employee.pk).exists())
        self.assertTrue(TaskAssignment.objects.filter(pk=assignment.pk).exists())
        self.assertTrue(Task.objects.filter(pk=task.pk).exists())
        trash_item = TrashItem.objects.get(object_id=str(self.employee.pk))
        self.assertEqual(
            trash_item.related_records,
            [
                {"model": "tasks", "field": "assigned employees", "count": 1},
                {"model": "task assignments", "field": "employee", "count": 1},
            ],
        )
        restored = self.client.post(reverse("trash:restore", args=[trash_item.pk]))
        self.assertRedirects(restored, reverse("trash:list"))
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.is_active)
        self.assertTrue(TaskAssignment.objects.filter(pk=assignment.pk).exists())

    def test_last_active_admin_is_blocked_from_deletion(self):
        blockers = employee_deletion_blockers(self.admin)

        self.assertIn(
            "The last active administrator account cannot be deleted.",
            blockers,
        )

    def test_admin_can_create_edit_and_toggle_employee_account(self):
        self.client.login(username="admin_mgr", password="AdminPassword123!")

        create_res = self.client.post(
            reverse("accounts:employee_create"),
            {
                "username": "rohan_dev",
                "first_name": "Rohan",
                "last_name": "Thapa",
                "email": "rohan@pranam.local",
                "role": User.Role.EMPLOYEE,
                "designation": "IT & Web Specialist",
                "phone": "9800000001",
                "employee_code": "PRN-005",
                "department": "IT & Technical",
                "joining_date": "2026-12-01",
                "password1": "StrongUserPass123!",
                "password2": "StrongUserPass123!",
            },
        )
        created_user = User.objects.get(username="rohan_dev")
        self.assertRedirects(
            create_res, reverse("accounts:employee_detail", kwargs={"pk": created_user.pk})
        )
        self.assertEqual(created_user.profile.employee_code, "PRN-005")
        self.assertEqual(created_user.profile.department, "IT & Technical")

        # Deactivate employee
        toggle_off = self.client.post(
            reverse("accounts:employee_toggle_active", kwargs={"pk": created_user.pk})
        )
        self.assertRedirects(
            toggle_off, reverse("accounts:employee_detail", kwargs={"pk": created_user.pk})
        )
        created_user.refresh_from_db()
        self.assertFalse(created_user.is_active)

        # Reactivate employee
        self.client.post(
            reverse("accounts:employee_toggle_active", kwargs={"pk": created_user.pk})
        )
        created_user.refresh_from_db()
        self.assertTrue(created_user.is_active)

    def test_admin_cannot_deactivate_self(self):
        self.client.login(username="admin_mgr", password="AdminPassword123!")
        self.client.post(
            reverse("accounts:employee_toggle_active", kwargs={"pk": self.admin.pk})
        )
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_employee_can_edit_own_profile_without_escalating_role(self):
        self.client.login(username="sita_design", password="EmployeePassword123!")
        response = self.client.post(
            reverse("accounts:profile_edit"),
            {
                "first_name": "Sita",
                "last_name": "Gurung",
                "email": "sita.updated@pranam.local",
                "phone": "9811111111",
                "emergency_contact": "9822222222",
                "address": "Kathmandu",
                "bio": "Social media designer",
                "role": User.Role.ADMIN,  # Attempted privilege escalation must be ignored
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.email, "sita.updated@pranam.local")
        self.assertEqual(self.employee.role, User.Role.EMPLOYEE)


PRIVATE_TEST_ROOT = Path(tempfile.mkdtemp(prefix="workhub-private-media-tests-"))
PRIVATE_TEST_MEDIA_ROOT = PRIVATE_TEST_ROOT / "public"
PRIVATE_TEST_STORAGE_ROOT = PRIVATE_TEST_ROOT / "private"


@override_settings(
    MEDIA_ROOT=PRIVATE_TEST_MEDIA_ROOT,
    PRIVATE_MEDIA_ROOT=PRIVATE_TEST_STORAGE_ROOT,
    STORAGES=build_storage_overrides(
        PRIVATE_TEST_MEDIA_ROOT,
        PRIVATE_TEST_STORAGE_ROOT,
    ),
)
class PrivateMediaAndBackupTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(PRIVATE_TEST_ROOT, ignore_errors=True)

    def setUp(self):
        self.admin = User.objects.create_user(
            username="private_admin",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="private_employee",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )
        self.other_employee = User.objects.create_user(
            username="private_other",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )

    def test_avatar_is_private_and_available_only_to_owner_or_admin(self):
        profile = self.employee.profile
        profile.avatar.save("employee.png", ContentFile(png_content()), save=True)

        self.client.login(username="private_employee", password="EmployeePassword123!")
        avatar_url = reverse("accounts:employee_avatar", args=[self.employee.pk])
        response = self.client.get(avatar_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        response.close()
        self.assertContains(self.client.get(reverse("accounts:profile")), avatar_url)
        with self.assertRaises(ValueError):
            _ = profile.avatar.url
        self.assertEqual(
            self.client.get(f"/media/{profile.avatar.name}").status_code,
            404,
        )

        denied = self.client.get(
            reverse("accounts:employee_avatar", args=[self.other_employee.pk])
        )
        self.assertEqual(denied.status_code, 403)

        self.client.login(username="private_admin", password="AdminPassword123!")
        admin_response = self.client.get(avatar_url)
        self.assertEqual(admin_response.status_code, 200)
        admin_response.close()

    def test_existing_media_migration_copies_files_and_is_restart_safe(self):
        from django.apps import apps
        from django.db import connection

        from clients.models import Client
        from pranam_workhub.private_media_migrations import move_model_files

        source = FileSystemStorage(location=PRIVATE_TEST_MEDIA_ROOT)
        old_name = source.save(
            "clients/logos/legacy.png",
            ContentFile(png_content()),
        )
        client = Client.objects.create(
            name="Migration Client",
            contact_person="Test Contact",
            phone="9800000000",
            logo=old_name,
        )

        schema_editor = SimpleNamespace(connection=connection)
        move_model_files(
            apps,
            schema_editor,
            "clients",
            "Client",
            "logo",
        )
        move_model_files(
            apps,
            schema_editor,
            "clients",
            "Client",
            "logo",
        )

        client.refresh_from_db()
        destination = FileSystemStorage(location=PRIVATE_TEST_STORAGE_ROOT)
        self.assertTrue(source.exists(old_name))
        self.assertTrue(destination.exists(client.logo.name))
        with source.open(old_name, "rb") as source_file:
            source_bytes = source_file.read()
        with destination.open(client.logo.name, "rb") as destination_file:
            self.assertEqual(destination_file.read(), source_bytes)
        self.assertEqual(client.logo.name, old_name)

    def test_backup_command_creates_database_and_private_media_bundle(self):
        backup_root = PRIVATE_TEST_ROOT / "backups"
        private_storage = FileSystemStorage(location=PRIVATE_TEST_STORAGE_ROOT)
        private_storage.save("backup-fixture.bin", ContentFile(b"private media fixture"))
        database = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "workhub",
            "USER": "workhub_backup",
            "PASSWORD": "secret:with\\special",
            "HOST": "db.internal",
            "PORT": "5432",
            "OPTIONS": {"sslmode": "require"},
        }
        owner_sid = "S-1-5-21-1000"

        def fake_pg_dump(command, **kwargs):
            executable = str(command[0]).lower()
            if "whoami" in executable:
                return SimpleNamespace(
                    returncode=0,
                    stdout=f'"WORKHUB\\backup","{owner_sid}"\n',
                    stderr="",
                )
            if "icacls" in executable:
                if len(command) == 2:
                    return SimpleNamespace(
                        returncode=0,
                        stdout=f"{command[1]} WORKHUB\\backup:(F)\n",
                        stderr="",
                    )
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            self.assertNotIn(database["PASSWORD"], command)
            passfile_path = Path(kwargs["env"]["PGPASSFILE"])
            passfile_contents = passfile_path.read_text(encoding="utf-8")
            self.assertIn(r"secret\:with\\special", passfile_contents)
            dump_path = Path(command[command.index("--file") + 1])
            dump_path.write_bytes(b"postgres custom format")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with override_settings(
            MEDIA_ROOT=PRIVATE_TEST_MEDIA_ROOT,
            PRIVATE_MEDIA_ROOT=PRIVATE_TEST_STORAGE_ROOT,
            STORAGES=build_storage_overrides(
                PRIVATE_TEST_MEDIA_ROOT,
                PRIVATE_TEST_STORAGE_ROOT,
            ),
        ):
            with patch(
                "accounts.management.commands.backup_workhub.connection",
                SimpleNamespace(vendor="postgresql"),
            ), patch(
                "accounts.management.commands.backup_workhub.settings.DATABASES",
                {"default": database},
            ), patch(
                "accounts.management.commands.backup_workhub.subprocess.run",
                side_effect=fake_pg_dump,
            ):
                call_command("backup_workhub", destination=str(backup_root))

        backup_dirs = list(backup_root.glob("pranam-workhub-*"))
        self.assertEqual(len(backup_dirs), 1)
        backup_dir = backup_dirs[0]
        self.assertTrue((backup_dir / "database.dump").is_file())
        self.assertTrue((backup_dir / "public-media.tar.gz").is_file())
        manifest = json.loads((backup_dir / "COMPLETED.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["media_backend"], "filesystem")
        with tarfile.open(backup_dir / "private-media.tar.gz", "r:gz") as archive:
            self.assertEqual(
                archive.extractfile("private_media/backup-fixture.bin").read(),
                b"private media fixture",
            )

    def test_s3_backup_refuses_public_access_configuration(self):
        from accounts.management.commands.backup_workhub import Command

        class InsecureBucketClient:
            def get_public_access_block(self, **kwargs):
                return {
                    "PublicAccessBlockConfiguration": {
                        "BlockPublicAcls": True,
                        "IgnorePublicAcls": True,
                        "BlockPublicPolicy": True,
                        "RestrictPublicBuckets": False,
                    }
                }

        storage = SimpleNamespace(
            bucket_name="live-media",
            connection=SimpleNamespace(
                meta=SimpleNamespace(client=InsecureBucketClient())
            ),
        )
        with patch.dict(
            "os.environ",
            {"WORKHUB_BACKUP_S3_BUCKET": "backup-media"},
        ):
            with self.assertRaisesRegex(CommandError, "four S3 backup-bucket"):
                Command()._validate_s3_backup_bucket(storage)

    def test_backup_command_refuses_sqlite(self):
        with self.assertRaises(CommandError):
            call_command(
                "backup_workhub",
                destination=str(PRIVATE_TEST_ROOT / "sqlite-backup"),
            )
