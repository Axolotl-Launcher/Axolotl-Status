"""Probe configuration, runtime state, episodes and maintenance windows."""

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from .enums import (
    BlindSpotReason,
    EpisodeState,
    ErrorClass,
    MaintenanceStrategy,
    ProbeType,
    ScriptInstallStatus,
    Status,
)


class Tag(models.Model):
    name = models.CharField(max_length=64, unique=True)
    color = models.CharField(max_length=7, default="#6366f1")

    class Meta:
        db_table = "probes_tag"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Probe(models.Model):
    name = models.CharField(max_length=128)
    type = models.CharField(max_length=24, choices=ProbeType.choices)
    paused = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)

    interval = models.PositiveIntegerField(default=60)
    timeout = models.PositiveIntegerField(null=True, blank=True)
    max_retries = models.PositiveIntegerField(default=0)
    retry_interval = models.PositiveIntegerField(default=60)
    retry_only_on_status_code_failure = models.BooleanField(default=False)
    resend_interval = models.PositiveIntegerField(default=0)
    upside_down = models.BooleanField(default=False)
    # Third-party dependency: its failures are shown as "not our fault" and never
    # degrade component or overall status on status pages.
    external = models.BooleanField(default=False)

    confirmation_k = models.PositiveIntegerField(default=2)
    confirmation_t = models.PositiveIntegerField(default=0)
    recovery_m = models.PositiveIntegerField(default=2)
    recovery_t = models.PositiveIntegerField(default=0)
    flap_window_seconds = models.PositiveIntegerField(default=600)
    flap_threshold = models.PositiveIntegerField(default=6)
    dedupe_window_seconds = models.PositiveIntegerField(default=300)
    rule_version = models.PositiveIntegerField(default=1)

    options = models.JSONField(default=dict)
    assertions = models.JSONField(default=list, blank=True)

    status = models.SmallIntegerField(choices=Status.choices, default=Status.PENDING)
    retries = models.PositiveIntegerField(default=0)
    confirmation_count = models.PositiveIntegerField(default=0)
    recovery_count = models.PositiveIntegerField(default=0)
    first_failed_at = models.DateTimeField(null=True, blank=True)
    first_recovered_at = models.DateTimeField(null=True, blank=True)
    last_heartbeat_at = models.DateTimeField(null=True, blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    next_run_at = models.DateTimeField(null=True, blank=True)
    last_status_change_at = models.DateTimeField(null=True, blank=True)

    skipped_runs_total = models.PositiveBigIntegerField(default=0)
    last_skipped_at = models.DateTimeField(null=True, blank=True)
    last_skip_reason = models.CharField(max_length=32, blank=True, default="")

    current_script_version = models.PositiveIntegerField(null=True, blank=True)

    push_token_hash = models.CharField(max_length=64, unique=True, null=True, blank=True)
    push_token_prefix = models.CharField(max_length=12, blank=True, default="")
    push_token_rotated_at = models.DateTimeField(null=True, blank=True)

    probe_node = models.CharField(max_length=64, default="local")
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="children",
    )

    tags = models.ManyToManyField(Tag, related_name="probes", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_probes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "probes_probe"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(interval__gte=1), name="probe_interval_gte_1"),
            models.CheckConstraint(
                condition=Q(timeout__isnull=True)
                | (Q(timeout__gte=1) & Q(timeout__lte=F("interval"))),
                name="probe_timeout_within_interval",
            ),
            models.CheckConstraint(
                condition=Q(confirmation_k__gte=1) & Q(recovery_m__gte=1),
                name="probe_confirmation_positive",
            ),
            models.CheckConstraint(
                condition=Q(flap_window_seconds__gte=1) & Q(flap_threshold__gte=1),
                name="probe_flap_positive",
            ),
            models.CheckConstraint(condition=Q(status__in=[0, 1, 2, 3]), name="probe_status_valid"),
        ]
        indexes = [
            models.Index(
                fields=["status"],
                name="probe_active_status",
                condition=Q(archived_at__isnull=True),
            ),
            models.Index(
                fields=["next_run_at"],
                name="probe_next_run",
                condition=Q(archived_at__isnull=True, paused=False),
            ),
            models.Index(
                fields=["type"],
                name="probe_type_idx",
                condition=Q(archived_at__isnull=True),
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    @property
    def effective_timeout(self) -> int:
        """Default to 80% of the interval, matching the probe engine contract."""
        if self.timeout:
            return self.timeout
        return max(1, int(self.interval * 0.8))


class ProbeSecret(models.Model):
    probe = models.ForeignKey(Probe, on_delete=models.CASCADE, related_name="secrets")
    key = models.CharField(max_length=64)
    ciphertext = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    rotated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "probes_secret"
        constraints = [
            models.UniqueConstraint(fields=["probe", "key"], name="secret_unique_per_probe")
        ]

    def __str__(self) -> str:
        return f"{self.probe_id}:{self.key}"


class ScriptVersion(models.Model):
    """Immutable-by-convention script revision; only install_* fields may change."""

    probe = models.ForeignKey(Probe, on_delete=models.CASCADE, related_name="script_versions")
    version = models.PositiveIntegerField()
    source = models.TextField()
    entrypoint = models.CharField(max_length=64, default="handler")
    requirements = models.TextField(blank=True, default="")
    requirements_lock = models.TextField(blank=True, default="")
    sha256 = models.CharField(max_length=64)
    venv_path = models.CharField(max_length=512, blank=True, default="")
    timeout_seconds = models.PositiveIntegerField(default=60)
    cpu_limit = models.PositiveIntegerField(default=1)
    memory_limit_mb = models.PositiveIntegerField(default=256)
    install_status = models.CharField(
        max_length=16,
        choices=ScriptInstallStatus.choices,
        default=ScriptInstallStatus.PENDING,
    )
    install_error = models.TextField(blank=True, default="")
    note = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_script_versions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "probes_script_version"
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["probe", "version"], name="script_version_unique_per_probe"
            )
        ]

    def __str__(self) -> str:
        return f"{self.probe_id} v{self.version}"


