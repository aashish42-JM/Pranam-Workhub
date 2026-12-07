"""Forms for authentication, self-service profile updates, and admin user management."""

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction

from .models import EmployeeProfile

User = get_user_model()


class BootstrapFormMixin:
    """Apply consistent Bootstrap 5 classes to Django form widgets."""

    def _apply_bootstrap_classes(self):
        for field_name, field in self.fields.items():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault("class", "form-select")
            elif isinstance(widget, forms.FileInput):
                widget.attrs.setdefault("class", "form-control")
            else:
                widget.attrs.setdefault("class", "form-control")


class WorkHubAuthenticationForm(BootstrapFormMixin, AuthenticationForm):
    """Styled authentication form supporting optional session persistence."""

    remember_me = forms.BooleanField(required=False, initial=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
        self.fields["username"].widget.attrs.update(
            {"placeholder": "Enter your username", "autocomplete": "username"}
        )
        self.fields["password"].widget.attrs.update(
            {"placeholder": "Enter your password", "autocomplete": "current-password"}
        )

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.is_demo_account and not settings.DEBUG:
            raise ValidationError(
                self.error_messages["invalid_login"],
                code="invalid_login",
                params={"username": self.username_field},
            )


class WorkHubPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    """Styled password change form for authenticated users."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class WorkHubPasswordResetForm(BootstrapFormMixin, PasswordResetForm):
    """Styled password reset request form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
        self.fields["email"].widget.attrs.update(
            {"placeholder": "you@pranamitsolutions.com", "autocomplete": "email"}
        )


class WorkHubSetPasswordForm(BootstrapFormMixin, SetPasswordForm):
    """Styled password reset confirmation form."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class AdminEmployeeCreateForm(BootstrapFormMixin, UserCreationForm):
    """Form used by Admins to create new Employee or Admin accounts with profile data."""

    first_name = forms.CharField(max_length=150, required=True)
    last_name = forms.CharField(max_length=150, required=True)
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=User.Role.choices, initial=User.Role.EMPLOYEE)
    designation = forms.CharField(max_length=100, required=False)
    phone = forms.CharField(max_length=20, required=False)
    employee_code = forms.CharField(max_length=20, required=False)
    department = forms.CharField(max_length=100, required=False)
    joining_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "role",
            "designation",
            "phone",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("A user with this email address already exists.")
        return email

    def clean_employee_code(self):
        code = (self.cleaned_data.get("employee_code") or "").strip().upper()
        if not code:
            return None
        if EmployeeProfile.objects.filter(employee_code__iexact=code).exists():
            raise forms.ValidationError("This employee code is already assigned.")
        return code

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            profile, _ = EmployeeProfile.objects.get_or_create(user=user)
            profile.employee_code = self.cleaned_data.get("employee_code")
            profile.department = self.cleaned_data.get("department", "").strip()
            profile.joining_date = self.cleaned_data.get("joining_date")
            profile.save()
        return user


class AdminEmployeeUpdateForm(BootstrapFormMixin, forms.ModelForm):
    """Form used by Admins to update an employee's account and HR profile."""

    first_name = forms.CharField(max_length=150, required=True)
    last_name = forms.CharField(max_length=150, required=True)
    email = forms.EmailField(required=True)
    employee_code = forms.CharField(max_length=20, required=False)
    department = forms.CharField(max_length=100, required=False)
    joining_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    emergency_contact = forms.CharField(max_length=100, required=False)
    address = forms.CharField(max_length=255, required=False)

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "email",
            "role",
            "designation",
            "phone",
            "is_active",
        )

    def __init__(self, *args, current_admin=None, **kwargs):
        self.current_admin = current_admin
        super().__init__(*args, **kwargs)
        profile, _ = EmployeeProfile.objects.get_or_create(user=self.instance)
        self._profile = profile
        self.fields["employee_code"].initial = profile.employee_code
        self.fields["department"].initial = profile.department
        self.fields["joining_date"].initial = profile.joining_date
        self.fields["emergency_contact"].initial = profile.emergency_contact
        self.fields["address"].initial = profile.address
        self._apply_bootstrap_classes()

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another user already uses this email address.")
        return email

    def clean_employee_code(self):
        code = (self.cleaned_data.get("employee_code") or "").strip().upper()
        if not code:
            return None
        qs = EmployeeProfile.objects.filter(employee_code__iexact=code).exclude(user=self.instance)
        if qs.exists():
            raise forms.ValidationError("This employee code is already assigned to another user.")
        return code

    def clean_is_active(self):
        is_active = self.cleaned_data["is_active"]
        if self.current_admin and self.current_admin.pk == self.instance.pk and not is_active:
            raise forms.ValidationError("You cannot deactivate your own account.")
        return is_active

    def clean_role(self):
        role = self.cleaned_data["role"]
        if (
            self.current_admin
            and self.current_admin.pk == self.instance.pk
            and role != User.Role.ADMIN
        ):
            raise forms.ValidationError("You cannot remove your own Admin role.")
        return role

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            profile = self._profile
            profile.employee_code = self.cleaned_data.get("employee_code")
            profile.department = self.cleaned_data.get("department", "").strip()
            profile.joining_date = self.cleaned_data.get("joining_date")
            profile.emergency_contact = self.cleaned_data.get("emergency_contact", "").strip()
            profile.address = self.cleaned_data.get("address", "").strip()
            profile.save()
        return user


class SelfProfileUpdateForm(BootstrapFormMixin, forms.ModelForm):
    """Least-privilege profile update form for any logged-in user (cannot edit role/status)."""

    first_name = forms.CharField(max_length=150, required=True)
    last_name = forms.CharField(max_length=150, required=True)
    email = forms.EmailField(required=True)
    emergency_contact = forms.CharField(max_length=100, required=False)
    address = forms.CharField(max_length=255, required=False)
    bio = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    avatar = forms.ImageField(required=False)

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        profile, _ = EmployeeProfile.objects.get_or_create(user=self.instance)
        self._profile = profile
        self.fields["emergency_contact"].initial = profile.emergency_contact
        self.fields["address"].initial = profile.address
        self.fields["bio"].initial = profile.bio
        self._apply_bootstrap_classes()

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        if isinstance(avatar, UploadedFile) and avatar.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Profile images must be 5 MB or smaller.")
        return avatar

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another user already uses this email address.")
        return email

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
            profile = self._profile
            profile.emergency_contact = self.cleaned_data.get("emergency_contact", "").strip()
            profile.address = self.cleaned_data.get("address", "").strip()
            profile.bio = self.cleaned_data.get("bio", "").strip()
            if self.cleaned_data.get("avatar"):
                profile.avatar = self.cleaned_data["avatar"]
            profile.save()
        return user
