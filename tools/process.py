"""Bounded subprocess execution with process-group cleanup.

One owner for process creation, timeout handling, cancellation, process-group
termination and reaping. Callers own their command, environment and policy.

Ordinary descendants that remain in the process group are terminated when
execution completes, times out, raises, or the supervisor is cancelled. A
descendant that deliberately detaches into another session is not covered.

The supervisor is a Python CLI. An external ``SIGTERM`` is recorded by a
temporary handler and turns into process-group cleanup plus a non-success exit,
so killing the CLI cannot orphan its compiler, renderer or Ghidra worker.
This covers cooperative cancellation only: an unconditional ``SIGKILL``, a
machine failure or a deliberately detached process remains outside the
guarantee.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time

INTERVAL = 0.25


def run(command, *, timeout: float, cwd=None, env=None,
        stdin_text: str | None = None) -> subprocess.CompletedProcess:
    """Run one command in its own process group and always clean it up.

    Cancellation or the deadline kills the whole group, so descendants of the
    launcher cannot survive it. Raises TimeoutError on the deadline and exits
    with status 143 when the supervisor is terminated.
    """
    command = [str(argument) for argument in command]
    cancelled = threading.Event()
    previous = None
    main_thread = threading.current_thread() is threading.main_thread()

    if main_thread:
        previous = signal.getsignal(signal.SIGTERM)

        def record(_signum, _frame):
            cancelled.set()

        signal.signal(signal.SIGTERM, record)
    try:
        if cancelled.is_set():
            raise SystemExit(128 + signal.SIGTERM)
        deadline = time.monotonic() + timeout
        with subprocess.Popen(
                command, cwd=cwd, env=env,
                stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=True, text=True) as child:
            try:
                first = stdin_text
                while True:
                    if cancelled.is_set():
                        _stop(child)
                        raise SystemExit(128 + signal.SIGTERM)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        _stop(child)
                        raise TimeoutError(f"process exceeded {timeout}s")
                    try:
                        # A short interval bounds how long a recorded signal or
                        # an expired deadline waits behind blocked output.
                        stdout, stderr = child.communicate(
                            input=first, timeout=min(INTERVAL, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        first = None
            finally:
                _terminate_group(child)
            return subprocess.CompletedProcess(command, child.returncode,
                                               stdout, stderr)
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)


def _stop(child: subprocess.Popen) -> None:
    """Kill the group, then reap the direct child."""
    _terminate_group(child)
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _terminate_group(child: subprocess.Popen) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
