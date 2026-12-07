"""URL routes for the dashboard application."""

from django.urls import path

from .views import (
    admin_dashboard_view,
    employee_dashboard_view,
    home_redirect_view,
    ui_states_view,
)

app_name = "dashboard"

urlpatterns = [
    path("", home_redirect_view, name="home"),
    path("admin/", admin_dashboard_view, name="admin_dashboard"),
    path("employee/", employee_dashboard_view, name="employee_dashboard"),
    path("ui-states/", ui_states_view, name="ui_states"),
]
