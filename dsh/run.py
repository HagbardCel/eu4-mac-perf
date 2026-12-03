"""Launch one bounded native DSH session over a linked candidate worktree.

DSH owns the model, goals, continuation and sessions. This launcher binds one
candidate, approved validator revision, trusted checkout and environment,
qualification storage and absolute deadline, then starts the dedicated profile.
It does not run a second agent runtime.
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
GIT_OPTIONS = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
               "-c", "commit.gpgSign=false"]
REQUIRED = ("eu4", "goal", "goal-round-driver", "tools", "sandbox", "sandbox-policy")
DISABLED = ("schedule", "terminal-controller", "workspace-files", "ui-deliverables",
            "ui-sidebar-terminal")


def run_once(command: list[str], *, env: dict | None = None, cwd: Path = ROOT,
             timeout: float = 60) -> str:
    try:
        completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                                   text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit(f"run: {' '.join(command)} exceeded {timeout}s")
    if completed.returncode:
        raise SystemExit(f"run: {' '.join(command)} failed: {completed.stderr.strip()}")
    return completed.stdout


def git(directory: Path, *arguments: str) -> str:
    return run_once([GIT, "-C", str(directory), *GIT_OPTIONS, *arguments], cwd=directory,
                    env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": ENV.get("HOME", "/tmp")})


def nested(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def protect(path: Path, candidate: Path, roots: set[Path], *, overlap: bool) -> Path:
    resolved = path.expanduser().resolve()
    if resolved == candidate or candidate in resolved.parents:
        raise SystemExit(f"run: trusted location is candidate-controlled: {resolved}")
    if overlap and resolved in candidate.parents:
        raise SystemExit(f"run: candidate is inside a trusted location: {resolved}")
    if any(resolved == root or root in resolved.parents for root in roots):
        raise SystemExit(f"run: trusted location overlaps temporary storage: {resolved}")
    return resolved


def writable_roots() -> set[Path]:
    roots = {Path("/tmp"), Path("/tmp").resolve(), Path(tempfile.gettempdir()).resolve()}
    roots.update(Path(ENV[name]).expanduser().resolve()
                 for name in ("TMPDIR", "TMP", "TEMP") if ENV.get(name))
    return roots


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


def resolve(args) -> dict:
    candidate = Path(args.workspace).expanduser().resolve(strict=True)
    validator = Path(args.validator).expanduser().resolve(strict=True)
    if nested(candidate, validator):
        raise SystemExit("run: candidate and validator must be distinct, non-nested checkouts")
    if not (candidate / ".git").is_file():
        raise SystemExit("run: candidate must be a linked Git worktree")
    git_dir = git(candidate, "rev-parse", "--absolute-git-dir").strip()
    common = Path(git(candidate, "rev-parse", "--git-common-dir").strip())
    common = (common if common.is_absolute() else candidate / common).resolve()
    home = Path(ENV.get("EU4_DSH_HOME", "~/.local/share/eu4-dsh")).expanduser().resolve()
    return {"candidate": candidate, "validator": validator, "git_dir": git_dir,
            "git_common": common, "home": home, "profile": home / "profiles" / PROFILE}


def admit(paths: dict, args) -> dict:
    candidate, validator = paths["candidate"], paths["validator"]
    branch = git(candidate, "symbolic-ref", "--quiet", "HEAD").strip()
    if not branch.startswith("refs/heads/"):
        raise SystemExit("run: candidate must be on a named branch")
    head = git(candidate, "rev-parse", "HEAD").strip()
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
    return {"branch": branch.removeprefix("refs/heads/"), "head": head}


def trusted_setup(paths: dict) -> dict:
    roots = writable_roots()
    candidate = paths["candidate"]
    sys.path.insert(0, str(ROOT))
    from tools.evidence import root
    evidence = root()
    if not evidence.is_dir():
        raise SystemExit(f"run: the evidence root is missing: {evidence}")
    for path, overlap in ((ROOT, True), (paths["validator"], True), (paths["home"], False),
                          (evidence, True), (Path(sys.executable), False),
                          (Path(sys.prefix), False), (paths["git_common"], True)):
        protect(path, candidate, roots, overlap=overlap)
    report_link = evidence / "qualification"
    if report_link.is_symlink():
        raise SystemExit(f"run: qualification report directory is a symlink: {report_link}")
    report_root = protect(report_link, candidate, roots, overlap=True)
    qualification_tmp = protect(paths["home"] / "state/qualification-tmp",
                                candidate, roots, overlap=False)
    qualification_tmp.mkdir(parents=True, exist_ok=True)
    trusted_home = Path(ENV.get("HOME", "/tmp")).resolve()
    if trusted_home == candidate or candidate in trusted_home.parents:
        raise SystemExit(f"run: HOME is candidate-controlled: {trusted_home}")
    entries = []
    for item in ENV.get("PATH", "/usr/bin:/bin").split(os.pathsep):
        if not item:
            continue
        entry = Path(item).expanduser().resolve()
        if entry == candidate or candidate in entry.parents:
            raise SystemExit(f"run: PATH entry is candidate-controlled: {entry}")
        if any(entry == root or root in entry.parents for root in roots):
            raise SystemExit(f"run: PATH entry is in writable temporary storage: {entry}")
        entries.append(str(entry))
    if not entries:
        raise SystemExit("run: PATH has no usable executable directory")
    build = (candidate / ".build").resolve()
    if build != candidate and candidate not in build.parents:
        raise SystemExit("run: candidate .build resolves outside the candidate")
    overrides = {}
    for key in ("EU4_GL_HOST", "EU4_METAL_HOST"):
        if ENV.get(key):
            path = Path(ENV[key]).expanduser().resolve(strict=True)
            if build not in path.parents or not path.is_file():
                raise SystemExit(f"run: {key} must be an executable inside the candidate build")
            overrides[key] = str(path)
    return {"evidence": evidence, "report_root": report_root, "home": trusted_home,
            "qualification_tmp": qualification_tmp, "path": os.pathsep.join(entries),
            "overrides": overrides}


def compose(paths: dict, bindings: dict) -> None:
    profile = paths["profile"]
    if not profile.is_dir():
        raise SystemExit("run: the dedicated profile is absent; run dsh/provision.sh")
    profile.joinpath("cordis.patch.yml").write_bytes(PATCH.read_bytes())
    link = profile / "node_modules/@eu4/dsh"
    if not link.exists() or link.resolve() != PLUGIN:
        raise SystemExit("run: the EU4 plugin is not linked from the trusted checkout")
    if shutil.which("dsh") is None or run_once(["dsh", "--version"]).strip() != DSH:
        raise SystemExit(f"run: install the pinned DSH {DSH}")
    rows = dict(re.findall(r"(?ms)^- id: ([^\n]+)\n(.*?)(?=^- id: |\Z)",
                           run_once(["dsh", "--profile", PROFILE, "--dump-config"],
                                    env=bindings)))
    for name in REQUIRED:
        row = rows.get(name, "")
        if not row or re.search(r"(?m)^  disabled: (?!false\s*$)", row):
            raise SystemExit(f"run: {name} is unavailable in the composed profile")
    for name in DISABLED:
        if "  disabled: true\n" not in rows.get(name, ""):
            raise SystemExit(f"run: {name} must be disabled in the composed profile")
    if "config: !!js JSON.parse(process.env.EU4_DSH_BINDINGS)" not in rows.get("eu4", ""):
        raise SystemExit("run: unexpected EU4 plugin configuration binding")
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
    paths = resolve(args)
    locks = []
    try:
        locks.append(hold_lock(paths["home"] / "state/launcher.lock"))
        locks.append(hold_lock(Path(paths["git_dir"]) / "eu4-dsh.lock"))
        identity = admit(paths, args)
        trusted = trusted_setup(paths)
        deadline = time.time() + args.minutes * 60
        stop = paths["home"] / "state" / f"stopped-{uuid.uuid4().hex}"
        session = {
            "python": sys.executable, "infra": str(ROOT),
            "validator": str(paths["validator"]), "validatorCommit": args.validator_commit,
            "evidenceRoot": str(trusted["evidence"]),
            "qualifierEnvironment": {
                "PATH": trusted["path"], "HOME": str(trusted["home"]),
                "TMPDIR": str(trusted["qualification_tmp"]), "LC_ALL": "C",
            },
            "native": {
                "workspace": str(paths["candidate"]), "branch": identity["branch"],
                "gitDir": paths["git_dir"], "head": identity["head"],
                "deadline": str(deadline), "stopPath": str(stop),
            },
        }
        environment = {
            **ENV, "DSH_HOME": str(paths["home"]),
            "DSH_PERMISSION_MODE": "workspace-write",
            "EU4_DSH_BINDINGS": json.dumps(session),
            "EU4_EVIDENCE_ROOT": str(trusted["evidence"]),
            **trusted["overrides"],
        }
        if subprocess.run([session["python"], "-E", "-s", "-c", "import numpy"],
                          capture_output=True).returncode:
            raise SystemExit(f"run: {session['python']} cannot import numpy; launch with python3.14")
        compose(paths, environment)
        register_workspace(paths["home"], paths["candidate"])
        print(f"Native candidate {identity['head']} on {identity['branch']}\n"
              f"Worktree {paths['candidate']}\n"
              f"Validator {paths['validator']} at {args.validator_commit}\n"
              f"Python {session['python']}, evidence {trusted['evidence']}\n"
              f"Deadline {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(deadline))}, "
              f"stop marker {stop}", flush=True)
        os.execvpe("dsh", ["dsh", "--profile", PROFILE, "--port", str(args.port)], environment)
        return 0
    except SystemExit:
        for descriptor in locks:
            os.close(descriptor)
        raise


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
