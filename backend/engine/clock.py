"""Worker clock synchronized against the database clock."""

from datetime import timedelta

from django.db import connection
from django.utils import timezone


class Clock:
    """Keep local time aligned with the database to avoid clock drift bugs."""

    def __init__(self) -> None:
        self._offset = timedelta(0)

    def sync(self) -> timedelta:
        with connection.cursor() as cursor:
            cursor.execute("SELECT now()")
            database_now = cursor.fetchone()[0]
        self._offset = database_now - timezone.now()
        return self._offset

    def now(self):
        return timezone.now() + self._offset
