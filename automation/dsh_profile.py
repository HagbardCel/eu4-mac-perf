"""Resolve and verify the packages actually linked into a DSH profile.

`preflight.sh` previously hashed the tracked source ``package.json`` while the
profile could link ``@eu4/dsh-goal`` or ``@eu4/dsh-tools`` from a different
checkout. Preflight must validate what DSH will execute, so this module resolves
the package through the profile's own ``node_modules`` and checks both package
identity and the canonical checkout destination.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path


class ProfileError(RuntimeError):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(kind if not detail else f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def package_json_path(profile_dir: Path | str, name: str) -> Path:
    """The package.json that Node resolves for ``name`` in this profile."""
    return Path(profile_dir) / "node_modules" / name / "package.json"


def resolve_installed_package(profile_dir: Path | str, name: str) -> dict:
    """Read the installed package manifest and its canonical package root."""
    path = package_json_path(profile_dir, name)
    if not path.is_file():
        raise ProfileError(
            "not_installed",
            f"{name} is not installed in {profile_dir}; run dsh/scripts/provision.sh --init",
        )
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProfileError("manifest", f"{path}: {exc}") from exc
    root = path.parent.resolve()
    return {
        "name": manifest.get("name"),
        "package_json": str(path),
        "root": str(root),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def link_matches(link: Path | str, expected: Path | str) -> bool:
    """True when ``link`` resolves to the canonical ``expected`` package root."""
    try:
        return Path(link).resolve() == Path(expected).resolve()
    except OSError:
        return False


def verify_local_plugin(plugin_id: str, spec: dict, profile_dir: Path | str,
                        infra: Path | str) -> list[str]:
    """Return the problems with one tracked local plugin link.

    ``spec`` is one ``required_plugins`` entry. Its ``package_json`` is the
    repository-relative expected manifest; the installed package is resolved
    from the profile, not from that source path.
    """
    relative = spec.get("package_json")
    if not relative:
        return []
    expected = Path(infra) / relative
    expected_root = expected.parent.resolve()
    try:
        installed = resolve_installed_package(profile_dir, spec["name"])
    except ProfileError as exc:
        return [str(exc)]

    problems: list[str] = []
    if installed["name"] != spec["name"]:
        problems.append(
            f"{plugin_id} installed manifest names {installed['name']!r}, "
            f"expected {spec['name']!r}"
        )
    expected_digest = spec.get("package_json_sha256")
    if not expected_digest:
        problems.append(f"{plugin_id} has no package_json_sha256 pin")
    elif installed["sha256"] != expected_digest:
        problems.append(
            f"{plugin_id} installed package.json sha256 {installed['sha256']} "
            f"!= pinned {expected_digest}"
        )
    if Path(installed["root"]) != expected_root:
        problems.append(
            f"{plugin_id} is linked from {installed['root']}, but this checkout "
            f"provides {expected_root}; run dsh/scripts/provision.sh --init or "
            f"relink with dsh plugin --profile <profile> add link:{expected_root}"
        )
    return problems


def register_workspace(home: Path, directory: Path, *, strict: bool = True) -> None:
    """Select the worktree in the pinned DSH workspace registry."""
    import datetime
    import uuid

    from automation.state import atomic_write

    path = home / "storages/workspace.json"
    location = str(directory.resolve())
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if not strict:
            return
        record = {"unit": {"name": "workspace", "version": 2}, "global": {}, "tables": {}}
    except (OSError, ValueError):
        if strict:
            raise
        return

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


def exec_native(workspace: Path, state_path: Path | None, minutes: float, argv: list[str]) -> None:
    """Lease the linked worktree for one native DSH host process."""
    import math
    import subprocess
    import sys
    import tempfile
    import uuid

    from automation import campaign_guard, gfx_revision, state

    repo = gfx_revision.ROOT
    workspace = workspace.resolve(strict=True)
    common = state.git_common_dir(repo)
    if not math.isfinite(minutes) or not 0 < minutes <= 120:
        raise ProfileError("deadline", "minutes must be positive and at most 120")
    # Seatbelt's standard temp write grants also apply outside the worktree.
    dsh_temp = os.environ.get("TMPDIR") or os.environ.get("TMP") or os.environ.get("TEMP") or "/tmp"
    temp_roots = {Path(path).resolve() for path in ("/tmp", dsh_temp, tempfile.gettempdir())}

    def protect(path: Path) -> Path:
        path = state.outside_workspace(path, workspace)
        if any(path.is_relative_to(root) or root.is_relative_to(path) for root in temp_roots):
            raise ProfileError("unprotected_path", str(path))
        return path

    home = protect(Path(os.environ["DSH_HOME"]))
    state_path = protect(state_path or home / "native-windows" / f"{uuid.uuid4().hex}.json")
    for path in (repo, common, state_path, campaign_guard._marker_path(),
                 Path(sys.executable), Path(sys.prefix),
                 Path(os.environ[gfx_revision.POLICY])):
        protect(path)
    runtime = json.loads((repo / "dsh/runtime.json").read_text())
    version = subprocess.check_output([argv[0], "--version"], text=True).strip()
    if version != runtime["dsh"]["version"]:
        raise ProfileError("version-pin", f"pinned DSH {runtime['dsh']['version']}, found {version}")
    pins = runtime["required_plugins"]
    profile = home / "profiles/eu4-web"
    dump = subprocess.run([*argv[:5], "--dump-config"], text=True, capture_output=True, check=True)
    rows = {}
    for section in re.split(r"(?m)^- id: +", dump.stdout)[1:]:
        name, _, row = section.partition("\n")
        rows[name.strip()] = row
    bindings = {
        "eu4-goal": ('python: !!js process.env.EU4_DSH_PYTHON ?? ""', "native: !!js |-"),
        "eu4-tools": ("python: !!js process.env.EU4_DSH_PYTHON ?? ''",
                      "infra: !!js process.env.EU4_DSH_INFRA_ROOT ?? process.cwd()",
                      "nativeWorkspace: !!js process.env.EU4_NATIVE_WORKSPACE ?? ''"),
    }
    for name, required in bindings.items():
        row = rows.get(name, "")
        disabled = re.search(r"(?m)^  disabled:[ \t]*(.*)$", row)
        package = re.search(r"(?m)^  name:[ \t]*(.*)$", row)
        enabled_value = "!!js Boolean(!process.env.EU4_NATIVE_WORKSPACE)" if name == "eu4-goal" else "false"
        if ("patch: entry" in dump.stderr or any(f"    {binding}" not in row.splitlines()
                                                for binding in required)
                or not package or package[1].strip("'\"") != pins[name]["name"]
                or (disabled and disabled[1].strip() not in ("false", enabled_value))):
            raise ProfileError("profile", f"{name} is unavailable in the composed native profile")
    for plugin in ("eu4-goal", "eu4-tools"):
        problems = verify_local_plugin(plugin, pins[plugin], profile, repo)
        if problems:
            raise ProfileError("profile", "; ".join(problems))
    if os.environ.get("DSH_PERMISSION_MODE", "workspace-write") != "workspace-write":
        raise ProfileError("permissions", "native reconstruction requires workspace-write")
    with state.campaign_lock(common / "eu4-native.lock") as lease:
        head = state.trusted_git(workspace, "rev-parse", "HEAD").strip()
        branch = state.trusted_git(workspace, "symbolic-ref", "HEAD").strip()
        policy, _digest = gfx_revision._policy(workspace, head)
        protect(Path(policy["run_root"]))
        for root in policy.get("evidence_roots", []):
            protect(Path(root if isinstance(root, str) else root["path"]))
        for evidence in policy.get("evidence", {}).values():
            for name in ("path", "package", "expected"):
                if name in evidence:
                    protect(Path(evidence[name]))
        qualified = state.trusted_git(repo, "rev-parse", "--verify", policy["qualified_ref"]).strip()
        state.trusted_git(repo, "merge-base", "--is-ancestor", qualified, head)
        guard = campaign_guard.Guard(state_path)
        # Host restart requires worker recovery before the workspace is re-admitted.
        if state_path.exists():
            raise ProfileError("recovery_required", "existing native window cannot be restarted automatically")
        record = guard.init(worktree=str(workspace), deadline_seconds=minutes * 60)
        os.environ.update(EU4_NATIVE_WORKSPACE=str(workspace), EU4_NATIVE_BRANCH=branch,
                          EU4_NATIVE_DEADLINE=str(record["deadline_epoch"]),
                          EU4_DSH_INFRA_ROOT=str(repo),
                          EU4_CAMPAIGN_STATE=str(state_path), EU4_TEST_PROFILE="offline",
                          EU4_OFFLINE_ONLY="1")
        try:
            register_workspace(home, workspace)
            print(f"Native reconstruction at {head}, qualified baseline {qualified}; "
                  f"deadline {record['deadline_epoch']}\n"
                  f"Workspace: {workspace}\n"
                  f"Session state: {state_path}\n"
                  f"Qualified ref: {policy['qualified_ref']}", flush=True)
            os.set_inheritable(lease.fileno(), True)
            os.execvp(argv[0], argv)
        finally:
            guard.deactivate()
