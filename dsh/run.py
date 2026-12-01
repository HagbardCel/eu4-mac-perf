"""Launch one bounded native DSH session over a linked candidate worktree.

DSH owns the model, goals, continuation and sessions. This launcher binds the
candidate, the approved validator revision, the trusted integration checkout,
the Python interpreter, the evidence root and an absolute deadline before DSH
starts, then starts the dedicated web profile. It does not run a second agent
runtime.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent
DSH = "0.2.2-rc.5"
PROFILE = "eu4"
PATCH = ROOT / "dsh/profile/cordis.patch.yml"
PLUGIN = ROOT / "dsh/plugin"
SHA = re.compile(r"[0-9a-f]{40}")
REQUIRED = ("eu4", "goal", "goal-round-driver", "tools", "sandbox", "sandbox-policy")
DISABLED = ("schedule", "terminal-controller", "workspace-files", "ui-deliverables",
            "ui-sidebar-terminal")
PRESET = ("tool-goal", "command-goal", "agent-instructions", "tool-bash", "tool-fs")


def git(directory: Path, *arguments: str) -> str:
    completed = subprocess.run([GIT, "-C", str(directory), *arguments],
                               capture_output=True, text=True)
    if completed.returncode:
        raise SystemExit(f"run: git {' '.join(arguments)} failed: {completed.stderr.strip()}")
    return completed.stdout


def run_once(command: list[str], *, cwd: Path, env: dict) -> str:
    completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)
    if completed.returncode:
        raise SystemExit(f"run: {' '.join(command)} failed: {completed.stderr.strip()}")
    return completed.stdout


def nested(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def register_workspace(home: Path, directory: Path) -> None:
    """Select the candidate in the pinned DSH workspace registry."""
    path = home / "storages/workspace.json"
    location = str(directory)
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
    if candidate == validator or nested(candidate, validator):
        raise SystemExit("run: candidate and validator must be distinct, non-nested checkouts")
    if not candidate.is_dir() or not validator.is_dir():
        raise SystemExit("run: candidate and validator must be directories")
    if not (candidate / ".git").is_file():
        raise SystemExit("run: candidate must be a linked Git worktree")
    branch = git(candidate, "symbolic-ref", "--quiet", "HEAD").strip()
    if not branch.startswith("refs/heads/"):
        raise SystemExit("run: candidate must be on a named branch")
    short = branch.removeprefix("refs/heads/")
    head = git(candidate, "rev-parse", "HEAD").strip()
    git_dir = git(candidate, "rev-parse", "--absolute-git-dir").strip()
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
    return {"candidate": candidate, "validator": validator, "branch": short,
            "head": head, "git_dir": git_dir}


def trusted_paths(bindings: dict) -> dict:
    home = Path(os.environ.get("EU4_DSH_HOME", "~/.local/share/eu4-dsh")).expanduser().resolve()
    profile = home / "profiles" / PROFILE
    if bindings["candidate"] in ROOT.parents:
        raise SystemExit("run: the candidate must not contain the trusted integration checkout")
    for name, path in (("candidate", bindings["candidate"]),
                       ("validator", bindings["validator"])):
        if nested(home, path) or path in home.parents:
            raise SystemExit(f"run: the dedicated DSH home overlaps the {name}")
    if not profile.is_dir():
        raise SystemExit("run: the dedicated profile is absent; run dsh/provision.sh")
    if (profile / "cordis.patch.yml").read_bytes() != PATCH.read_bytes():
        raise SystemExit("run: the profile differs from the tracked overlay; run dsh/provision.sh")
    link = profile / "node_modules/@eu4/dsh"
    if not link.exists() or link.resolve() != PLUGIN:
        raise SystemExit("run: the EU4 plugin is not linked from the trusted checkout")
    if shutil.which("dsh") is None:
        raise SystemExit("run: dsh is not installed")
    version = subprocess.check_output(["dsh", "--version"], text=True).strip()
    if version != DSH:
        raise SystemExit(f"run: install the pinned DSH {DSH}, found {version}")
    return {"home": home, "profile": profile}


def evidence_root(python: str) -> Path:
    environment = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                   "HOME": os.environ.get("HOME", "/tmp")}
    if "EU4_EVIDENCE_ROOT" in os.environ:
        environment["EU4_EVIDENCE_ROOT"] = os.environ["EU4_EVIDENCE_ROOT"]
    output = run_once([python, "-E", "-s", "-c",
                       "from tools.evidence import root; print(root())"],
                      cwd=ROOT, env=environment).strip()
    return Path(output).resolve(strict=True)


def composed_profile(environment: dict) -> str:
    completed = subprocess.run(["dsh", "--profile", PROFILE, "--dump-config"],
                               env=environment, capture_output=True, text=True)
    if completed.returncode:
        raise SystemExit(f"run: the composed profile does not load: {completed.stderr.strip()}")
    return completed.stdout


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
                    "validator: !!js process.env.EU4_NATIVE_VALIDATOR",
                    "validatorCommit: !!js process.env.EU4_NATIVE_VALIDATOR_COMMIT",
                    "workspace: process.env.EU4_NATIVE_WORKSPACE",
                    "branch: process.env.EU4_NATIVE_BRANCH",
                    "gitDir: process.env.EU4_NATIVE_GIT_DIR",
                    "deadline: process.env.EU4_NATIVE_DEADLINE",
                    "stopPath: process.env.EU4_NATIVE_STOP"):
        if binding not in eu4:
            raise SystemExit(f"run: unexpected EU4 plugin binding; missing {binding!r}")
    if "policy: never" not in rows.get("approval", ""):
        raise SystemExit("run: the bounded profile must not wait for interactive approval")
    if "defaultPreset: autonomous" not in rows.get("permission", ""):
        raise SystemExit("run: the bounded permission preset is not configured")
    preset = rows.get("preset-standard", "")
    for name in PRESET:
        if name not in preset:
            raise SystemExit(f"run: the standard preset is missing {name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch one bounded EU4 native DSH session.")
    parser.add_argument("--workspace", required=True, help="linked candidate worktree")
    parser.add_argument("--validator", required=True, help="separate trusted validator checkout")
    parser.add_argument("--validator-commit", required=True, help="approved full validator SHA")
    parser.add_argument("--minutes", type=int, default=120, help="1..120, default 120")
    parser.add_argument("--port", type=int, default=0, help="web port; 0 selects dynamically")
    args = parser.parse_args(argv)
    if not 1 <= args.minutes <= 120:
        raise SystemExit("run: --minutes must be between 1 and 120")
    if not 0 <= args.port <= 65535:
        raise SystemExit("run: --port must be between 0 and 65535")
    global GIT
    GIT = shutil.which("git")
    if GIT is None:
        raise SystemExit("run: git is not installed")
    bindings = bound(args)
    paths = trusted_paths(bindings)
    python = sys.executable
    if subprocess.run([python, "-c", "import numpy"], capture_output=True).returncode:
        raise SystemExit(f"run: {python} cannot import numpy; launch with python3.14")
    evidence = evidence_root(python)
    if nested(evidence, bindings["candidate"]):
        raise SystemExit("run: candidate and the evidence root must not overlap")
    if nested(evidence, bindings["validator"]):
        raise SystemExit("run: validator and the evidence root must not overlap")
    deadline = time.time() + args.minutes * 60
    stop = paths["home"] / "state" / f"stopped-{uuid.uuid4().hex}"
    stop.parent.mkdir(parents=True, exist_ok=True)
    environment = {
        **os.environ,
        "DSH_HOME": str(paths["home"]),
        "DSH_PERMISSION_MODE": "workspace-write",
        "EU4_DSH_PYTHON": python,
        "EU4_DSH_INFRA_ROOT": str(ROOT),
        "EU4_EVIDENCE_ROOT": str(evidence),
        "EU4_NATIVE_WORKSPACE": str(bindings["candidate"]),
        "EU4_NATIVE_BRANCH": bindings["branch"],
        "EU4_NATIVE_GIT_DIR": bindings["git_dir"],
        "EU4_NATIVE_DEADLINE": str(deadline),
        "EU4_NATIVE_STOP": str(stop),
        "EU4_NATIVE_VALIDATOR": str(bindings["validator"]),
        "EU4_NATIVE_VALIDATOR_COMMIT": args.validator_commit,
    }
    verify_profile(composed_profile(environment))
    register_workspace(paths["home"], bindings["candidate"])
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
