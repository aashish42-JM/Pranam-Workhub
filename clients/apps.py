"""App configuration for clients."""

from django.apps import AppConfig


class ClientsConfig(AppConfig):
    """Configuration metadata for the clients application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "clients"
    verbose_name = "Client Management"
