from django import forms
from django.contrib.auth import get_user_model

from accounts.forms import BootstrapFormMixin
from clients.models import Client
from projects.models import Project

from .models import Task

User = get_user_model()


class TaskForm(BootstrapFormMixin, forms.ModelForm):
    assigned_employees = forms.ModelMultipleChoiceField(
        queryset=User.objects.filter(is_active=True, role=User.Role.EMPLOYEE).order_by("first_name", "last_name", "username"),
        required=True,
        widget=forms.CheckboxSelectMultiple(),
    )

    class Meta:
        model = Task
        fields = (
            "title",
            "description",
            "client",
            "project",
            "category",
            "priority",
            "start_date",
            "deadline",
            "estimated_hours",
            "assigned_employees",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "deadline": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["client"].queryset = Client.objects.filter(is_active=True).order_by("name")
        project_qs = Project.objects.filter(status__in=[Project.Status.PLANNING, Project.Status.ACTIVE]).select_related("client")
        if self.instance.pk and self.instance.project_id:
            project_qs = Project.objects.filter(pk=self.instance.project_id) | project_qs
        if self.data.get("client"):
            project_qs = project_qs.filter(client_id=self.data.get("client"))
        elif self.initial.get("client"):
            project_qs = project_qs.filter(client_id=self.initial["client"])
        elif self.instance.pk:
            project_qs = project_qs.filter(client_id=self.instance.client_id)
        self.fields["project"].queryset = project_qs.distinct().order_by("name")
        self._apply_bootstrap_classes()
        self.fields["assigned_employees"].widget.attrs.pop("class", None)

    def clean(self):
        cleaned = super().clean()
        client = cleaned.get("client")
        project = cleaned.get("project")
        start = cleaned.get("start_date")
        deadline = cleaned.get("deadline")
        if client and project and project.client_id != client.pk:
            self.add_error("project", "The selected project does not belong to this client.")
        if start and deadline and deadline < start:
            self.add_error("deadline", "Deadline cannot be earlier than the start date.")
        title = (cleaned.get("title") or "").strip()
        if title:
            cleaned["title"] = title
        return cleaned
