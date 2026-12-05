from django.apps import AppConfig


class ProbesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.probes"

    def ready(self) -> None:
        from .crypto import validate_key

        validate_key()
