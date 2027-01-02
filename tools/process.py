"""Bounded subprocess execution with process-group cleanup.

One owner for process creation, timeout, cancellation, termination and reaping.
Ordinary descendants in the process group are terminated on completion,
timeout, error or cancellation; a deliberately detached process is not covered.
An external ``SIGTERM`` records cancellation, cleans the group and exits 143.
"""

from __future__ import annotations

import math
import os
import signal
import subprocess
import threading
import time

INTERVAL = 0.25


def run(command, *, timeout: float, cwd=None, env=None,
        stdin_text: str | None = None, handle_sigterm: bool = True,
        pass_fds: tuple[int, ...] = (), cancelled=None,
        on_spawn=None, settle: float = 0) -> subprocess.CompletedProcess:
    """Run one command in its own process group and always clean it up.

    Cancellation or the deadline kills the whole group, so descendants of the
    launcher cannot survive it. Raises TimeoutError on the deadline and exits
    with status 143 when the supervisor is terminated or the caller's
    cancellation callback becomes true. A command that runs its own workers
    through this function needs `settle` seconds to clean up their groups first.
    """
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("timeout must be finite and positive")
    command = [str(argument) for argument in command]
    interrupted = False
    previous = None
    main_thread = handle_sigterm and threading.current_thread() is threading.main_thread()
    if main_thread:
        previous = signal.getsignal(signal.SIGTERM)

        def record(_signum, _frame):
            nonlocal interrupted
            interrupted = True

        signal.signal(signal.SIGTERM, record)
    try:
        if interrupted or (cancelled is not None and cancelled()):
            raise SystemExit(128 + signal.SIGTERM)
        deadline = time.monotonic() + timeout
        with subprocess.Popen(
                command, cwd=cwd, env=env,
                stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=True, text=True, pass_fds=pass_fds) as child:
            try:
                if on_spawn is not None:
                    on_spawn()
                first = stdin_text
                while True:
                    if interrupted or (cancelled is not None and cancelled()):
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError(f"process exceeded {timeout}s")
                    try:
                        stdout, stderr = child.communicate(
                            input=first, timeout=min(INTERVAL, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        first = None
            finally:
                _terminate_group(child, settle)
        if interrupted or (cancelled is not None and cancelled()):
            raise SystemExit(128 + signal.SIGTERM)
        return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)


def _terminate_group(child: subprocess.Popen, settle: float) -> None:
    try:
        if settle:
            os.killpg(child.pid, signal.SIGTERM)
            end = time.monotonic() + settle
            while time.monotonic() < end:
                time.sleep(0.05)
                os.killpg(child.pid, 0)
        os.killpg(child.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass  # nothing in the group is running; macOS reports EPERM for an unreaped leader
