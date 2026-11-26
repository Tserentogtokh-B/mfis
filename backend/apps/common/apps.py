"""App config for apps.common."""

from django.apps import AppConfig


class CommonConfig(AppConfig):
    """apps.common application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.common"
    label = "common"
