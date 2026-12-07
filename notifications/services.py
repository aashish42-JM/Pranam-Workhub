from django.contrib.auth import get_user_model
from django.db.models import Q

from .models import Notification

User = get_user_model()


def create_notification(*, recipient, category, title, message, target_url="", dedupe_key):
    notification, _ = Notification.objects.get_or_create(
        dedupe_key=dedupe_key,
        defaults={
            "recipient": recipient,
            "category": category,
            "title": title,
            "message": message,
            "target_url": target_url,
        },
    )
    return notification


def notify_admins(*, category, title, message, target_url="", dedupe_key):
    admins = User.objects.filter(is_active=True).filter(
        Q(role=User.Role.ADMIN) | Q(is_superuser=True)
    )
    return [
        create_notification(
            recipient=admin,
            category=category,
            title=title,
            message=message,
            target_url=target_url,
            dedupe_key=f"{dedupe_key}:user:{admin.pk}",
        )
        for admin in admins
    ]
