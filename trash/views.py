import logging

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import ListView

from accounts.models import EmployeeProfile
from accounts.permissions import AdminRequiredMixin, admin_required
from clients.models import ClientBrandAsset
from content.models import ManagedFile

from .models import TrashItem
from .services import employee_related_records

User = get_user_model()
audit_logger = logging.getLogger("accounts.audit")
TRASHABLE_MODELS = {
    ("accounts", "user"): User,
    ("clients", "clientbrandasset"): ClientBrandAsset,
    ("content", "managedfile"): ManagedFile,
}


class TrashListView(AdminRequiredMixin, ListView):
    model = TrashItem
    template_name = "trash/trash_list.html"
    context_object_name = "trash_items"
    paginate_by = 30

    def get_queryset(self):
        return TrashItem.objects.select_related("content_type", "deleted_by")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "trash",
                "page_title": "Trash",
                "page_subtitle": "Restore removed items or permanently purge them.",
            }
        )
        return context


def _trash_confirmation(request, instance, *, cancel_url, related_records=None):
    object_label = getattr(instance, "title", None)
    if not object_label and hasattr(instance, "get_full_name"):
        object_label = instance.get_full_name().strip() or instance.username
    return render(
        request,
        "trash/confirm_delete.html",
        {
            "active_nav": "trash",
            "page_title": "Move to Trash",
            "page_subtitle": "Confirm the item to remove from active records.",
            "object_label": object_label or str(instance),
            "delete_url": request.path,
            "cancel_url": cancel_url,
            "related_records": related_records or [],
        },
    )


@admin_required
@require_http_methods(["GET", "POST"])
def confirm_managed_file_delete_view(request, pk):
    managed_file = get_object_or_404(ManagedFile, pk=pk)
    linked_uploads = managed_file.history.count()
    if request.method == "GET":
        related_records = [
            {"model": "upload history records", "count": linked_uploads},
            {
                "model": "other file versions",
                "count": ManagedFile.objects.filter(
                    version_group=managed_file.version_group
                ).exclude(pk=managed_file.pk).count(),
            }
        ]
        return _trash_confirmation(
            request,
            managed_file,
            cancel_url=reverse("content:file_detail", kwargs={"pk": managed_file.pk}),
            related_records=[item for item in related_records if item["count"]],
        )

    if request.POST.get("confirm_delete") != "yes":
        messages.error(request, "Tick the agreement box to move this file to Trash.")
        return _trash_confirmation(
            request,
            managed_file,
            cancel_url=reverse("content:file_detail", kwargs={"pk": managed_file.pk}),
        )

    from .services import move_to_trash

    move_to_trash(
        managed_file,
        request.user,
        related_records=(
            [{"model": "upload history records", "count": linked_uploads}]
            if linked_uploads
            else []
        ),
    )
    messages.success(request, f"'{managed_file.title}' was moved to Trash.")
    return redirect("content:file_list")


@admin_required
@require_http_methods(["GET", "POST"])
def confirm_brand_asset_delete_view(request, pk, asset_pk):
    from clients.models import Client

    client = get_object_or_404(Client, pk=pk)
    asset = get_object_or_404(ClientBrandAsset, pk=asset_pk, client=client)
    if request.method == "GET":
        return _trash_confirmation(
            request,
            asset,
            cancel_url=reverse("clients:client_detail", kwargs={"pk": client.pk}),
        )
    if request.POST.get("confirm_delete") != "yes":
        messages.error(request, "Tick the agreement box to move this brand asset to Trash.")
        return _trash_confirmation(
            request,
            asset,
            cancel_url=reverse("clients:client_detail", kwargs={"pk": client.pk}),
        )

    from .services import move_to_trash

    move_to_trash(asset, request.user)
    messages.success(request, f"Brand asset '{asset.title}' was moved to Trash.")
    return redirect("clients:client_detail", pk=client.pk)


@admin_required
@require_POST
def restore_trash_item_view(request, pk):
    with transaction.atomic():
        item = get_object_or_404(TrashItem.objects.select_for_update(), pk=pk)
        target = item.content_object
        if target is None:
            messages.error(request, "The original record is missing and cannot be restored.")
            return redirect("trash:list")

        model_key = (item.content_type.app_label, item.content_type.model)
        if model_key not in TRASHABLE_MODELS:
            raise PermissionDenied("This type of item cannot be restored here.")
        if isinstance(target, User):
            target.is_active = item.original_state.get("is_active", True)
            target.save(update_fields=["is_active", "updated_at"])
        label = item.object_label
        item.delete()
    messages.success(request, f"'{label}' was restored.")
    return redirect("trash:list")


@admin_required
@require_POST
def purge_trash_item_view(request, pk):
    if request.POST.get("confirm_purge") != "yes":
        messages.error(request, "Tick the agreement box to permanently purge this item.")
        return redirect("trash:list")

    with transaction.atomic():
        item = get_object_or_404(TrashItem.objects.select_for_update(), pk=pk)
        target = item.content_object
        model_key = (item.content_type.app_label, item.content_type.model)
        if model_key not in TRASHABLE_MODELS:
            raise PermissionDenied("This type of item cannot be purged here.")
        if target is None:
            label = item.object_label
            item.delete()
        else:
            if isinstance(target, User):
                linked_records = employee_related_records(target)
                if linked_records:
                    summary = ", ".join(
                        f'{record["count"]} {record["model"]}'
                        for record in linked_records
                    )
                    messages.error(
                        request,
                        "This account's linked history must be retained. "
                        f"Permanent purge is blocked: {summary}.",
                    )
                    return redirect("trash:list")
                profile = EmployeeProfile.objects.filter(user=target).first()
                avatar_storage = (
                    profile.avatar.storage
                    if profile and profile.avatar
                    else None
                )
                avatar_name = (
                    profile.avatar.name
                    if profile and profile.avatar
                    else None
                )
            elif isinstance(target, (ManagedFile, ClientBrandAsset)):
                avatar_storage = target.file.storage
                avatar_name = target.file.name
            else:
                raise PermissionDenied("This type of item cannot be purged here.")

            label = item.object_label
            target.delete()
            item.delete()
            if avatar_storage and avatar_name:
                transaction.on_commit(
                    lambda: avatar_storage.delete(avatar_name)
                )
        actor_id = request.user.pk
        transaction.on_commit(
            lambda: audit_logger.warning(
                "trash.purge completed actor_id=%s item=%r",
                actor_id,
                label,
            )
        )

    messages.success(request, f"'{label}' was permanently purged.")
    return redirect("trash:list")
