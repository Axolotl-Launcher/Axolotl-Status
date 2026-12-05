"""Run the housekeeping worker: rollups, partitions and retention."""

import asyncio

from django.core.management.base import BaseCommand

from engine.housekeeping import run_housekeeping


class Command(BaseCommand):
    help = "Run housekeeping: rollups, partition pre-creation and retention."

    def handle(self, *args, **options):
        try:
            asyncio.run(run_housekeeping())
        except KeyboardInterrupt:
            self.stdout.write("housekeeping stopped")
