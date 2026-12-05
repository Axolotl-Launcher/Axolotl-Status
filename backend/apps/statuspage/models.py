"""Status pages, components, subscribers and cached snapshots."""

from django.conf import settings
from django.db import models

from .enums import PUBLIC_STATUS_CHOICES, ComponentStatus, Visibility


class Page(models.Model):
    slug = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=128)
    description = models.TextField(blank=True, default="")
    visibility = models.CharField(
        max_length=16, choices=Visibility.choices, default=Visibility.PRIVATE
    )
    custom_domain = models.CharField(max_length=255, blank=True, default="")
    timezone = models.CharField(max_length=64, default="UTC")
    footer_text = models.TextField(blank=True, default="")
    show_unconfirmed = models.BooleanField(default=False)
    # Shows the public "subscribe" button and accepts new public sign-ups.
    allow_subscriptions = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "statuspage_page"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class PageACL(models.Model):
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="acl")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="status_page_acl"
    )

    class Meta:
        db_table = "statuspage_page_acl"
        constraints = [models.UniqueConstraint(fields=["page", "user"], name="acl_unique_user")]

    def __str__(self) -> str:
        return f"acl {self.page_id}:{self.user_id}"


class ComponentGroup(models.Model):
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="groups")
    name = models.CharField(max_length=128)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "statuspage_component_group"
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return self.name


class Component(models.Model):
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="components")
    group = models.ForeignKey(
        ComponentGroup,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="components",
    )
    name = models.CharField(max_length=128)
    description = models.TextField(blank=True, default="")
    order = models.PositiveIntegerField(default=0)
    manual_override = models.BooleanField(default=False)
    manual_status = models.CharField(
        max_length=32, choices=PUBLIC_STATUS_CHOICES, default=ComponentStatus.OPERATIONAL
    )
    manual_status_until = models.DateTimeField(null=True, blank=True)
    show_uptime = models.BooleanField(default=True)
    probes = models.ManyToManyField("probes.Probe", related_name="components", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "statuspage_component"
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return self.name


class ComponentStatusHistory(models.Model):
    component = models.ForeignKey(
        Component, on_delete=models.CASCADE, related_name="status_history"
    )
    status = models.CharField(max_length=32, choices=ComponentStatus.choices)
    source = models.CharField(max_length=16, default="system")
    episode_id = models.BigIntegerField(null=True, blank=True)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "statuspage_component_status_history"
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["component", "-started_at"], name="status_hist_component")]

    def __str__(self) -> str:
        return f"{self.component_id}:{self.status}"


class Subscriber(models.Model):
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="subscribers")
    email = models.EmailField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
    bounce_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "statuspage_subscriber"
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["page", "email"], name="subscriber_unique")]

    def __str__(self) -> str:
        return self.email


class Snapshot(models.Model):
    page = models.OneToOneField(
        Page, on_delete=models.CASCADE, primary_key=True, related_name="snapshot"
    )
    revision = models.PositiveBigIntegerField(default=0)
    generated_at = models.DateTimeField()
    payload = models.JSONField(default=dict)
    checksum = models.CharField(max_length=64, blank=True, default="")
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    last_attempt_error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "statuspage_snapshot"

    def __str__(self) -> str:
        return f"snapshot of page {self.page_id}"
