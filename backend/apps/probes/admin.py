from django.contrib import admin

from .models import Episode, Maintenance, Probe, Tag, WorkerHeartbeat


@admin.register(Probe)
class ProbeAdmin(admin.ModelAdmin):
    list_display = ("name", "type", "status", "paused", "interval", "last_heartbeat_at")
    list_filter = ("type", "status", "paused")
    search_fields = ("name",)
    readonly_fields = ("created_at", "updated_at", "push_token_hash")


@admin.register(Episode)
class EpisodeAdmin(admin.ModelAdmin):
    list_display = ("id", "probe", "state", "started_at", "ended_at", "flapping")
    list_filter = ("state", "flapping")
    search_fields = ("probe__name",)


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name", "color")
    search_fields = ("name",)


@admin.register(Maintenance)
class MaintenanceAdmin(admin.ModelAdmin):
    list_display = ("name", "strategy", "active", "start_at", "end_at")
    list_filter = ("strategy", "active")
    search_fields = ("name",)


@admin.register(WorkerHeartbeat)
class WorkerHeartbeatAdmin(admin.ModelAdmin):
    list_display = ("node", "last_seen_at", "running_count", "queue_depth", "skipped_total")
    readonly_fields = [field.name for field in WorkerHeartbeat._meta.fields]
