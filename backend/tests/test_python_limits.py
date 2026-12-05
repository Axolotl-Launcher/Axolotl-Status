"""rlimits applied to Python probe scripts (POSIX only)."""

import os
import subprocess
import sys

import pytest

from engine.python_runtime import _resource_limits

pytestmark = pytest.mark.skipif(os.name == "nt", reason="rlimits are only applied on POSIX")

THREADS = """
import concurrent.futures, ssl, threading
# 16 threads alive at once, each allocating: glibc gives concurrent threads their
# own malloc arena (a 64 MB address-space reservation each). Under an
# address-space limit this fails deterministically; real memory use stays small.
barrier = threading.Barrier(16, timeout=10)
def work():
    barrier.wait()
    chunks = [bytearray(64 * 1024) for _ in range(8)]
    barrier.wait()
ts = [threading.Thread(target=work) for _ in range(16)]
try:
    [t.start() for t in ts]
except RuntimeError:
    barrier.abort()  # release threads that did start, then report the failure
    raise
[t.join() for t in ts]
with concurrent.futures.ThreadPoolExecutor(8) as pool:
    list(pool.map(abs, range(64)))
print("ok")
"""


def run_limited(code: str, memory_mb: int = 256) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        preexec_fn=_resource_limits(30, memory_mb),
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_scripts_can_start_threads_under_the_default_limits():
    result = run_limited(THREADS)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_memory_limit_still_stops_large_allocations():
    within = run_limited("b = bytearray(64 * 1024 * 1024); print('ok')")
    assert within.returncode == 0, within.stderr

    beyond = run_limited("b = bytearray(512 * 1024 * 1024)")
    assert beyond.returncode != 0
    assert "MemoryError" in beyond.stderr