class Maintenance(models.Model):
    name = models.CharField(max_length=128)
    strategy = models.CharField(max_length=24, choices=MaintenanceStrategy.choices)
    timezone = models.CharField(max_length=64, default="UTC")
    duration_seconds = models.PositiveIntegerField(default=3600)
    start_at = models.DateTimeField(null=True, blank=True)
    end_at = models.DateTimeField(null=True, blank=True)
    cron_expr = models.CharField(max_length=64, blank=True, default="")
    interval_days = models.PositiveIntegerField(null=True, blank=True)
    weekdays = models.JSONField(default=list, blank=True)
    day_of_month = models.PositiveIntegerField(null=True, blank=True)
    auto_end_after_successes = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    probes = models.ManyToManyField(Probe, related_name="maintenances", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "probes_maintenance"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Episode(models.Model):
    probe = models.ForeignKey(Probe, on_delete=models.CASCADE, related_name="episodes")
    state = models.CharField(max_length=8, choices=EpisodeState.choices, default=EpisodeState.OPEN)
    started_at = models.DateTimeField()
    state_changed_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    start_heartbeat_id = models.BigIntegerField(null=True, blank=True)
    end_heartbeat_id = models.BigIntegerField(null=True, blank=True)
    cause_error_class = models.CharField(
        max_length=32, choices=ErrorClass.choices, default=ErrorClass.NONE
    )
    flapping = models.BooleanField(default=False)
    flap_count = models.PositiveIntegerField(default=0)
    flap_window_seconds = models.PositiveIntegerField(default=0)
    maintenance_overlap_seconds = models.PositiveIntegerField(default=0)
    rule_version = models.PositiveIntegerField(default=1)
    incident = models.ForeignKey(
        "incidents.Incident",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="linked_episodes",
    )
    human_confirmed_at = models.DateTimeField(null=True, blank=True)
    human_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="confirmed_episodes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "probes_episode"
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["probe"],
                condition=Q(state=EpisodeState.OPEN),
                name="episode_one_open_per_probe",
            )
        ]
        indexes = [
            models.Index(fields=["probe", "-started_at"], name="episode_probe_started"),
            models.Index(fields=["state", "-started_at"], name="episode_state_started"),
            models.Index(
                fields=["started_at"],
                name="episode_unconfirmed",
                condition=Q(state=EpisodeState.OPEN, human_confirmed_at__isnull=True),
            ),
        ]

    def __str__(self) -> str:
        return f"episode {self.pk} of probe {self.probe_id}"


