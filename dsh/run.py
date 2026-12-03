"""Launch one bounded native DSH session over a linked candidate worktree.

DSH owns the model, goals, continuation and sessions. This launcher binds the
candidate, approved validator revision, trusted integration checkout, Python
interpreter, evidence root and absolute deadline, then starts the dedicated
profile. It does not run a second agent runtime.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent
DSH, PROFILE, GIT = "0.2.2-rc.5", "eu4", "/usr/bin/git"
PATCH, PLUGIN = ROOT / "dsh/profile/cordis.patch.yml", ROOT / "dsh/plugin"
SHA, ENV = re.compile(r"[0-9a-f]{40}"), os.environ
REQUIRED = ("eu4", "goal", "goal-round-driver", "tools", "sandbox", "sandbox-policy")
DISABLED = ("schedule", "terminal-controller", "workspace-files", "ui-deliverables",
            "ui-sidebar-terminal")


def run_once(command: list[str], *, env: dict | None = None, cwd: Path = ROOT) -> str:
    completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)
    if completed.returncode:
        raise SystemExit(f"run: {' '.join(command)} failed: {completed.stderr.strip()}")
    return completed.stdout


def git(directory: Path, *arguments: str) -> str:
    return run_once([GIT, "-C", str(directory), *arguments], cwd=directory,
                    env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": ENV.get("HOME", "/tmp")})


def nested(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def protect(path: Path, candidate: Path, roots: set[Path], *, overlap: bool) -> Path:
    resolved = path.expanduser().resolve()
    if resolved == candidate or candidate in resolved.parents:
        raise SystemExit(f"run: trusted location is candidate-controlled: {resolved}")
    if overlap and resolved in candidate.parents:
        raise SystemExit(f"run: candidate is inside a trusted location: {resolved}")
    if any(resolved == root or root in resolved.parents or resolved in root.parents
           for root in roots):
        raise SystemExit(f"run: trusted location overlaps temporary storage: {resolved}")
    return resolved


def register_workspace(home: Path, directory: Path) -> None:
    """Select the candidate in the pinned DSH workspace registry."""
    path, location = home / "storages/workspace.json", str(directory)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        record = {"unit": {"name": "workspace", "version": 2}, "global": {}, "tables": {}}
    workspaces = record.setdefault("tables", {}).setdefault("workspaces", {})
    settings = record.setdefault("global", {})
    ids = settings.setdefault("workspaceIds", [])
    workspace_id = next((key for key, value in workspaces.items()
                         if os.path.realpath(value["path"]) == location), None)
    if workspace_id is None:
        workspace_id = str(uuid.uuid4())
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        workspaces[workspace_id] = {"path": location, "title": Path(location).name,
                                    "sessionIds": [], "createdAt": now, "updatedAt": now}
    if workspace_id not in ids:
        ids.append(workspace_id)
    settings.update(initialized=True, defaultWorkspaceId=workspace_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def bound(args) -> dict:
    candidate = Path(args.workspace).expanduser().resolve(strict=True)
    validator = Path(args.validator).expanduser().resolve(strict=True)
    if nested(candidate, validator):
        raise SystemExit("run: candidate and validator must be distinct, non-nested checkouts")
    if not (candidate / ".git").is_file():
        raise SystemExit("run: candidate must be a linked Git worktree")
    branch = git(candidate, "symbolic-ref", "--quiet", "HEAD").strip()
    if not branch.startswith("refs/heads/"):
        raise SystemExit("run: candidate must be on a named branch")
    head = git(candidate, "rev-parse", "HEAD").strip()
    git_dir = git(candidate, "rev-parse", "--absolute-git-dir").strip()
    common = Path(git(candidate, "rev-parse", "--git-common-dir").strip())
    common = (common if common.is_absolute() else candidate / common).resolve()
    listing = git(candidate, "worktree", "list", "--porcelain").splitlines()
    registered = any(line == f"worktree {candidate}" and index + 2 < len(listing)
                     and listing[index + 2] == f"branch {branch}"
                     for index, line in enumerate(listing))
    if not registered:
        raise SystemExit("run: candidate is not the registered worktree for its branch")
    if git(candidate, "status", "--porcelain").strip():
        raise SystemExit("run: candidate worktree must be clean before a bounded session")
    if not SHA.fullmatch(args.validator_commit):
        raise SystemExit("run: --validator-commit must be a full 40-character SHA")
    if git(validator, "rev-parse", "HEAD").strip() != args.validator_commit:
        raise SystemExit("run: validator HEAD is not the approved validator commit")
    if git(validator, "status", "--porcelain").strip():
        raise SystemExit("run: validator checkout must be clean")
    return {"candidate": candidate, "validator": validator,
            "branch": branch.removeprefix("refs/heads/"), "head": head,
            "git_dir": git_dir, "git_common": common}


def verify_profile(dump: str) -> None:
    rows = dict(re.findall(r"(?ms)^- id: ([^\n]+)\n(.*?)(?=^- id: |\Z)", dump))
    for name in REQUIRED:
        row = rows.get(name, "")
        if not row or re.search(r"(?m)^  disabled: (?!false\s*$)", row):
            raise SystemExit(f"run: {name} is unavailable in the composed profile")
    for name in DISABLED:
        if "  disabled: true\n" not in rows.get(name, ""):
            raise SystemExit(f"run: {name} must be disabled in the composed profile")
    eu4 = rows.get("eu4", "")
    for binding in ("name: '@eu4/dsh'", "python: !!js process.env.EU4_DSH_PYTHON",
                    "infra: !!js process.env.EU4_DSH_INFRA_ROOT",
                    "validatorCommit: !!js process.env.EU4_NATIVE_VALIDATOR_COMMIT",
                    "workspace: process.env.EU4_NATIVE_WORKSPACE",
                    "gitDir: process.env.EU4_NATIVE_GIT_DIR",
                    "head: process.env.EU4_NATIVE_HEAD",
                    "deadline: process.env.EU4_NATIVE_DEADLINE"):
        if binding not in eu4:
            raise SystemExit(f"run: unexpected EU4 plugin binding; missing {binding!r}")
    if "policy: never" not in rows.get("approval", ""):
        raise SystemExit("run: the bounded profile must not wait for interactive approval")
    if "defaultPreset: autonomous" not in rows.get("permission", ""):
        raise SystemExit("run: the bounded permission preset is not configured")


def hold_lock(path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(descriptor)
        raise SystemExit(f"run: another bounded session holds {path}")
    os.set_inheritable(descriptor, True)
    return descriptor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch one bounded EU4 native DSH session.")
    parser.add_argument("--workspace", required=True, help="linked candidate worktree")
    parser.add_argument("--validator", required=True, help="separate trusted validator checkout")
    parser.add_argument("--validator-commit", required=True, help="approved full validator SHA")
    parser.add_argument("--minutes", type=int, default=120, help="1..120, default 120")
    parser.add_argument("--port", type=int, default=0, help="web port; 0 selects dynamically")
    args = parser.parse_args(argv)
    if not 1 <= args.minutes <= 120 or not 0 <= args.port <= 65535:
        raise SystemExit("run: --minutes must be 1..120 and --port 0..65535")
    bindings = bound(args)
    python = sys.executable
    if subprocess.run([python, "-E", "-s", "-c", "import numpy"], capture_output=True).returncode:
        raise SystemExit(f"run: {python} cannot import numpy; launch with python3.14")
    sys.path.insert(0, str(ROOT))
    from tools.evidence import root
    evidence = root()
    if not evidence.is_dir():
        raise SystemExit(f"run: the evidence root is missing: {evidence}")
    home = Path(ENV.get("EU4_DSH_HOME", "~/.local/share/eu4-dsh")).expanduser().resolve()
    profile = home / "profiles" / PROFILE
    roots = {Path("/tmp"), Path(tempfile.gettempdir()).resolve()}
    roots.update(Path(ENV[name]).expanduser().resolve()
                 for name in ("TMPDIR", "TMP", "TEMP") if ENV.get(name))
    for path, overlap in ((ROOT, True), (bindings["validator"], True), (home, False),
                          (evidence, True), (Path(python), False),
                          (Path(sys.prefix), False), (bindings["git_common"], True)):
        protect(path, bindings["candidate"], roots, overlap=overlap)
    if not profile.is_dir():
        raise SystemExit("run: the dedicated profile is absent; run dsh/provision.sh")
    if not (profile / "cordis.patch.yml").read_bytes().startswith(PATCH.read_bytes()):
        raise SystemExit("run: the profile differs from the tracked overlay; run dsh/provision.sh")
    link = profile / "node_modules/@eu4/dsh"
    if not link.exists() or link.resolve() != PLUGIN:
        raise SystemExit("run: the EU4 plugin is not linked from the trusted checkout")
    if shutil.which("dsh") is None or run_once(["dsh", "--version"]).strip() != DSH:
        raise SystemExit(f"run: install the pinned DSH {DSH}")
    entries = [Path(item).resolve() for item in ENV.get("PATH", "/usr/bin:/bin").split(os.pathsep) if item]
    if any(entry == bindings["candidate"] or bindings["candidate"] in entry.parents
           for entry in entries):
        raise SystemExit("run: a PATH entry is candidate-controlled")
    trusted_home = Path(ENV.get("HOME", "/tmp")).resolve()
    trusted_tmp = Path(ENV.get("TMPDIR", tempfile.gettempdir())).resolve()
    for name, path in (("HOME", trusted_home), ("TMPDIR", trusted_tmp)):
        if path == bindings["candidate"] or bindings["candidate"] in path.parents:
            raise SystemExit(f"run: {name} is candidate-controlled: {path}")
    build = (bindings["candidate"] / ".build").resolve()
    for key in ("EU4_GL_HOST", "EU4_METAL_HOST"):
        value = ENV.get(key)
        if value:
            path = Path(value).expanduser().resolve(strict=True)
            if build not in path.parents or not path.is_file():
                raise SystemExit(f"run: {key} must be executable inside the candidate build")
    deadline = time.time() + args.minutes * 60
    stop = home / "state" / f"stopped-{uuid.uuid4().hex}"
    environment = {
        **ENV, "DSH_HOME": str(home), "DSH_PERMISSION_MODE": "workspace-write",
        "EU4_DSH_PYTHON": python, "EU4_DSH_INFRA_ROOT": str(ROOT),
        "EU4_EVIDENCE_ROOT": str(evidence),
        "EU4_QUALIFY_PATH": ENV.get("PATH", "/usr/bin:/bin"),
        "EU4_QUALIFY_HOME": str(trusted_home), "EU4_QUALIFY_TMPDIR": str(trusted_tmp),
        "EU4_NATIVE_WORKSPACE": str(bindings["candidate"]),
        "EU4_NATIVE_BRANCH": bindings["branch"], "EU4_NATIVE_GIT_DIR": bindings["git_dir"],
        "EU4_NATIVE_HEAD": bindings["head"], "EU4_NATIVE_DEADLINE": str(deadline),
        "EU4_NATIVE_STOP": str(stop), "EU4_NATIVE_VALIDATOR": str(bindings["validator"]),
        "EU4_NATIVE_VALIDATOR_COMMIT": args.validator_commit,
    }
    verify_profile(run_once(["dsh", "--profile", PROFILE, "--dump-config"], env=environment))
    locks = []
    try:
        locks.append(hold_lock(home / "state/launcher.lock"))
        locks.append(hold_lock(Path(bindings["git_dir"]) / "eu4-dsh.lock"))
    except SystemExit:
        for descriptor in locks:
            os.close(descriptor)
        raise
    register_workspace(home, bindings["candidate"])
    print(f"Native candidate {bindings['head']} on {bindings['branch']}\n"
          f"Worktree {bindings['candidate']}\n"
          f"Validator {bindings['validator']} at {args.validator_commit}\n"
          f"Python {python}, evidence {evidence}\n"
          f"Deadline {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(deadline))}, "
          f"stop marker {stop}", flush=True)
    os.execvpe("dsh", ["dsh", "--profile", PROFILE, "--port", str(args.port)], environment)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
