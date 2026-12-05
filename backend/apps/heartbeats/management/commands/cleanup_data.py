"""One-off retention run for cron or manual execution."""

from django.core.management.base import BaseCommand

from engine.retention import run_cleanup


class Command(BaseCommand):
    help = "Run retention immediately (drop expired partitions and old rollups)."

    def handle(self, *args, **options):
        log = run_cleanup(triggered_by="manual")
        if log is None:
            self.stdout.write("cleanup did not run (locked or failed)")
            return
        self.stdout.write(
            f"cleanup {log.status}: dropped {len(log.partitions_dropped)} partitions, "
            f"skipped {len(log.partitions_skipped)}, deleted {log.rows_affected} rollup rows"
        )
