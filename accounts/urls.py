"""URL routes for authentication, profile, and Admin employee management."""

from django.contrib.auth.decorators import login_required
from django.urls import path

from .views import (
    EmployeeCreateView,
    EmployeeDetailView,
    EmployeeListView,
    EmployeeUpdateView,
    WorkHubLoginView,
    WorkHubLogoutView,
    WorkHubPasswordChangeView,
    WorkHubPasswordResetCompleteView,
    WorkHubPasswordResetConfirmView,
    WorkHubPasswordResetDoneView,
    WorkHubPasswordResetView,
    delete_employee_view,
    employee_avatar_view,
    profile_edit_view,
    profile_view,
    toggle_employee_active_view,
)

app_name = "accounts"

urlpatterns = [
    path("login/", WorkHubLoginView.as_view(), name="login"),
    path("logout/", WorkHubLogoutView.as_view(), name="logout"),
    path(
        "accounts/password-change/",
        login_required(WorkHubPasswordChangeView.as_view()),
        name="password_change",
    ),
    path(
        "accounts/password-reset/",
        WorkHubPasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "accounts/password-reset/done/",
        WorkHubPasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "accounts/reset/<uidb64>/<token>/",
        WorkHubPasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "accounts/reset/done/",
        WorkHubPasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path("accounts/profile/", profile_view, name="profile"),
    path("accounts/profile/edit/", profile_edit_view, name="profile_edit"),
    path("accounts/employees/<int:pk>/avatar/", employee_avatar_view, name="employee_avatar"),
    path("accounts/employees/", EmployeeListView.as_view(), name="employee_list"),
    path("accounts/employees/create/", EmployeeCreateView.as_view(), name="employee_create"),
    path("accounts/employees/<int:pk>/", EmployeeDetailView.as_view(), name="employee_detail"),
    path("accounts/employees/<int:pk>/edit/", EmployeeUpdateView.as_view(), name="employee_update"),
    path(
        "accounts/employees/<int:pk>/delete/",
        delete_employee_view,
        name="employee_delete",
    ),
    path(
        "accounts/employees/<int:pk>/toggle-active/",
        toggle_employee_active_view,
        name="employee_toggle_active",
    ),
]
