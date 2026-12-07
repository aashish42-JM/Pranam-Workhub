from .models import Notification


def notification_summary(request):
    if not request.user.is_authenticated:
        return {}
    recent = Notification.objects.filter(recipient=request.user)
    unread_count = recent.filter(read_at__isnull=True).count()
    return {
        "notifications": {
            "items": recent[:5],
            "unread_count": unread_count,
        }
    }
