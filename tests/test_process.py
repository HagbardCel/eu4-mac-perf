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
descendant = subprocess.Popen(['/bin/sleep', '300'], stdin=subprocess.DEVNULL,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
open(sys.argv[1], 'w').write(str(descendant.pid))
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
    if alive(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


CALLBACK_SUPERVISOR = """
import sys
from pathlib import Path
from tools.process import run
flag = Path(sys.argv[3])
run([sys.executable, '-c', {child!r}, sys.argv[1], sys.argv[2], "sigterm"],
    timeout=600, cancelled=flag.exists)
"""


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
        supervisor = subprocess.Popen(
            [sys.executable, "-c", SUPERVISOR.format(child=CHILD, timeout=timeout),
             str(sleep_pid), str(child_pid), mode], cwd=support.REPO_ROOT)
        pids = []
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and not (sleep_pid.is_file() and child_pid.is_file()):
                time.sleep(0.05)
            self.assertTrue(sleep_pid.is_file() and child_pid.is_file(), "workers did not start")
            pids = [int(sleep_pid.read_text()), int(child_pid.read_text())]
            if mode == "sigterm":
                self.assertTrue(all(alive(pid) for pid in pids), "workers are not alive")
                supervisor.send_signal(signal.SIGTERM)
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
                                        ("sigterm", 600, 128 + signal.SIGTERM)):
            with self.subTest(mode=mode):
                self.run_case(mode, timeout, expected)

    def test_external_cancellation_terminates_group(self):
        scratch = support.scratch(self, prefix="eu4-process-cancel-")
        sleep_pid, child_pid = scratch / "sleep.pid", scratch / "child.pid"
        flag = scratch / "cancel"
        supervisor = subprocess.Popen(
            [sys.executable, "-c", CALLBACK_SUPERVISOR.format(child=CHILD),
             str(sleep_pid), str(child_pid), str(flag)], cwd=support.REPO_ROOT)
        pids = []
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and not (
                    sleep_pid.is_file() and child_pid.is_file()):
                time.sleep(0.05)
            self.assertTrue(sleep_pid.is_file() and child_pid.is_file(),
                            "workers did not start")
            pids = [int(sleep_pid.read_text()), int(child_pid.read_text())]
            self.assertTrue(all(alive(pid) for pid in pids), "workers are not alive")
            flag.write_text("cancel")
            self.assertEqual(supervisor.wait(timeout=15), 128 + signal.SIGTERM)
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
