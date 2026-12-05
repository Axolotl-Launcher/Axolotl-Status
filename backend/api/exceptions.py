"""Unified API error envelope: {"error": {code, message, details, request_id}}."""

import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)

_CODE_BY_STATUS = {
    status.HTTP_400_BAD_REQUEST: "validation_error",
    status.HTTP_401_UNAUTHORIZED: "not_authenticated",
    status.HTTP_403_FORBIDDEN: "permission_denied",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_409_CONFLICT: "conflict",
    status.HTTP_422_UNPROCESSABLE_ENTITY: "unprocessable",
    status.HTTP_429_TOO_MANY_REQUESTS: "throttled",
}


def _request_id(request) -> str | None:
    value = getattr(request, "request_id", None)
    return str(value) if value else None


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    request = context.get("request")

    if response is None:
        logger.exception("Unhandled API exception", extra={"request_id": _request_id(request)})
        return Response(
            {
                "error": {
                    "code": "internal_error",
                    "message": "Internal server error.",
                    "details": {},
                    "request_id": _request_id(request),
                }
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    code = getattr(exc, "default_code", None) or _CODE_BY_STATUS.get(response.status_code, "error")
    if code == "invalid":
        code = "validation_error"

    details = response.data
    message = "Request failed."
    if isinstance(details, dict) and set(details.keys()) == {"detail"}:
        message = str(details["detail"])
        details = {}
        if message.startswith("CSRF"):
            code = "csrf_failed"
    elif isinstance(details, list):
        message = "Request failed."
    elif isinstance(details, dict):
        message = "Validation failed." if response.status_code == 400 else "Request failed."

    response.data = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": _request_id(request),
        }
    }
    return response
