"""Environment variable helpers with explicit defaults and type coercion."""

import os
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _parse_value(raw: str) -> str:
    """Value part of ``KEY=value`` with the quoting a POSIX shell would apply.

    Single quotes are literal; double quotes honour ``\\"`` and ``\\\\``;
    unquoted values drop a trailing `` # comment``. No ``$VAR`` expansion.
    """
    raw = raw.strip()
    if raw[:1] == "'":
        end = raw.find("'", 1)
        return raw[1:end] if end != -1 else raw[1:]
    if raw[:1] == '"':
        out, i = [], 1
        while i < len(raw) and raw[i] != '"':
            if raw[i] == "\\" and i + 1 < len(raw) and raw[i + 1] in '"\\':
                i += 1
            out.append(raw[i])
            i += 1
        return "".join(out)
    return re.split(r"\s+#", raw, maxsplit=1)[0].strip()


def parse_env_file(text: str) -> dict[str, str]:
    """Parse ``KEY=value`` lines (optionally prefixed with ``export``)."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = line.removeprefix("export ").lstrip()
        key, sep, raw = line.partition("=")
        key = key.strip()
        if not sep or not _KEY.fullmatch(key):
            continue
        values[key] = _parse_value(raw)
    return values


def load_env_files(paths: Iterable[Path]) -> list[Path]:
    """Load the first-listed files first; never override variables already set.

    Variables from the real environment (systemd ``EnvironmentFile``, ``export``)
    always win, and an earlier file wins over a later one. Returns the files read.
    """
    loaded: list[Path] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except OSError as exc:
            print(f"warning: cannot read {path}: {exc.strerror}", file=sys.stderr)
            continue
        for key, value in parse_env_file(text).items():
            os.environ.setdefault(key, value)
        loaded.append(path)
    return loaded


def env(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)


def env_required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Required environment variable {name!r} is not set.")
    return value


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable {name!r} must be an integer.") from exc


def env_list(name: str, default: Sequence[str] | None = None) -> list[str]:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return list(default or [])
    return [item.strip() for item in raw.split(",") if item.strip()]
