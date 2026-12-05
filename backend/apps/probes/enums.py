"""Enumerations shared by probe configuration, heartbeats and episodes."""

from django.db import models


class ProbeType(models.TextChoices):
    HTTP = "http", "http"
    KEYWORD = "keyword", "keyword"
    JSON_QUERY = "json_query", "json_query"
    PORT = "port", "port"
    PING = "ping", "ping"
    DNS = "dns", "dns"
    TLS = "tls", "tls"
    PUSH = "push", "push"
    POSTGRES = "postgres", "postgres"
    MYSQL = "mysql", "mysql"
    REDIS = "redis", "redis"
    PYTHON = "python", "python"
    MANUAL = "manual", "manual"
    GROUP = "group", "group"


class Status(models.IntegerChoices):
    DOWN = 0, "down"
    UP = 1, "up"
    PENDING = 2, "pending"
    MAINTENANCE = 3, "maintenance"


class ErrorClass(models.TextChoices):
    TIMEOUT = "timeout", "timeout"
    DNS = "dns", "dns"
    TLS = "tls", "tls"
    TCP = "tcp", "tcp"
    HTTP_STATUS = "http_status", "http_status"
    ASSERTION = "assertion", "assertion"
    SCRIPT_EXCEPTION = "script_exception", "script_exception"
    RESOURCE_EXCEEDED = "resource_exceeded", "resource_exceeded"
    CONFIG = "config", "config"
    NODE_UNREACHABLE = "node_unreachable", "node_unreachable"
    NONE = "none", "none"


class EpisodeState(models.TextChoices):
    OPEN = "open", "open"
    CLOSED = "closed", "closed"


class MaintenanceStrategy(models.TextChoices):
    MANUAL = "manual", "manual"
    SINGLE = "single", "single"
    CRON = "cron", "cron"
    RECURRING_INTERVAL = "recurring-interval", "recurring-interval"
    RECURRING_WEEKDAY = "recurring-weekday", "recurring-weekday"
    RECURRING_DAY_OF_MONTH = "recurring-day-of-month", "recurring-day-of-month"


class BlindSpotReason(models.TextChoices):
    PAUSED = "paused", "paused"
    WORKER_DOWN = "worker_down", "worker_down"
    DB_UNAVAILABLE = "db_unavailable", "db_unavailable"
    QUEUE_SKIPPED = "queue_skipped", "queue_skipped"
    ARCHIVED = "archived", "archived"
    NO_DATA = "no_data", "no_data"


class ScriptInstallStatus(models.TextChoices):
    PENDING = "pending", "pending"
    INSTALLING = "installing", "installing"
    READY = "ready", "ready"
    FAILED = "failed", "failed"
