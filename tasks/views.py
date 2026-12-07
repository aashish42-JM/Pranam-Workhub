from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.permissions import ActiveLoginRequiredMixin, AdminRequiredMixin
from notifications.models import Notification
from notifications.services import create_notification, notify_admins

from .forms import TaskForm
from .models import (
    Task,
    TaskAssignment,
    TaskAttachment,
    TaskComment,
    TaskReassignmentHistory,
    TaskStatusHistory,
)
from .validators import safe_upload_name, validate_task_attachment

User = get_user_model()


def _validate_attachment_or_message(request, uploaded_file):
    try:
        validate_task_attachment(uploaded_file)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return False
    uploaded_file.name = safe_upload_name(uploaded_file.name)
    return True


def _change_task_status(task, new_status, user, note=""):
    old_status = task.status
    if old_status == new_status:
        return None
    task.status = new_status
    task.save(update_fields=["status", "updated_at"])
    return TaskStatusHistory.objects.create(
        task=task,
        from_status=old_status,
        to_status=new_status,
        changed_by=user,
        note=note,
    )


def _notify_task_assigned(task, assignment):
    create_notification(
        recipient=assignment.employee,
        category=Notification.Category.TASK_ASSIGNED,
        title="New task assigned",
        message=f"You have been assigned '{task.title}', due {task.deadline:%b %d, %Y}.",
        target_url=reverse("tasks:task_detail", kwargs={"pk": task.pk}),
        dedupe_key=f"task-assigned:assignment:{assignment.pk}",
    )


class TaskListView(ActiveLoginRequiredMixin, ListView):
    model = Task
    template_name = "tasks/task_list.html"
    context_object_name = "tasks"
    paginate_by = 12

    def get_queryset(self):
        user = self.request.user
        qs = Task.objects.select_related("client", "project", "creator").prefetch_related("assignment_records__employee")
        if not user.is_admin:
            qs = qs.filter(assignment_records__employee=user)

        query = (self.request.GET.get("q") or "").strip()
        status = (self.request.GET.get("status") or "").strip()
        priority = (self.request.GET.get("priority") or "").strip()
        employee_id = (self.request.GET.get("employee") or "").strip()
        scope = (self.request.GET.get("scope") or "").strip()

        if query:
            qs = qs.filter(Q(title__icontains=query) | Q(description__icontains=query) | Q(project__name__icontains=query) | Q(client__name__icontains=query))
        if status in Task.Status.values:
            qs = qs.filter(status=status)
        if priority in Task.Priority.values:
            qs = qs.filter(priority=priority)
        if user.is_admin and employee_id.isdigit():
            qs = qs.filter(assignment_records__employee_id=int(employee_id))
        if not user.is_admin and scope == "team":
            assigned_project_ids = user.assigned_projects.values_list("pk", flat=True)
            qs = Task.objects.filter(project_id__in=assigned_project_ids).distinct()

        return qs.distinct().order_by("-created_at", "deadline")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        base = Task.objects.all() if user.is_admin else Task.objects.filter(assignment_records__employee=user)
        context.update({
            "active_nav": "tasks",
            "page_title": "Tasks & Approvals",
            "page_subtitle": "Manage assignments, progress, submissions, and revisions.",
            "search_query": self.request.GET.get("q", "").strip(),
            "selected_status": self.request.GET.get("status", "").strip(),
            "selected_priority": self.request.GET.get("priority", "").strip(),
            "selected_employee": self.request.GET.get("employee", "").strip(),
            "selected_scope": self.request.GET.get("scope", "").strip(),
            "status_choices": Task.Status.choices,
            "priority_choices": Task.Priority.choices,
            "employee_options": User.objects.filter(is_active=True, role=User.Role.EMPLOYEE).order_by("first_name", "username") if user.is_admin else User.objects.none(),
            "total_tasks": base.count(),
            "in_progress_tasks": base.filter(status__in=[Task.Status.ASSIGNED, Task.Status.IN_PROGRESS]).count(),
            "review_tasks": base.filter(status__in=[Task.Status.SUBMITTED_FOR_REVIEW, Task.Status.UNDER_REVIEW]).count(),
            "overdue_tasks": sum(task.is_overdue for task in base),
        })
        return context


