"""App configuration for projects."""

from django.apps import AppConfig


class ProjectsConfig(AppConfig):
    """Configuration metadata for the projects application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "projects"
    verbose_name = "Project Management"
