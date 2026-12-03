"""Bounded process supervision: completion, timeout and external cancellation."""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import unittest

from tests import support

REPO_ROOT = Path(__file__).resolve().parent.parent
CHILD = """
import os, subprocess, sys, time
descendant = subprocess.Popen(['/bin/sleep', '300'], stdin=subprocess.DEVNULL,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
open(sys.argv[1], 'w').write(str(descendant.pid))
open(sys.argv[2], 'w').write(str(os.getpid()))
if sys.argv[3] != 'completion':
    time.sleep(300)
"""
SUPERVISOR = """
import sys
from tools.process import run
run([sys.executable, '-c', {child!r}, *sys.argv[1:4]], timeout={timeout})
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class ProcessSupervision(unittest.TestCase):
    def start(self, mode: str, timeout: float) -> tuple[subprocess.Popen, list[int]]:
        scratch = support.scratch(self, prefix="eu4-process-")
        sleep_pid, child_pid = scratch / "sleep.pid", scratch / "child.pid"
        supervisor = subprocess.Popen(
            [sys.executable, "-c", SUPERVISOR.format(child=CHILD, timeout=timeout),
             str(sleep_pid), str(child_pid), mode], cwd=REPO_ROOT)
        self.addCleanup(lambda: supervisor.poll() is None and (supervisor.kill(), supervisor.wait()))
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not (sleep_pid.is_file() and child_pid.is_file()):
            time.sleep(0.05)
        self.assertTrue(sleep_pid.is_file() and child_pid.is_file(), "workers did not start")
        return supervisor, [int(sleep_pid.read_text()), int(child_pid.read_text())]

    def observe(self, pids: list[int]) -> None:
        deadline = time.monotonic() + 15
        survivors = pids
        while time.monotonic() < deadline:
            survivors = [pid for pid in pids if _alive(pid)]
            if not survivors:
                break
            time.sleep(0.02)
        try:
            self.assertFalse(survivors, f"workers survived: {survivors}")
        finally:
            for pid in survivors:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def test_normal_completion_terminates_a_lingering_descendant(self) -> None:
        supervisor, pids = self.start("completion", 5)
        self.assertEqual(supervisor.wait(timeout=15), 0)
        self.observe(pids)

    def test_timeout_terminates_the_worker_group(self) -> None:
        supervisor, pids = self.start("timeout", 0.5)
        self.assertNotEqual(supervisor.wait(timeout=15), 0)
        self.observe(pids)

    def test_sigterm_terminates_the_worker_group(self) -> None:
        supervisor, pids = self.start("sigterm", 600)
        self.assertTrue(all(_alive(pid) for pid in pids), "workers are not alive")
        supervisor.send_signal(signal.SIGTERM)
        self.assertEqual(supervisor.wait(timeout=15), 128 + signal.SIGTERM)
        self.observe(pids)


if __name__ == "__main__":
    unittest.main()
