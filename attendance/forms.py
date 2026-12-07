from datetime import datetime

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from accounts.forms import BootstrapFormMixin

from .models import AttendanceRecord

User = get_user_model()


class AttendanceCorrectionForm(BootstrapFormMixin, forms.Form):
    status = forms.ChoiceField(choices=AttendanceRecord.Status.choices)
    check_in = forms.TimeField(required=False, widget=forms.TimeInput(attrs={"type": "time"}))
    check_out = forms.TimeField(required=False, widget=forms.TimeInput(attrs={"type": "time"}))
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), help_text="Required: explain why the attendance record is being corrected.")

    def __init__(self, *args, record=None, **kwargs):
        self.record = record
        initial = kwargs.setdefault("initial", {})
        if record:
            initial.setdefault("status", record.status)
            if record.check_in:
                initial.setdefault("check_in", timezone.localtime(record.check_in).time())
            if record.check_out:
                initial.setdefault("check_out", timezone.localtime(record.check_out).time())
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()

    def clean(self):
        cleaned = super().clean()
        status = cleaned.get("status")
        check_in = cleaned.get("check_in")
        check_out = cleaned.get("check_out")
        if not (cleaned.get("reason") or "").strip():
            self.add_error("reason", "A correction reason is required.")
        if status == AttendanceRecord.Status.ABSENT and (check_in or check_out):
            raise forms.ValidationError("Absent records cannot have check-in or check-out times.")
        if status == AttendanceRecord.Status.PRESENT and check_out and not check_in:
            self.add_error("check_in", "A check-in is required before check-out.")
        if check_in and check_out and check_out < check_in:
            self.add_error("check_out", "Check-out cannot be earlier than check-in.")
        return cleaned

    def aware_time(self, field_name, date):
        value = self.cleaned_data[field_name]
        if not value:
            return None
        naive = datetime.combine(date, value)
        return timezone.make_aware(naive, timezone.get_current_timezone())
