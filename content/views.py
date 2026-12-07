import calendar
import os
import uuid
from datetime import timedelta
from django.core.exceptions import ValidationError

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from accounts.permissions import ActiveLoginRequiredMixin, AdminRequiredMixin
from pranam_workhub.private_files import private_download_response
from tasks.models import Task

from .forms import ContentCalendarItemForm, ManagedFileForm
from .models import ALLOWED_FILE_EXTENSIONS, MAX_FILE_SIZE
from .models import ManagedFile, ManagedFileUpload, ContentCalendarItem

User = get_user_model()


def _can_access_file(user, managed_file):
    if user.is_admin or managed_file.uploaded_by_id == user.pk:
        return True
    if managed_file.task_id:
        return managed_file.task.assignment_records.filter(employee=user).exists()
    if managed_file.project_id:
        return managed_file.project.assigned_employees.filter(pk=user.pk).exists()
    return False


class ManagedFileListView(ActiveLoginRequiredMixin, ListView):
    model = ManagedFile
    template_name = "content/file_list.html"
    context_object_name = "files"
    paginate_by = 20

    def get_queryset(self):
        user = self.request.user
        qs = ManagedFile.objects.select_related("client", "project", "task", "uploaded_by")
        if not user.is_admin:
            qs = qs.filter(
                Q(uploaded_by=user)
                | Q(task__assignment_records__employee=user)
                | Q(project__assigned_employees=user)
            ).distinct()
        query = self.request.GET.get("q", "").strip()
        kind = self.request.GET.get("kind", "").strip()
        if query:
            qs = qs.filter(Q(title__icontains=query) | Q(original_name__icontains=query) | Q(client__name__icontains=query) | Q(task__title__icontains=query))
        if kind in ManagedFile.Kind.values:
            qs = qs.filter(kind=kind)
        return qs.order_by("-created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            "active_nav": "files",
            "page_title": "File Library",
            "page_subtitle": "Validated uploads, deliverables, references, and version history.",
            "search_query": self.request.GET.get("q", "").strip(),
            "selected_kind": self.request.GET.get("kind", "").strip(),
            "kind_choices": ManagedFile.Kind.choices,
        })
        return context


class ManagedFileUploadView(AdminRequiredMixin, CreateView):
    model = ManagedFile
    form_class = ManagedFileForm
    template_name = "content/file_form.html"

    def get_initial(self):
        initial = super().get_initial()
        for name in ("client", "project", "task"):
            value = self.request.GET.get(name)
            if value and value.isdigit():
                initial[name] = value
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"active_nav": "files", "page_title": "Upload File", "page_subtitle": "Images, videos, PDFs, and scripts up to 50 MB.", "is_edit": False})
        return context

    def form_valid(self, form):
        uploaded = form.save(commit=False)
        uploaded.uploaded_by = self.request.user
        uploaded.original_name = form.cleaned_data["file"].name
        uploaded.content_type = getattr(form.cleaned_data["file"], "content_type", "")
        uploaded.size = form.cleaned_data["file"].size
        uploaded.version_group = uuid.uuid4().hex
        uploaded.save()
        ManagedFileUpload.objects.create(managed_file=uploaded, uploaded_by=self.request.user, action="UPLOADED", note="Initial upload")
        messages.success(self.request, f"Uploaded '{uploaded.title}'.")
        return redirect("content:file_detail", pk=uploaded.pk)


class ManagedFileDetailView(ActiveLoginRequiredMixin, DetailView):
    model = ManagedFile
    template_name = "content/file_detail.html"
    context_object_name = "managed_file"

    def get_object(self, queryset=None):
        item = super().get_object(queryset)
        if not _can_access_file(self.request.user, item):
            raise PermissionDenied("You do not have permission to access this file.")
        return item

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        siblings = ManagedFile.objects.filter(version_group=self.object.version_group).order_by("-version", "-created_at")
        context.update({
            "active_nav": "files",
            "page_title": self.object.title,
            "page_subtitle": f"Version {self.object.version} · {self.object.original_name}",
            "versions": siblings,
            "history": ManagedFileUpload.objects.filter(managed_file__version_group=self.object.version_group).select_related("uploaded_by", "managed_file").order_by("-created_at"),
        })
        return context


@require_POST
def managed_file_version_view(request, pk):
    if not request.user.is_authenticated or not request.user.is_admin:
        raise PermissionDenied("Admin privileges are required.")
    base = get_object_or_404(ManagedFile, pk=pk)
    uploaded_file = request.FILES.get("file")
    if not uploaded_file:
        messages.error(request, "Please select a file.")
        return redirect("content:file_detail", pk=base.pk)
    extension = os.path.splitext(uploaded_file.name)[1].lower()
    if extension not in ALLOWED_FILE_EXTENSIONS:
        messages.error(request, "Unsupported file type.")
        return redirect("content:file_detail", pk=base.pk)
    if uploaded_file.size > MAX_FILE_SIZE:
        messages.error(request, "File exceeds the 50 MB size limit.")
        return redirect("content:file_detail", pk=base.pk)
    version_group = base.version_group or uuid.uuid4().hex
    latest = ManagedFile.objects.filter(version_group=version_group).order_by("-version").first()
    new_file = ManagedFile(
        title=base.title,
        kind=base.kind,
        client=base.client,
        project=base.project,
        task=base.task,
        uploaded_by=request.user,
        original_name=uploaded_file.name,
        content_type=getattr(uploaded_file, "content_type", ""),
        size=uploaded_file.size,
        version=(latest.version + 1) if latest else 1,
        version_group=version_group,
        is_private=base.is_private,
        file=uploaded_file,
    )
    new_file.save()
    ManagedFileUpload.objects.create(managed_file=new_file, uploaded_by=request.user, action="NEW_VERSION", note=f"Uploaded version {new_file.version}")
    messages.success(request, f"New version {new_file.version} uploaded.")
    return redirect("content:file_detail", pk=new_file.pk)


