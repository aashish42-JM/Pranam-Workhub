"""Role-based dashboard dispatch and views for Pranam WorkHub."""

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from accounts.permissions import admin_required
from clients.models import Client
from leave.models import LeaveRequest
from projects.models import Project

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
                "title": "Pending Approvals (Sample)",
                "value": "4",
                "subtitle": "Task approval module in Phase 5",
                "icon": "bi-patch-check",
                "tone": "warning",
            },
        ],
        "approval_queue": [
            {
                "title": "Diwali Promo Reel — Final Cut",
                "client": "Everest Mart",
                "service": "Reels & Video Editing",
                "assignee": "Aarav Sharma",
                "initials": "AS",
                "status": "Submitted for Review",
                "status_key": "submitted",
                "due_date": "Dec 04, 2026",
            },
            {
                "title": "December Carousel Posts (5x)",
                "client": "TechNova Nepal",
                "service": "Social Media Designing",
                "assignee": "Sita Gurung",
                "initials": "SG",
                "status": "Under Review",
                "status_key": "under-review",
                "due_date": "Dec 04, 2026",
            },
        ],
        "team_roster": team_roster,
        "workflow_chart_data": {
            "labels": [
                "Assigned",
                "In Progress",
                "Submitted",
                "Under Review",
                "Revision Requested",
                "Approved",
                "Completed",
            ],
            "counts": [4, 6, 2, 2, 2, 3, 9],
        },
    }
    return render(request, "dashboard/admin_dashboard.html", context)


@login_required
def employee_dashboard_view(request):
    """Render the Employee workspace dashboard for the authenticated user."""
    assigned_projects = (
        request.user.assigned_projects.select_related("client")
        .order_by("-created_at")[:6]
    )
    active_project_count = request.user.assigned_projects.filter(
        status__in=[Project.Status.PLANNING, Project.Status.ACTIVE]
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
                "title": "Assigned Tasks (Sample)",
                "value": "5",
                "subtitle": "Task module activates next phase",
                "icon": "bi-inbox",
                "tone": "primary",
            },
            {
                "title": "Revision Requested (Sample)",
                "value": "1",
                "subtitle": "Requires updated cut",
                "icon": "bi-arrow-repeat",
                "tone": "danger",
            },
            {
                "title": "Hours This Week (Sample)",
                "value": "31.5h",
                "subtitle": "Target: 40.0h weekly",
                "icon": "bi-clock-history",
                "tone": "success",
            },
        ],
        "my_tasks": [
            {
                "title": "Himalayan Brew Reel v2",
                "client": "Himalayan Brew",
                "project": "Q4 Reels Campaign",
                "status": "Revision Requested",
                "status_key": "revision",
                "priority": "High",
                "due_date": "Dec 04, 2026",
            },
            {
                "title": "Product Launch Motion Graphics",
                "client": "TechNova Nepal",
                "project": "Product Launch Video",
                "status": "In Progress",
                "status_key": "in-progress",
                "priority": "High",
                "due_date": "Dec 05, 2026",
            },
            {
                "title": "Diwali Promo Reel — Final Cut",
                "client": "Everest Mart",
                "project": "Festival Marketing",
                "status": "Submitted for Review",
                "status_key": "submitted",
                "priority": "Medium",
                "due_date": "Dec 04, 2026",
            },
        ],
        "upcoming_calendar": [
            {
                "date": "Dec 04",
                "platform": "Instagram Reels",
                "title": "Everest Mart Festival Offer Reel",
                "status": "Submitted",
            },
            {
                "date": "Dec 05",
                "platform": "Facebook & LinkedIn",
                "title": "TechNova Feature Teaser Clip",
                "status": "In Production",
            },
        ],
        "revision_notes": [
            {
                "task": "Himalayan Brew Reel v2",
                "reviewer": "Pranam Admin",
                "note": "Tighten intro hook (0:00–0:04) and brighten logo end-slate.",
                "time": "Today, 04:15 PM",
            }
        ],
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
