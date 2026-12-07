from django.urls import path

from .views import (
    LeaveCalendarView,
    LeaveDecisionView,
    LeaveRequestCreateView,
    LeaveRequestListView,
    leave_attachment_download_view,
)

app_name = "leave"

urlpatterns = [
    path("", LeaveRequestListView.as_view(), name="list"),
    path("request/", LeaveRequestCreateView.as_view(), name="create"),
    path("calendar/", LeaveCalendarView.as_view(), name="calendar"),
    path("<int:pk>/attachment/", leave_attachment_download_view, name="attachment"),
    path("<int:pk>/decision/", LeaveDecisionView.as_view(), name="decision"),
]