@require_POST
def managed_file_delete_view(request, pk):
    if not request.user.is_authenticated or not request.user.is_admin:
        raise PermissionDenied("Admin privileges are required.")
    managed_file = get_object_or_404(ManagedFile, pk=pk)
    managed_file.file.delete(save=False)
    managed_file.delete()
    messages.success(request, "File deleted.")
    return redirect("content:file_list")


def managed_file_download_view(request, pk):
    if not request.user.is_authenticated:
        raise PermissionDenied
    managed_file = get_object_or_404(ManagedFile, pk=pk)
    if not _can_access_file(request.user, managed_file):
        raise PermissionDenied("You do not have permission to download this file.")
    return private_download_response(managed_file.file, managed_file.original_name)


class ContentCalendarListView(ActiveLoginRequiredMixin, ListView):
    model = ContentCalendarItem
    template_name = "content/calendar.html"
    context_object_name = "items"

    def get_queryset(self):
        user = self.request.user
        qs = ContentCalendarItem.objects.select_related("client", "project", "assigned_creator")
        if not user.is_admin:
            qs = qs.filter(Q(assigned_creator=user) | Q(project__assigned_employees=user)).distinct()

        today = timezone.localdate()
        view_mode = self.request.GET.get("view", "month")
        month_value = self.request.GET.get("month")
        try:
            if month_value:
                year, month = (int(part) for part in month_value.split("-", 1))
                anchor = today.replace(year=year, month=month, day=1)
            else:
                anchor = today
        except (ValueError, TypeError):
            anchor = today

        if view_mode == "week":
            start = anchor - timedelta(days=anchor.weekday())
            end = start + timedelta(days=6)
            return qs.filter(Q(publication_date__range=(start, end)) | Q(editing_deadline__range=(start, end))).distinct()
        start = anchor.replace(day=1)
        end = start.replace(year=start.year + (1 if start.month == 12 else 0), month=(start.month % 12) + 1, day=1) - timedelta(days=1)
        return qs.filter(Q(publication_date__range=(start, end)) | Q(editing_deadline__range=(start, end)) | Q(shooting_date__range=(start, end))).distinct()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        month_value = self.request.GET.get("month")
        view_mode = self.request.GET.get("view", "month")
        try:
            if month_value:
                year, month = (int(part) for part in month_value.split("-", 1))
                anchor = today.replace(year=year, month=month, day=1)
            else:
                anchor = today
        except (ValueError, TypeError):
            anchor = today

        items_by_date = {}
        for item in context["items"]:
            date = item.publication_date or item.editing_deadline or item.shooting_date
            if date:
                items_by_date.setdefault(date, []).append(item)

        if view_mode == "week":
            start = anchor - timedelta(days=anchor.weekday())
            days = [start + timedelta(days=i) for i in range(7)]
            prev_anchor = start - timedelta(days=7)
            next_anchor = start + timedelta(days=7)
        else:
            start = anchor.replace(day=1)
            offset = start.weekday()
            grid_start = start - timedelta(days=offset)
            days = [grid_start + timedelta(days=i) for i in range(42)]
            prev_month = (start.replace(day=1) - timedelta(days=1)).replace(day=1)
            next_month = (start.replace(year=start.year + (1 if start.month == 12 else 0), month=(start.month % 12) + 1, day=1))
            prev_anchor = prev_month
            next_anchor = next_month
        day_items = [{"date": day, "items": items_by_date.get(day, [])} for day in days]

        context.update({
            "active_nav": "calendar",
            "page_title": "Content Calendar",
            "page_subtitle": "Plan production separately from scheduled publication.",
            "view_mode": view_mode,
            "anchor": anchor,
            "days": days,
            "day_items": day_items,
            "items_by_date": items_by_date,
            "prev_anchor": prev_anchor,
            "next_anchor": next_anchor,
            "month_value": anchor.strftime("%Y-%m"),
            "production_choices": ContentCalendarItem.ProductionStatus.choices,
            "publishing_choices": ContentCalendarItem.PublishingStatus.choices,
        })
        return context


class ContentCalendarCreateView(AdminRequiredMixin, CreateView):
    model = ContentCalendarItem
    form_class = ContentCalendarItemForm
    template_name = "content/calendar_form.html"

    def get_initial(self):
        initial = super().get_initial()
        for name in ("client", "project"):
            value = self.request.GET.get(name)
            if value and value.isdigit():
                initial[name] = value
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"active_nav": "calendar", "page_title": "Create Calendar Item", "page_subtitle": "Schedule production and publication independently.", "is_edit": False})
        return context

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, f"Calendar item '{self.object.title}' created.")
        return response

    def get_success_url(self):
        return reverse("content:calendar")


class ContentCalendarUpdateView(AdminRequiredMixin, UpdateView):
    model = ContentCalendarItem
    form_class = ContentCalendarItemForm
    template_name = "content/calendar_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"active_nav": "calendar", "page_title": f"Edit: {self.object.title}", "page_subtitle": "Update production or publishing details.", "is_edit": True})
        return context

    def get_success_url(self):
        return reverse("content:calendar")
