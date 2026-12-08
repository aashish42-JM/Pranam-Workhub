"""Authentication, profile, and Admin employee management views."""

import logging

from django.apps import apps
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from pranam_workhub.private_files import private_image_response

from .forms import (
    AdminEmployeeCreateForm,
    AdminEmployeeUpdateForm,
    SelfProfileUpdateForm,
    WorkHubAuthenticationForm,
    WorkHubPasswordChangeForm,
    WorkHubPasswordResetForm,
    WorkHubSetPasswordForm,
)
from .models import EmployeeProfile
from .permissions import AdminRequiredMixin, admin_required

User = get_user_model()
audit_logger = logging.getLogger("accounts.audit")


def employee_deletion_blockers(employee, actor_id=None):
    """Return reasons deletion would remove or orphan business/audit history."""
    blockers = []
    if employee.pk == actor_id:
        blockers.append("You cannot permanently delete your own account.")

    if employee.is_active and employee.is_admin:
        active_admins = User.objects.filter(is_active=True).filter(
            Q(role=User.Role.ADMIN) | Q(is_superuser=True)
        )
        if active_admins.count() <= 1:
            blockers.append("The last active administrator account cannot be deleted.")

    for model in apps.get_models():
        if model is User or model is EmployeeProfile:
            continue
        for field in model._meta.get_fields():
            if field.auto_created or not field.is_relation or field.related_model is not User:
                continue
            if not (field.many_to_one or field.one_to_one or field.many_to_many):
                continue
            count = model._base_manager.filter(**{field.name: employee}).count()
            if count:
                blockers.append(
                    f"{model._meta.verbose_name_plural} ({field.verbose_name}): "
                    f"{count} linked record(s) must be retained."
                )

    return blockers


def _employee_delete_context(employee, request):
    blockers = employee_deletion_blockers(employee, actor_id=request.user.pk)
    return {
        "active_nav": "employees",
        "page_title": "Delete Employee",
        "page_subtitle": "Review the account and related records before continuing.",
        "employee": employee,
        "deletion_blockers": blockers,
        "can_delete": not blockers,
    }


class WorkHubLoginView(LoginView):
    """Authenticate Admin and Employee accounts and redirect by role."""

    template_name = "accounts/login.html"
    authentication_form = WorkHubAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        remember_me = form.cleaned_data.get("remember_me")
        response = super().form_valid(form)
        if not remember_me:
            # Expire session cookie when the browser closes
            self.request.session.set_expiry(0)
        messages.success(
            self.request,
            f"Welcome back, {self.request.user.get_full_name() or self.request.user.username}.",
        )
        return response


class WorkHubLogoutView(LogoutView):
    """Sign out via POST and return to the login page."""

    next_page = reverse_lazy("accounts:login")

    def post(self, request, *args, **kwargs):
        messages.info(request, "You have been signed out.")
        return super().post(request, *args, **kwargs)


class WorkHubPasswordChangeView(PasswordChangeView):
    """Allow an authenticated user to change their own password."""

    form_class = WorkHubPasswordChangeForm
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "profile",
                "page_title": "Change Password",
                "page_subtitle": "Update your account password securely.",
            }
        )
        return context

    def form_valid(self, form):
        messages.success(self.request, "Your password has been updated.")
        response = super().form_valid(form)
        self.request.user.must_change_password = False
        self.request.user.save(update_fields=["must_change_password"])
        return response


class WorkHubPasswordResetView(PasswordResetView):
    """Initiate tokenized password reset email."""

    form_class = WorkHubPasswordResetForm
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")


class WorkHubPasswordResetDoneView(PasswordResetDoneView):
    """Confirm password reset instructions have been dispatched."""

    template_name = "accounts/password_reset_done.html"


class WorkHubPasswordResetConfirmView(PasswordResetConfirmView):
    """Validate token and allow setting a new password."""

    form_class = WorkHubSetPasswordForm
    template_name = "accounts/password_reset_confirm.html"
    success_url = reverse_lazy("accounts:password_reset_complete")


class WorkHubPasswordResetCompleteView(PasswordResetCompleteView):
    """Confirm password reset completed."""

    template_name = "accounts/password_reset_complete.html"


@login_required
def profile_view(request):
    """Display the authenticated user's profile and role summary."""
    profile, _ = EmployeeProfile.objects.get_or_create(user=request.user)
    return render(
        request,
        "accounts/profile.html",
        {
            "active_nav": "profile",
            "page_title": "My Profile",
            "page_subtitle": "View your account, role, and workplace contact information.",
            "profile_user": request.user,
            "profile": profile,
        },
    )


@login_required
def profile_edit_view(request):
    """Allow the authenticated user to update their permitted personal fields."""
    if request.method == "POST":
        form = SelfProfileUpdateForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("accounts:profile")
    else:
        form = SelfProfileUpdateForm(instance=request.user)

    return render(
        request,
        "accounts/profile_edit.html",
        {
            "active_nav": "profile",
            "page_title": "Edit My Profile",
            "page_subtitle": "Update your contact details, address, bio, and profile photo.",
            "form": form,
        },
    )


@login_required
def employee_avatar_view(request, pk):
    profile = get_object_or_404(EmployeeProfile, user_id=pk)
    if profile.user_id != request.user.pk and not request.user.is_admin:
        raise PermissionDenied("You do not have permission to view this avatar.")
    if not profile.avatar:
        raise Http404("This employee has no profile image.")
    return private_image_response(profile.avatar)


