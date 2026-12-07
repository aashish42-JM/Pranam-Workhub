import calendar
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from pranam_workhub.private_files import private_download_response
from django.views import View
from django.views.generic import CreateView, TemplateView

from accounts.permissions import ActiveLoginRequiredMixin, AdminRequiredMixin
from attendance.models import (
    AttendanceCorrection,
    AttendanceDayFinalization,
    AttendanceRecord,
)
from notifications.models import Notification
from notifications.services import create_notification, notify_admins

from .forms import LeaveRequestForm
from .models import LeaveRequest, LeaveRequestHistory

User = get_user_model()


@login_required
def leave_attachment_download_view(request, pk):
    leave_request = get_object_or_404(LeaveRequest, pk=pk)
    if not request.user.is_admin and leave_request.employee_id != request.user.pk:
        raise PermissionDenied("You do not have permission to access this attachment.")
    if not leave_request.attachment:
        raise Http404("This leave request has no attachment.")
    return private_download_response(leave_request.attachment)


class LeaveRequestListView(ActiveLoginRequiredMixin, TemplateView):
    template_name = "leave/leave_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        requests = LeaveRequest.objects.select_related("employee").prefetch_related(
            "history__changed_by"
        )
        if not user.is_admin:
            requests = requests.filter(employee=user)
        selected_status = self.request.GET.get("status", "")
        if selected_status in LeaveRequest.Status.values:
            requests = requests.filter(status=selected_status)
        pending_requests = LeaveRequest.objects.filter(status=LeaveRequest.Status.PENDING)
        context.update({
            "active_nav": "leave",
            "page_title": "Leave Management",
            "page_subtitle": (
                "Review employee leave requests and their approval history."
                if user.is_admin
                else "Request leave and review your leave history."
            ),
            "leave_requests": requests,
            "selected_status": selected_status,
            "status_choices": LeaveRequest.Status.choices,
            "pending_count": pending_requests.count() if user.is_admin else 0,
            "pending_requests": pending_requests.select_related("employee")[:6] if user.is_admin else [],
            "is_admin": user.is_admin,
        })
        return context


class LeaveRequestCreateView(ActiveLoginRequiredMixin, CreateView):
    model = LeaveRequest
    form_class = LeaveRequestForm
    template_name = "leave/leave_form.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_admin:
            raise PermissionDenied("Leave requests are for employee accounts.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            "active_nav": "leave",
            "page_title": "Request Leave",
            "page_subtitle": "Submit your dates and reason for admin review.",
        })
        return context

    @transaction.atomic
    def form_valid(self, form):
        form.instance.employee = self.request.user
        response = super().form_valid(form)
        LeaveRequestHistory.objects.create(
            request=self.object,
            to_status=LeaveRequest.Status.PENDING,
            changed_by=self.request.user,
            note="Leave request submitted.",
        )
        employee_name = self.request.user.get_full_name() or self.request.user.username
        notify_admins(
            category=Notification.Category.LEAVE_SUBMITTED,
            title="Leave request submitted",
            message=(
                f"{employee_name} requested {self.object.get_leave_type_display()} "
                f"from {self.object.start_date:%b %d} to {self.object.end_date:%b %d, %Y}."
            ),
            target_url=reverse("leave:list"),
            dedupe_key=f"leave-submitted:{self.object.pk}",
        )
        messages.success(self.request, "Your leave request has been submitted for review.")
        return response

    def get_success_url(self):
        return reverse("leave:list")


