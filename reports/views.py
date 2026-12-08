from collections import defaultdict

from django.contrib.auth import get_user_model
from django.db.models import Count, Min, Q
from django.utils import timezone
from django.views.generic import TemplateView

from accounts.permissions import ActiveLoginRequiredMixin
from attendance.models import AttendanceRecord
from leave.models import LeaveRequest
from tasks.models import Task, TaskStatusHistory

from .forms import ReportFilterForm

User = get_user_model()

CLOSED_STATUSES = (Task.Status.APPROVED, Task.Status.COMPLETED)
PENDING_STATUSES = (
    Task.Status.ASSIGNED,
    Task.Status.IN_PROGRESS,
    Task.Status.REVISION_REQUESTED,
)
REVIEW_STATUSES = (Task.Status.SUBMITTED_FOR_REVIEW, Task.Status.UNDER_REVIEW)


def _apply_date_range(queryset, field_name, start_date, end_date):
    if start_date:
        queryset = queryset.filter(**{f"{field_name}__gte": start_date})
    if end_date:
        queryset = queryset.filter(**{f"{field_name}__lte": end_date})
    return queryset


class ReportsView(ActiveLoginRequiredMixin, TemplateView):
    template_name = "reports/reports.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        request = self.request
        is_admin = request.user.is_admin
        filter_form = ReportFilterForm(request.GET if request.GET else None)
        valid_filters = filter_form.is_valid()
        filters = filter_form.cleaned_data if valid_filters else {}
        start_date = filters.get("start_date")
        end_date = filters.get("end_date")
        selected_client = filters.get("client")
        selected_employee = filters.get("employee") if is_admin else None
        today = timezone.localdate()

        task_queryset = Task.objects.all()
        task_queryset = _apply_date_range(
            task_queryset,
            "deadline",
            start_date,
            end_date,
        )
        if selected_client:
            task_queryset = task_queryset.filter(client=selected_client)
        if is_admin:
            if selected_employee:
                task_queryset = task_queryset.filter(
                    assignment_records__employee=selected_employee
                )
        else:
            task_queryset = task_queryset.filter(
                assignment_records__employee=request.user
            )
        task_queryset = task_queryset.distinct()

        total_tasks = task_queryset.count()
        completed_tasks = task_queryset.filter(status__in=CLOSED_STATUSES)
        completed_count = completed_tasks.count()
        pending_count = task_queryset.filter(status__in=PENDING_STATUSES).count()
        awaiting_approval_count = task_queryset.filter(status__in=REVIEW_STATUSES).count()
        overdue_tasks = task_queryset.filter(deadline__lt=today).exclude(
            status__in=CLOSED_STATUSES
        )
        overdue_count = overdue_tasks.count()

        completion_deadlines = dict(
            completed_tasks.values_list("pk", "deadline")
        )
        completion_events = (
            TaskStatusHistory.objects.filter(
                task_id__in=completion_deadlines,
                to_status=Task.Status.COMPLETED,
            )
            .values("task_id")
            .annotate(completed_at=Min("created_at"))
        )
        eligible_completed = 0
        on_time_completed = 0
        for event in completion_events:
            deadline = completion_deadlines[event["task_id"]]
            completed_on = timezone.localtime(event["completed_at"]).date()
            eligible_completed += 1
            on_time_completed += int(completed_on <= deadline)
        on_time_rate = (
            round(on_time_completed * 100 / eligible_completed, 1)
            if eligible_completed
            else None
        )

        open_tasks = task_queryset.filter(
            status__in=PENDING_STATUSES + REVIEW_STATUSES
        ).order_by()
        workload_queryset = User.objects.filter(
            role=User.Role.EMPLOYEE,
            is_active=True,
        )
        if selected_employee:
            workload_queryset = workload_queryset.filter(pk=selected_employee.pk)
        workload_queryset = workload_queryset.annotate(
            open_task_count=Count(
                "task_assignment_records__task",
                filter=Q(task_assignment_records__task__in=open_tasks),
                distinct=True,
            )
        ).order_by("-open_task_count", "first_name", "username")
        if not selected_employee:
            workload_queryset = workload_queryset.filter(open_task_count__gt=0)
        workload_rows = list(workload_queryset)

        client_rows = list(
            task_queryset.values("client_id", "client__name")
            .annotate(
                total=Count("pk", distinct=True),
                completed=Count(
                    "pk",
                    filter=Q(status__in=CLOSED_STATUSES),
                    distinct=True,
                ),
                pending=Count(
                    "pk",
                    filter=Q(status__in=PENDING_STATUSES),
                    distinct=True,
                ),
                awaiting_approval=Count(
                    "pk",
                    filter=Q(status__in=REVIEW_STATUSES),
                    distinct=True,
                ),
                overdue=Count(
                    "pk",
                    filter=Q(deadline__lt=today) & ~Q(status__in=CLOSED_STATUSES),
                    distinct=True,
                ),
            )
            .order_by("-total", "client__name")
        )

        attendance_queryset = AttendanceRecord.objects.filter(
            employee__role=User.Role.EMPLOYEE
        )
        if start_date:
            attendance_queryset = attendance_queryset.filter(date__gte=start_date)
        if end_date:
            attendance_queryset = attendance_queryset.filter(date__lte=end_date)
        if is_admin and selected_employee:
            attendance_queryset = attendance_queryset.filter(employee=selected_employee)
        elif not is_admin:
            attendance_queryset = attendance_queryset.filter(employee=request.user)

        present_count = attendance_queryset.filter(
            status=AttendanceRecord.Status.PRESENT
        ).count()
        absent_count = attendance_queryset.filter(
            status=AttendanceRecord.Status.ABSENT,
            finalized_absence=True,
        ).count()
        on_leave_count = attendance_queryset.filter(
            status=AttendanceRecord.Status.ON_LEAVE
        ).count()
        incomplete_count = attendance_queryset.filter(
            status=AttendanceRecord.Status.PRESENT,
            check_out__isnull=True,
        ).count()

        completed_shifts = attendance_queryset.filter(
            check_in__isnull=False,
            check_out__isnull=False,
        ).only("date", "check_in", "check_out")
        total_work_seconds = 0
        work_seconds_by_day = defaultdict(float)
        for record in completed_shifts.iterator():
            seconds = (record.check_out - record.check_in).total_seconds()
            total_work_seconds += seconds
            work_seconds_by_day[record.date] += seconds
        work_hours = round(total_work_seconds / 3600, 2)

        leave_queryset = LeaveRequest.objects.select_related("employee")
        if start_date:
            leave_queryset = leave_queryset.filter(end_date__gte=start_date)
        if end_date:
            leave_queryset = leave_queryset.filter(start_date__lte=end_date)
        if is_admin and selected_employee:
            leave_queryset = leave_queryset.filter(employee=selected_employee)
        elif not is_admin:
            leave_queryset = leave_queryset.filter(employee=request.user)

        leave_pending_count = leave_queryset.filter(
            status=LeaveRequest.Status.PENDING
        ).count()
        leave_approved_count = leave_queryset.filter(
            status=LeaveRequest.Status.APPROVED
        ).count()
        leave_rejected_count = leave_queryset.filter(
            status=LeaveRequest.Status.REJECTED
        ).count()
        approved_leave_days = 0
        for leave_request in leave_queryset.filter(status=LeaveRequest.Status.APPROVED):
            leave_start = max(leave_request.start_date, start_date) if start_date else leave_request.start_date
            leave_end = min(leave_request.end_date, end_date) if end_date else leave_request.end_date
            approved_leave_days += (leave_end - leave_start).days + 1
        completed_shift_count = completed_shifts.count()
        has_on_time_data = eligible_completed > 0
        on_time_rate_display = f"{on_time_rate:.1f}%" if has_on_time_data else "—"
        on_time_subtitle = (
            f"{on_time_completed} of {eligible_completed} auditable completions"
            if has_on_time_data
            else "No completion timestamps available for this period"
        )

        task_status_chart = {
            "labels": ["Completed", "Pending work", "Awaiting approval"],
            "values": [completed_count, pending_count, awaiting_approval_count],
        }
        client_chart_rows = client_rows[:10]
        client_chart = {
            "labels": [row["client__name"] for row in client_chart_rows],
            "values": [row["total"] for row in client_chart_rows],
        }
        recent_work_days = sorted(work_seconds_by_day)[-31:]
        work_hours_chart = {
            "labels": [day.isoformat() for day in recent_work_days],
            "values": [
                round(work_seconds_by_day[day] / 3600, 2)
                for day in recent_work_days
            ],
        }

        context.update({
            "active_nav": "reports",
            "page_title": "Reports & Analytics",
            "page_subtitle": (
                "Company-wide task, staffing, attendance, leave, and work-hour reports."
                if is_admin
                else "Your task, attendance, leave, and recorded work-hour history."
            ),
            "is_admin": is_admin,
            "filter_form": filter_form,
            "total_tasks": total_tasks,
            "completed_count": completed_count,
            "pending_count": pending_count,
            "awaiting_approval_count": awaiting_approval_count,
            "overdue_count": overdue_count,
            "on_time_rate": on_time_rate,
            "on_time_completed": on_time_completed,
            "eligible_completed": eligible_completed,
            "has_on_time_data": has_on_time_data,
            "on_time_rate_display": on_time_rate_display,
            "on_time_subtitle": on_time_subtitle,
            "workload_rows": workload_rows,
            "client_rows": client_rows,
            "present_count": present_count,
            "absent_count": absent_count,
            "on_leave_count": on_leave_count,
            "incomplete_count": incomplete_count,
            "work_hours": work_hours,
            "completed_shift_count": completed_shift_count,
            "work_hours_subtitle": f"{completed_shift_count} complete check-in/out records",
            "leave_pending_count": leave_pending_count,
            "leave_approved_count": leave_approved_count,
            "leave_rejected_count": leave_rejected_count,
            "approved_leave_days": approved_leave_days,
            "approved_leave_subtitle": (
                f"{leave_approved_count} approved request(s), inclusive calendar days"
            ),
            "attendance_history": attendance_queryset.select_related("employee").order_by("-date")[:20],
            "leave_history": leave_queryset.order_by("-created_at")[:20],
            "employee_task_history": task_queryset.select_related("client", "project").order_by("deadline")[:25],
            "task_status_chart": task_status_chart,
            "task_status_chart_has_data": total_tasks > 0,
            "client_chart": client_chart,
            "client_chart_has_data": bool(client_chart_rows),
            "work_hours_chart": work_hours_chart,
            "work_hours_chart_has_data": completed_shift_count > 0,
            "start_date": start_date,
            "end_date": end_date,
            "selected_client": selected_client,
            "selected_employee": selected_employee,
        })
        return context
