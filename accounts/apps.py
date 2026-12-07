"""App configuration for accounts."""

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Configuration metadata for the accounts application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
    verbose_name = "Accounts & Users"

    def ready(self):
        """Register model signal receivers."""
        import accounts.signals  # noqa: F401
