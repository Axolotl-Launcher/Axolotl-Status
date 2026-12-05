"""rlimits applied to Python probe scripts (POSIX only)."""

import os
import subprocess
import sys

import pytest

from engine.python_runtime import RUNNER_PRELUDE, _resource_limits

pytestmark = pytest.mark.skipif(os.name == "nt", reason="rlimits are only applied on POSIX")

# 40 threads alive at once (a ThreadPoolExecutor(32) plus a few), each touching
# a little memory. With glibc's default 8 MiB stacks this exceeds the default
# 256 MB cap deterministically; real memory use stays small.
THREADS = """
import threading
barrier = threading.Barrier(40, timeout=10)
def work():
    barrier.wait()
    chunks = [bytearray(64 * 1024) for _ in range(4)]
    barrier.wait()
ts = [threading.Thread(target=work) for _ in range(40)]
try:
    [t.start() for t in ts]
except RuntimeError:
    barrier.abort()  # release threads that did start, then report the failure
    raise
[t.join() for t in ts]
print("ok")
"""


def run_limited(code: str, memory_mb: int = 256) -> subprocess.CompletedProcess:
    # Same prelude and limits as the real runner.py.
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", RUNNER_PRELUDE + code],
        preexec_fn=_resource_limits(30, memory_mb),
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_scripts_can_run_many_concurrent_threads_under_the_default_limits():
    result = run_limited(THREADS)
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.strip() == "ok"


def test_memory_limit_still_stops_large_allocations():
    within = run_limited("b = bytearray(64 * 1024 * 1024); print('ok')")
    assert within.returncode == 0, within.stderr

    beyond = run_limited("b = bytearray(512 * 1024 * 1024)")
    assert beyond.returncode != 0
    assert "MemoryError" in beyond.stderr
