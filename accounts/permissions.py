"""Reusable role-based access control decorators and mixins."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied


def role_required(*allowed_roles):
    """
    Restrict a function-based view to active users holding one of allowed_roles.

    Superusers always pass. Anonymous users are redirected to LOGIN_URL, while
    authenticated users lacking the required role receive HTTP 403 Forbidden.
    """

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            user = request.user
            if not user.is_active:
                raise PermissionDenied("Your account is deactivated.")
            if user.is_superuser or user.role in allowed_roles:
                return view_func(request, *args, **kwargs)
            raise PermissionDenied("You do not have permission to access this page.")

        return _wrapped_view

    return decorator


def admin_required(view_func):
    """Restrict a function-based view to Admin users only."""

    @login_required
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        user = request.user
        if not user.is_active or not user.is_admin:
            raise PermissionDenied("Admin privileges are required to access this page.")
        return view_func(request, *args, **kwargs)

    return _wrapped_view


class ActiveLoginRequiredMixin(LoginRequiredMixin):
    """Require an authenticated and active user account."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_active:
            raise PermissionDenied("Your account is deactivated.")
        return super().dispatch(request, *args, **kwargs)


class RoleRequiredMixin(ActiveLoginRequiredMixin, UserPassesTestMixin):
    """
    Restrict a class-based view to users whose role is in allowed_roles.

    Anonymous users redirect to LOGIN_URL; unauthorized authenticated users
    receive HTTP 403 Forbidden.
    """

    allowed_roles: tuple[str, ...] = ()

    def test_func(self) -> bool:
        user = self.request.user
        return bool(user.is_superuser or user.role in self.allowed_roles)

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return LoginRequiredMixin.handle_no_permission(self)
        raise PermissionDenied("You do not have permission to access this page.")


class AdminRequiredMixin(ActiveLoginRequiredMixin, UserPassesTestMixin):
    """Restrict a class-based view to Admin users only."""

    def test_func(self) -> bool:
        return bool(self.request.user.is_admin)

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return LoginRequiredMixin.handle_no_permission(self)
        raise PermissionDenied("Admin privileges are required to access this page.")
