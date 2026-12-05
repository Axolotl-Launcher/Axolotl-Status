"""Reset one probe's monitoring history, e.g. after a misconfiguration."""

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.probes.enums import Status
from apps.probes.models import BlindSpot, Episode, Probe, StateFlip

_HEARTBEAT_TABLES = (
    "heartbeats_heartbeat",
    "heartbeats_rollup_minute",
    "heartbeats_rollup_hour",
    "heartbeats_rollup_day",
)


def _count(table: str, probe_id: int) -> int:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM {table} WHERE probe_id = %s", [probe_id])  # noqa: S608
        return cursor.fetchone()[0]


def _delete(table: str, probe_id: int) -> int:
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {table} WHERE probe_id = %s", [probe_id])  # noqa: S608
        return cursor.rowcount


class Command(BaseCommand):
    help = (
        "Clear one probe's monitoring history (heartbeats, minute/hour/day rollups, "
        "episodes, state flips, blind spots) and reset it to pending. Monitoring "
        "restarts now: earlier time shows as no data instead of counting as uptime. "
        "Configuration, secrets, script versions and incidents are kept."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "probe_id", type=int, help="Probe ID (the number in the probe page URL)"
        )
        parser.add_argument(
            "--yes", action="store_true", help="Apply. Without it, only show what would be removed."
        )

    def handle(self, *args, probe_id: int, yes: bool, **options):
        probe = Probe.objects.filter(pk=probe_id).first()
        if probe is None:
            raise CommandError(f"Probe {probe_id} does not exist.")

        counts = {table: _count(table, probe_id) for table in _HEARTBEAT_TABLES}
        counts["episodes"] = Episode.objects.filter(probe_id=probe_id).count()
        counts["state_flips"] = StateFlip.objects.filter(probe_id=probe_id).count()
        counts["blind_spots"] = BlindSpot.objects.filter(probe_id=probe_id).count()

        self.stdout.write(
            f"Probe #{probe.id} {probe.name!r} ({probe.get_status_display()}), rows to remove:"
        )
        for name, value in counts.items():
            self.stdout.write(f"  {name:<26} {value}")
        if not yes:
            self.stdout.write(
                self.style.WARNING("Dry run, nothing changed. Re-run with --yes to apply.")
            )
            return

        now = timezone.now()
        with transaction.atomic():
            # Same row lock the worker takes per heartbeat, so no beat interleaves.
            Probe.objects.select_for_update().get(pk=probe_id)
            for table in _HEARTBEAT_TABLES:
                _delete(table, probe_id)
            # Incident links to these episodes cascade; incidents themselves stay.
            Episode.objects.filter(probe_id=probe_id).delete()
            StateFlip.objects.filter(probe_id=probe_id).delete()
            BlindSpot.objects.filter(probe_id=probe_id).delete()
            Probe.objects.filter(pk=probe_id).update(
                status=Status.PENDING,
                retries=0,
                confirmation_count=0,
                recovery_count=0,
                first_failed_at=None,
                first_recovered_at=None,
                last_heartbeat_at=None,
                last_run_at=None,
                last_status_change_at=None,
                next_run_at=now,
                # Monitoring starts over: availability is measured from here.
                created_at=now,
                updated_at=now,
            )

        from engine.statuspage import generate_snapshots

        generate_snapshots(now)
        self.stdout.write(
            self.style.SUCCESS(
                "Probe reset and status page snapshots refreshed; the next check runs now."
            )
        )
