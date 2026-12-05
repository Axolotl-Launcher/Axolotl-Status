"""Serializers for probes, heartbeats and episodes."""

from croniter import croniter
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .enums import EpisodeState, ProbeType
from .models import Episode, Maintenance, Probe, ScriptVersion, Tag

# Minimal per-type option requirements, validated at the API boundary.
_REQUIRED_OPTIONS = {
    ProbeType.HTTP: ("url",),
    ProbeType.KEYWORD: ("url",),
    ProbeType.JSON_QUERY: ("url",),
    ProbeType.PORT: ("hostname", "port"),
    ProbeType.PING: ("hostname",),
    ProbeType.DNS: ("hostname",),
    ProbeType.TLS: ("hostname",),
    ProbeType.POSTGRES: ("hostname", "port"),
    ProbeType.MYSQL: ("hostname", "port"),
    ProbeType.REDIS: ("hostname", "port"),
}

# Credentials must never be stored in plaintext JSON.
_FORBIDDEN_OPTION_KEYS = {"password", "secret", "token", "api_key", "private_key"}

_ALLOWED_ASSERTION_SEVERITIES = {"fatal", "observe"}
_RULE_FIELDS = {
    "max_retries",
    "retry_only_on_status_code_failure",
    "confirmation_k",
    "confirmation_t",
    "recovery_m",
    "recovery_t",
    "flap_window_seconds",
    "flap_threshold",
    "dedupe_window_seconds",
}
_ALLOWED_ASSERTION_OPERATORS = {
    "equals",
    "not_equals",
    "contains",
    "not_contains",
    "regex",
    "gt",
    "gte",
    "lt",
    "lte",
    "in",
    "not_in",
    "exists",
    "is_json",
    "json_schema",
}


class TagSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tag
        fields = ("id", "name", "color")


class EpisodeBriefSerializer(serializers.ModelSerializer):
    unconfirmed = serializers.SerializerMethodField()

    class Meta:
        model = Episode
        fields = (
            "id",
            "state",
            "started_at",
            "state_changed_at",
            "cause_error_class",
            "flapping",
            "unconfirmed",
        )
        read_only_fields = fields

    def get_unconfirmed(self, obj) -> bool:
        # External (third-party) episodes need no triage, so they are never unconfirmed.
        return (
            obj.state == EpisodeState.OPEN
            and obj.human_confirmed_at is None
            and not obj.probe.external
        )


