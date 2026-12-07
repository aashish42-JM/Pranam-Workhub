from django import forms
from django.utils import timezone

from accounts.forms import BootstrapFormMixin

from .models import LeaveRequest


class LeaveRequestForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ("leave_type", "start_date", "end_date", "reason", "attachment")
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "reason": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
        self.fields["attachment"].help_text = "PDF, Word document, or image (maximum 10 MB)."

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and start < timezone.localdate():
            self.add_error("start_date", "Leave requests cannot start in the past.")
        if start and end and end < start:
            self.add_error("end_date", "End date cannot be earlier than the start date.")
        reason = (cleaned.get("reason") or "").strip()
        if reason:
            cleaned["reason"] = reason
        return cleaned
