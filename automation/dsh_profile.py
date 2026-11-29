"""Bind a linked worktree and a fixed native DSH window before launch."""

from __future__ import annotations

import json
import os
from pathlib import Path

def register_workspace(home: Path, directory: Path) -> None:
    """Select the worktree in the pinned DSH workspace registry."""
    import datetime
    import uuid

    from automation.state import atomic_write

    path = home / "storages/workspace.json"
    location = str(directory.resolve())
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        record = {"unit": {"name": "workspace", "version": 2}, "global": {}, "tables": {}}

    workspaces = record.setdefault("tables", {}).setdefault("workspaces", {})
    settings = record.setdefault("global", {})
    ids = settings.setdefault("workspaceIds", [])
    workspace_id = next(
        (key for key, workspace in workspaces.items()
         if os.path.realpath(workspace["path"]) == location), None)
    if workspace_id is None:
        workspace_id = str(uuid.uuid4())
        now = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
        workspaces[workspace_id] = {"path": location, "title": Path(location).name,
                                   "sessionIds": [], "createdAt": now, "updatedAt": now}
    if workspace_id not in ids:
        ids.append(workspace_id)
    settings.update(initialized=True, defaultWorkspaceId=workspace_id)
    atomic_write(path, json.dumps(record, indent=2) + "\n")


