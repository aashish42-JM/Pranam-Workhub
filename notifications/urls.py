from django.urls import path

from .views import NotificationListView, NotificationMarkAllReadView, NotificationMarkView

app_name = "notifications"

urlpatterns = [
    path("", NotificationListView.as_view(), name="list"),
    path("mark-all-read/", NotificationMarkAllReadView.as_view(), name="mark_all_read"),
    path("<int:pk>/mark/", NotificationMarkView.as_view(), name="mark"),
]
