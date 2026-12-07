from django.urls import path

from .views import (
    MyAttendanceView,
    MonthlyAttendanceView,
    attendance_correction_view,
    check_in_view,
    check_out_view,
    daily_attendance_view,
    finalize_attendance_day_view,
)

app_name = "attendance"

urlpatterns = [
    path("", MyAttendanceView.as_view(), name="my_attendance"),
    path("my/", MyAttendanceView.as_view(), name="my_attendance"),
    path("daily/", daily_attendance_view, name="daily"),
    path("monthly/", MonthlyAttendanceView.as_view(), name="monthly"),
    path("check-in/", check_in_view, name="check_in"),
    path("check-out/", check_out_view, name="check_out"),
    path("finalize/", finalize_attendance_day_view, name="finalize"),
    path("correction/", attendance_correction_view, name="correction_create"),
    path("<int:pk>/correct/", attendance_correction_view, name="correction"),
]
