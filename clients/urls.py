"""URL routes for Client Management."""

from django.urls import path

from .views import (
    ClientCreateView,
    ClientDetailView,
    ClientListView,
    ClientUpdateView,
    brand_asset_download_view,
    client_logo_view,
    delete_brand_asset_view,
    toggle_client_active_view,
    upload_brand_asset_view,
)

app_name = "clients"

urlpatterns = [
    path("", ClientListView.as_view(), name="client_list"),
    path("create/", ClientCreateView.as_view(), name="client_create"),
    path("<int:pk>/", ClientDetailView.as_view(), name="client_detail"),
    path("<int:pk>/logo/", client_logo_view, name="client_logo"),
    path("<int:pk>/edit/", ClientUpdateView.as_view(), name="client_update"),
    path("<int:pk>/toggle-active/", toggle_client_active_view, name="client_toggle_active"),
    path("<int:pk>/assets/upload/", upload_brand_asset_view, name="brand_asset_upload"),
    path(
        "<int:pk>/assets/<int:asset_pk>/download/",
        brand_asset_download_view,
        name="brand_asset_download",
    ),
    path(
        "<int:pk>/assets/<int:asset_pk>/delete/",
        delete_brand_asset_view,
        name="brand_asset_delete",
    ),
]
