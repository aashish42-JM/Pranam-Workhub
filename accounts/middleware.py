"""Restrict temporary demo accounts and enforce required password changes."""

from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse


class RequirePasswordChangeMiddleware:
    """Keep temporary accounts out of production and require password updates."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = request.user
        if not user.is_authenticated:
            return None

        if not user.is_active:
            logout(request)
            return redirect("accounts:login")

        if user.is_demo_account and not settings.DEBUG:
            logout(request)
            return redirect("accounts:login")

        if not user.must_change_password:
            return None

        allowed_paths = {
            reverse("accounts:password_change"),
            reverse("accounts:logout"),
        }
        static_path = urlsplit(settings.STATIC_URL).path
        if request.path_info in allowed_paths or (
            static_path and request.path_info.startswith(static_path)
        ):
            return None

        return redirect("accounts:password_change")
