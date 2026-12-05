"""Unmanaged model for the partitioned heartbeat table.

The physical table is created by migration 0001 with explicit ``RunSQL`` so
that partition and index definitions stay under our control.
"""

from django.db import models

from apps.probes.enums import ErrorClass, Status


class Heartbeat(models.Model):
    id = models.BigAutoField(primary_key=True)
    probe_id = models.BigIntegerField()
    checked_at = models.DateTimeField()
    status = models.SmallIntegerField(choices=Status.choices)
    important = models.BooleanField(default=False)
    msg = models.TextField(blank=True, default="")
    latency_ms = models.IntegerField(null=True, blank=True)
    dns_ms = models.IntegerField(null=True, blank=True)
    tcp_ms = models.IntegerField(null=True, blank=True)
    tls_ms = models.IntegerField(null=True, blank=True)
    ttfb_ms = models.IntegerField(null=True, blank=True)
    http_status = models.IntegerField(null=True, blank=True)
    error_class = models.CharField(
        max_length=32, choices=ErrorClass.choices, default=ErrorClass.NONE
    )
    retries = models.PositiveSmallIntegerField(default=0)
    confirmation_count = models.PositiveSmallIntegerField(default=0)
    recovery_count = models.PositiveSmallIntegerField(default=0)
    probe_node = models.CharField(max_length=64, default="local")
    script_version = models.PositiveIntegerField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    artifact_ref = models.JSONField(null=True, blank=True)
    duration = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "heartbeats_heartbeat"
        ordering = ["-checked_at", "-id"]

    def __str__(self) -> str:
        return f"heartbeat {self.pk} probe {self.probe_id}"
