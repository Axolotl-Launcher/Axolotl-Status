import logging

from django.apps import AppConfig
from django.db import DatabaseError
from django.db.models.signals import post_migrate

logger = logging.getLogger(__name__)


def _ensure_partitions(sender, **kwargs) -> None:
    from .partitions import ensure_partitions

    try:
        ensure_partitions()
    except DatabaseError as exc:
        # Never block migrations because partition maintenance failed; the
        # write path retries partition creation before inserting.
        logger.warning("Could not ensure heartbeat partitions: %s", exc)


class HeartbeatsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.heartbeats"

    def ready(self) -> None:
        post_migrate.connect(_ensure_partitions, sender=self)
