"""Runtime for administrator authored Python probes.

Scripts run in a dedicated virtualenv and a subprocess. They never receive
database credentials or control-plane secrets.
"""

import hashlib
import json
import mimetypes
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from apps.probes.enums import ErrorClass, ScriptInstallStatus
from apps.probes.models import Artifact, ScriptVersion
from engine.executors.base import ExecutionResult

_MAX_ARTIFACT_BYTES = 10 * 1024 * 1024
_MAX_TOTAL_ARTIFACT_BYTES = 50 * 1024 * 1024
_REFERENCE_FILES = {"handler.py", "runner.py", "result.json"}
_SECRET_ENV_DENYLIST = {
    "DATABASE_URL",
    "DJANGO_SECRET_KEY",
    "AXOLOTL_SECRET_KEY",
    "DJANGO_SETTINGS_MODULE",
}
_ENV_ALLOWLIST = {
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
    "PYTHONIOENCODING",
    "PYTHONUTF8",
}

# Thread stacks are private writable mappings, so they count against the
# RLIMIT_DATA memory cap: at glibc's default (ulimit -s, usually 8 MiB per
# thread) a 256 MB cap fits only ~15 threads. 2 MiB is ample for Python code
# (pure-Python recursion barely uses the C stack since 3.11).
THREAD_STACK_BYTES = 2 * 1024 * 1024
RUNNER_PRELUDE = f"import threading\nthreading.stack_size({THREAD_STACK_BYTES})\n"

RUNNER_SOURCE = (
    RUNNER_PRELUDE
    + """
import json
import os
import sys
import traceback

sys.path.insert(0, os.getcwd())


def main():
    event = json.loads(os.environ["AXOLOTL_EVENT"])
    context = json.loads(os.environ["AXOLOTL_CONTEXT"])
    try:
        from handler import handler
        result = handler(event, context)
        if result is not None:
            with open("result.json", "w", encoding="utf-8") as handle:
                json.dump(result, handle)
        sys.exit(0)
    except Exception:
        with open("result.json", "w", encoding="utf-8") as handle:
            json.dump({"status": "down", "logs": [traceback.format_exc()]}, handle)
        sys.exit(1)


if __name__ == "__main__":
    main()
"""
)


def _data_dir() -> Path:
    return Path(settings.AXOLOTL["DATA_DIR"])


def _venv_python(venv: Path) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def _lock_key(requirements: str) -> str:
    return hashlib.sha256((requirements or "").strip().encode()).hexdigest()[:16]


def ensure_venv(version: ScriptVersion, timeout: int) -> Path:
    venv = _data_dir() / "venvs" / _lock_key(version.requirements)
    if _venv_python(venv).exists():
        return venv

    venv.parent.mkdir(parents=True, exist_ok=True)
    staging = venv.parent / f".staging-{uuid.uuid4().hex}"
    try:
        # Trusted interpreter path; arguments are ours.
        subprocess.run(  # noqa: S603
            [sys.executable, "-m", "venv", str(staging)],
            check=True,
            capture_output=True,
            timeout=max(60, timeout),
        )
        if (version.requirements or "").strip():
            requirements_file = staging / "requirements.txt"
            requirements_file.write_text(version.requirements, encoding="utf-8")
            # venv python path is generated from DATA_DIR.
            subprocess.run(  # noqa: S603
                [
                    str(_venv_python(staging)),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "-r",
                    str(requirements_file),
                ],
                check=True,
                capture_output=True,
                timeout=max(180, timeout),
            )
        if venv.exists():
            shutil.rmtree(staging, ignore_errors=True)
        else:
            staging.rename(venv)
        return venv
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _resource_limits(cpu_seconds: int, memory_mb: int):
    """rlimits applied in the script process before exec (POSIX only).

    Memory uses RLIMIT_DATA (heap and private writable mappings), not
    RLIMIT_AS: address-space limits also count reserved-but-unused ranges such
    as thread stacks and glibc malloc arenas, so a 256 MB AS limit already made
    ``threading.Thread.start()`` fail with "can't start new thread".

    There is deliberately no RLIMIT_NPROC: Linux counts every process and
    thread of the *user*, so it is exhausted by the worker and web services
    running as the same account. Process counts are capped per service by
    systemd ``TasksMax=`` on the worker unit instead.
    """

    def apply():
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        if memory_mb:
            limit = memory_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_DATA, (limit, limit))
        resource.setrlimit(resource.RLIMIT_FSIZE, (_MAX_ARTIFACT_BYTES, _MAX_ARTIFACT_BYTES))

    return apply


