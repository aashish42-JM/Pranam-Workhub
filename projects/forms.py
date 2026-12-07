"""Forms and validations for Project Management."""

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from accounts.forms import BootstrapFormMixin
from clients.models import Client

from .models import Project

User = get_user_model()


class ProjectForm(BootstrapFormMixin, forms.ModelForm):
    """Admin form for creating/editing projects and assigning employees."""

    assigned_employees = forms.ModelMultipleChoiceField(
        queryset=User.objects.filter(is_active=True).order_by("first_name", "last_name", "username"),
        required=False,
        widget=forms.CheckboxSelectMultiple(),
        help_text="Select active team members assigned to this project.",
    )

    class Meta:
        model = Project
        fields = (
            "client",
            "name",
            "service_category",
            "description",
            "start_date",
            "end_date",
            "status",
            "assigned_employees",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        client_qs = Client.objects.filter(is_active=True)
        if self.instance.pk and self.instance.client_id:
            client_qs = Client.objects.filter(
                Q(is_active=True) | Q(pk=self.instance.client_id)
            )
        self.fields["client"].queryset = client_qs.order_by("name")

        employee_qs = User.objects.filter(is_active=True)
        if self.instance.pk:
            employee_qs = User.objects.filter(
                Q(is_active=True) | Q(assigned_projects=self.instance)
            ).distinct()
        self.fields["assigned_employees"].queryset = employee_qs.order_by(
            "first_name", "last_name", "username"
        )

        self._apply_bootstrap_classes()
        # CheckboxSelectMultiple should not carry form-control on its outer container
        self.fields["assigned_employees"].widget.attrs.pop("class", None)
        self.fields["name"].widget.attrs.setdefault("placeholder", "e.g., Q1 Reels & Social Retainer")

    def clean(self):
        cleaned_data = super().clean()
        client = cleaned_data.get("client")
        name = (cleaned_data.get("name") or "").strip()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        status = cleaned_data.get("status")

        if name:
            cleaned_data["name"] = name

        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "End date cannot be earlier than start date.")

        if client and name:
            dup_qs = Project.objects.filter(client=client, name__iexact=name)
            if self.instance.pk:
                dup_qs = dup_qs.exclude(pk=self.instance.pk)
            if dup_qs.exists():
                self.add_error(
                    "name",
                    "A project with this name already exists for the selected client.",
                )

        if client and not client.is_active and status in {Project.Status.PLANNING, Project.Status.ACTIVE}:
            if not self.instance.pk or self.instance.status != status:
                self.add_error(
                    "client",
                    "Cannot assign an active or planning project to an inactive client.",
                )

        return cleaned_data