class EmployeeListView(AdminRequiredMixin, ListView):
    """Admin-only directory of all company employees and admins."""

    model = User
    template_name = "accounts/employee_list.html"
    context_object_name = "employees"
    paginate_by = 15

    def get_queryset(self):
        qs = User.objects.select_related("profile").order_by("first_name", "last_name", "username")
        query = (self.request.GET.get("q") or "").strip()
        status = (self.request.GET.get("status") or "").strip()
        role = (self.request.GET.get("role") or "").strip()

        if query:
            qs = qs.filter(
                Q(username__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(email__icontains=query)
                | Q(designation__icontains=query)
                | Q(profile__department__icontains=query)
                | Q(profile__employee_code__icontains=query)
            )
        if status == "active":
            qs = qs.filter(is_active=True)
        elif status == "inactive":
            qs = qs.filter(is_active=False)

        if role in {User.Role.ADMIN, User.Role.EMPLOYEE}:
            qs = qs.filter(role=role)

        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "employees",
                "page_title": "Employee Management",
                "page_subtitle": "Create accounts, manage roles, and control active access.",
                "search_query": (self.request.GET.get("q") or "").strip(),
                "selected_status": (self.request.GET.get("status") or "").strip(),
                "selected_role": (self.request.GET.get("role") or "").strip(),
                "total_count": User.objects.count(),
                "active_count": User.objects.filter(is_active=True).count(),
                "inactive_count": User.objects.filter(is_active=False).count(),
                "role_choices": User.Role.choices,
            }
        )
        return context


class EmployeeCreateView(AdminRequiredMixin, CreateView):
    """Admin-only view to create a new Employee or Admin account."""

    model = User
    form_class = AdminEmployeeCreateForm
    template_name = "accounts/employee_form.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "employees",
                "page_title": "Add Employee Account",
                "page_subtitle": "Create a new Pranam WorkHub account with an initial password.",
                "is_edit": False,
            }
        )
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f"Account created for {self.object.get_full_name() or self.object.username}.",
        )
        return response

    def get_success_url(self):
        return reverse("accounts:employee_detail", kwargs={"pk": self.object.pk})


class EmployeeDetailView(AdminRequiredMixin, DetailView):
    """Admin-only view displaying an employee's full account and HR profile."""

    model = User
    template_name = "accounts/employee_detail.html"
    context_object_name = "employee"

    def get_queryset(self):
        return User.objects.select_related("profile")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile, _ = EmployeeProfile.objects.get_or_create(user=self.object)
        context.update(
            {
                "active_nav": "employees",
                "page_title": self.object.get_full_name() or self.object.username,
                "page_subtitle": f"Account details & workplace profile ({self.object.get_role_display()})",
                "profile": profile,
            }
        )
        return context


@admin_required
@require_http_methods(["GET", "POST"])
def delete_employee_view(request, pk):
    """Require an explicit, safe POST confirmation before deleting an account."""
    if request.method == "GET":
        employee = get_object_or_404(User, pk=pk)
        return render(
            request,
            "accounts/employee_confirm_delete.html",
            _employee_delete_context(employee, request),
        )

    with transaction.atomic():
        employee = get_object_or_404(User.objects.select_for_update(), pk=pk)
        blockers = employee_deletion_blockers(employee, actor_id=request.user.pk)
        if blockers:
            messages.error(
                request,
                "This account cannot be deleted safely. Deactivate it instead.",
            )
            return render(
                request,
                "accounts/employee_confirm_delete.html",
                _employee_delete_context(employee, request),
            )

        profile = EmployeeProfile.objects.filter(user=employee).first()
        avatar_storage = profile.avatar.storage if profile and profile.avatar else None
        avatar_name = profile.avatar.name if profile and profile.avatar else None
        target_user_id = employee.pk
        target_username = employee.username
        actor_id = request.user.pk

        employee.delete()

        if avatar_storage and avatar_name:
            transaction.on_commit(
                lambda: avatar_storage.delete(avatar_name)
            )
        transaction.on_commit(
            lambda: audit_logger.warning(
                "employee.delete completed actor_id=%s target_user_id=%s",
                actor_id,
                target_user_id,
            )
        )

    messages.success(request, f"Account '{target_username}' was permanently deleted.")
    return redirect("accounts:employee_list")


class EmployeeUpdateView(AdminRequiredMixin, UpdateView):
    """Admin-only view to edit an employee's role, profile, and active state."""

    model = User
    form_class = AdminEmployeeUpdateForm
    template_name = "accounts/employee_form.html"
    context_object_name = "employee"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["current_admin"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "active_nav": "employees",
                "page_title": f"Edit: {self.object.get_full_name() or self.object.username}",
                "page_subtitle": "Update role, workplace details, or activation status.",
                "is_edit": True,
            }
        )
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f"Updated account for {self.object.get_full_name() or self.object.username}.",
        )
        return response

    def get_success_url(self):
        return reverse("accounts:employee_detail", kwargs={"pk": self.object.pk})


@admin_required
@require_POST
def toggle_employee_active_view(request, pk):
    """Activate or deactivate an employee account (Admin-only, POST-only)."""
    employee = get_object_or_404(User, pk=pk)

    if employee.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect("accounts:employee_detail", pk=employee.pk)

    employee.is_active = not employee.is_active
    employee.save(update_fields=["is_active", "updated_at"])

    state_label = "activated" if employee.is_active else "deactivated"
    messages.success(
        request,
        f"Account '{employee.username}' has been {state_label}.",
    )

    next_url = request.POST.get("next")
    if next_url == "list":
        return redirect("accounts:employee_list")
    return redirect("accounts:employee_detail", pk=employee.pk)
