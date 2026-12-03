"""Bounded process supervision: completion, timeout and external cancellation."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import unittest

from tests import support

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
try:
    run([sys.executable, '-c', {child!r}, *sys.argv[1:4]], timeout={timeout})
except TimeoutError:
    raise SystemExit(42)
"""


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def kill(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


class ProcessSupervision(unittest.TestCase):
    def start(self, mode: str, timeout: float):
        scratch = support.scratch(self, prefix="eu4-process-")
        sleep_pid, child_pid = scratch / "sleep.pid", scratch / "child.pid"
        supervisor = subprocess.Popen(
            [sys.executable, "-c", SUPERVISOR.format(child=CHILD, timeout=timeout),
             str(sleep_pid), str(child_pid), mode], cwd=support.REPO_ROOT)

        def cleanup(pids=()):
            if supervisor.poll() is None:
                supervisor.terminate()
                try:
                    supervisor.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    supervisor.kill()
                    supervisor.wait()
            for pid in pids:
                if alive(pid):
                    kill(pid)

        deadline = time.monotonic() + 15
        try:
            while time.monotonic() < deadline and not (sleep_pid.is_file() and child_pid.is_file()):
                time.sleep(0.05)
            self.assertTrue(sleep_pid.is_file() and child_pid.is_file(), "workers did not start")
            pids = [int(sleep_pid.read_text()), int(child_pid.read_text())]
        except BaseException:
            cleanup()
            raise
        return supervisor, pids, cleanup

    def observe(self, pids: list[int]) -> None:
        deadline = time.monotonic() + 15
        survivors = pids
        while time.monotonic() < deadline:
            survivors = [pid for pid in pids if alive(pid)]
            if not survivors:
                return
            time.sleep(0.02)
        self.fail(f"workers survived: {survivors}")

    def test_termination_modes(self):
        for mode, timeout, expected in (("completion", 5, 0), ("timeout", 0.5, 42),
                                        ("sigterm", 600, 128 + signal.SIGTERM)):
            with self.subTest(mode=mode):
                supervisor, pids, cleanup = self.start(mode, timeout)
                try:
                    if mode == "sigterm":
                        self.assertTrue(all(alive(pid) for pid in pids), "workers are not alive")
                        supervisor.send_signal(signal.SIGTERM)
                    self.assertEqual(supervisor.wait(timeout=15), expected)
                    self.observe(pids)
                finally:
                    cleanup(pids)


if __name__ == "__main__":
    unittest.main()
