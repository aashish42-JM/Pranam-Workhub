import os
import uuid

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from accounts.forms import BootstrapFormMixin
from clients.models import Client
from projects.models import Project
from tasks.models import Task

from .models import ALLOWED_FILE_EXTENSIONS, MAX_FILE_SIZE, ContentCalendarItem, ManagedFile

User = get_user_model()


class ManagedFileForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ManagedFile
        fields = ("title", "kind", "client", "project", "task", "file")
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g., Campaign hero deliverable"}),
            "file": forms.ClearableFileInput(attrs={"accept": ".jpg,.jpeg,.png,.gif,.webp,.mp4,.mov,.avi,.mkv,.webm,.pdf,.doc,.docx,.txt,.rtf,.md,.srt"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = Client.objects.filter(is_active=True).order_by("name")
        self.fields["project"].queryset = Project.objects.filter(status__in=[Project.Status.PLANNING, Project.Status.ACTIVE]).select_related("client").order_by("name")
        self.fields["task"].queryset = Task.objects.select_related("client", "project").order_by("-created_at")
        self._apply_bootstrap_classes()

    def clean_file(self):
        file = self.cleaned_data["file"]
        extension = os.path.splitext(file.name)[1].lower()
        if extension not in ALLOWED_FILE_EXTENSIONS:
            raise forms.ValidationError("Unsupported file type. Upload images, videos, PDFs, or script/text files.")
        if file.size > MAX_FILE_SIZE:
            raise forms.ValidationError("File exceeds the 50 MB size limit.")
        return file

    def clean(self):
        cleaned = super().clean()
        client = cleaned.get("client")
        project = cleaned.get("project")
        task = cleaned.get("task")
        if project and client and project.client_id != client.pk:
            self.add_error("project", "The project must belong to the selected client.")
        if task:
            if client and task.client_id != client.pk:
                self.add_error("task", "The task must belong to the selected client.")
            if project and task.project_id != project.pk:
                self.add_error("task", "The task must belong to the selected project.")
        return cleaned


class ManagedFileVersionForm(ManagedFileForm):
    pass


class ContentCalendarItemForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ContentCalendarItem
        fields = (
            "client", "project", "platform", "content_type", "title", "caption",
            "script", "assigned_creator", "shooting_date", "editing_deadline",
            "publication_date", "production_status", "publishing_status",
            "published_url",
        )
        widgets = {
            "caption": forms.Textarea(attrs={"rows": 4}),
            "script": forms.Textarea(attrs={"rows": 7}),
            "shooting_date": forms.DateInput(attrs={"type": "date"}),
            "editing_deadline": forms.DateInput(attrs={"type": "date"}),
            "publication_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = Client.objects.filter(is_active=True).order_by("name")
        self.fields["project"].queryset = Project.objects.filter(status__in=[Project.Status.PLANNING, Project.Status.ACTIVE]).select_related("client").order_by("name")
        self.fields["assigned_creator"].queryset = User.objects.filter(is_active=True, role=User.Role.EMPLOYEE).order_by("first_name", "last_name", "username")
        self._apply_bootstrap_classes()

    def clean(self):
        cleaned = super().clean()
        client = cleaned.get("client")
        project = cleaned.get("project")
        shooting = cleaned.get("shooting_date")
        editing = cleaned.get("editing_deadline")
        publication = cleaned.get("publication_date")
        if project and client and project.client_id != client.pk:
            self.add_error("project", "The project must belong to the selected client.")
        if shooting and editing and editing < shooting:
            self.add_error("editing_deadline", "Editing deadline cannot be earlier than shooting date.")
        if editing and publication and publication < editing:
            self.add_error("publication_date", "Publication date cannot be earlier than editing deadline.")
        if cleaned.get("publishing_status") == ContentCalendarItem.PublishingStatus.PUBLISHED and not cleaned.get("published_url"):
            self.add_error("published_url", "A published URL is required when marking content as published.")
        return cleaned
