"""Status page enums and ordering rules."""

from django.db import models


class Visibility(models.TextChoices):
    PRIVATE = "private", "private"
    RESTRICTED = "restricted", "restricted"
    PUBLIC = "public", "public"


class ComponentStatus(models.TextChoices):
    OPERATIONAL = "operational", "operational"
    UNDER_MAINTENANCE = "under_maintenance", "under_maintenance"
    DEGRADED_PERFORMANCE = "degraded_performance", "degraded_performance"
    PARTIAL_OUTAGE = "partial_outage", "partial_outage"
    MAJOR_OUTAGE = "major_outage", "major_outage"
    UNCONFIRMED = "unconfirmed", "unconfirmed"
    UNKNOWN = "unknown", "unknown"


PUBLIC_STATUSES = [
    ComponentStatus.OPERATIONAL,
    ComponentStatus.UNDER_MAINTENANCE,
    ComponentStatus.DEGRADED_PERFORMANCE,
    ComponentStatus.PARTIAL_OUTAGE,
    ComponentStatus.MAJOR_OUTAGE,
]
PUBLIC_STATUS_CHOICES = [(item.value, item.label) for item in PUBLIC_STATUSES]

# Unknown ranks just above operational so it never masks a real outage.
STATUS_ORDER = {
    ComponentStatus.OPERATIONAL: 0,
    ComponentStatus.UNKNOWN: 1,
    ComponentStatus.UNDER_MAINTENANCE: 2,
    ComponentStatus.DEGRADED_PERFORMANCE: 3,
    ComponentStatus.UNCONFIRMED: 3,
    ComponentStatus.PARTIAL_OUTAGE: 4,
    ComponentStatus.MAJOR_OUTAGE: 5,
}


def worst_status(statuses) -> ComponentStatus:
    statuses = [ComponentStatus(status) for status in statuses]
    if not statuses:
        return ComponentStatus.UNKNOWN
    return max(statuses, key=lambda item: STATUS_ORDER[item])