class StateFlip(models.Model):
    probe = models.ForeignKey(Probe, on_delete=models.CASCADE, related_name="state_flips")
    episode = models.ForeignKey(
        Episode,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="state_flips",
    )
    flipped_at = models.DateTimeField()
    from_status = models.SmallIntegerField(choices=Status.choices)
    to_status = models.SmallIntegerField(choices=Status.choices)

    class Meta:
        db_table = "probes_state_flip"
        indexes = [
            models.Index(fields=["probe", "-flipped_at"], name="flip_probe_time"),
            models.Index(fields=["flipped_at"], name="flip_time"),
        ]

    def __str__(self) -> str:
        return f"flip {self.probe_id}@{self.flipped_at}"


class BlindSpot(models.Model):
    """Periods without probe data; excluded from availability, never counted as down."""

    probe = models.ForeignKey(Probe, on_delete=models.CASCADE, related_name="blind_spots")
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=24, choices=BlindSpotReason.choices)
    note = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "probes_blind_spot"
        indexes = [models.Index(fields=["probe", "-started_at"], name="blind_probe_started")]

    def __str__(self) -> str:
        return f"{self.probe_id}:{self.reason}"


class MaintenanceProbeState(models.Model):
    """Per-probe success counter used by early maintenance termination."""

    maintenance = models.ForeignKey(
        "probes.Maintenance",
        on_delete=models.CASCADE,
        related_name="probe_states",
    )
    probe = models.ForeignKey(Probe, on_delete=models.CASCADE, related_name="maintenance_states")
    consecutive_successes = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "probes_maintenance_probe_state"
        constraints = [
            models.UniqueConstraint(
                fields=["maintenance", "probe"], name="maintenance_probe_state_unique"
            )
        ]

    def __str__(self) -> str:
        return f"maintenance {self.maintenance_id} probe {self.probe_id}"


class DomainExpiry(models.Model):
    """Cached RDAP domain expiry information."""

    domain = models.CharField(max_length=253, unique=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "probes_domain_expiry"
        ordering = ["domain"]

    def __str__(self) -> str:
        return self.domain


class TestRun(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "pending"
        RUNNING = "running", "running"
        DONE = "done", "done"
        FAILED = "failed", "failed"

    probe = models.ForeignKey(Probe, on_delete=models.CASCADE, related_name="test_runs")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    result = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="probe_test_runs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "probes_test_run"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"test run {self.pk} of probe {self.probe_id}"


class Artifact(models.Model):
    """File produced by a probe execution; only metadata lives in the database."""

    probe = models.ForeignKey(Probe, on_delete=models.CASCADE, related_name="artifacts")
    heartbeat_id = models.BigIntegerField(null=True, blank=True)
    path = models.CharField(max_length=512)
    sha256 = models.CharField(max_length=64)
    size = models.BigIntegerField(default=0)
    content_type = models.CharField(max_length=128, default="application/octet-stream")
    kind = models.CharField(max_length=32, default="file")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "probes_artifact"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"artifact {self.pk} of probe {self.probe_id}"


class WorkerHeartbeat(models.Model):
    node = models.CharField(max_length=64, primary_key=True)
    last_seen_at = models.DateTimeField()
    version = models.CharField(max_length=32, blank=True, default="")
    running_count = models.PositiveIntegerField(default=0)
    queue_depth = models.PositiveIntegerField(default=0)
    python_running = models.PositiveIntegerField(default=0)
    skipped_total = models.PositiveBigIntegerField(default=0)
    clock_skew_ms = models.IntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    meta = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "probes_worker_heartbeat"

    def __str__(self) -> str:
        return self.node
