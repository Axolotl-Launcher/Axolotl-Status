from django.contrib import admin

from .models import Heartbeat


@admin.register(Heartbeat)
class HeartbeatAdmin(admin.ModelAdmin):
    list_display = ("id", "probe_id", "checked_at", "status", "error_class", "latency_ms")
    list_filter = ("status", "error_class")
    search_fields = ("probe_id",)
    ordering = ("-checked_at",)

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False
