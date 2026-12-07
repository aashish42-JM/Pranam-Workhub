"""Views for Project Management (CRUD, team assignment, and task visibility)."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.permissions import ActiveLoginRequiredMixin, AdminRequiredMixin, admin_required
from clients.models import Client

from .forms import ProjectForm
from .models import Project

User = get_user_model()


class ProjectListView(ActiveLoginRequiredMixin, ListView):
    """List projects with filtering (Employees only see projects assigned to them)."""

    model = Project
    template_name = "projects/project_list.html"
    context_object_name = "projects"
    paginate_by = 12

    def get_queryset(self):
        user = self.request.user
        qs = Project.objects.select_related("client").prefetch_related("assigned_employees")
        if not user.is_admin:
            qs = qs.filter(assigned_employees=user)

        query = (self.request.GET.get("q") or "").strip()
        client_id = (self.request.GET.get("client") or "").strip()
        status = (self.request.GET.get("status") or "").strip()
        category = (self.request.GET.get("category") or "").strip()
        employee_id = (self.request.GET.get("employee") or "").strip()

        if query:
            qs = qs.filter(
                Q(name__icontains=query)
                | Q(description__icontains=query)
                | Q(client__name__icontains=query)
            )
        if client_id.isdigit():
            qs = qs.filter(client_id=int(client_id))
        if status in Project.Status.values:
            qs = qs.filter(status=status)
        if category in Project.ServiceCategory.values:
            qs = qs.filter(service_category=category)
        if user.is_admin and employee_id.isdigit():
            qs = qs.filter(assigned_employees__id=int(employee_id))

        return qs.distinct().order_by("-created_at", "name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        base_qs = Project.objects.all() if user.is_admin else Project.objects.filter(assigned_employees=user)

        client_options = (
            Client.objects.filter(is_active=True).order_by("name")
            if user.is_admin
            else Client.objects.filter(projects__assigned_employees=user).distinct().order_by("name")
        )

        context.update(
            {
                "active_nav": "projects",
                "page_title": "Projects",
                "page_subtitle": "Track client deliverables, timelines, and assigned team members.",
                "search_query": (self.request.GET.get("q") or "").strip(),
                "selected_client": (self.request.GET.get("client") or "").strip(),
                "selected_status": (self.request.GET.get("status") or "").strip(),
                "selected_category": (self.request.GET.get("category") or "").strip(),
                "selected_employee": (self.request.GET.get("employee") or "").strip(),
                "client_options": client_options,
                "status_choices": Project.Status.choices,
                "category_choices": Project.ServiceCategory.choices,
                "employee_options": User.objects.filter(is_active=True).order_by("first_name", "username")
                if user.is_admin
                else User.objects.none(),
                "total_projects": base_qs.count(),
                "active_projects": base_qs.filter(status=Project.Status.ACTIVE).count(),
                "planning_projects": base_qs.filter(status=Project.Status.PLANNING).count(),
                "completed_projects": base_qs.filter(status=Project.Status.COMPLETED).count(),
            }
        )
        return context


class ProjectDetailView(ActiveLoginRequiredMixin, DetailView):
    """View project details, assigned team members, client info, and project tasks."""

    model = Project
    template_name = "projects/project_detail.html"
    context_object_name = "project"

    def get_queryset(self):
        return Project.objects.select_related("client", "created_by").prefetch_related(
            "assigned_employees"
        )

    def get_object(self, queryset=None):
        project = super().get_object(queryset)
        user = self.request.user
        if not user.is_admin and not project.assigned_employees.filter(pk=user.pk).exists():
            raise PermissionDenied("You are not assigned to this project.")
        return project

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Task app is introduced in the Task Management phase; bind cleanly when present
        project_tasks = (
            self.object.tasks.select_related("creator").prefetch_related("assignment_records__employee").order_by("-created_at")
            if hasattr(self.object, "tasks")
            else []
        )
        context.update(
            {
                "active_nav": "projects",
                "page_title": self.object.name,
                "page_subtitle": f"{self.object.client.name} — {self.object.get_service_category_display()}",
                "assigned_team": self.object.assigned_employees.select_related("profile"),
                "project_tasks": project_tasks,
                "tasks_module_ready": hasattr(self.object, "tasks"),
                "status_choices": Project.Status.choices,
            }
        )
        return context


class ProjectCreateView(AdminRequiredMixin, CreateView):
    """Admin-only view to create a new project under a client."""

    model = Project
    form_class = ProjectForm
    template_name = "projects/project_form.html"

    def get_initial(self):
        initial = super().get_initial()
        client_id = self.request.GET.get("client")
        if client_id and client_id.isdigit():
            initial["client"] = client_id
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "projects",
                "page_title": "Create Project",
                "page_subtitle": "Set up a client project, timeline, and team assignments.",
                "is_edit": False,
            }
        )
        return context

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, f"Project '{self.object.name}' has been created.")
        return response

    def get_success_url(self):
        return reverse("projects:project_detail", kwargs={"pk": self.object.pk})


class ProjectUpdateView(AdminRequiredMixin, UpdateView):
    """Admin-only view to update project details, dates, status, and team assignments."""

    model = Project
    form_class = ProjectForm
    template_name = "projects/project_form.html"
    context_object_name = "project"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "projects",
                "page_title": f"Edit Project: {self.object.name}",
                "page_subtitle": "Modify schedule, status, description, or assigned employees.",
                "is_edit": True,
            }
        )
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Project '{self.object.name}' has been updated.")
        return response

    def get_success_url(self):
        return reverse("projects:project_detail", kwargs={"pk": self.object.pk})


@admin_required
@require_POST
def update_project_status_view(request, pk):
    """Quickly update project status from the detail page (Admin-only, POST-only)."""
    project = get_object_or_404(Project, pk=pk)
    new_status = request.POST.get("status")
    if new_status not in Project.Status.values:
        messages.error(request, "Invalid project status selected.")
        return redirect("projects:project_detail", pk=project.pk)

    project.status = new_status
    project.save(update_fields=["status", "updated_at"])
    messages.success(
        request,
        f"Project '{project.name}' status updated to {project.get_status_display()}.",
    )
    return redirect("projects:project_detail", pk=project.pk)
