"""HTTP family executor: http, keyword and json_query probes."""

import base64
import json
import secrets as random_secrets
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from apps.probes.enums import ProbeType
from engine.assertions import evaluate_assertions
from engine.errors import ExecutorConfigError, classify_exception, describe_exception

from .base import ExecContext, ExecutionResult

# Reading more than the storage excerpt keeps JSON assertions useful while
# response_max_length still bounds what is persisted.
_MIN_READ_BYTES = 64 * 1024
_MAX_READ_BYTES = 1024 * 1024


def _opt(options: dict, *names, default=None):
    for name in names:
        if name in options:
            return options[name]
    return default


class HttpExecutor:
    async def execute(self, ctx: ExecContext) -> ExecutionResult:
        options = ctx.probe.options or {}
        try:
            request = self._build_request(ctx.probe, options)
            await self._apply_auth(options, ctx, request["headers"])
        except ExecutorConfigError as exc:
            return ExecutionResult(ok=False, error_class="config", msg=str(exc))

        started = time.perf_counter()
        try:
            status_code, response_headers, body_text = await self._send(ctx, options, request)
        except Exception as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            return ExecutionResult(
                ok=False,
                error_class=classify_exception(exc),
                msg=describe_exception(exc),
                latency_ms=elapsed,
            )
        elapsed = max(0, int((time.perf_counter() - started) * 1000))
        return self._evaluate(ctx.probe, options, status_code, response_headers, body_text, elapsed)

    def _build_request(self, probe, options: dict) -> dict:
        url = options.get("url")
        if not url:
            raise ExecutorConfigError("options.url is required.")

        ip_family = _opt(options, "ip_family", "ipFamily")
        if ip_family not in (None, "", "null"):
            raise ExecutorConfigError("ipFamily is not supported yet.")

        auth_method = str(_opt(options, "auth_method", "authMethod", default="none"))
        if auth_method == "mtls":
            raise ExecutorConfigError("mTLS authentication is not supported yet.")

        if probe.type == ProbeType.KEYWORD and not options.get("keyword"):
            raise ExecutorConfigError("keyword probes require options.keyword.")
        if probe.type == ProbeType.JSON_QUERY and not (
            options.get("json_path") or options.get("jsonPath")
        ):
            raise ExecutorConfigError("json_query probes require options.json_path.")

        headers: dict[str, str] = {}
        for header in _opt(options, "headers", default=[]) or []:
            if isinstance(header, dict) and header.get("name"):
                headers[str(header["name"])] = str(header.get("value", ""))

        body = _opt(options, "body", default="") or ""
        if body and not any(name.lower() == "content-type" for name in headers):
            encoding = str(_opt(options, "http_body_encoding", "httpBodyEncoding", default="json"))
            content_type = {
                "json": "application/json",
                "form": "application/x-www-form-urlencoded",
                "xml": "application/xml",
            }.get(encoding)
            if content_type:
                headers["Content-Type"] = content_type

        if _opt(options, "cache_bust", "cacheBust", default=False):
            url = _with_cache_bust(str(url))

        return {
            "method": str(_opt(options, "method", default="GET")).upper(),
            "url": str(url),
            "headers": headers,
            "content": body or None,
        }

    async def _apply_auth(self, options: dict, ctx: ExecContext, headers: dict) -> None:
        method = str(_opt(options, "auth_method", "authMethod", default="none"))
        if method in {"", "none"}:
            return
        if method == "basic":
            username = str(_opt(options, "auth_username", "authUsername", default=""))
            password = ctx.secrets.get("http_basic", "")
            if not username or not password:
                raise ExecutorConfigError(
                    "basic auth requires options.auth_username and the http_basic secret."
                )
            encoded = base64.b64encode(f"{username}:{password}".encode()).decode()
            headers["Authorization"] = f"Basic {encoded}"
            return
        if method == "bearer":
            token = ctx.secrets.get("http_bearer", "")
            if not token:
                raise ExecutorConfigError("bearer auth requires the http_bearer secret.")
            headers["Authorization"] = f"Bearer {token}"
            return
        if method == "oauth2-cc":
            token = await self._oauth2_token(options, ctx)
            headers["Authorization"] = f"Bearer {token}"
            return
        raise ExecutorConfigError(f"Unsupported auth_method: {method}")

    async def _oauth2_token(self, options: dict, ctx: ExecContext) -> str:
        token_url = options.get("token_url")
        client_id = options.get("client_id")
        client_secret = ctx.secrets.get("oauth2_client_secret", "")
        if not token_url or not client_id or not client_secret:
            raise ExecutorConfigError(
                "oauth2-cc requires token_url, client_id and the oauth2_client_secret secret."
            )
        data = {"grant_type": "client_credentials", "client_id": client_id}
        if options.get("scope"):
            data["scope"] = str(options["scope"])
        try:
            async with httpx.AsyncClient(timeout=min(10.0, ctx.timeout_seconds)) as client:
                response = await client.post(str(token_url), data=data)
        except httpx.HTTPError as exc:
            raise ExecutorConfigError(f"OAuth2 token request failed: {exc}") from exc
        if response.status_code >= 400:
            raise ExecutorConfigError(
                f"OAuth2 token endpoint returned HTTP {response.status_code}."
            )
        try:
            return str(response.json()["access_token"])
        except (KeyError, ValueError) as exc:
            raise ExecutorConfigError("OAuth2 token response has no access_token.") from exc

    async def _send(self, ctx: ExecContext, options: dict, request: dict):
        timeout = httpx.Timeout(float(ctx.timeout_seconds))
        redirects = int(_opt(options, "max_redirects", "maxredirects", default=10))
        proxy = _opt(options, "proxy", default="") or None
        verify = not bool(_opt(options, "ignore_tls", "ignoreTls", default=False))
        read_cap = min(
            max(
                int(
                    _opt(
                        options,
                        "response_max_length",
                        "responseMaxLength",
                        default=1024,
                    )
                ),
                _MIN_READ_BYTES,
            ),
            _MAX_READ_BYTES,
        )

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=redirects > 0,
            max_redirects=max(1, redirects),
            verify=verify,
            proxy=proxy,
        ) as client:
            async with client.stream(
                request["method"],
                request["url"],
                headers=request["headers"],
                content=request["content"],
            ) as response:
                status_code = response.status_code
                headers = {key.lower(): value for key, value in response.headers.items()}
                encoding = response.encoding or "utf-8"
                buffer = bytearray()
                async for chunk in response.aiter_bytes():
                    buffer.extend(chunk)
                    if len(buffer) >= read_cap:
                        break
                body_text = bytes(buffer[:read_cap]).decode(encoding, errors="replace")
        return status_code, headers, body_text

    def _evaluate(
        self,
        probe,
        options: dict,
        status_code: int,
        response_headers: dict,
        body_text: str,
        elapsed_ms: int,
    ) -> ExecutionResult:
        accepted = _accepted_codes(options)
        status_ok = _status_accepted(status_code, accepted)

        assertions = self._collect_assertions(probe, options)
        context = {
            "status_code": status_code,
            "headers": response_headers,
            "body": body_text,
            "json": _try_json(body_text),
            "latency_ms": elapsed_ms,
        }
        results, fatal_failures = evaluate_assertions(assertions, context)

        if not status_ok:
            error_class = "http_status"
            message = f"HTTP {status_code} is not in the accepted ranges."
        elif fatal_failures:
            error_class = "assertion"
            first = fatal_failures[0]
            message = (
                f"{first['source']} {first['operator']} failed "
                f"(expected {first['expected']!r}, actual {first['actual']!r})"
            )
        else:
            error_class = "none"
            message = "OK"

        payload = {
            "assertions": results,
            "headers": dict(list(response_headers.items())[:20]),
        }
        save_response = bool(_opt(options, "save_response", "saveResponse", default=False))
        save_error = bool(_opt(options, "save_error_response", "saveErrorResponse", default=True))
        if status_ok and not fatal_failures:
            error = False
        else:
            error = True
        if (error and save_error) or (not error and save_response):
            limit = int(_opt(options, "response_max_length", "responseMaxLength", default=1024))
            payload["response_excerpt"] = body_text[:limit]

        return ExecutionResult(
            ok=not error,
            error_class=error_class,
            msg=message[:500],
            latency_ms=elapsed_ms,
            http_status=status_code,
            payload=payload,
            is_status_code_failure=not status_ok,
        )

    @staticmethod
    def _collect_assertions(probe, options: dict) -> list[dict]:
        assertions = list(probe.assertions or [])
        if probe.type == ProbeType.KEYWORD:
            inverse = bool(options.get("inverse", False))
            assertions.append(
                {
                    "source": "body",
                    "operator": "not_contains" if inverse else "contains",
                    "expected": options.get("keyword", ""),
                    "severity": "fatal",
                }
            )
        elif probe.type == ProbeType.JSON_QUERY:
            assertions.append(
                {
                    "source": "json_path",
                    "expr": options.get("json_path") or options.get("jsonPath"),
                    "operator": options.get("json_path_operator")
                    or options.get("jsonPathOperator")
                    or "equals",
                    "expected": options.get("expected_value", options.get("expectedValue")),
                    "severity": "fatal",
                }
            )
        return assertions


def _accepted_codes(options: dict) -> list:
    raw = _opt(options, "accepted_statuscodes", "acceptedStatusCodes", default=["200-299"])
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list | tuple):
        return list(raw)
    return ["200-299"]


def _status_accepted(status_code: int, accepted: list) -> bool:
    for entry in accepted:
        if isinstance(entry, int):
            if entry == status_code:
                return True
            continue
        text = str(entry).strip()
        if "-" in text:
            low, _, high = text.partition("-")
            if low.strip().isdigit() and high.strip().isdigit():
                if int(low) <= status_code <= int(high):
                    return True
        elif text.isdigit() and int(text) == status_code:
            return True
    return False


def _try_json(body: str):
    try:
        return json.loads(body)
    except (TypeError, ValueError):
        return None


def _with_cache_bust(url: str) -> str:
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["_axolotl_cb"] = random_secrets.token_hex(8)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
