from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from accounts.permissions import ActiveLoginRequiredMixin, AdminRequiredMixin
from accounts.permissions import admin_required

from leave.models import LeaveRequest

from .forms import AttendanceCorrectionForm
from .models import AttendanceCorrection, AttendanceDayFinalization, AttendanceRecord, configured_time

User = get_user_model()


def _require_active_login(request):
    if not request.user.is_authenticated:
        raise PermissionDenied("Sign in is required.")
    if not request.user.is_active:
        raise PermissionDenied("Your account is deactivated.")


def _parse_date(value, default):
    try:
        return date.fromisoformat(value) if value else default
    except (TypeError, ValueError):
        return default


def _page_context(request, title, subtitle):
    return {
        "active_nav": "attendance",
        "page_title": title,
        "page_subtitle": subtitle,
        "start_time": configured_time("ATTENDANCE_START_TIME", "11:00"),
        "end_time": configured_time("ATTENDANCE_END_TIME", "17:00"),
        "late_grace_minutes": settings.ATTENDANCE_LATE_GRACE_MINUTES,
    }


class MyAttendanceView(ActiveLoginRequiredMixin, TemplateView):
    template_name = "attendance/my_attendance.html"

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
        records = AttendanceRecord.objects.filter(employee=self.request.user, date__year=month_start.year, date__month=month_start.month)
        today_record = AttendanceRecord.objects.filter(employee=self.request.user, date=today).first()
        context.update(_page_context(self.request, "My Attendance", "Check in and out, and review your attendance history."))
        context.update({
            "today": today,
            "today_record": today_record,
            "records": records,
            "month_value": month_value,
            "previous_month": (month_start.replace(day=1) - timedelta(days=1)).replace(day=1).strftime("%Y-%m"),
            "next_month": next_month.strftime("%Y-%m"),
            "today_finalized": AttendanceDayFinalization.objects.filter(date=today).exists(),
        })
        return context


@admin_required
def daily_attendance_view(request):
    today = timezone.localdate()
    selected_date = _parse_date(request.GET.get("date"), today)
    employees = User.objects.filter(role=User.Role.EMPLOYEE, is_active=True).order_by("first_name", "last_name", "username")
    employee_count = employees.count()
    records = AttendanceRecord.objects.filter(date=selected_date).select_related("employee").order_by("employee__first_name", "employee__username")
    context = _page_context(request, "Daily Attendance", "Team check-ins, incomplete records, late arrivals, and early departures.")
    context.update({
        "selected_date": selected_date,
        "records": records,
        "employee_count": employee_count,
        "employee_count_subtitle": f"Of {employee_count} active employees",
        "present_count": records.filter(status=AttendanceRecord.Status.PRESENT).count(),
        "absent_count": records.filter(status=AttendanceRecord.Status.ABSENT, finalized_absence=True).count(),
        "leave_count": records.filter(status=AttendanceRecord.Status.ON_LEAVE).count(),
        "late_count": sum(record.is_late for record in records),
        "incomplete_count": records.filter(status=AttendanceRecord.Status.PRESENT, check_out__isnull=True).count(),
        "finalization": AttendanceDayFinalization.objects.filter(date=selected_date).select_related("finalized_by").first(),
        "is_today": selected_date == today,
        "is_future": selected_date > today,
        "now_local": timezone.localtime(),
    })
    return render(request, "attendance/daily.html", context)


class MonthlyAttendanceView(AdminRequiredMixin, TemplateView):
    template_name = "attendance/monthly.html"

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
        employees = User.objects.filter(role=User.Role.EMPLOYEE, is_active=True).order_by("first_name", "last_name", "username")
        month_records = AttendanceRecord.objects.filter(date__year=month_start.year, date__month=month_start.month).select_related("employee")
        report_rows = []
        for employee in employees:
            employee_records = month_records.filter(employee=employee)
            report_rows.append({
                "employee": employee,
                "present": employee_records.filter(status=AttendanceRecord.Status.PRESENT).count(),
                "absent": employee_records.filter(status=AttendanceRecord.Status.ABSENT, finalized_absence=True).count(),
                "leave": employee_records.filter(status=AttendanceRecord.Status.ON_LEAVE).count(),
                "late": sum(record.is_late for record in employee_records),
                "early": sum(record.is_early_departure for record in employee_records),
                "incomplete": employee_records.filter(status=AttendanceRecord.Status.PRESENT, check_out__isnull=True).count(),
                "records": employee_records.order_by("date"),
            })
        context.update(_page_context(self.request, "Monthly Attendance Report", "Attendance recorded and explicitly finalized for each employee."))
        context.update({
            "month_value": month_value,
            "month_start": month_start,
            "previous_month": (month_start.replace(day=1) - timedelta(days=1)).replace(day=1).strftime("%Y-%m"),
            "next_month": next_month.strftime("%Y-%m"),
            "report_rows": report_rows,
        })
        return context


