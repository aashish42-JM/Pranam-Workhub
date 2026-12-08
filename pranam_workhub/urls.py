"""URL configuration for Pranam WorkHub."""

from django.contrib import admin
from django.urls import include, path

from dashboard.views import home_redirect_view

admin.site.site_header = "Pranam WorkHub Administration"
admin.site.site_title = "Pranam WorkHub Admin"
admin.site.index_title = "Pranam IT Solutions — Internal Portal"

urlpatterns = [
    path("", home_redirect_view, name="root"),
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("dashboard/", include("dashboard.urls")),
    path("clients/", include("clients.urls")),
    path("projects/", include("projects.urls")),
    path("tasks/", include("tasks.urls")),
    path("content/", include("content.urls")),
    path("attendance/", include("attendance.urls")),
    path("leave/", include("leave.urls")),
    path("notifications/", include("notifications.urls")),
    path("reports/", include("reports.urls")),
    path("trash/", include("trash.urls")),
]
