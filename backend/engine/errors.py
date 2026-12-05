"""Mapping transport exceptions to stable probe error classes."""

import socket
import ssl

import httpx

from apps.probes.enums import ErrorClass


class ExecutorConfigError(Exception):
    """The probe configuration cannot be executed as-is."""


def classify_exception(exc: BaseException) -> str:
    if isinstance(exc, ExecutorConfigError):
        return ErrorClass.CONFIG
    if isinstance(exc, TimeoutError | httpx.TimeoutException):
        return ErrorClass.TIMEOUT
    if isinstance(exc, httpx.ConnectError):
        cause = exc.__cause__
        if isinstance(cause, socket.gaierror):
            return ErrorClass.DNS
        if isinstance(cause, ssl.SSLError):
            return ErrorClass.TLS
        return ErrorClass.TCP
    if isinstance(exc, socket.gaierror):
        return ErrorClass.DNS
    if isinstance(exc, ssl.SSLError):
        return ErrorClass.TLS
    if isinstance(exc, ConnectionRefusedError | ConnectionResetError | BrokenPipeError):
        return ErrorClass.TCP
    if isinstance(exc, httpx.UnsupportedProtocol):
        return ErrorClass.CONFIG
    if isinstance(exc, httpx.HTTPError):
        return ErrorClass.TCP
    return ErrorClass.CONFIG


def describe_exception(exc: BaseException) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    return text[:500]
