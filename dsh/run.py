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
import sys
import tempfile
import time
import uuid
from unicodedata import normalize

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "docs/knowledge/target.json"
DSH, PROFILE, GIT = "0.2.2-rc.5", "eu4", "/usr/bin/git"
PATCH, PLUGIN = ROOT / "dsh/profile/cordis.patch.yml", ROOT / "dsh/plugin"
SHA, ENV = re.compile(r"[0-9a-f]{40}"), os.environ
GIT_OPTIONS = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
               "-c", "commit.gpgSign=false"]
REQUIRED = ("eu4", "goal", "goal-round-driver", "tools", "sandbox", "sandbox-policy")
DISABLED = ("schedule", "terminal-controller", "workspace-files", "ui-deliverables",
            "ui-sidebar-terminal")
CEILING = 51740
GOAL = ("/goal Drive the autonomous native Metal migration of authentic EU4 defined in AGENTS.md "
        "within the authorized session envelope. Resume from the current repository state. Continue "
        "autonomously until the envelope is exhausted, a genuine blocker prevents further meaningful "
        "authorized progress, or the mission is achieved.")

sys.path.insert(0, str(ROOT))
from tools import process as bounded_run  # noqa: E402
from tools.evidence import root as evidence_root, sha256_file  # noqa: E402


def run_once(command: list[str], *, env: dict | None = None, cwd: Path = ROOT,
             timeout: float = 60) -> str:
    try:
        completed = bounded_run.run(command, cwd=cwd, env=env, timeout=timeout)
    except TimeoutError:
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
    roots = {Path("/tmp").resolve(), Path(tempfile.gettempdir()).resolve()}
    roots.update(Path(ENV[name]).expanduser().resolve()
                 for name in ("TMPDIR", "TMP", "TEMP") if ENV.get(name))
    return roots


def research_corpus(evidence: Path) -> Path:
    configured = ENV.get("EU4_RESEARCH_CORPUS")
    if configured is None:
        return (evidence / "original" / "static-research").resolve()
    path = Path(configured).expanduser()
    if not path.is_absolute():
        raise SystemExit("run: EU4_RESEARCH_CORPUS must be an absolute path")
    path = path.resolve()
    if not path.is_dir():
        raise SystemExit(f"run: the configured research corpus is missing: {path}")
    return path


def launch_record(stop: Path) -> Path:
    """Sanitized launch facts beside the unique stop marker in the dedicated home."""
    return stop.with_name(f"launch-{stop.name.removeprefix('stopped-')}.json")