class LeaveDecisionView(AdminRequiredMixin, View):
    http_method_names = ["post"]

    @transaction.atomic
    def post(self, request, pk):
        leave_request = get_object_or_404(
            LeaveRequest.objects.select_for_update().select_related("employee"),
            pk=pk,
        )
        if leave_request.status != LeaveRequest.Status.PENDING:
            messages.error(request, "This leave request has already been reviewed.")
            return redirect("leave:list")

        decision = request.POST.get("decision")
        if decision not in (LeaveRequest.Status.APPROVED, LeaveRequest.Status.REJECTED):
            raise PermissionDenied("Invalid leave decision.")
        note = (request.POST.get("note") or "").strip()

        if decision == LeaveRequest.Status.APPROVED:
            User.objects.select_for_update().get(pk=leave_request.employee_id)
            conflicts = LeaveRequest.objects.filter(
                employee_id=leave_request.employee_id,
                status=LeaveRequest.Status.APPROVED,
                start_date__lte=leave_request.end_date,
                end_date__gte=leave_request.start_date,
            ).exclude(pk=leave_request.pk)
            if conflicts.exists():
                messages.error(request, "This request overlaps an already approved leave request.")
                return redirect("leave:list")
            leave_request.status = LeaveRequest.Status.APPROVED
            try:
                leave_request.full_clean()
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
                return redirect("leave:list")
            leave_request.save(update_fields=["status", "updated_at"])
            self._convert_finalized_absences(leave_request, request.user)
        else:
            leave_request.status = LeaveRequest.Status.REJECTED
            leave_request.save(update_fields=["status", "updated_at"])

        LeaveRequestHistory.objects.create(
            request=leave_request,
            from_status=LeaveRequest.Status.PENDING,
            to_status=decision,
            changed_by=request.user,
            note=note,
        )
        approved = decision == LeaveRequest.Status.APPROVED
        create_notification(
            recipient=leave_request.employee,
            category=(
                Notification.Category.LEAVE_APPROVED
                if approved
                else Notification.Category.LEAVE_REJECTED
            ),
            title="Leave request approved" if approved else "Leave request rejected",
            message=(
                f"Your {leave_request.get_leave_type_display().lower()} request "
                f"for {leave_request.start_date:%b %d}–{leave_request.end_date:%b %d, %Y} "
                f"was {'approved' if approved else 'rejected'}."
                + (f" Admin note: {note}" if note else "")
            ),
            target_url=reverse("leave:list"),
            dedupe_key=f"leave-decision:{leave_request.pk}:{decision}",
        )
        messages.success(request, f"Leave request {decision.lower()}.")
        return redirect("leave:list")

    @staticmethod
    def _convert_finalized_absences(leave_request, approved_by):
        records = AttendanceRecord.objects.filter(
            employee=leave_request.employee,
            date__range=(leave_request.start_date, leave_request.end_date),
            status=AttendanceRecord.Status.ABSENT,
            finalized_absence=True,
        )
        for record in records:
            old_status = record.status
            record.status = AttendanceRecord.Status.ON_LEAVE
            record.finalized_absence = False
            record.full_clean()
            record.save(update_fields=["status", "finalized_absence", "updated_at"])
            AttendanceCorrection.objects.create(
                record=record,
                corrected_by=approved_by,
                reason=f"Approved leave request #{leave_request.pk}.",
                old_status=old_status,
                new_status=record.status,
            )


class LeaveCalendarView(ActiveLoginRequiredMixin, TemplateView):
    template_name = "leave/leave_calendar.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        month_value = self.request.GET.get("month", today.strftime("%Y-%m"))
        try:
            year, month = (int(part) for part in month_value.split("-", 1))
            month_start = date(year, month, 1)
        except (TypeError, ValueError):
            month_start = today.replace(day=1)
            month_value = month_start.strftime("%Y-%m")
        next_month = date(month_start.year + (month_start.month == 12), month_start.month % 12 + 1, 1)
        previous_month = (month_start - timedelta(days=1)).replace(day=1)
        month_last_day = next_month - timedelta(days=1)
        requests = LeaveRequest.objects.filter(
            status=LeaveRequest.Status.APPROVED,
            start_date__lte=month_last_day,
            end_date__gte=month_start,
        ).select_related("employee")
        if not self.request.user.is_admin:
            requests = requests.filter(employee=self.request.user)
        leave_by_day = {}
        for leave_request in requests:
            current = max(leave_request.start_date, month_start)
            last_day = min(leave_request.end_date, month_last_day)
            while current <= last_day:
                leave_by_day.setdefault(current.day, []).append(leave_request)
                current += timedelta(days=1)
        calendar_rows = []
        for week in calendar.Calendar(firstweekday=0).monthdayscalendar(
            month_start.year, month_start.month
        ):
            calendar_rows.append([
                {"day": day, "leave_requests": leave_by_day.get(day, [])}
                if day else {"day": 0, "leave_requests": []}
                for day in week
            ])
        context.update({
            "active_nav": "leave",
            "page_title": "Leave Calendar",
            "page_subtitle": "Approved leave for your team by day.",
            "month_start": month_start,
            "month_value": month_value,
            "previous_month": previous_month.strftime("%Y-%m"),
            "next_month": next_month.strftime("%Y-%m"),
            "calendar_rows": calendar_rows,
            "leave_by_day": leave_by_day,
            "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            "is_admin": self.request.user.is_admin,
        })
        return context