class TaskCreateView(AdminRequiredMixin, CreateView):
    model = Task
    form_class = TaskForm
    template_name = "tasks/task_form.html"

    def get_initial(self):
        initial = super().get_initial()
        client_id = self.request.GET.get("client")
        project_id = self.request.GET.get("project")
        if client_id and client_id.isdigit():
            initial["client"] = client_id
        if project_id and project_id.isdigit():
            initial["project"] = project_id
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"active_nav": "tasks", "page_title": "Create Task", "page_subtitle": "Create and assign work to one or more employees.", "is_edit": False})
        return context

    @transaction.atomic
    def form_valid(self, form):
        form.instance.creator = self.request.user
        response = super().form_valid(form)
        employees = form.cleaned_data["assigned_employees"]
        for employee in employees:
            assignment, _ = TaskAssignment.objects.get_or_create(
                task=self.object,
                employee=employee,
            )
            _notify_task_assigned(self.object, assignment)
        _change_task_status(self.object, Task.Status.ASSIGNED, self.request.user, "Task created and assigned.")
        messages.success(self.request, f"Task '{self.object.title}' created and assigned to {employees.count()} employee(s).")
        return response

    def get_success_url(self):
        return reverse("tasks:task_detail", kwargs={"pk": self.object.pk})


class TaskUpdateView(AdminRequiredMixin, UpdateView):
    model = Task
    form_class = TaskForm
    template_name = "tasks/task_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"active_nav": "tasks", "page_title": f"Edit Task: {self.object.title}", "page_subtitle": "Update task details or reassign employees.", "is_edit": True})
        return context

    @transaction.atomic
    def form_valid(self, form):
        old_ids = set(self.object.assignment_records.values_list("employee_id", flat=True))
        new_employees = list(form.cleaned_data["assigned_employees"])
        new_ids = {employee.pk for employee in new_employees}
        removed_ids = old_ids - new_ids
        removed_employees = list(User.objects.filter(pk__in=removed_ids))
        response = super().form_valid(form)
        for employee in new_employees:
            assignment, _ = TaskAssignment.objects.get_or_create(
                task=self.object,
                employee=employee,
            )
            if employee.pk not in old_ids:
                _notify_task_assigned(self.object, assignment)
        for employee in removed_employees:
            TaskReassignmentHistory.objects.create(task=self.object, from_employee=employee, to_employee=None, changed_by=self.request.user, note="Employee removed from task.")
        for employee in new_employees:
            if employee.pk not in old_ids:
                TaskReassignmentHistory.objects.create(task=self.object, from_employee=None, to_employee=employee, changed_by=self.request.user, note="Employee added to task.")
        messages.success(self.request, f"Task '{self.object.title}' updated.")
        return response

    def get_success_url(self):
        return reverse("tasks:task_detail", kwargs={"pk": self.object.pk})


class TaskDetailView(ActiveLoginRequiredMixin, DetailView):
    model = Task
    template_name = "tasks/task_detail.html"
    context_object_name = "task"

    def get_object(self, queryset=None):
        task = super().get_object(queryset)
        if not self.request.user.is_admin and not task.assignment_records.filter(employee=self.request.user).exists():
            raise PermissionDenied("You are not assigned to this task.")
        return task

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        own_assignment = self.object.assignment_records.filter(employee=user).first()
        context.update({
            "active_nav": "tasks",
            "page_title": self.object.title,
            "page_subtitle": f"{self.object.client.name} — {self.object.project.name}",
            "own_assignment": own_assignment,
            "assignments": self.object.assignment_records.select_related("employee"),
            "references": self.object.attachments.filter(kind=TaskAttachment.Kind.REFERENCE),
            "deliverables": self.object.attachments.filter(kind=TaskAttachment.Kind.DELIVERABLE),
            "comments": self.object.comments.select_related("author").all(),
            "status_history": self.object.status_history.select_related("changed_by").all(),
            "reassignment_history": self.object.reassignment_history.select_related("from_employee", "to_employee", "changed_by").all(),
        })
        return context