def write_json(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    temporary.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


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
    write_json(path, record)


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
    evidence = evidence_root()
    if not evidence.is_dir():
        raise SystemExit(f"run: the evidence root is missing: {evidence}")
    corpus = research_corpus(evidence)
    return {"candidate": candidate, "validator": validator, "git_dir": git_dir,
            "git_common": common, "home": home, "profile": home / "profiles" / PROFILE,
            "evidence": evidence, "research_corpus": corpus}


def validate(paths: dict) -> dict:
    roots = writable_roots()
    candidate = paths["candidate"]
    protected = ((ROOT, True), (paths["validator"], True), (paths["home"], False),
                 (paths["profile"], False), (Path(paths["git_dir"]), False),
                 (paths["git_common"], True), (paths["evidence"], True),
                 (paths["research_corpus"], True),
                 (Path(sys.executable), False), (Path(sys.prefix), False),
                 (paths["home"] / "state/launcher.lock", False),
                 (Path(paths["git_dir"]) / "eu4-dsh.lock", False))
    for path, overlap in protected:
        protect(path, candidate, roots, overlap=overlap)
    report_link = paths["evidence"] / "qualification"
    if report_link.is_symlink():
        raise SystemExit(f"run: qualification report directory is a symlink: {report_link}")
    protect(report_link, candidate, roots, overlap=True)
    research = paths["evidence"] / "research"
    if research.is_symlink() or not research.is_dir():
        raise SystemExit(f"run: retained research destination is not a directory: {research}")
    protect(research, candidate, roots, overlap=False)
    qualification_tmp = protect(paths["home"] / "state/qualification-tmp",
                                candidate, roots, overlap=False)
    trusted_home = protect(Path(ENV.get("HOME", "/tmp")), candidate, roots, overlap=False)
    entries = []
    for item in ENV.get("PATH", "/usr/bin:/bin").split(os.pathsep):
        if not item:
            continue
        entries.append(str(protect(Path(item), candidate, roots, overlap=False)))
    if not entries:
        raise SystemExit("run: PATH has no usable executable directory")
    path = os.pathsep.join(entries)
    resolved = shutil.which("dsh", path=path)
    if resolved is None:
        raise SystemExit("run: dsh is not installed in the validated PATH")
    dsh = protect(Path(resolved), candidate, roots, overlap=False)
    build = (candidate / ".build").resolve()
    if candidate not in build.parents:
        raise SystemExit("run: candidate .build must resolve strictly inside the candidate")
    return {"qualification_tmp": qualification_tmp, "home": trusted_home,
            "path": path, "dsh": dsh}


def admit(paths: dict, args) -> dict:
    candidate, validator = paths["candidate"], paths["validator"]
    if git(candidate, "rev-parse", "--absolute-git-dir").strip() != paths["git_dir"]:
        raise SystemExit("run: candidate Git metadata changed during admission")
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


def compose(paths: dict, environment: dict) -> None:
    profile = paths["profile"]
    if not profile.is_dir():
        raise SystemExit("run: the dedicated profile is absent; run dsh/provision.sh")
    profile.joinpath("cordis.patch.yml").write_bytes(PATCH.read_bytes())
    link = profile / "node_modules/@eu4/dsh"
    if not link.exists() or link.resolve() != PLUGIN:
        raise SystemExit("run: the EU4 plugin is not linked from the trusted checkout")
    if run_once([str(paths["dsh"]), "--version"], env=environment).strip() != DSH:
        raise SystemExit(f"run: install the pinned DSH {DSH}")
    rows = dict(re.findall(r"(?ms)^- id: ([^\n]+)\n(.*?)(?=^- id: |\Z)",
                           run_once([str(paths["dsh"]), "--profile", PROFILE,
                                     "--dump-config"], env=environment)))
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


def same_artifact(first: str, second: str) -> bool:
    if normalize("NFC", first).casefold() == normalize("NFC", second).casefold(): return True
    try: return os.path.exists(first) and os.path.exists(second) and os.path.samefile(first, second)
    except OSError: return False


def candidate_output(paths: dict, relative: Path, flag: str) -> dict:
    """One candidate-relative executable output admitted strictly inside .build."""
    if relative.is_absolute() or ".." in relative.parts:
        raise SystemExit(f"run: {flag} must be a candidate-relative path")
    build = (paths["candidate"] / ".build").resolve()
    artifact = (paths["candidate"] / relative).resolve()
    if build not in artifact.parents:
        raise SystemExit(f"run: {flag} must resolve strictly inside the candidate .build")
    return {"path": str(artifact), "root": str(build), "workspace": str(paths["candidate"])}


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
    parser.add_argument("--live-exe", help="operator-authorized original executable")
    parser.add_argument("--live-placement-lib", help="approved placement library")
    parser.add_argument("--live-isolate-lib", help="approved isolation library")
    parser.add_argument("--live-window-probe", help="operator-built placement probe")
    parser.add_argument("--live-timeout", type=float, default=120)
    parser.add_argument("--live-capture-lib", type=Path, help="approved original rendering interposer")
    parser.add_argument("--live-capture-mode", choices=("gl", "metal-live"), default="gl",
                        help="operator-authorized rendering acquisition mode (default: gl)")
    parser.add_argument("--live-candidate-metal", type=Path,
                        help="candidate-relative authorized Metal output for evolving artifacts")
    parser.add_argument("--live-candidate-gl", type=Path,
                        help="candidate-relative authorized reconstructed-GL output")
    parser.add_argument("--live-display-procedure", type=Path, help="pinned operator procedure checkout")
    args = parser.parse_args(argv)
    if not 1 <= args.minutes <= 120 or not 0 <= args.port <= 65535:
        raise SystemExit("run: --minutes must be 1..120 and --port 0..65535")
    paths = resolve(args)
    trusted = validate(paths)
    paths["dsh"] = trusted["dsh"]
    _locks = [hold_lock(paths["home"] / "state/launcher.lock"),
              hold_lock(Path(paths["git_dir"]) / "eu4-dsh.lock")]
    identity = admit(paths, args)
    trusted["qualification_tmp"].mkdir(parents=True, exist_ok=True)
    python = sys.executable
    run_once([python, "-E", "-s", "-c", "import numpy"], timeout=30)
    deadline = time.time() + args.minutes * 60
    stop = paths["home"] / "state" / f"stopped-{uuid.uuid4().hex}"
    live = None
    live_required = ("--live-exe", "--live-placement-lib", "--live-isolate-lib",
                     "--live-window-probe", "--live-capture-lib", "--live-display-procedure")
    live_requested = (any(getattr(args, flag[2:].replace("-", "_")) for flag in live_required)
                      or args.live_capture_mode != "gl" or args.live_timeout != 120
                      or args.live_candidate_metal is not None or args.live_candidate_gl is not None)
    if live_requested:
        missing = [flag for flag in live_required
                   if not getattr(args, flag[2:].replace("-", "_"))]
        if missing:
            raise SystemExit("run: live bindings require " + ", ".join(missing))
        if not 15 <= args.live_timeout <= 120:
            raise SystemExit("run: --live-timeout must be 15..120 seconds")
        if args.live_capture_mode == "metal-live" and args.live_candidate_metal is not None:
            raise SystemExit("run: --live-candidate-metal cannot be combined with the fixed Metal mode")
        if args.live_capture_mode == "metal-live" and args.live_candidate_gl is not None:
            raise SystemExit("run: --live-candidate-gl requires the original GL observer binding, "
                             "not the fixed Metal capture mode")
        executable = Path(args.live_exe).expanduser().resolve()
        try:
            executable_digest = sha256_file(executable)
        except OSError:
            executable_digest = None
        if executable_digest != json.loads(TARGET.read_text())["sha256"]:
            raise SystemExit("run: --live-exe is not the pinned original executable")
        procedure = protect(args.live_display_procedure, paths["candidate"], writable_roots(), overlap=True)
        if (git(procedure, "rev-parse", "HEAD").strip() != "23e8b99c79231fe5b9de7844d152edcbfd51bc9a"
                or git(procedure, "status", "--porcelain", "--untracked-files=all").strip()):
            raise SystemExit("run: live display procedure must be the clean pinned revision")
        bound = {key: protect(Path(value), paths["candidate"], writable_roots(), overlap=False)
                 for key, value in dict(exe=executable, library=args.live_capture_lib,
                     placement=args.live_placement_lib, isolate=args.live_isolate_lib,
                     window_probe=args.live_window_probe).items()}
        capture = dict(procedure=str(procedure), deadline=deadline, limit=args.live_timeout,
                       workspace=str(paths["candidate"]),
                       files={key: [str(path), sha256_file(path)] for key, path in bound.items()},
                       mode=args.live_capture_mode)
        if args.live_candidate_metal is not None:
            capture.pop("mode")
            capture.update(modes=["gl", "metal-live"],
                           candidate=candidate_output(paths, args.live_candidate_metal,
                                                      "--live-candidate-metal"))
        candidate_gl = (candidate_output(paths, args.live_candidate_gl, "--live-candidate-gl")
                        if args.live_candidate_gl is not None else None)
        if candidate_gl is not None:
            if "candidate" in capture and same_artifact(capture["candidate"]["path"], candidate_gl["path"]):
                raise SystemExit("run: --live-candidate-gl and --live-candidate-metal must be distinct")
            modes = capture.get("modes") or [capture["mode"]]
            capture["modes"] = list(dict.fromkeys([*modes, "gl-live"]))
            capture.pop("mode", None)
        live = {"capture": capture, **({} if candidate_gl is None else {"candidateGl": candidate_gl})}
    session = {
        "python": python, "infra": str(ROOT), "live": live,
        "validator": str(paths["validator"]), "validatorCommit": args.validator_commit,
        "evidenceRoot": str(paths["evidence"]),
        "qualifierEnvironment": {"PATH": trusted["path"], "HOME": str(trusted["home"]), "TMPDIR": str(trusted["qualification_tmp"]), "LC_ALL": "C"},
        "native": {"workspace": str(paths["candidate"]), "branch": identity["branch"],
                   "gitDir": paths["git_dir"], "head": identity["head"],
                   "deadline": str(deadline), "stopPath": str(stop)},
    }
    environment = {**ENV, "PATH": trusted["path"], "DSH_HOME": str(paths["home"]),
                   "DSH_PERMISSION_MODE": "workspace-write",
                   "EU4_DSH_BINDINGS": json.dumps(session),
                   "EU4_EVIDENCE_ROOT": str(paths["evidence"]),
                   "EU4_RESEARCH_CORPUS": str(paths["research_corpus"])}
    compose(paths, environment)
    register_workspace(paths["home"], paths["candidate"])
    utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(deadline))
    expired = time.time() >= deadline
    record = {
        "candidate": {"path": str(paths["candidate"]), "branch": identity["branch"], "head": identity["head"]},
        "validator": {"path": str(paths["validator"]), "commit": args.validator_commit},
        "envelope": {"minutes": args.minutes, "deadline": utc, "live": live is not None, "ceiling": CEILING},
        "locations": {"evidence": str(paths["evidence"]), "home": str(paths["home"]), "sessions": str(paths["home"] / "sessions")},
        "disposition": "expired" if expired else "awaiting_submission",
    }
    write_json(launch_record(stop), {"id": stop.name.removeprefix("stopped-"), **record})
    summary = (
        f"Candidate {record['candidate']['path']} on {record['candidate']['branch']} at {record['candidate']['head']}\n"
        f"Validator {record['validator']['path']} at {record['validator']['commit']}\n"
        f"Envelope {record['envelope']['minutes']} minutes, deadline {record['envelope']['deadline']}, "
        f"{'live-enabled' if record['envelope']['live'] else 'offline-only'}, "
        f"{record['envelope']['ceiling']:,} LOC permanent ceiling including tests\n"
        f"Locations evidence {record['locations']['evidence']}, DSH_HOME {record['locations']['home']}, sessions {record['locations']['sessions']}")
    if expired:
        print(f"{summary}\nWindow expired before launch; no fresh goal is offered.", flush=True)
        raise SystemExit("run: the authorized session window has expired")
    print(f"{summary}\nOperator open the URL reported by DSH, start a fresh session in "
          f"workspace {paths['candidate'].name} ({paths['candidate']}), and submit once:"
          f"\n{GOAL}", flush=True)
    os.execvpe(str(paths["dsh"]), [str(paths["dsh"]), "--profile", PROFILE,
                                  "--port", str(args.port)], environment)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
