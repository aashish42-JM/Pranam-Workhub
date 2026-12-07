"""Tests for Project Management, validations, employee scoping, and RBAC."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from clients.models import Client

from .models import Project

User = get_user_model()


class ProjectManagementTests(TestCase):
    """Verify project CRUD, date/client validations, assignments, and RBAC."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_proj",
            email="adminproj@pranam.local",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.emp1 = User.objects.create_user(
            username="emp_one",
            email="emp1@pranam.local",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Aarav",
            last_name="Sharma",
        )
        self.emp2 = User.objects.create_user(
            username="emp_two",
            email="emp2@pranam.local",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Sita",
            last_name="Gurung",
        )
        self.active_client = Client.objects.create(
            name="Apex Motors",
            contact_person="Suman Lama",
            phone="9800000100",
            is_active=True,
        )
        self.inactive_client = Client.objects.create(
            name="Paused Co",
            contact_person="Hari KC",
            phone="9800000200",
            is_active=False,
        )
        self.proj_emp1 = Project.objects.create(
            client=self.active_client,
            name="Showroom Launch Video",
            service_category=Project.ServiceCategory.VIDEO_PRODUCTION,
            start_date="2026-12-01",
            status=Project.Status.ACTIVE,
        )
        self.proj_emp1.assigned_employees.add(self.emp1)

        self.proj_emp2 = Project.objects.create(
            client=self.active_client,
            name="Social Media Monthly Posts",
            service_category=Project.ServiceCategory.DESIGN,
            start_date="2026-12-02",
            status=Project.Status.PLANNING,
        )
        self.proj_emp2.assigned_employees.add(self.emp2)

    def test_admin_can_create_edit_assign_and_update_status(self):
        self.client.login(username="admin_proj", password="AdminPassword123!")

        create_res = self.client.post(
            reverse("projects:project_create"),
            {
                "client": self.active_client.pk,
                "name": "Q1 Scriptwriting Retainer",
                "service_category": Project.ServiceCategory.SCRIPTWRITING,
                "description": "Weekly scripts for reels and explainer videos.",
                "start_date": "2026-12-10",
                "end_date": "2027-01-10",
                "status": Project.Status.PLANNING,
                "assigned_employees": [self.emp1.pk, self.emp2.pk],
            },
        )
        created = Project.objects.get(name="Q1 Scriptwriting Retainer")
        self.assertRedirects(
            create_res, reverse("projects:project_detail", kwargs={"pk": created.pk})
        )
        self.assertEqual(created.assigned_employees.count(), 2)

        # Quick status update
        self.client.post(
            reverse("projects:project_update_status", kwargs={"pk": created.pk}),
            {"status": Project.Status.ACTIVE},
        )
        created.refresh_from_db()
        self.assertEqual(created.status, Project.Status.ACTIVE)

    def test_project_date_and_inactive_client_validations(self):
        self.client.login(username="admin_proj", password="AdminPassword123!")

        # End date before start date
        bad_dates_res = self.client.post(
            reverse("projects:project_create"),
            {
                "client": self.active_client.pk,
                "name": "Invalid Date Project",
                "service_category": Project.ServiceCategory.IT_SERVICES,
                "start_date": "2026-12-15",
                "end_date": "2026-12-01",
                "status": Project.Status.ACTIVE,
            },
        )
        self.assertEqual(bad_dates_res.status_code, 200)
        self.assertFalse(Project.objects.filter(name="Invalid Date Project").exists())

        # Active project under inactive client
        inactive_client_res = self.client.post(
            reverse("projects:project_create"),
            {
                "client": self.inactive_client.pk,
                "name": "Inactive Client Project",
                "service_category": Project.ServiceCategory.IT_SERVICES,
                "start_date": "2026-12-05",
                "status": Project.Status.ACTIVE,
            },
        )
        self.assertEqual(inactive_client_res.status_code, 200)
        self.assertFalse(Project.objects.filter(name="Inactive Client Project").exists())

    def test_employee_only_sees_assigned_projects_and_cannot_modify(self):
        self.client.login(username="emp_one", password="EmployeePassword123!")

        list_res = self.client.get(reverse("projects:project_list"))
        self.assertEqual(list_res.status_code, 200)
        self.assertContains(list_res, "Showroom Launch Video")
        self.assertNotContains(list_res, "Social Media Monthly Posts")

        own_detail = self.client.get(
            reverse("projects:project_detail", kwargs={"pk": self.proj_emp1.pk})
        )
        self.assertEqual(own_detail.status_code, 200)
        self.assertContains(own_detail, "Tasks Belonging to This Project")

        other_detail = self.client.get(
            reverse("projects:project_detail", kwargs={"pk": self.proj_emp2.pk})
        )
        self.assertEqual(other_detail.status_code, 403)

        self.assertEqual(self.client.get(reverse("projects:project_create")).status_code, 403)
        self.assertEqual(
            self.client.get(
                reverse("projects:project_update", kwargs={"pk": self.proj_emp1.pk})
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("projects:project_update_status", kwargs={"pk": self.proj_emp1.pk}),
                {"status": Project.Status.COMPLETED},
            ).status_code,
            403,
        )
