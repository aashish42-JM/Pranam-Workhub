"""Signal handlers for automatically maintaining EmployeeProfile records."""

import logging

from django.conf import settings
from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import EmployeeProfile

audit_logger = logging.getLogger("accounts.audit")


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_employee_profile(sender, instance, created, **kwargs):
    """Ensure every User has a corresponding EmployeeProfile."""
    if created:
        EmployeeProfile.objects.get_or_create(user=instance)


@receiver(user_logged_in)
def audit_successful_login(sender, request, user, **kwargs):
    audit_logger.info(
        "auth.login.success user_id=%s username=%r",
        user.pk,
        user.get_username(),
    )


@receiver(user_login_failed)
def audit_failed_login(sender, credentials, request, **kwargs):
    audit_logger.warning(
        "auth.login.failure username=%r",
        credentials.get("username", ""),
    )


@receiver(user_logged_out)
def audit_logout(sender, request, user, **kwargs):
    if user is not None and user.is_authenticated:
        audit_logger.info(
            "auth.logout user_id=%s username=%r",
            user.pk,
            user.get_username(),
        )
