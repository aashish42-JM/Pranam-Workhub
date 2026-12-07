"""Role-based access control tests for Admin and Employee dashboards."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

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
