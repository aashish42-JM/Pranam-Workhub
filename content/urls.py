from django.urls import path

from .views import (
    ContentCalendarCreateView,
    ContentCalendarListView,
    ContentCalendarUpdateView,
    ManagedFileDetailView,
    ManagedFileListView,
    ManagedFileUploadView,
    managed_file_download_view,
    managed_file_version_view,
)
from trash.views import confirm_managed_file_delete_view

app_name = "content"

urlpatterns = [
    path("calendar/", ContentCalendarListView.as_view(), name="calendar"),
    path("calendar/create/", ContentCalendarCreateView.as_view(), name="calendar_create"),
    path("calendar/<int:pk>/edit/", ContentCalendarUpdateView.as_view(), name="calendar_update"),
    path("files/", ManagedFileListView.as_view(), name="file_list"),
    path("files/upload/", ManagedFileUploadView.as_view(), name="file_upload"),
    path("files/<int:pk>/", ManagedFileDetailView.as_view(), name="file_detail"),
    path("files/<int:pk>/download/", managed_file_download_view, name="file_download"),
    path("files/<int:pk>/version/", managed_file_version_view, name="file_version"),
    path("files/<int:pk>/delete/", confirm_managed_file_delete_view, name="file_delete"),
]
