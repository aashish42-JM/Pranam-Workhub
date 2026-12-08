"""Role-based access control tests for Admin and Employee dashboards."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from clients.models import Client
from projects.models import Project
from tasks.models import Task, TaskAssignment

User = get_user_model()


class DashboardRBACTests(TestCase):
    """Verify dashboard redirects and Admin vs. Employee access boundaries."""

    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin_user",
            email="admin@pranam.local",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="employee_user",
            email="employee@pranam.local",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
        )

    def test_anonymous_user_redirected_to_login(self):
        for route_name in ("root", "dashboard:home", "dashboard:admin_dashboard", "dashboard:employee_dashboard"):
            url = reverse(route_name)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("accounts:login"), response.url)

    def test_admin_accesses_admin_and_employee_dashboards(self):
        self.client.login(username="admin_user", password="AdminPassword123!")

        root_res = self.client.get(reverse("root"))
        self.assertRedirects(root_res, reverse("dashboard:admin_dashboard"))

        admin_res = self.client.get(reverse("dashboard:admin_dashboard"))
        self.assertEqual(admin_res.status_code, 200)
        self.assertContains(admin_res, "Admin Dashboard")

        ui_res = self.client.get(reverse("dashboard:ui_states"))
        self.assertEqual(ui_res.status_code, 200)

    def test_employee_redirected_to_employee_dashboard_and_blocked_from_admin(self):
        self.client.login(username="employee_user", password="EmployeePassword123!")

        root_res = self.client.get(reverse("root"))
        self.assertRedirects(root_res, reverse("dashboard:employee_dashboard"))

        emp_res = self.client.get(reverse("dashboard:employee_dashboard"))
        self.assertEqual(emp_res.status_code, 200)
        self.assertContains(emp_res, "My Workspace")

        admin_res = self.client.get(reverse("dashboard:admin_dashboard"))
        self.assertEqual(admin_res.status_code, 403)

    def test_empty_dashboards_use_zero_values_and_real_empty_states(self):
        self.client.login(username="admin_user", password="AdminPassword123!")
        admin_response = self.client.get(reverse("dashboard:admin_dashboard"))

        self.assertEqual(admin_response.status_code, 200)
        self.assertEqual(
            admin_response.context["workflow_chart_data"]["counts"],
            [0] * 7,
        )
        self.assertFalse(admin_response.context["has_workflow_data"])
        self.assertEqual(admin_response.context["pending_approval_count"], 0)
        self.assertContains(admin_response, "No Task Data")
        self.assertContains(admin_response, "No Pending Approvals")
        self.assertNotContains(admin_response, "Himalayan Brew")
        self.assertNotContains(admin_response, "TechNova Nepal")

        self.client.login(username="employee_user", password="EmployeePassword123!")
        employee_response = self.client.get(reverse("dashboard:employee_dashboard"))

        self.assertEqual(employee_response.status_code, 200)
        card_values = [card["value"] for card in employee_response.context["kpi_cards"]]
        self.assertEqual(card_values, ["0", "0", "0", "0.0h"])
        self.assertIsNone(employee_response.context["today_attendance"])
        self.assertEqual(employee_response.context["pending_leave_count"], 0)
        self.assertContains(employee_response, "No attendance record for today.")
        self.assertContains(employee_response, "No Revision Notes")
        self.assertContains(employee_response, "No Leave Requests")
        self.assertNotContains(employee_response, "09:32 AM")
        self.assertNotContains(employee_response, "Himalayan Brew")

    def test_dashboards_use_persisted_task_and_assignment_data(self):
        client_org = Client.objects.create(
            name="Operations Client",
            contact_person="Test Contact",
            phone="9800000000",
        )
        project = Project.objects.create(
            client=client_org,
            name="Operations Project",
            start_date="2026-12-01",
            status=Project.Status.ACTIVE,
        )
        task = Task.objects.create(
            title="Review actual deliverable",
            description="A persisted task.",
            client=client_org,
            project=project,
            category=Task.Category.DESIGN,
            start_date="2026-12-01",
            deadline="2026-12-20",
            status=Task.Status.SUBMITTED_FOR_REVIEW,
            creator=self.admin,
        )
        TaskAssignment.objects.create(
            task=task,
            employee=self.employee,
            status=Task.Status.SUBMITTED_FOR_REVIEW,
        )

        self.client.login(username="admin_user", password="AdminPassword123!")
        admin_response = self.client.get(reverse("dashboard:admin_dashboard"))
        self.assertEqual(admin_response.context["pending_approval_count"], 1)
        self.assertEqual(list(admin_response.context["approval_queue"]), [task])
        self.assertEqual(
            admin_response.context["workflow_chart_data"]["counts"][2],
            1,
        )

        self.client.login(username="employee_user", password="EmployeePassword123!")
        employee_response = self.client.get(reverse("dashboard:employee_dashboard"))
        self.assertEqual(list(employee_response.context["my_tasks"]), [task])
        self.assertContains(employee_response, "Review actual deliverable")
        self.assertContains(employee_response, "Operations Client")
