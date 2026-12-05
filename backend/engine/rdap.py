"""RDAP domain expiration lookups."""

import ipaddress
import logging
from datetime import datetime
from urllib.parse import urlsplit

import httpx
from django.utils import timezone

from apps.probes.models import DomainExpiry, Probe

logger = logging.getLogger(__name__)

RDAP_BASE = "https://rdap.org/domain/"


def domain_from_probe(probe: Probe) -> str | None:
    options = probe.options or {}
    host = options.get("hostname")
    if not host and options.get("url"):
        host = urlsplit(str(options["url"])).hostname
    if not host:
        return None
    host = str(host).strip().lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    if host == "localhost" or "." not in host:
        return None
    return host


def parse_expiration(payload: dict) -> datetime | None:
    for event in payload.get("events") or []:
        if str(event.get("eventAction", "")).lower() != "expiration":
            continue
        value = event.get("eventDate")
        if not value:
            continue
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def refresh_domain(domain: str, timeout: float = 10.0) -> DomainExpiry:
    record, _created = DomainExpiry.objects.get_or_create(domain=domain)
    try:
        response = httpx.get(
            f"{RDAP_BASE}{domain}",
            timeout=timeout,
            follow_redirects=True,
            headers={"Accept": "application/rdap+json"},
        )
        response.raise_for_status()
        expires_at = parse_expiration(response.json())
    except Exception as exc:
        record.error = str(exc)[:255]
        record.checked_at = timezone.now()
        record.save(update_fields=["error", "checked_at"])
        logger.warning("RDAP lookup failed for %s: %s", domain, exc)
        return record

    record.expires_at = expires_at
    record.error = ""
    record.checked_at = timezone.now()
    record.save(update_fields=["expires_at", "error", "checked_at"])
    return record


def refresh_all_domains() -> int:
    domains = set()
    for probe in Probe.objects.filter(archived_at__isnull=True).only("options"):
        domain = domain_from_probe(probe)
        if domain:
            domains.add(domain)
    for domain in sorted(domains):
        refresh_domain(domain)
    return len(domains)


def domain_expiry_days(probe: Probe) -> int | None:
    domain = domain_from_probe(probe)
    if domain is None:
        return None
    record = DomainExpiry.objects.filter(domain=domain).first()
    if record is None or record.expires_at is None:
        return None
    return (record.expires_at - timezone.now()).days