@require_POST
def check_in_view(request):
    _require_active_login(request)
    if request.user.is_admin:
        raise PermissionDenied("Attendance check-in is for employee accounts.")
    today = timezone.localdate()
    if LeaveRequest.objects.filter(
        employee=request.user,
        status=LeaveRequest.Status.APPROVED,
        start_date__lte=today,
        end_date__gte=today,
    ).exists():
        messages.error(request, "You have approved leave for today and cannot check in.")
        return redirect("attendance:my_attendance")
    now = timezone.now()
    try:
        with transaction.atomic():
            User.objects.select_for_update().get(pk=request.user.pk)
            if AttendanceDayFinalization.objects.filter(date=today).exists():
                record, created = None, False
                finalized = True
            else:
                record, created = AttendanceRecord.objects.get_or_create(
                    employee=request.user,
                    date=today,
                    defaults={"check_in": now, "status": AttendanceRecord.Status.PRESENT},
                )
                finalized = False
    except IntegrityError:
        created = False
        record = AttendanceRecord.objects.filter(employee=request.user, date=today).first()
        if record is None:
            raise
        finalized = False
    if finalized:
        messages.error(request, "Attendance for today has been finalized. Contact an admin for a correction.")
        return redirect("attendance:my_attendance")
    if not created:
        messages.error(request, "A daily attendance record already exists. Contact an admin if it needs correction.")
    else:
        record.refresh_from_db()
        label = "late" if record.is_late else "on time"
        messages.success(request, f"Checked in {label} at {timezone.localtime(now).strftime('%H:%M')} Kathmandu time.")
    return redirect("attendance:my_attendance")


@require_POST
def check_out_view(request):
    _require_active_login(request)
    if request.user.is_admin:
        raise PermissionDenied("Attendance check-out is for employee accounts.")
    today = timezone.localdate()
    with transaction.atomic():
        User.objects.select_for_update().get(pk=request.user.pk)
        if AttendanceDayFinalization.objects.filter(date=today).exists():
            messages.error(request, "Attendance for today has been finalized. Contact an admin for a correction.")
            return redirect("attendance:my_attendance")
        record = AttendanceRecord.objects.select_for_update().filter(employee=request.user, date=today).first()
        if not record or record.status != AttendanceRecord.Status.PRESENT or not record.check_in:
            messages.error(request, "You need a valid check-in before checking out.")
            return redirect("attendance:my_attendance")
        if record.check_out:
            messages.error(request, "You have already checked out today.")
            return redirect("attendance:my_attendance")
        now = timezone.now()
        if now < record.check_in:
            messages.error(request, "Check-out cannot be earlier than check-in.")
            return redirect("attendance:my_attendance")
        record.check_out = now
        record.full_clean()
        record.save(update_fields=["check_out", "updated_at"])
    messages.success(request, f"Checked out at {timezone.localtime(now).strftime('%H:%M')} Kathmandu time. Duration: {record.duration_display}.")
    return redirect("attendance:my_attendance")


@admin_required
@require_POST
@transaction.atomic
def finalize_attendance_day_view(request):
    today = timezone.localdate()
    selected_date = _parse_date(request.POST.get("date"), today)
    if selected_date > today:
        messages.error(request, "Future attendance days cannot be finalized.")
        return redirect(f"{reverse('attendance:daily')}?date={selected_date.isoformat()}")
    if selected_date == today and timezone.localtime().time().replace(tzinfo=None) < configured_time("ATTENDANCE_END_TIME", "17:00"):
        messages.error(request, f"Today cannot be finalized before {configured_time('ATTENDANCE_END_TIME', '17:00').strftime('%H:%M')} Kathmandu time.")
        return redirect(f"{reverse('attendance:daily')}?date={selected_date.isoformat()}")
    employees = list(User.objects.select_for_update().filter(role=User.Role.EMPLOYEE, is_active=True))
    finalization, created = AttendanceDayFinalization.objects.get_or_create(
        date=selected_date,
        defaults={"finalized_by": request.user, "note": (request.POST.get("note") or "").strip()},
    )
    if not created:
        messages.error(request, "This date has already been finalized.")
        return redirect(f"{reverse('attendance:daily')}?date={selected_date.isoformat()}")
    created_absences = 0
    for employee in employees:
        on_leave = LeaveRequest.objects.filter(
            employee=employee,
            status=LeaveRequest.Status.APPROVED,
            start_date__lte=selected_date,
            end_date__gte=selected_date,
        ).exists()
        _, created_record = AttendanceRecord.objects.get_or_create(
            employee=employee,
            date=selected_date,
            defaults={
                "status": AttendanceRecord.Status.ON_LEAVE if on_leave else AttendanceRecord.Status.ABSENT,
                "finalized_absence": not on_leave,
            },
        )
        created_absences += int(created_record and not on_leave)
    messages.success(request, f"Attendance finalized for {selected_date:%b %d, %Y}. Marked {created_absences} employee(s) absent.")
    return redirect(f"{reverse('attendance:daily')}?date={selected_date.isoformat()}")


