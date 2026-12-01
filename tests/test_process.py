"""Bounded process supervision: cancellation and deadline cleanup.

These launch a real Python supervisor through ``tools.process.run`` and check
that its compiler-like descendants die with it. Mocks would not establish the
process-group behaviour.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
CHILD = """
import os, subprocess, sys, time
sleep = subprocess.Popen(['/bin/sleep', '300'])
open(sys.argv[1], 'w').write(str(sleep.pid))
open(sys.argv[2], 'w').write(str(os.getpid()))
time.sleep(300)
"""
SUPERVISOR = """
from tools.process import run
run([__import__('sys').executable, '-c', {child!r}, *__import__('sys').argv[1:3]],
    timeout={timeout})
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _wait_gone(pids: list[int], seconds: float = 15) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and any(_alive(pid) for pid in pids):
        time.sleep(0.1)
    for pid in pids:
        if _alive(pid):
            os.kill(pid, signal.SIGKILL)
    if any(_alive(pid) for pid in pids):
        raise AssertionError(f"workers survived: {[pid for pid in pids if _alive(pid)]}")


class ProcessSupervision(unittest.TestCase):
    def supervise(self, timeout: float) -> tuple[subprocess.Popen, Path, Path]:
        scratch = Path(tempfile.mkdtemp(prefix="eu4-process-"))
        self.addCleanup(shutil.rmtree, scratch, ignore_errors=True)
        sleep_pid = scratch / "sleep.pid"
        child_pid = scratch / "child.pid"
        supervisor = subprocess.Popen(
            [sys.executable, "-c", SUPERVISOR.format(child=CHILD, timeout=timeout),
             str(sleep_pid), str(child_pid)],
            cwd=REPO_ROOT, env={**os.environ, "PYTHONPATH": str(REPO_ROOT)})
        self.addCleanup(lambda: supervisor.poll() is not None or supervisor.kill())
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not (sleep_pid.is_file() and child_pid.is_file()):
            time.sleep(0.05)
        self.assertTrue(sleep_pid.is_file() and child_pid.is_file(), "workers did not start")
        return supervisor, sleep_pid, child_pid

    def test_sigterm_kills_the_worker_group(self) -> None:
        supervisor, sleep_pid, child_pid = self.supervise(600)
        pids = [int(sleep_pid.read_text()), int(child_pid.read_text())]
        try:
            self.assertTrue(all(_alive(pid) for pid in pids))
            supervisor.send_signal(signal.SIGTERM)
            self.assertEqual(supervisor.wait(timeout=15), 128 + signal.SIGTERM)
            _wait_gone(pids)
        finally:
            supervisor.poll() is None and supervisor.kill()

    def test_deadline_kills_the_worker_group(self) -> None:
        started = time.monotonic()
        supervisor, sleep_pid, child_pid = self.supervise(0.5)
        pids = [int(sleep_pid.read_text()), int(child_pid.read_text())]
        try:
            self.assertNotEqual(supervisor.wait(timeout=15), 0)
            self.assertLess(time.monotonic() - started, 15)
            _wait_gone(pids)
        finally:
            supervisor.poll() is None and supervisor.kill()


if __name__ == "__main__":
    unittest.main()
