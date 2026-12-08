import logging

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q

from accounts.models import EmployeeProfile, User

from .models import TrashItem

audit_logger = logging.getLogger("accounts.audit")


def trash_content_type(model):
    return ContentType.objects.get_for_model(model, for_concrete_model=False)


def trashed_object_ids(model):
    content_type = trash_content_type(model)
    return [
        int(object_id)
        for object_id in TrashItem.objects.filter(content_type=content_type)
        .values_list("object_id", flat=True)
        if object_id.isdigit()
    ]


def active_records(model, queryset=None):
    queryset = queryset if queryset is not None else model._default_manager.all()
    return queryset.exclude(pk__in=trashed_object_ids(model))


def is_trashed(instance):
    return TrashItem.objects.filter(
        content_type=trash_content_type(instance.__class__),
        object_id=str(instance.pk),
    ).exists()


def employee_related_records(employee):
    related = []
    for model in apps.get_models():
        if model in {User, EmployeeProfile, TrashItem}:
            continue
        for field in model._meta.get_fields():
            if field.auto_created or not field.is_relation or field.related_model is not User:
                continue
            if not (field.many_to_one or field.one_to_one or field.many_to_many):
                continue
            count = model._base_manager.filter(**{field.name: employee}).count()
            if count:
                related.append(
                    {
                        "model": str(model._meta.verbose_name_plural),
                        "field": str(field.verbose_name),
                        "count": count,
                    }
                )
    return related


def employee_deletion_blockers(employee, actor_id=None):
    blockers = []
    if employee.pk == actor_id:
        blockers.append("You cannot move your own account to Trash.")
    if employee.is_active and employee.is_admin:
        active_admins = User.objects.filter(is_active=True).filter(
            Q(role=User.Role.ADMIN) | Q(is_superuser=True)
        )
        if active_admins.count() <= 1:
            blockers.append("The last active administrator account cannot be deleted.")
    return blockers


@transaction.atomic
def move_to_trash(instance, actor, *, original_state=None, related_records=None):
    content_type = trash_content_type(instance.__class__)
    if isinstance(instance, User):
        display_name = instance.get_full_name().strip() or instance.username
    else:
        display_name = getattr(instance, "title", None) or str(instance)
    item, created = TrashItem.objects.get_or_create(
        content_type=content_type,
        object_id=str(instance.pk),
        defaults={
            "object_label": str(display_name)[:255],
            "original_state": original_state or {},
            "related_records": related_records or [],
            "deleted_by": actor,
        },
    )
    if not created:
        raise ValueError("This record is already in Trash.")
    actor_id = actor.pk
    object_id = str(instance.pk)
    transaction.on_commit(
        lambda: audit_logger.info(
            "trash.move actor_id=%s content_type=%s object_id=%s label=%r",
            actor_id,
            content_type,
            object_id,
            item.object_label,
        )
    )
    return item
