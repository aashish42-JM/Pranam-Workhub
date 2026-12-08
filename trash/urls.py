from django.urls import path

from .views import (
    TrashListView,
    purge_trash_item_view,
    restore_trash_item_view,
)

app_name = "trash"

urlpatterns = [
    path("", TrashListView.as_view(), name="list"),
    path("<int:pk>/restore/", restore_trash_item_view, name="restore"),
    path("<int:pk>/purge/", purge_trash_item_view, name="purge"),
]