def _build_env(workdir: Path, event: dict, context: dict, options: dict, secrets: dict) -> dict:
    env = {key: os.environ[key] for key in _ENV_ALLOWLIST if key in os.environ}
    for key, value in (options.get("env") or {}).items():
        if str(key).upper() in _SECRET_ENV_DENYLIST:
            continue
        env[str(key)] = str(value)
    for key, value in secrets.items():
        if key.upper() in _SECRET_ENV_DENYLIST:
            continue
        env[str(key)] = value
    env["AXOLOTL_EVENT"] = json.dumps(event, default=str)
    env["AXOLOTL_CONTEXT"] = json.dumps(context, default=str)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _parse_result_file(workdir: Path):
    result_path = workdir / "result.json"
    if not result_path.exists():
        return None
    try:
        return json.loads(result_path.read_text(encoding="utf-8", errors="replace"))
    except ValueError:
        return None


def _archive_artifacts(probe_id: int, workdir: Path) -> list[dict]:
    artifacts: list[dict] = []
    total = 0
    target_dir = (
        _data_dir()
        / "artifacts"
        / timezone.now().strftime("%Y/%m/%d")
        / str(probe_id)
        / uuid.uuid4().hex
    )
    for path in sorted(workdir.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(workdir).as_posix()
        if relative in _REFERENCE_FILES or relative.startswith("__pycache__/"):
            continue
        size = path.stat().st_size
        if size > _MAX_ARTIFACT_BYTES or total + size > _MAX_TOTAL_ARTIFACT_BYTES:
            continue
        total += size
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / path.name
        shutil.copy2(path, target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        artifact = Artifact.objects.create(
            probe_id=probe_id,
            path=str(target.relative_to(_data_dir())),
            sha256=digest,
            size=size,
            content_type=content_type,
            kind=target.suffix.lstrip(".") or "file",
            expires_at=timezone.now() + timedelta(days=90),
        )
        artifacts.append(
            {
                "artifact_id": artifact.id,
                "path": artifact.path,
                "sha256": digest,
                "size": size,
                "content_type": content_type,
            }
        )
    return artifacts


def run_python_probe(probe, version_number: int, secrets: dict, timeout: int) -> ExecutionResult:
    close_old_connections()
    version = ScriptVersion.objects.filter(probe_id=probe.id, version=version_number).first()
    if version is None:
        return ExecutionResult(
            ok=False,
            error_class=ErrorClass.CONFIG,
            msg=f"Script version {version_number} does not exist.",
        )

    timeout = max(1, min(int(timeout), int(version.timeout_seconds or timeout)))

    if version.install_status == ScriptInstallStatus.FAILED:
        return ExecutionResult(
            ok=False,
            error_class=ErrorClass.CONFIG,
            msg=f"Script environment failed to install: {version.install_error[:300]}",
        )

    try:
        venv = ensure_venv(version, timeout)
    except Exception as exc:
        version.install_status = ScriptInstallStatus.FAILED
        version.install_error = str(exc)[:2000]
        version.save(update_fields=["install_status", "install_error"])
        return ExecutionResult(
            ok=False,
            error_class=ErrorClass.CONFIG,
            msg=f"Script environment failed to install: {str(exc)[:300]}",
        )

    if version.install_status != ScriptInstallStatus.READY:
        version.install_status = ScriptInstallStatus.READY
        version.install_error = ""
        version.venv_path = str(venv)
        version.save(update_fields=["install_status", "install_error", "venv_path"])

    workdir = _data_dir() / "runs" / str(probe.id) / uuid.uuid4().hex
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "handler.py").write_text(version.source, encoding="utf-8")
    (workdir / "runner.py").write_text(RUNNER_SOURCE, encoding="utf-8")

    event = {
        "probe_id": probe.id,
        "probe_name": probe.name,
        "options": probe.options or {},
    }
    context_payload = {
        "workdir": str(workdir),
        "artifact_dir": str(workdir),
        "timeout_seconds": timeout,
    }
    env = _build_env(workdir, event, context_payload, probe.options or {}, secrets)
    command = [str(_venv_python(venv)), str(workdir / "runner.py")]

    started = time.perf_counter()
    popen_kwargs = {
        "cwd": str(workdir),
        "env": env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
    }
    # Resource limits are POSIX-only; Windows development relies on the
    # hard timeout and does not apply CPU/memory quotas.
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        popen_kwargs["start_new_session"] = True
        popen_kwargs["preexec_fn"] = _resource_limits(
            max(1, timeout), int(version.memory_limit_mb or 0)
        )

    try:
        # Running administrator authored scripts is the feature.
        process = subprocess.Popen(command, **popen_kwargs)  # noqa: S603
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            if os.name != "nt":
                try:
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                except OSError:
                    process.kill()
            else:
                process.kill()
            process.communicate()
            return ExecutionResult(
                ok=False,
                error_class=ErrorClass.TIMEOUT,
                msg=f"Script exceeded its {timeout}s timeout.",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        latency_ms = int((time.perf_counter() - started) * 1000)
        stdout_text = (stdout or b"").decode("utf-8", errors="replace")[:65536]
        stderr_text = (stderr or b"").decode("utf-8", errors="replace")[:65536]
        data = _parse_result_file(workdir)
        payload = {
            "stdout": stdout_text,
            "stderr": stderr_text,
            "script_version": version.version,
        }
        if isinstance(data, dict):
            payload["logs"] = (data.get("logs") or [])[:100]
            payload["metrics"] = data.get("metrics") or {}
            payload["assertions"] = data.get("assertions") or []

        if process.returncode != 0:
            message = ""
            if stderr_text.strip():
                message = stderr_text.strip().splitlines()[-1]
            elif isinstance(data, dict) and data.get("logs"):
                message = str(data["logs"][-1]).strip().splitlines()[-1]
            if not message:
                message = "Script exited with a non-zero status."
            return ExecutionResult(
                ok=False,
                error_class=ErrorClass.SCRIPT_EXCEPTION,
                msg=message[:500],
                latency_ms=latency_ms,
                payload=payload,
            )

        if data is None:
            return ExecutionResult(
                ok=True,
                latency_ms=latency_ms,
                payload=payload,
                msg="Script completed without a result payload.",
            )

        status_value = str(data.get("status", "up"))
        assertions = data.get("assertions") or []
        fatal_failures = [
            item
            for item in assertions
            if item.get("severity", "fatal") == "fatal" and not item.get("passed", True)
        ]
        ok = status_value == "up" and not fatal_failures
        if not ok:
            if fatal_failures:
                first = fatal_failures[0]
                message = f"{first.get('name', 'assertion')} failed."
            else:
                message = "Script reported status down."
        else:
            message = "OK"

        artifacts = _archive_artifacts(probe.id, workdir)
        if artifacts:
            payload["artifacts"] = artifacts
        payload["latency_ms"] = data.get("latency_ms") or latency_ms

        return ExecutionResult(
            ok=ok,
            error_class=ErrorClass.ASSERTION if not ok else ErrorClass.NONE,
            msg=message[:500],
            latency_ms=latency_ms,
            payload=payload,
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        close_old_connections()
