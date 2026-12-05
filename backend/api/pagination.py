"""Pagination classes: page numbers for configuration lists, signed cursors for heartbeats."""

from django.core import signing
from django.db.models import Q
from rest_framework.pagination import BasePagination, PageNumberPagination
from rest_framework.response import Response

CURSOR_SALT = "heartbeats.cursor"


class StandardPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 200

    def get_paginated_response(self, data):
        return Response(
            {
                "results": data,
                "page": self.page.number,
                "page_size": self.get_page_size(self.request),
                "total": self.page.paginator.count,
            }
        )


class HeartbeatCursorPagination(BasePagination):
    """Keyset pagination over (checked_at, id) so deep pages stay cheap."""

    page_size = 100
    max_page_size = 500
    cursor_query_param = "cursor"
    limit_query_param = "limit"
    ordering = ("-checked_at", "-id")

    def paginate_queryset(self, queryset, request, view=None):
        self.request = request
        limit = self._get_limit(request)
        cursor = request.query_params.get(self.cursor_query_param)
        if cursor:
            checked_at, last_id = self._decode_cursor(cursor)
            queryset = queryset.filter(
                Q(checked_at__lt=checked_at) | Q(checked_at=checked_at, id__lt=last_id)
            )
        rows = list(queryset.order_by(*self.ordering)[: limit + 1])
        self.has_more = len(rows) > limit
        self.page = rows[:limit]
        return self.page

    def get_paginated_response(self, data):
        next_cursor = None
        if self.has_more and self.page:
            last = self.page[-1]
            next_cursor = self._encode_cursor(last.checked_at, last.id)
        return Response({"results": data, "next_cursor": next_cursor, "has_more": self.has_more})

    def _get_limit(self, request) -> int:
        raw = request.query_params.get(self.limit_query_param)
        if raw is None:
            return self.page_size
        try:
            value = int(raw)
        except ValueError:
            return self.page_size
        return max(1, min(value, self.max_page_size))

    @staticmethod
    def _encode_cursor(checked_at, row_id: int) -> str:
        return signing.dumps(
            {"ts": checked_at.isoformat(), "id": row_id},
            salt=CURSOR_SALT,
            compress=True,
        )

    @staticmethod
    def _decode_cursor(cursor: str):
        from datetime import datetime

        payload = signing.loads(cursor, salt=CURSOR_SALT, max_age=7 * 24 * 3600)
        return datetime.fromisoformat(payload["ts"]), int(payload["id"])