@require_POST
def task_comment_view(request, pk):
    if not request.user.is_authenticated:
        raise PermissionDenied
    task = get_object_or_404(Task, pk=pk)
    if not request.user.is_admin and not task.assignment_records.filter(employee=request.user).exists():
        raise PermissionDenied("You cannot comment on this task.")
    body = (request.POST.get("body") or "").strip()
    file = request.FILES.get("file")
    if file and not _validate_attachment_or_message(request, file):
        return redirect("tasks:task_detail", pk=task.pk)
    if body:
        TaskComment.objects.create(task=task, author=request.user, body=body)
        if file:
            TaskAttachment.objects.create(task=task, uploaded_by=request.user, kind=TaskAttachment.Kind.COMMENT, file=file, original_name=file.name)
        messages.success(request, "Comment added.")
    return redirect("tasks:task_detail", pk=task.pk)


@require_POST
def task_upload_reference_view(request, pk):
    if not request.user.is_authenticated or not request.user.is_admin:
        raise PermissionDenied("Admin privileges are required.")
    task = get_object_or_404(Task, pk=pk)
    file = request.FILES.get("file")
    if file:
        if not _validate_attachment_or_message(request, file):
            return redirect("tasks:task_detail", pk=task.pk)
        TaskAttachment.objects.create(task=task, uploaded_by=request.user, kind=TaskAttachment.Kind.REFERENCE, file=file, original_name=file.name)
        messages.success(request, "Reference attachment uploaded.")
    return redirect("tasks:task_detail", pk=task.pk)


