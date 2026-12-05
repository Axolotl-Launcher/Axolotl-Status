"""Run the probe execution worker."""

import asyncio

from django.core.management.base import BaseCommand

from engine.worker import run_worker


class Command(BaseCommand):
    help = "Run the probe execution worker (scheduler, push watchdog, heartbeats)."

    def handle(self, *args, **options):
        try:
            asyncio.run(run_worker())
        except KeyboardInterrupt:
            self.stdout.write("probe worker stopped")
