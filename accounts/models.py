"""Custom User model, UserManager, and EmployeeProfile for Pranam WorkHub."""

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.db import models

from pranam_workhub.storage import private_media_storage


class UserManager(DjangoUserManager):
    """Custom manager ensuring role defaults align with account type."""

    def create_user(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", self.model.Role.EMPLOYEE)
        return super().create_user(username, email=email, password=password, **extra_fields)

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", self.model.Role.ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return super().create_superuser(username, email=email, password=password, **extra_fields)


class User(AbstractUser):
    """
    Custom User model for Pranam WorkHub.

    Defined before the initial migration so all future apps reference
    settings.AUTH_USER_MODEL cleanly without migration conflicts.
    """

    class Role(models.TextChoices):
        """
        Active organizational roles.

        Keep max_length=20 on User.role so TEAM_LEADER ("TEAM_LEADER", "Team Leader")
        can be added cleanly in a future phase without altering column schema.
        """

        ADMIN = "ADMIN", "Admin"
        EMPLOYEE = "EMPLOYEE", "Employee"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.EMPLOYEE,
        db_index=True,
        help_text="Primary organizational role governing access permissions.",
    )
    is_demo_account = models.BooleanField(
        default=False,
        help_text="Marks accounts created for local development demos.",
    )
    must_change_password = models.BooleanField(
        default=False,
        help_text="Require the user to change their password before using the workspace.",
    )
    phone = models.CharField(
        max_length=20,
        blank=True,
        help_text="Internal contact phone number.",
    )
    designation = models.CharField(
        max_length=100,
        blank=True,
        help_text="Job title (e.g., Video Editor, Graphic Designer, Developer).",
    )
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    class Meta:
        ordering = ["first_name", "last_name", "username"]
        verbose_name = "User"
        verbose_name_plural = "Users"

    @property
    def is_admin(self) -> bool:
        """Return True if the user holds Admin authority."""
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_employee(self) -> bool:
        """Return True if the user holds the standard Employee role."""
        return self.role == self.Role.EMPLOYEE and not self.is_superuser

    @property
    def can_approve_tasks(self) -> bool:
        """Only authorized Admins may approve tasks."""
        return self.is_admin

    @property
    def initials(self) -> str:
        """Return 1-2 character uppercase initials for avatar badges."""
        first = (self.first_name or "").strip()[:1]
        last = (self.last_name or "").strip()[:1]
        if first or last:
            return f"{first}{last}".upper()
        return self.username[:2].upper()

    def __str__(self) -> str:
        full_name = self.get_full_name().strip()
        return f"{full_name} ({self.username})" if full_name else self.username


class EmployeeProfile(models.Model):
    """Extended HR and workplace profile linked 1:1 to each User."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    employee_code = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        null=True,
        help_text="Optional internal staff code (e.g., PRN-001).",
    )
    department = models.CharField(
        max_length=100,
        blank=True,
        help_text="Primary team (e.g., Video Production, Social Media, Design, IT).",
    )
    joining_date = models.DateField(blank=True, null=True)
    emergency_contact = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=255, blank=True)
    avatar = models.ImageField(
        upload_to="avatars/",
        storage=private_media_storage,
        blank=True,
        null=True,
    )
    bio = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["user__first_name", "user__username"]
        verbose_name = "Employee Profile"
        verbose_name_plural = "Employee Profiles"

    def __str__(self) -> str:
        return f"Profile: {self.user}"
