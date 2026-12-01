"""Bounded subprocess execution with process-group cleanup.

One owner for process creation, timeout handling, process-group termination and
reaping. Callers construct their own command, environment and policy; nothing
qualification-specific or research-specific belongs here.
"""

from __future__ import annotations

import os
import signal
import subprocess


def run(command, *, timeout: float, cwd=None, env=None,
        stdin_text: str | None = None) -> subprocess.CompletedProcess:
    """Run one command in its own process group and always clean it up.

    A timeout or cancellation kills the whole group, so descendants of the
    launcher cannot survive it. Raises TimeoutError on the deadline.
    """
    command = [str(argument) for argument in command]
    with subprocess.Popen(
            command, cwd=cwd, env=env,
            stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True, text=True) as child:
        try:
            stdout, stderr = child.communicate(input=stdin_text, timeout=timeout)
        except subprocess.TimeoutExpired as expired:
            _terminate_group(child)
            child.wait()
            raise TimeoutError(f"process exceeded {timeout}s") from expired
        finally:
            _terminate_group(child)
        return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)


def _terminate_group(child: subprocess.Popen) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