@admin_required
def attendance_correction_view(request, pk=None):
    record = get_object_or_404(AttendanceRecord, pk=pk) if pk else None
    employee_id = request.GET.get("employee")
    selected_date = _parse_date(request.GET.get("date"), timezone.localdate())
    if request.method == "POST":
        if record is None:
            employee_id = request.POST.get("employee")
            record_date = _parse_date(request.POST.get("date"), timezone.localdate())
            employee = get_object_or_404(User, pk=employee_id, role=User.Role.EMPLOYEE)
            record = AttendanceRecord.objects.filter(employee=employee, date=record_date).first()
        form = AttendanceCorrectionForm(request.POST, record=record)
        if form.is_valid():
            employee = record.employee if record else get_object_or_404(User, pk=request.POST.get("employee"), role=User.Role.EMPLOYEE)
            record_date = record.date if record else _parse_date(request.POST.get("date"), timezone.localdate())
            if record_date > timezone.localdate():
                form.add_error(None, "Future attendance records cannot be corrected.")
            if (
                form.cleaned_data["status"] == AttendanceRecord.Status.ABSENT
                and not AttendanceDayFinalization.objects.filter(date=record_date).exists()
            ):
                form.add_error(None, "An employee can only be marked absent after an admin finalizes that date.")
            if form.is_valid():
                old_status = record.status if record else ""
                old_check_in = record.check_in if record else None
                old_check_out = record.check_out if record else None
                if record is None:
                    record = AttendanceRecord(employee=employee, date=record_date)
                record.status = form.cleaned_data["status"]
                record.check_in = form.aware_time("check_in", record_date)
                record.check_out = form.aware_time("check_out", record_date)
                now_local = timezone.localtime()
                if record_date == now_local.date() and any(
                    timestamp and timezone.localtime(timestamp) > now_local
                    for timestamp in (record.check_in, record.check_out)
                ):
                    form.add_error(None, "Today’s attendance times cannot be in the future.")
                    context = _page_context(request, "Correct Attendance" if record else "Add Attendance Record", "All changes are stored in the attendance audit history.")
                    context.update({
                        "form": form,
                        "record": record,
                        "employees": User.objects.filter(role=User.Role.EMPLOYEE).order_by("first_name", "last_name", "username"),
                        "selected_employee": employee_id or (record.employee_id if record else ""),
                        "selected_date": record.date if record else selected_date,
                        "correction_history": record.corrections.select_related("corrected_by").all() if record else [],
                    })
                    return render(request, "attendance/correction_form.html", context)
                record.finalized_absence = record.status == AttendanceRecord.Status.ABSENT and (
                    record.finalized_absence or AttendanceDayFinalization.objects.filter(date=record_date).exists()
                )
                try:
                    record.full_clean()
                    record.save()
                except ValidationError as exc:
                    form.add_error(None, exc)
                else:
                    AttendanceCorrection.objects.create(
                        record=record,
                        corrected_by=request.user,
                        reason=form.cleaned_data["reason"].strip(),
                        old_status=old_status,
                        new_status=record.status,
                        old_check_in=old_check_in,
                        new_check_in=record.check_in,
                        old_check_out=old_check_out,
                        new_check_out=record.check_out,
                    )
                    messages.success(request, "Attendance correction saved and audited.")
                    return redirect("attendance:daily")
    else:
        form = AttendanceCorrectionForm(record=record)
    employees = User.objects.filter(role=User.Role.EMPLOYEE).order_by("first_name", "last_name", "username")
    context = _page_context(request, "Correct Attendance" if record else "Add Attendance Record", "All changes are stored in the attendance audit history.")
    context.update({
        "form": form,
        "record": record,
        "employees": employees,
        "selected_employee": employee_id or (record.employee_id if record else ""),
        "selected_date": record.date if record else selected_date,
        "correction_history": record.corrections.select_related("corrected_by").all() if record else [],
    })
    return render(request, "attendance/correction_form.html", context)