def exec_native(workspace: Path, minutes: float) -> None:
    import math
    import re
    import subprocess
    import sys
    import tempfile
    import time
    import uuid

    from automation import campaign_guard, gfx_revision, state

    repo = gfx_revision.ROOT
    workspace = workspace.resolve(strict=True)
    common = state.git_common_dir(repo)
    if not math.isfinite(minutes) or not 0 < minutes <= 120:
        raise ValueError("minutes must be positive and at most 120")
    temp_roots = {Path(path).resolve() for path in ("/tmp", tempfile.gettempdir())}
    temp_roots.update(Path(os.environ[key]).resolve()
                      for key in ("TMPDIR", "TMP", "TEMP") if os.environ.get(key))

    def protect(path: Path) -> Path:
        path = state.outside_workspace(path, workspace)
        if any(path.is_relative_to(root) or root.is_relative_to(path) for root in temp_roots):
            raise ValueError(f"trusted path overlaps temporary storage: {path}")
        return path

    marker = protect(campaign_guard.marker_path())
    home = protect(Path(os.environ["DSH_HOME"]))
    for path in (repo, common, Path(sys.executable), Path(sys.prefix),
                 Path(os.environ[gfx_revision.POLICY])):
        protect(path)
    runtime = json.loads((repo / "dsh/runtime.json").read_bytes())
    profile = home / "profiles" / runtime["profile"]
    overlay = repo / "dsh/profile" / profile.name / "cordis.patch.yml"
    launch = ["dsh", "--profile", profile.name]
    with state.campaign_lock(marker.with_suffix(".lock")) as lease:
        if marker.exists() or any(path.exists() for path in campaign_guard.legacy_markers()):
            raise ValueError("offline window marker exists; confirm all prior workers are stopped before recovery")
        if subprocess.check_output(["dsh", "--version"], text=True).strip() != runtime["dsh"]:
            raise ValueError(f"install pinned DSH {runtime['dsh']}")
        if (profile / "cordis.patch.yml").read_bytes() != overlay.read_bytes():
            raise ValueError("profile differs from the tracked overlay; run dsh/scripts/provision.sh")
        for plugin in ("goal", "tools"):
            link = profile / "node_modules/@eu4" / f"dsh-{plugin}"
            if link.resolve(strict=True) != repo / "dsh" / f"eu4-{plugin}-plugin":
                raise ValueError(f"unexpected EU4 {plugin} package; run dsh/scripts/provision.sh")
        if os.environ.get("DSH_PERMISSION_MODE", "workspace-write") != "workspace-write":
            raise ValueError("native reconstruction requires workspace-write")
        head = state.trusted_git(workspace, "rev-parse", "HEAD").strip()
        branch = state.trusted_git(workspace, "symbolic-ref", "HEAD").strip()
        policy, _ = gfx_revision._policy(workspace, head)
        protect(Path(policy["run_root"]))
        for root in policy.get("evidence_roots", []):
            protect(Path(root if isinstance(root, str) else root["path"]))
        for evidence in policy.get("evidence", {}).values():
            for key in ("path", "package", "expected"):
                if key in evidence:
                    protect(Path(evidence[key]))
        qualified = state.trusted_git(repo, "rev-parse", "--verify", policy["qualified_ref"]).strip()
        state.trusted_git(repo, "merge-base", "--is-ancestor", qualified, head)
        skills = workspace / ".opencode/skills"
        if not (skills / "opengl-metal-reconstruction/SKILL.md").is_file():
            raise ValueError("reconstruction skill is missing from the candidate")
        deadline = time.time() + minutes * 60
        stop_path = marker.with_name(f"stopped-{uuid.uuid4().hex}")
        os.environ.update(DSH_HOME=str(home), EU4_NATIVE_WORKSPACE=str(workspace),
                          EU4_NATIVE_BRANCH=branch, EU4_NATIVE_DEADLINE=str(deadline),
                          EU4_DSH_PYTHON=sys.executable, EU4_DSH_INFRA_ROOT=str(repo),
                          EU4_DSH_SKILL_ROOT=str(skills), EU4_NATIVE_SESSION=str(stop_path),
                          EU4_TEST_PROFILE="offline", EU4_OFFLINE_ONLY="1")
        dump = subprocess.run([*launch, "--dump-config"], check=True, text=True,
                              capture_output=True)
        rows = dict(re.findall(r"(?ms)^- id: ([^\n]+)\n(.*?)(?=^- id: |\Z)", dump.stdout))
        for plugin in ("eu4-goal", "eu4-tools", "goal", "goal-round-driver",
                       "tool-goal", "command-goal", "ui-goal", "skill-filesystem"):
            row = rows.get(plugin, "")
            if not row or re.search(r"(?m)^  disabled: (?!false\s*$)", row):
                raise ValueError(f"{plugin} is unavailable in the composed profile")
        for plugin in ("terminal-controller", "workspace-files", "schedule",
                       "ui-deliverables", "ui-sidebar-terminal"):
            if "  disabled: true\n" not in rows.get(plugin, ""):
                raise ValueError(f"{plugin} must be disabled in the composed profile")
        for plugin, binding in (("eu4-goal", "stopPath: process.env.EU4_NATIVE_SESSION"),
                                ("eu4-tools", "nativeWorkspace: !!js process.env.EU4_NATIVE_WORKSPACE")):
            row = rows[plugin]
            if (f"  name: '@eu4/dsh-{plugin.removeprefix('eu4-')}'" not in row
                    or "infra: !!js process.env.EU4_DSH_INFRA_ROOT" not in row
                    or "python: !!js process.env.EU4_DSH_PYTHON" not in row
                    or binding not in row):
                raise ValueError(f"unexpected {plugin} execution binding")
        register_workspace(home, workspace)
        state.atomic_write(marker, json.dumps({"workspace": str(workspace),
                                                "session": str(stop_path), "deadline": deadline}))
        # Keep the host lock with the DSH process across exec. A stale marker
        # after shutdown requires inspection before admitting another session.
        print(f"Native candidate {head}, qualified baseline {qualified}\n"
              f"Worktree {workspace}, deadline {deadline}\n"
              f"Python {sys.executable}, recovery marker {marker}", flush=True)
        os.set_inheritable(lease.fileno(), True)
        try:
            os.execvp(launch[0], [*launch, "--port", os.environ.get("EU4_DSH_PORT", "0")])
        except OSError:
            marker.unlink()
            raise


def main(workspace: str, minutes: str) -> None:
    try:
        exec_native(Path(workspace), float(minutes))
    except (RuntimeError, ValueError, KeyError, OSError) as exc:
        raise SystemExit(f"run: {exc}") from exc
