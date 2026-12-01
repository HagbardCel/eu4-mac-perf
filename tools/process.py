"""Bounded subprocess execution with process-group cleanup.

One owner for process creation, timeout handling and process-group termination.
Callers own their command, environment and policy.

Ordinary descendants that remain in the process group are terminated when
execution completes, times out or raises an exception inside the supervising
process. A descendant that deliberately detaches into another session is not
covered.
"""

from __future__ import annotations

import os
import signal
import subprocess


def run(command, *, timeout: float, cwd=None, env=None,
        stdin_text: str | None = None) -> subprocess.CompletedProcess:
    """Run one command in its own process group and clean up ordinary children."""
    command = [str(argument) for argument in command]
    with subprocess.Popen(
            command, cwd=cwd, env=env,
            stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True, text=True) as child:
        try:
            stdout, stderr = child.communicate(input=stdin_text, timeout=timeout)
        except subprocess.TimeoutExpired as expired:
            raise TimeoutError(f"process exceeded {timeout}s") from expired
        finally:
            _terminate_group(child)
        return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)


def _terminate_group(child: subprocess.Popen) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
