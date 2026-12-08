from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from attendance.models import AttendanceRecord
from clients.models import Client
from leave.models import LeaveRequest
from projects.models import Project
from tasks.models import Task, TaskAssignment, TaskStatusHistory

User = get_user_model()
KATHMANDU = ZoneInfo("Asia/Kathmandu")


class ReportsWorkflowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="reports_admin",
            password="AdminPassword123!",
            role=User.Role.ADMIN,
        )
        self.employee = User.objects.create_user(
            username="reports_employee",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Mira",
        )
        self.other_employee = User.objects.create_user(
            username="reports_other",
            password="EmployeePassword123!",
            role=User.Role.EMPLOYEE,
            first_name="Ravi",
        )
        self.client_one = Client.objects.create(
            name="Reports Client One",
            contact_person="One Contact",
            phone="9800000031",
        )
        self.client_two = Client.objects.create(
            name="Reports Client Two",
            contact_person="Two Contact",
            phone="9800000032",
        )
        today = timezone.localdate()
        self.project_one = Project.objects.create(
            client=self.client_one,
            name="Reports Project One",
            start_date=today - timedelta(days=10),
            status=Project.Status.ACTIVE,
        )
        self.project_two = Project.objects.create(
            client=self.client_two,
            name="Reports Project Two",
            start_date=today - timedelta(days=10),
            status=Project.Status.ACTIVE,
        )
        self.today = today

    def test_empty_reports_use_zero_metrics_and_empty_chart_states(self):
        self.client.login(username="reports_admin", password="AdminPassword123!")
        response = self.client.get(reverse("reports:home"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_tasks"], 0)
        self.assertEqual(response.context["completed_count"], 0)
        self.assertEqual(response.context["work_hours"], 0)
        self.assertFalse(response.context["task_status_chart_has_data"])
        self.assertFalse(response.context["client_chart_has_data"])
        self.assertFalse(response.context["work_hours_chart_has_data"])
        self.assertContains(response, "No Task Data")
        self.assertContains(response, "No Client Task Data")
        self.assertContains(response, "No Work-Hour Data")

    def create_task(self, title, *, status, deadline, employee=None, client=None, project=None):
        client = client or self.client_one
        project = project or self.project_one
        task = Task.objects.create(
            title=title,
            description=title,
            client=client,
            project=project,
            category=Task.Category.DESIGN,
            start_date=min(deadline, self.today),
            deadline=deadline,
            creator=self.admin,
            status=status,
        )
        TaskAssignment.objects.create(
            task=task,
            employee=employee or self.employee,
        )
        return task

    def add_completion_history(self, task):
        return TaskStatusHistory.objects.create(
            task=task,
            from_status=Task.Status.APPROVED,
            to_status=Task.Status.COMPLETED,
            changed_by=self.admin,
            note="Approved completion.",
        )

    def test_admin_task_metrics_and_on_time_rate_use_completion_history(self):
        on_time = self.create_task(
            "Completed on time",
            status=Task.Status.COMPLETED,
            deadline=self.today + timedelta(days=2),
        )
        late = self.create_task(
            "Completed late",
            status=Task.Status.COMPLETED,
            deadline=self.today - timedelta(days=1),
        )
        self.create_task(
            "Completed without audit",
            status=Task.Status.COMPLETED,
            deadline=self.today + timedelta(days=3),
        )
        self.create_task(
            "Pending task",
            status=Task.Status.ASSIGNED,
            deadline=self.today + timedelta(days=1),
        )
        self.create_task(
            "Review task",
            status=Task.Status.SUBMITTED_FOR_REVIEW,
            deadline=self.today + timedelta(days=1),
        )
        self.create_task(
            "Overdue task",
            status=Task.Status.IN_PROGRESS,
            deadline=self.today - timedelta(days=2),
        )
        self.add_completion_history(on_time)
        self.add_completion_history(late)

        self.client.login(username="reports_admin", password="AdminPassword123!")
        response = self.client.get(
            reverse("reports:home"),
            {
                "start_date": (self.today - timedelta(days=4)).isoformat(),
                "end_date": (self.today + timedelta(days=4)).isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_tasks"], 6)
        self.assertEqual(response.context["completed_count"], 3)
        self.assertEqual(response.context["pending_count"], 2)
        self.assertEqual(response.context["awaiting_approval_count"], 1)
        self.assertEqual(response.context["overdue_count"], 1)
        self.assertEqual(response.context["eligible_completed"], 2)
        self.assertEqual(response.context["on_time_completed"], 1)
        self.assertEqual(response.context["on_time_rate"], 50.0)
        self.assertContains(response, "Tasks by Client")
        self.assertContains(response, "completion history are excluded")
        self.assertContains(response, "Counts, not a productivity score")

    def test_filters_limit_admin_tasks_and_employee_data_is_always_private(self):
        own_task = self.create_task(
            "Employee own task",
            status=Task.Status.ASSIGNED,
            deadline=self.today,
        )
        self.create_task(
            "Other employee task",
            status=Task.Status.ASSIGNED,
            deadline=self.today,
            employee=self.other_employee,
            client=self.client_two,
            project=self.project_two,
        )

        self.client.login(username="reports_admin", password="AdminPassword123!")
        response = self.client.get(
            reverse("reports:home"),
            {
                "start_date": self.today.isoformat(),
                "end_date": self.today.isoformat(),
                "client": self.client_one.pk,
                "employee": self.employee.pk,
            },
        )
        self.assertEqual(response.context["total_tasks"], 1)
        self.assertEqual(response.context["employee_task_history"][0], own_task)

        self.client.login(
            username="reports_employee",
            password="EmployeePassword123!",
        )
        response = self.client.get(
            reverse("reports:home"),
            {
                "start_date": self.today.isoformat(),
                "end_date": self.today.isoformat(),
                "employee": self.other_employee.pk,
            },
        )
        self.assertEqual(response.context["total_tasks"], 1)
        self.assertContains(response, "Employee own task")
        self.assertNotContains(response, "Other employee task")
        self.assertFalse(response.context["is_admin"])

    def test_attendance_hours_exclude_incomplete_and_leave_days_clip_to_period(self):
        start = self.today - timedelta(days=3)
        check_in = timezone.make_aware(
            datetime.combine(self.today, time(9, 0)),
            KATHMANDU,
        )
        check_out = timezone.make_aware(
            datetime.combine(self.today, time(17, 0)),
            KATHMANDU,
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            date=self.today,
            check_in=check_in,
            check_out=check_out,
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            date=self.today - timedelta(days=1),
            check_in=check_in - timedelta(days=1),
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            date=start,
            status=AttendanceRecord.Status.ABSENT,
            finalized_absence=True,
        )
        AttendanceRecord.objects.create(
            employee=self.employee,
            date=start + timedelta(days=1),
            status=AttendanceRecord.Status.ON_LEAVE,
        )
        LeaveRequest.objects.create(
            employee=self.employee,
            leave_type=LeaveRequest.LeaveType.CASUAL,
            start_date=start - timedelta(days=3),
            end_date=self.today + timedelta(days=3),
            reason="Extended leave.",
            status=LeaveRequest.Status.APPROVED,
        )

        self.client.login(
            username="reports_employee",
            password="EmployeePassword123!",
        )
        response = self.client.get(
            reverse("reports:home"),
            {
                "start_date": start.isoformat(),
                "end_date": self.today.isoformat(),
            },
        )
        self.assertEqual(response.context["work_hours"], 8.0)
        self.assertEqual(response.context["completed_shift_count"], 1)
        self.assertEqual(response.context["incomplete_count"], 1)
        self.assertEqual(response.context["absent_count"], 1)
        self.assertEqual(response.context["on_leave_count"], 1)
        self.assertEqual(response.context["leave_approved_count"], 1)
        self.assertEqual(response.context["approved_leave_days"], 4)

    def test_reversed_date_range_is_reported_without_silently_filtering(self):
        self.create_task(
            "Visible task",
            status=Task.Status.ASSIGNED,
            deadline=self.today,
        )
        self.client.login(username="reports_admin", password="AdminPassword123!")
        response = self.client.get(
            reverse("reports:home"),
            {
                "start_date": (self.today + timedelta(days=2)).isoformat(),
                "end_date": self.today.isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_tasks"], 1)
        self.assertContains(response, "start date must be on or before the end date")
