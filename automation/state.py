"""Shared Git, file publication and process locks."""

from __future__ import annotations

import fcntl
import hashlib
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def git_common_dir(path: Path) -> Path:
    """Absolute git common directory. Relative git output is resolved from ``path``."""
    raw = _git(path, "rev-parse", "--git-common-dir")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = path / candidate
    return candidate.resolve()


def require_worktree(path: Path, repo: Path, commit: str) -> None:
    path = Path(path).resolve()
    repo = Path(repo).resolve()
    if not path.is_dir():
        raise RuntimeError(f"worktree does not exist: {path}")
    if path == repo or (path / ".git").is_dir():
        raise RuntimeError("refusing the primary checkout")
    if not (path / ".git").is_file():
        raise RuntimeError("not a linked git worktree")
    if _git(path, "rev-parse", "--is-inside-work-tree") != "true":
        raise RuntimeError("not a git worktree")
    if git_common_dir(path) != git_common_dir(repo):
        raise RuntimeError("worktree belongs to a different repository")
    if _git(path, "rev-parse", "HEAD") != commit:
        raise RuntimeError("worktree HEAD is not the pinned commit")


def outside_workspace(path: Path, workspace: Path) -> Path:
    resolved = path.expanduser().resolve()
    if resolved.is_relative_to(workspace) or workspace.is_relative_to(resolved):
        raise RuntimeError(f"path overlaps candidate workspace: {resolved}")
    return resolved


def _git(path: Path, *args: str) -> str:
    return trusted_git(path, *args).strip()


def trusted_git(path: Path, *args: str, text: bool = True, index_file: Path | None = None):
    """Run Git without caller environment or replace refs."""
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    if index_file is not None:
        env["GIT_INDEX_FILE"] = str(index_file)
    try:
        completed = subprocess.run(
            ["/usr/bin/git", "--no-replace-objects", "-c", "core.fsmonitor=false",
             "-C", str(path), *args],
            env=env, capture_output=True, text=text, check=True, timeout=60,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = exc.stderr if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        if isinstance(detail, bytes):
            detail = detail.decode(errors="replace")
        raise RuntimeError(f"git {' '.join(args)} failed: {detail}") from exc
    return completed.stdout


@contextmanager
def campaign_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        raise RuntimeError(f"campaign lock held: {path}") from None
    try:
        yield handle
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def repo_root(start: Path) -> Path:
    for parent in (start, *start.parents):
        if (parent / ".git").exists():
            return parent
    raise RuntimeError("repository root not found")
