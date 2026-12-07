"""App configuration for dashboard."""

from django.apps import AppConfig


class DashboardConfig(AppConfig):
    """Configuration metadata for the dashboard application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "dashboard"
    verbose_name = "WorkHub Dashboards"