@require_POST
def task_start_view(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if not request.user.is_admin:
        assignment = get_object_or_404(TaskAssignment, task=task, employee=request.user)
        if not assignment.started_at:
            assignment.started_at = timezone.now()
        assignment.status = Task.Status.IN_PROGRESS
        assignment.save(update_fields=["started_at", "status", "updated_at"])
    _change_task_status(task, Task.Status.IN_PROGRESS, request.user, "Work started.")
    messages.success(request, "Task is now in progress.")
    return redirect("tasks:task_detail", pk=task.pk)


@require_POST
def task_progress_view(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if request.user.is_admin:
        raise PermissionDenied("Employees update their own progress.")
    assignment = get_object_or_404(TaskAssignment, task=task, employee=request.user)
    try:
        progress = int(request.POST.get("progress", 0))
    except (TypeError, ValueError):
        progress = 0
    progress = max(0, min(100, progress))
    assignment.progress = progress
    assignment.status = Task.Status.IN_PROGRESS
    if not assignment.started_at:
        assignment.started_at = timezone.now()
    assignment.save(update_fields=["progress", "status", "started_at", "updated_at"])
    if task.status not in {Task.Status.IN_PROGRESS, Task.Status.REVISION_REQUESTED}:
        _change_task_status(task, Task.Status.IN_PROGRESS, request.user, "Progress updated.")
    messages.success(request, f"Progress updated to {progress}%.")
    return redirect("tasks:task_detail", pk=task.pk)


@require_POST
@transaction.atomic
def task_submit_view(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if request.user.is_admin:
        raise PermissionDenied("Only an assigned employee can submit work.")
    assignment = get_object_or_404(TaskAssignment, task=task, employee=request.user)
    file = request.FILES.get("deliverable")
    if not file:
        messages.error(request, "Please upload at least one deliverable file.")
        return redirect("tasks:task_detail", pk=task.pk)
    if not _validate_attachment_or_message(request, file):
        return redirect("tasks:task_detail", pk=task.pk)
    TaskAttachment.objects.create(task=task, uploaded_by=request.user, kind=TaskAttachment.Kind.DELIVERABLE, file=file, original_name=file.name)
    assignment.progress = 100
    assignment.status = Task.Status.SUBMITTED_FOR_REVIEW
    assignment.submitted_at = timezone.now()
    assignment.save(update_fields=["progress", "status", "submitted_at", "updated_at"])
    _change_task_status(task, Task.Status.SUBMITTED_FOR_REVIEW, request.user, f"{request.user.username} submitted deliverables.")
    notify_admins(
        category=Notification.Category.WORK_SUBMITTED,
        title="Work submitted for review",
        message=f"{request.user.get_full_name() or request.user.username} submitted work for '{task.title}'.",
        target_url=reverse("tasks:task_detail", kwargs={"pk": task.pk}),
        dedupe_key=(
            f"task-submitted:{task.pk}:{assignment.pk}:"
            f"{assignment.submitted_at.isoformat()}"
        ),
    )
    messages.success(request, "Deliverable submitted for review.")
    return redirect("tasks:task_detail", pk=task.pk)


@require_GET
@login_required
def task_attachment_download_view(request, attachment_pk):
    attachment = get_object_or_404(
        TaskAttachment.objects.select_related("task"),
        pk=attachment_pk,
    )
    if not request.user.is_admin and not attachment.task.assignment_records.filter(
        employee=request.user
    ).exists():
        raise PermissionDenied("You are not assigned to this task.")
    try:
        uploaded_file = attachment.file.open("rb")
    except FileNotFoundError as error:
        raise Http404("Attachment not found.") from error

    response = FileResponse(
        uploaded_file,
        as_attachment=True,
        filename=safe_upload_name(
            attachment.original_name or attachment.file.name
        ),
        content_type="application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@require_POST
def task_review_view(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if not request.user.is_admin:
        raise PermissionDenied("Only admins can review work.")
    _change_task_status(task, Task.Status.UNDER_REVIEW, request.user, "Admin opened the submission for review.")
    task.assignment_records.filter(status=Task.Status.SUBMITTED_FOR_REVIEW).update(status=Task.Status.UNDER_REVIEW)
    messages.success(request, "Task moved under review.")
    return redirect("tasks:task_detail", pk=task.pk)


@require_POST
@transaction.atomic
def task_revision_view(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if not request.user.is_admin:
        raise PermissionDenied("Only admins can request revisions.")
    reason = (request.POST.get("reason") or "").strip()
    if not reason:
        messages.error(request, "Revision reason is required.")
        return redirect("tasks:task_detail", pk=task.pk)
    history = _change_task_status(task, Task.Status.REVISION_REQUESTED, request.user, reason)
    task.assignment_records.update(status=Task.Status.REVISION_REQUESTED)
    if history:
        for assignment in task.assignment_records.select_related("employee").filter(
            employee__is_active=True
        ):
            create_notification(
                recipient=assignment.employee,
                category=Notification.Category.REVISION_REQUESTED,
                title="Revision requested",
                message=f"Admin requested a revision for '{task.title}': {reason}",
                target_url=reverse("tasks:task_detail", kwargs={"pk": task.pk}),
                dedupe_key=f"task-revision:{history.pk}:user:{assignment.employee_id}",
            )
    messages.success(request, "Revision requested.")
    return redirect("tasks:task_detail", pk=task.pk)


@require_POST
@transaction.atomic
def task_approve_view(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if not request.user.is_admin:
        raise PermissionDenied("Only admins can approve work.")
    note = (request.POST.get("note") or "").strip()
    old_status = task.status
    approval_history = _change_task_status(task, Task.Status.APPROVED, request.user, note)
    task.assignment_records.update(status=Task.Status.APPROVED)
    if approval_history and old_status not in {Task.Status.APPROVED, Task.Status.COMPLETED}:
        for assignment in task.assignment_records.select_related("employee").filter(
            employee__is_active=True
        ):
            create_notification(
                recipient=assignment.employee,
                category=Notification.Category.TASK_APPROVED,
                title="Task approved",
                message=f"Your work on '{task.title}' has been approved.",
                target_url=reverse("tasks:task_detail", kwargs={"pk": task.pk}),
                dedupe_key=f"task-approved:{task.pk}:user:{assignment.employee_id}",
            )
    # Approval is the final accepted state; keep a completion transition in history.
    _change_task_status(task, Task.Status.COMPLETED, request.user, note or "Approved deliverables completed.")
    task.assignment_records.update(status=Task.Status.COMPLETED)
    messages.success(request, "Task approved and marked completed.")
    return redirect("tasks:task_detail", pk=task.pk)
