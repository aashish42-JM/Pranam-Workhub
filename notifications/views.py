from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.views.generic import ListView

from accounts.permissions import ActiveLoginRequiredMixin

from .models import Notification


class NotificationListView(ActiveLoginRequiredMixin, ListView):
    model = Notification
    template_name = "notifications/notification_list.html"
    context_object_name = "notification_list"
    paginate_by = 25

    def get_queryset(self):
        queryset = Notification.objects.filter(recipient=self.request.user)
        read_filter = self.request.GET.get("read", "")
        if read_filter == "unread":
            queryset = queryset.filter(read_at__isnull=True)
        elif read_filter == "read":
            queryset = queryset.filter(read_at__isnull=False)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            "active_nav": "notifications",
            "page_title": "Notifications",
            "page_subtitle": "Your notification history and read status.",
            "selected_read_filter": self.request.GET.get("read", ""),
            "unread_count": Notification.objects.filter(
                recipient=self.request.user,
                read_at__isnull=True,
            ).count(),
        })
        return context


class NotificationMarkView(ActiveLoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        notification = get_object_or_404(
            Notification,
            pk=pk,
            recipient=request.user,
        )
        action = request.POST.get("action")
        if action == "read":
            notification.read_at = notification.read_at or timezone.now()
            notification.save(update_fields=["read_at"])
            messages.success(request, "Notification marked as read.")
        elif action == "unread":
            notification.read_at = None
            notification.save(update_fields=["read_at"])
            messages.success(request, "Notification marked as unread.")
        else:
            raise PermissionDenied("Invalid notification action.")
        return redirect("notifications:list")


class NotificationMarkAllReadView(ActiveLoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request):
        Notification.objects.filter(
            recipient=request.user,
            read_at__isnull=True,
        ).update(read_at=timezone.now())
        messages.success(request, "All notifications marked as read.")
        return redirect("notifications:list")
