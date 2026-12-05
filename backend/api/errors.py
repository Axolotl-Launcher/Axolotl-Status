"""Domain-level API exceptions with stable error codes."""

from rest_framework.exceptions import APIException


class Conflict(APIException):
    status_code = 409
    default_code = "conflict"
    default_detail = "The resource conflicts with an existing one."


class InvalidState(APIException):
    status_code = 409
    default_code = "invalid_state"
    default_detail = "The resource is not in a state that allows this operation."


class Unprocessable(APIException):
    status_code = 422
    default_code = "unprocessable"
    default_detail = "The request is well-formed but semantically invalid."