class ProbeSerializer(serializers.ModelSerializer):
    tags = TagSerializer(many=True, read_only=True)
    tag_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        write_only=True,
        required=False,
        queryset=Tag.objects.all(),
        source="tags",
    )
    status = serializers.CharField(source="get_status_display", read_only=True)
    status_code = serializers.IntegerField(source="status", read_only=True)
    runtime = serializers.SerializerMethodField()
    open_episode = serializers.SerializerMethodField()
    push_token = serializers.SerializerMethodField()
    availability = serializers.SerializerMethodField()
    domain_expiry_days = serializers.SerializerMethodField()
    parent = serializers.PrimaryKeyRelatedField(
        queryset=Probe.objects.all(), required=False, allow_null=True
    )

    class Meta:
        model = Probe
        fields = (
            "id",
            "name",
            "type",
            "paused",
            "archived_at",
            "interval",
            "timeout",
            "max_retries",
            "retry_interval",
            "retry_only_on_status_code_failure",
            "resend_interval",
            "upside_down",
            "external",
            "confirmation_k",
            "confirmation_t",
            "recovery_m",
            "recovery_t",
            "flap_window_seconds",
            "flap_threshold",
            "dedupe_window_seconds",
            "rule_version",
            "options",
            "assertions",
            "status",
            "status_code",
            "runtime",
            "open_episode",
            "availability",
            "domain_expiry_days",
            "tags",
            "tag_ids",
            "parent",
            "current_script_version",
            "push_token_prefix",
            "push_token",
            "probe_node",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "archived_at",
            "rule_version",
            "current_script_version",
            "push_token_prefix",
            "probe_node",
            "created_at",
            "updated_at",
        )

    def get_runtime(self, obj) -> dict:
        return {
            "retries": obj.retries,
            "confirmation_count": obj.confirmation_count,
            "recovery_count": obj.recovery_count,
            "first_failed_at": obj.first_failed_at,
            "first_recovered_at": obj.first_recovered_at,
            "last_heartbeat_at": obj.last_heartbeat_at,
            "last_run_at": obj.last_run_at,
            "last_status_change_at": obj.last_status_change_at,
            "skipped_runs_total": obj.skipped_runs_total,
            "last_skipped_at": obj.last_skipped_at,
            "last_skip_reason": obj.last_skip_reason,
        }

    @extend_schema_field(EpisodeBriefSerializer)
    def get_open_episode(self, obj):
        episodes = getattr(obj, "open_episodes", None)
        episode = episodes[0] if episodes else None
        if episode is None:
            return None
        return EpisodeBriefSerializer(episode).data

    def get_push_token(self, obj) -> str | None:
        return getattr(obj, "_plaintext_push_token", None)

    def get_domain_expiry_days(self, obj) -> int | None:
        from engine.rdap import domain_expiry_days

        return domain_expiry_days(obj)

    def get_availability(self, obj) -> dict | None:
        item = (self.context.get("availability") or {}).get(obj.id)
        if item is None:
            return None
        return {**item, "window": "24h"}

    def validate_parent(self, value):
        if value is None:
            return value
        if value.type != ProbeType.GROUP:
            raise serializers.ValidationError("parent must reference a group probe.")
        if self.instance is not None and value.pk == self.instance.pk:
            raise serializers.ValidationError("A probe cannot be its own parent.")
        return value

    def update(self, instance, validated_data):
        # Episodes record the rule version so historical availability stays
        # reproducible after threshold changes.
        if _RULE_FIELDS.intersection(validated_data):
            validated_data["rule_version"] = instance.rule_version + 1
        return super().update(instance, validated_data)

    def validate_options(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("options must be an object.")
        forbidden = _FORBIDDEN_OPTION_KEYS.intersection(value)
        if forbidden:
            raise serializers.ValidationError(
                "Do not store credentials in options; "
                f"use the secrets endpoint: {sorted(forbidden)}"
            )
        return value

    def validate_assertions(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("assertions must be a list.")
        for index, item in enumerate(value):
            if not isinstance(item, dict):
                raise serializers.ValidationError(f"assertion {index} must be an object.")
            if item.get("operator") not in _ALLOWED_ASSERTION_OPERATORS:
                raise serializers.ValidationError(f"assertion {index} has an unsupported operator.")
            if item.get("severity", "fatal") not in _ALLOWED_ASSERTION_SEVERITIES:
                raise serializers.ValidationError(f"assertion {index} has an unsupported severity.")
        return value

    def validate(self, attrs):
        instance = self.instance
        probe_type = attrs.get("type", getattr(instance, "type", None))
        interval = attrs.get("interval", getattr(instance, "interval", 60))
        timeout = attrs.get("timeout", getattr(instance, "timeout", None))
        options = attrs.get("options", getattr(instance, "options", {}) or {})

        if interval is not None and interval < 1:
            raise serializers.ValidationError({"interval": ["Must be at least 1 second."]})
        if timeout is not None and timeout > interval:
            raise serializers.ValidationError({"timeout": ["Must not exceed the probe interval."]})

        required = _REQUIRED_OPTIONS.get(probe_type, ())
        missing = [key for key in required if options.get(key) in (None, "")]
        if missing:
            raise serializers.ValidationError(
                {"options": [f"Missing required keys for {probe_type}: {missing}"]}
            )
        return attrs


class HeartbeatSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    probe_id = serializers.IntegerField()
    checked_at = serializers.DateTimeField()
    status = serializers.CharField(source="get_status_display")
    status_code = serializers.IntegerField(source="status")
    important = serializers.BooleanField()
    msg = serializers.CharField()
    latency_ms = serializers.IntegerField(allow_null=True)
    dns_ms = serializers.IntegerField(allow_null=True)
    tcp_ms = serializers.IntegerField(allow_null=True)
    tls_ms = serializers.IntegerField(allow_null=True)
    ttfb_ms = serializers.IntegerField(allow_null=True)
    http_status = serializers.IntegerField(allow_null=True)
    error_class = serializers.CharField()
    retries = serializers.IntegerField()
    confirmation_count = serializers.IntegerField()
    recovery_count = serializers.IntegerField()
    probe_node = serializers.CharField()
    script_version = serializers.IntegerField(allow_null=True)
    duration = serializers.IntegerField(allow_null=True)
    payload = serializers.JSONField()
    artifact_ref = serializers.JSONField(allow_null=True)


class EpisodeSerializer(serializers.ModelSerializer):
    probe_name = serializers.CharField(source="probe.name", read_only=True)
    probe_external = serializers.BooleanField(source="probe.external", read_only=True)
    unconfirmed = serializers.SerializerMethodField()
    duration_seconds = serializers.SerializerMethodField()
    human_confirmed_by = serializers.SerializerMethodField()

    class Meta:
        model = Episode
        fields = (
            "id",
            "probe",
            "probe_name",
            "probe_external",
            "state",
            "started_at",
            "state_changed_at",
            "ended_at",
            "duration_seconds",
            "cause_error_class",
            "flapping",
            "flap_count",
            "flap_window_seconds",
            "maintenance_overlap_seconds",
            "rule_version",
            "unconfirmed",
            "human_confirmed_at",
            "human_confirmed_by",
            "start_heartbeat_id",
            "end_heartbeat_id",
        )
        read_only_fields = fields

    def get_unconfirmed(self, obj) -> bool:
        # External (third-party) episodes need no triage, so they are never unconfirmed.
        return (
            obj.state == EpisodeState.OPEN
            and obj.human_confirmed_at is None
            and not obj.probe.external
        )

    def get_duration_seconds(self, obj) -> int:
        end = obj.ended_at or timezone.now()
        return max(0, int((end - obj.started_at).total_seconds()))

    @extend_schema_field(
        {
            "type": "object",
            "nullable": True,
            "properties": {
                "id": {"type": "integer"},
                "username": {"type": "string"},
            },
        }
    )
    def get_human_confirmed_by(self, obj):
        if obj.human_confirmed_by_id is None:
            return None
        return {
            "id": obj.human_confirmed_by_id,
            "username": obj.human_confirmed_by.username,
        }


class HeartbeatPageSerializer(serializers.Serializer):
    results = HeartbeatSerializer(many=True)
    next_cursor = serializers.CharField(allow_null=True)
    has_more = serializers.BooleanField()


class HealthResponseSerializer(serializers.Serializer):
    status = serializers.CharField()
    database = serializers.BooleanField()
    worker = serializers.DictField()
    generated_at = serializers.DateTimeField()


class PushIngestResponseSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    heartbeat_id = serializers.IntegerField(required=False)
    duplicate = serializers.BooleanField(required=False)


class ProbeSecretSerializer(serializers.Serializer):
    key = serializers.CharField()
    has_value = serializers.BooleanField()
    rotated_at = serializers.DateTimeField()


class ProbeSecretWriteSerializer(serializers.Serializer):
    value = serializers.CharField(trim_whitespace=False)


class PushTokenRotatedSerializer(serializers.Serializer):
    push_token = serializers.CharField()
    push_token_prefix = serializers.CharField()
    rotated_at = serializers.DateTimeField()


class ManualStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["up", "down", "pending"])
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class ScriptVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScriptVersion
        fields = (
            "id",
            "version",
            "source",
            "requirements",
            "requirements_lock",
            "sha256",
            "entrypoint",
            "install_status",
            "install_error",
            "note",
            "timeout_seconds",
            "cpu_limit",
            "memory_limit_mb",
            "created_at",
        )
        read_only_fields = fields


class ScriptVersionCreateSerializer(serializers.Serializer):
    source = serializers.CharField(allow_blank=False)
    requirements = serializers.CharField(required=False, allow_blank=True, default="")
    note = serializers.CharField(required=False, allow_blank=True, default="", max_length=255)
    timeout_seconds = serializers.IntegerField(
        required=False, min_value=1, max_value=3600, default=60
    )
    cpu_limit = serializers.IntegerField(required=False, min_value=1, max_value=32, default=1)
    memory_limit_mb = serializers.IntegerField(
        required=False, min_value=32, max_value=8192, default=256
    )


class StatusCountsSerializer(serializers.Serializer):
    """Schema helper for the status bar payload."""

    generated_at = serializers.DateTimeField()
    stale = serializers.BooleanField()
    failing_probes = serializers.IntegerField()
    external_failing_probes = serializers.IntegerField()
    pending_probes = serializers.IntegerField()
    unconfirmed_episodes = serializers.IntegerField()
    open_incidents = serializers.IntegerField()
    flapping_episodes = serializers.IntegerField()
    blind_probes = serializers.IntegerField()
    maintenance_probes = serializers.IntegerField()
    node = serializers.DictField()
    top_failures = serializers.ListField(child=serializers.DictField())


class MaintenanceSerializer(serializers.ModelSerializer):
    probes = serializers.PrimaryKeyRelatedField(
        queryset=Probe.objects.all(), many=True, required=False
    )

    class Meta:
        model = Maintenance
        fields = (
            "id",
            "name",
            "strategy",
            "timezone",
            "duration_seconds",
            "start_at",
            "end_at",
            "cron_expr",
            "interval_days",
            "weekdays",
            "day_of_month",
            "auto_end_after_successes",
            "active",
            "probes",
        )
        read_only_fields = ("id",)

    def validate(self, attrs):
        strategy = attrs.get("strategy", getattr(self.instance, "strategy", None))
        if strategy == "cron":
            expression = attrs.get("cron_expr", getattr(self.instance, "cron_expr", ""))
            if not expression or not croniter.is_valid(expression):
                raise serializers.ValidationError(
                    {"cron_expr": ["A valid cron expression is required."]}
                )
        if strategy == "single":
            start = attrs.get("start_at", getattr(self.instance, "start_at", None))
            end = attrs.get("end_at", getattr(self.instance, "end_at", None))
            if not start or not end:
                raise serializers.ValidationError(
                    {"detail": ["single windows require start_at and end_at."]}
                )
        return attrs


class BulkActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["pause", "resume", "archive"])
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, max_length=500)
