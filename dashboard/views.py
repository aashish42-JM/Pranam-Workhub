"""Role-based dashboard dispatch and views for Pranam WorkHub."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.permissions import admin_required
from attendance.models import AttendanceRecord
from clients.models import Client
from leave.models import LeaveRequest
from projects.models import Project
from tasks.models import Task, TaskStatusHistory

User = get_user_model()

def home_redirect_view(request):
    """Redirect users to login or their role-appropriate dashboard."""
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    if request.user.is_admin:
        return redirect("dashboard:admin_dashboard")
    return redirect("dashboard:employee_dashboard")


@admin_required
def admin_dashboard_view(request):
    """Render the Admin-only operations dashboard."""
    active_users = User.objects.select_related("profile").filter(is_active=True)
    total_employees = User.objects.filter(role=User.Role.EMPLOYEE).count()
    active_employees = User.objects.filter(role=User.Role.EMPLOYEE, is_active=True).count()
    active_clients = Client.objects.filter(is_active=True).count()
    total_clients = Client.objects.count()
    active_projects = Project.objects.filter(
        status__in=[Project.Status.PLANNING, Project.Status.ACTIVE]
    ).count()
    total_projects = Project.objects.count()
    pending_leave_requests = (
        LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING)
        .select_related("employee")
        .order_by("created_at")[:6]
    )
    pending_leave_count = LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING).count()
    pending_approval_statuses = (
        Task.Status.SUBMITTED_FOR_REVIEW,
        Task.Status.UNDER_REVIEW,
    )
    pending_approval_count = Task.objects.filter(
        status__in=pending_approval_statuses
    ).count()
    approval_queue = (
        Task.objects.filter(status__in=pending_approval_statuses)
        .select_related("client", "project")
        .prefetch_related("assigned_employees")
        .order_by("deadline", "pk")[:6]
    )
    workflow_counts = dict(
        Task.objects.values("status")
        .annotate(total=Count("pk"))
        .values_list("status", "total")
    )
    workflow_chart_data = {
        "labels": [label for _, label in Task.Status.choices],
        "counts": [
            workflow_counts.get(status, 0) for status, _ in Task.Status.choices
        ],
    }

    team_roster = [
        {
            "pk": member.pk,
            "name": member.get_full_name() or member.username,
            "initials": member.initials,
            "designation": member.designation or member.get_role_display(),
            "role_label": member.get_role_display(),
            "department": getattr(getattr(member, "profile", None), "department", "") or "—",
            "status_label": "Active" if member.is_active else "Inactive",
            "status_key": "approved" if member.is_active else "revision",
        }
        for member in active_users[:10]
    ]

    context = {
        "active_nav": "admin_dashboard",
        "page_title": "Admin Dashboard",
        "page_subtitle": "Company-wide operations, clients, projects, and team oversight.",
        "pending_leave_requests": pending_leave_requests,
        "pending_leave_count": pending_leave_count,
        "pending_approval_count": pending_approval_count,
        "kpi_cards": [
            {
                "title": "Active Employees",
                "value": str(active_employees),
                "subtitle": f"{total_employees} total employee accounts",
                "icon": "bi-people",
                "tone": "success",
            },
            {
                "title": "Active Clients",
                "value": str(active_clients),
                "subtitle": f"{total_clients} total client organizations",
                "icon": "bi-buildings",
                "tone": "primary",
            },
            {
                "title": "Active Projects",
                "value": str(active_projects),
                "subtitle": f"{total_projects} total projects tracked",
                "icon": "bi-folder2-open",
                "tone": "navy",
            },
            {
                "title": "Pending Approvals",
                "value": str(pending_approval_count),
                "subtitle": "Tasks submitted for review",
                "icon": "bi-patch-check",
                "tone": "warning",
            },
        ],
        "approval_queue": approval_queue,
        "team_roster": team_roster,
        "workflow_chart_data": workflow_chart_data,
        "has_workflow_data": any(workflow_chart_data["counts"]),
    }
    return render(request, "dashboard/admin_dashboard.html", context)


@login_required
def employee_dashboard_view(request):
    """Render the Employee workspace dashboard for the authenticated user."""
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    task_queryset = Task.objects.filter(
        assignment_records__employee=request.user
    ).distinct()
    active_tasks = (
        task_queryset.exclude(
            status__in=(Task.Status.APPROVED, Task.Status.COMPLETED)
        )
        .select_related("client", "project")
        .order_by("deadline", "pk")
    )
    revision_count = task_queryset.filter(
        status=Task.Status.REVISION_REQUESTED
    ).count()
    revision_notes = (
        TaskStatusHistory.objects.filter(
            task__assignment_records__employee=request.user,
            to_status=Task.Status.REVISION_REQUESTED,
        )
        .select_related("task", "changed_by")
        .distinct()
        .order_by("-created_at")[:5]
    )
    assigned_projects = (
        request.user.assigned_projects.select_related("client")
        .order_by("-created_at")[:6]
    )
    active_project_count = request.user.assigned_projects.filter(
        status__in=[Project.Status.PLANNING, Project.Status.ACTIVE]
    ).count()
    attendance_records = AttendanceRecord.objects.filter(
        employee=request.user,
        date__gte=week_start,
        date__lte=today,
        check_in__isnull=False,
        check_out__isnull=False,
    ).only("check_in", "check_out")
    recorded_seconds = sum(
        (record.check_out - record.check_in).total_seconds()
        for record in attendance_records
    )
    weekly_hours = f"{recorded_seconds / 3600:.1f}h"
    today_attendance = AttendanceRecord.objects.filter(
        employee=request.user,
        date=today,
    ).first()
    my_leave_requests = LeaveRequest.objects.filter(
        employee=request.user
    ).order_by("-created_at")[:5]
    pending_leave_count = LeaveRequest.objects.filter(
        employee=request.user,
        status=LeaveRequest.Status.PENDING,
    ).count()

    context = {
        "active_nav": "employee_dashboard",
        "page_title": "My Workspace",
        "page_subtitle": "Track assigned projects, deliverables, revisions, and attendance.",
        "assigned_projects": assigned_projects,
        "kpi_cards": [
            {
                "title": "My Assigned Projects",
                "value": str(active_project_count),
                "subtitle": f"{request.user.assigned_projects.count()} total assigned",
                "icon": "bi-folder2-open",
                "tone": "navy",
            },
            {
                "title": "Assigned Tasks",
                "value": str(active_tasks.count()),
                "subtitle": "Open assignments",
                "icon": "bi-inbox",
                "tone": "primary",
            },
            {
                "title": "Revision Requested",
                "value": str(revision_count),
                "subtitle": "Assignments needing changes",
                "icon": "bi-arrow-repeat",
                "tone": "danger",
            },
            {
                "title": "Hours This Week",
                "value": weekly_hours,
                "subtitle": "Recorded check-in/out hours",
                "icon": "bi-clock-history",
                "tone": "success",
            },
        ],
        "my_tasks": active_tasks[:10],
        "revision_notes": revision_notes,
        "today_attendance": today_attendance,
        "my_leave_requests": my_leave_requests,
        "pending_leave_count": pending_leave_count,
    }
    return render(request, "dashboard/employee_dashboard.html", context)


@login_required
def ui_states_view(request):
    """Render reusable cards, tables, badges, buttons, empty/loading/error states."""
    context = {
        "active_nav": "ui_states",
        "page_title": "UI Components & States",
        "page_subtitle": "Reusable cards, badges, buttons, empty states, loading states, and alerts.",
        "workflow_badges": [
            ("Assigned", "assigned"),
            ("In Progress", "in-progress"),
            ("Submitted for Review", "submitted"),
            ("Under Review", "under-review"),
            ("Revision Requested", "revision"),
            ("Approved", "approved"),
            ("Completed", "completed"),
        ],
    }
    return render(request, "dashboard/ui_states.html", context)
