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
open(sys.argv[2], 'w').write(str(os.getpid()))
if sys.argv[3] == 'nested':
    from tools.process import run
    run(['/bin/sh', '-c', 'echo $$ >"$0"; exec sleep 300', sys.argv[1]], timeout=600)
descendant = subprocess.Popen(['/bin/sleep', '300'], stdin=subprocess.DEVNULL,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
open(sys.argv[1], 'w').write(str(descendant.pid))
if sys.argv[3] != 'completion':
    time.sleep(300)
"""
SUPERVISOR = """
import sys
from pathlib import Path
from tools.process import run
mode, timeout = sys.argv[3], float(sys.argv[4])
callback = lambda: mode == "callback" and Path(sys.argv[5]).exists()
try:
    run([sys.executable, "-c", {child!r}, *sys.argv[1:3], mode],
        timeout=timeout, cancelled=callback if mode == "callback" else None,
        settle=10 if mode == "nested" else 0)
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
    if alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


class ProcessSupervision(unittest.TestCase):
    def observe(self, pids: list[int]) -> None:
        deadline = time.monotonic() + 15
        survivors = pids
        while time.monotonic() < deadline:
            survivors = [pid for pid in pids if alive(pid)]
            if not survivors:
                return
            time.sleep(0.02)
        self.fail(f"workers survived: {survivors}")

    def run_case(self, mode: str, timeout: float, expected: int) -> None:
        scratch = support.scratch(self, prefix="eu4-process-")
        sleep_pid, child_pid = scratch / "sleep.pid", scratch / "child.pid"
        flag = scratch / "cancel"
        supervisor = subprocess.Popen(
            [sys.executable, "-c", SUPERVISOR.format(child=CHILD),
             str(sleep_pid), str(child_pid), mode, str(timeout), str(flag)],
            cwd=support.REPO_ROOT)
        pids = []
        try:
            deadline = time.monotonic() + 15
            started = lambda: all(path.is_file() and path.read_text() for path in (sleep_pid, child_pid))
            while time.monotonic() < deadline and not started():
                time.sleep(0.05)
            self.assertTrue(started(), "workers did not start")
            pids = [int(sleep_pid.read_text()), int(child_pid.read_text())]
            if mode in ("sigterm", "nested"):
                self.assertTrue(all(alive(pid) for pid in pids), "workers are not alive")
                supervisor.send_signal(signal.SIGTERM)
            elif mode == "callback":
                self.assertTrue(all(alive(pid) for pid in pids), "workers are not alive")
                flag.write_text("cancel")
            self.assertEqual(supervisor.wait(timeout=15), expected)
            self.observe(pids)
        finally:
            if supervisor.poll() is None:
                supervisor.terminate()
                try:
                    supervisor.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    supervisor.kill()
                    supervisor.wait()
            for pid in pids:
                kill(pid)
            for path in (child_pid, sleep_pid):
                if path.is_file():
                    kill(int(path.read_text()))

    def test_termination_modes(self):
        for mode, timeout, expected in (("completion", 5, 0), ("timeout", 0.5, 42),
                                        ("sigterm", 600, 128 + signal.SIGTERM),
                                        ("nested", 600, 128 + signal.SIGTERM),
                                        ("callback", 600, 128 + signal.SIGTERM)):
            with self.subTest(mode=mode):
                self.run_case(mode, timeout, expected)
