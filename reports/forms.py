from django import forms
from django.contrib.auth import get_user_model

from accounts.forms import BootstrapFormMixin
from clients.models import Client

User = get_user_model()


class ReportFilterForm(BootstrapFormMixin, forms.Form):
    start_date = forms.DateField(
        required=False,
        label="From",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    end_date = forms.DateField(
        required=False,
        label="To",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    client = forms.ModelChoiceField(
        queryset=Client.objects.all(),
        required=False,
        empty_label="All clients",
    )
    employee = forms.ModelChoiceField(
        queryset=User.objects.filter(
            role=User.Role.EMPLOYEE,
        ).order_by("first_name", "last_name", "username"),
        required=False,
        empty_label="All employees",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end and start > end:
            raise forms.ValidationError("The start date must be on or before the end date.")
        return cleaned
