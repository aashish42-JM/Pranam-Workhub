from django.urls import path

from .views import (
    TaskCreateView,
    TaskDetailView,
    TaskListView,
    TaskUpdateView,
    task_approve_view,
    task_comment_view,
    task_progress_view,
    task_review_view,
    task_revision_view,
    task_start_view,
    task_submit_view,
    task_attachment_download_view,
    task_upload_reference_view,
)

app_name = "tasks"

urlpatterns = [
    path("", TaskListView.as_view(), name="task_list"),
    path("create/", TaskCreateView.as_view(), name="task_create"),
    path("<int:pk>/", TaskDetailView.as_view(), name="task_detail"),
    path("attachments/<int:attachment_pk>/download/", task_attachment_download_view, name="attachment_download"),
    path("<int:pk>/edit/", TaskUpdateView.as_view(), name="task_update"),
    path("<int:pk>/comment/", task_comment_view, name="task_comment"),
    path("<int:pk>/upload-reference/", task_upload_reference_view, name="task_upload_reference"),
    path("<int:pk>/start/", task_start_view, name="task_start"),
    path("<int:pk>/progress/", task_progress_view, name="task_progress"),
    path("<int:pk>/submit/", task_submit_view, name="task_submit"),
    path("<int:pk>/review/", task_review_view, name="task_review"),
    path("<int:pk>/revision/", task_revision_view, name="task_revision"),
    path("<int:pk>/approve/", task_approve_view, name="task_approve"),
]
