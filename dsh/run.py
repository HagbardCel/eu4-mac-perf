"""Launch one bounded native DSH session over a linked candidate worktree.

DSH owns the model, goals, continuation and sessions. This launcher binds one
candidate, approved validator revision, trusted checkout and environment,
qualification storage and absolute deadline, then starts the dedicated profile.
It does not run a second agent runtime.
"""

from __future__ import annotations

import argparse
import ast
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import site
import stat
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
SANDBOX = "/usr/bin/sandbox-exec"
RUNNER_ERROR = "eu4-seatbelt:"
RUNNER_ARGS = ["--ro-bind", "/", "/", "--dev", "/dev", "--unshare-pid",
               "--proc", "/proc", "--die-with-parent"]
# Seatbelt's regex engine needs explicit repetitions for the mkdtemp suffix.
ACQUISITION = r"dsh-(trace|metal|gl|capture)-" + "[a-z0-9_]" * 8
DIAGNOSTICS = ("e3b-consolidated-association", "g2/menu-frame/input")
SHADER_DEPS_DEFAULT = Path("~/.local/share/eu4-shader-deps")
GHIDRA_DEFAULTS = (Path("/opt/homebrew/opt/ghidra/libexec"), Path("~/ghidra_12.2_PUBLIC"))
JAVA_HOME_DEFAULTS = (
    Path("/opt/homebrew/opt/openjdk@25/libexec/openjdk.jdk/Contents/Home"),
    Path("/opt/homebrew/opt/openjdk/libexec/openjdk.jdk/Contents/Home"),
)
HARNESS_DOC_FILES = ("AGENTS.md", "docs/budget.md")
HARNESS_DOC_TREES = ("docs/assessment", "docs/plans")
MIGRATION_INSTRUCTIONS, MAX_INSTRUCTION_BYTES, PRESET = "AGENTS.migration.md", 65536, "standard"
REQUIRED = ("eu4", "goal", "goal-round-driver", "tools", "sandbox", "sandbox-policy",
            "agent-preset-registry", "preset-standard")
DISABLED = ("schedule", "terminal-controller", "workspace-files", "ui-deliverables",
            "deliverable-file-references", "ui-sidebar-terminal", "agent-instructions",
            "agent-team", "tool-agent-team", "ui-agent-team",
            "skill-office", "office-kit", "tool-working-directory",
            "harness-dev-context",
            "preset-ptc", "preset-minimal", "preset-cordis")
PRESET_DISABLED = ("tool-schedule", "skill-filesystem", "tool-skill", "planning",
                   "delegation", "tool-ask-user", "tool-todo", "tool-web",
                   "present", "tool-office", "tool-plugin-manager")
PRESET_PLUGINS = re.compile(
    r"(?ms)^      - id: ([^\n]+)\n(.*?)(?=^      - id: |\Z)")
PRESET_COMPACTION_BASIC = re.compile(
    r"(?ms)^          - id: compaction-basic\n(.*?)(?=^          - id: |\Z)")
PRESET_TOOL_RESULT_PRUNER = re.compile(
    r"(?ms)^          - id: tool-result-pruner\n(.*?)(?=^          - id: |\Z)")
PRESET_INSTRUCTIONS_BLOCK = (
    "        name: '@deepseek-ai/dsh-agent-instructions'\n"
    "        config:\n"
    f"          maxBytes: {MAX_INSTRUCTION_BYTES}\n"
    "          instructionFileCandidates:\n"
    f"            - {MIGRATION_INSTRUCTIONS}\n"
    "          localInstructionFileCandidates: []\n")
COMPACTION_BASIC_BLOCK = (
    "            name: '@deepseek-ai/dsh-compaction-basic'\n"
    "            config:\n"
    "              modelPolicies:\n"
    "                - provider: opencode-go\n"
    "                  model: deepseek-v4.1-flash\n"
    "                  thresholdRatio: 0.28\n"
    "                  retainTokens: 40000\n")
TOOL_RESULT_PRUNER_BLOCK = (
    "            name: '@deepseek-ai/dsh-compaction-tool-result-pruner'\n"
    "            disabled: true\n")
TOOL_FS_READ_LIMIT, TOOL_FS_READ_MAX_BYTES = 400, 24576
PRESET_TOOL_FS_BLOCK = (
    "        name: '@deepseek-ai/dsh-tool-fs'\n"
    "        config:\n"
    "          applyPatch: false\n"
    f"          readLimit: {TOOL_FS_READ_LIMIT}\n"
    f"          readMaxBytes: {TOOL_FS_READ_MAX_BYTES}\n")
MAX_INLINE_TOKENS = 3000
MAX_MINUTES = (2**31 - 1) // 60_000  # session.js uses one Node setTimeout in milliseconds.
SOURCE_POLICY = ("harness-development source budget applies cumulatively to harness work "
                 "from the agreed role-separation baseline; autonomous migration source "
                 "growth is informational")


GOAL = (f"/goal Resume the autonomous native Metal migration defined in {MIGRATION_INSTRUCTIONS} "
        "within the authorized session envelope (deadline {utc}). {priority} "
        "Checkpoint the measured boundary, its evidence, and verified changes. Continue until the "
        "envelope ends, authorized work is blocked, or the mission is achieved.")
GAMEPLAY_PRIORITY = ("A pinned save is bound. Establish original stability with two corresponding GL runs "
                     "or their applicable receipts, then compare cumulative reconstructed GL and exclusive Metal "
                     "at that gameplay boundary as admitted. Refresh only gating function proofs. If live inputs cannot be matched, ")
REPLAY_PRIORITY = ("use retained two-frame replay to test one unresolved GPU effect on matched inputs. "
                   "Reuse prior controls, record the result or missing prerequisite, and move on once decided.")

sys.path.insert(0, str(ROOT))
from tools import candidate as artifacts, evidence as evidence_store, live_session, original_process, process as bounded_run, replay as replay_tool, research  # noqa: E402
from tools.evidence import sha256_file  # noqa: E402
from validation import function_compare as fc  # noqa: E402


def launch_arguments(values: object) -> list:
    try:
        return original_process.launch_arguments(values)
    except original_process.LaunchError as error:
        raise SystemExit(f"run: {error}") from None


def reviewed_effects() -> dict[str, list[str]]:
    effects: dict[str, list[str]] = {
        entry: list(contract.effects)
        for entry, contract in fc.LIVE_CONTRACTS.items()}
    for spec in fc.GPU_EFFECTS.values():
        effects.setdefault(spec["entry"], []).append(spec["effect"])
    return {entry: list(dict.fromkeys(names)) for entry, names in effects.items()}


def _trusted_abi_paths(checkout: Path) -> list[str]:
    qualify_file = checkout / "validation/qualify.py"
    try:
        tree = ast.parse(qualify_file.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeError) as error:
        raise SystemExit(f"run: cannot read validator TRUSTED_ABI from {qualify_file}: {error}") from None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "TRUSTED_ABI" for t in node.targets):
            value = ast.literal_eval(node.value)
            if isinstance(value, (tuple, list)) and all(isinstance(item, str) for item in value):
                return list(value)
    raise SystemExit(f"run: validator {qualify_file} does not declare TRUSTED_ABI")


def verify_validator_abi(validator: Path, candidate: Path, validator_commit: str) -> dict:
    if not (ROOT / "validation/qualify.py").is_file():
        return {"commit": validator_commit, "integration": [], "candidate": []}
    trusted_abi = _trusted_abi_paths(validator)
    def differs(directory: Path, rel: str) -> bool:
        a, b = validator / rel, directory / rel
        return not (a.is_file() and b.is_file()) or a.read_bytes() != b.read_bytes()
    root_drift = [rel for rel in trusted_abi if differs(ROOT, rel)]
    if root_drift:
        print(f"Warning: bound validator {validator_commit[:8]} TRUSTED_ABI drifts from "
              f"integration checkout ({', '.join(root_drift)}); refresh the approved "
              "validator checkout before commencing the next session", flush=True)
    cand_drift = [rel for rel in trusted_abi if differs(candidate, rel)]
    if cand_drift:
        print(f"Warning: candidate TRUSTED_ABI differs from validator {validator_commit[:8]} "
              f"({', '.join(cand_drift)}); scientific migration may continue, but "
              "eu4_qualify will report invalid_provenance until reconciled", flush=True)
    return {"commit": validator_commit, "integration": root_drift, "candidate": cand_drift}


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


def seed_candidate(destination: Path, revision: str) -> None:
    if not SHA.fullmatch(revision):
        raise SystemExit("run: --revision must be a full commit SHA")
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    store = destination / "candidate.git"
    workspace = destination / "workspace"
    git(destination, "init", "--bare", "--initial-branch=candidate", str(store))
    git(store, "fetch", "--no-tags", "--depth=1", "--",
        ROOT.as_uri(), f"{revision}:refs/heads/candidate")
    git(store, "worktree", "add", "--no-checkout", str(workspace), "candidate")
    git(workspace, "sparse-checkout", "init", "--no-cone")
    exclusions = [*(f"!/{p}" for p in HARNESS_DOC_FILES), *(f"!/{p}/" for p in HARNESS_DOC_TREES)]
    git(workspace, "sparse-checkout", "set", "--no-cone", "/*", *exclusions)
    git(workspace, "checkout", "candidate")


def isolated_repository(paths: dict, branch: str, head: str) -> str:
    common, candidate = paths["git_common"], paths["candidate"]
    def refuse():
        raise SystemExit("run: candidate needs an independent shallow Git store containing only its checkpoint chain")
    shallow = common / "shallow"
    if (not shallow.is_file() or shallow.is_symlink()
            or git(common, "rev-parse", "--is-bare-repository").strip() != "true"
            or git(common, "for-each-ref", "--format=%(refname)").splitlines() != [branch]
            or git(common, "remote").strip()
            or len(git(common, "worktree", "list", "--porcelain").strip().split("\n\n")) != 2):
        refuse()
    anchor = shallow.read_text().strip()
    if not SHA.fullmatch(anchor) or anchor not in git(candidate, "rev-list", "--first-parent", head).splitlines():
        refuse()
    for path in (common / "objects").rglob("*"):
        if (path.is_symlink() or path.name in ("alternates", "http-alternates")
                or path.suffix == ".promisor" or (path.is_file() and path.stat().st_nlink != 1)):
            refuse()
    reachable = {row.split()[0] for row in git(candidate, "rev-list", "--objects", head).splitlines()}
    stored = set(git(candidate, "cat-file", "--batch-all-objects",
                     "--batch-check=%(objectname)").splitlines())
    if reachable != stored or git(candidate, "rev-list", "--merges", head).strip():
        refuse()
    return anchor


def shader_deps_prefix() -> Path | None:
    raw = ENV.get("EU4_SHADER_DEPS_PREFIX", "").strip()
    candidate = Path(raw).expanduser() if raw else SHADER_DEPS_DEFAULT.expanduser()
    return candidate.resolve() if candidate.is_dir() else None


def _resolve_install(env_name: str, defaults: tuple[Path, ...], marker: str) -> Path | None:
    raw = ENV.get(env_name, "").strip()
    for item in ((Path(raw),) if raw else defaults):
        resolved = item.expanduser().resolve()
        if (resolved / marker).is_file():
            return resolved
    return None


def emulation_binding(paths: dict, roots: set[Path]) -> dict | None:
    """Resolve and protect optional Ghidra/JDK emulation prerequisites."""
    ghidra = _resolve_install("GHIDRA_INSTALL", GHIDRA_DEFAULTS, "support/analyzeHeadless")
    java = _resolve_install("JAVA_HOME", JAVA_HOME_DEFAULTS, "bin/java")
    metadata = paths["evidence"] / "original/ghidra_project.json"
    if ghidra is None or java is None or metadata.is_symlink() or not metadata.is_file():
        return None
    try:
        project = research._load_project(metadata, research.load_target())
    except (OSError, ValueError, research.ResearchError):
        return None
    candidate = paths["candidate"]
    ghidra = protect(ghidra, candidate, roots, overlap=False)
    java = protect(java, candidate, roots, overlap=False)
    project_dir = protect(project["dir"], candidate, roots, overlap=True)
    return {"ghidra": ghidra, "java": java, "metadata": metadata.resolve(),
            "project_dir": project_dir}


def sandbox_profile(paths: dict, trusted: dict) -> str:
    workspace = paths["candidate"]
    research_root = (paths["evidence"] / "research").resolve()
    static = [research_root / name for name in DIAGNOSTICS]
    for directory in (*static, *(p for p in research_root.iterdir() if re.fullmatch(ACQUISITION, p.name))):
        if directory.exists() and (directory.resolve() != directory or any(directory.rglob(".git"))):
            raise SystemExit(f"run: diagnostic evidence includes a checkout or redirected root: {directory}")
    toolchain = [Path(p) for p in (
        "/bin", "/sbin", "/usr", "/System", "/dev", "/private/etc",
        "/Library/Developer", "/Library/Apple/usr", "/Applications/Xcode.app",
        "/Library/Preferences/com.apple.dt.Xcode.plist",
        "/private/var/db/oah", "/opt/homebrew/bin", "/opt/homebrew/Cellar",
        "/opt/homebrew/opt", "/opt/homebrew/lib", "/opt/homebrew/include", "/opt/homebrew/share",
        "/opt/homebrew/etc", "/opt/homebrew/Library/Homebrew",
    )]
    toolchain += [Path(p).resolve() for p in (*site.getsitepackages(), sys.prefix, sys.base_prefix)]
    emulation = trusted.get("emulation")
    if emulation is not None:
        toolchain += [emulation["java"], emulation["ghidra"], emulation["project_dir"]]
    else:
        toolchain += [Path(ENV[name]).resolve() for name in ("JAVA_HOME", "GHIDRA_INSTALL") if ENV.get(name)]
    toolchain += [Path(tool).resolve() for name in ("rg", "cmake", "ninja") if (tool := shutil.which(name))]
    if (shader_deps := shader_deps_prefix()) is not None:
        toolchain.append(shader_deps)
    pinned = json.loads(TARGET.read_text()).get("default_executable")
    scratch = emulation.get("scratch") if emulation is not None else None
    reads = [workspace, paths["git_common"], trusted["research_corpus"],
             *static, *toolchain, *([Path(pinned).resolve()] if pinned else []),
             *([emulation["metadata"]] if emulation is not None else []),
             *([scratch] if scratch is not None else [])]
    if any(nested(path, forbidden) for path in toolchain
           for forbidden in (ROOT, paths["validator"], paths["evidence"], paths["home"])):
        raise SystemExit("run: compiler or interpreter roots overlap operator data")
    read_forms = " ".join(
        f'({"subpath" if path.is_dir() else "literal"} {json.dumps(str(path), ensure_ascii=False)})'
        for path in dict.fromkeys(reads))
    acquisitions = f"^{re.escape(str(research_root))}/{ACQUISITION}(/|$)"
    hidden_forms = " ".join((
        *(f'(literal {json.dumps(str(workspace / path), ensure_ascii=False)})' for path in HARNESS_DOC_FILES),
        *(f'(subpath {json.dumps(str(workspace / path), ensure_ascii=False)})' for path in HARNESS_DOC_TREES),
    ))
    extra_writes = (f' (subpath {json.dumps(str(scratch), ensure_ascii=False)})'
                    if scratch is not None else "")
    return "\n".join((
        "(version 3)", "(allow default)", "(deny file-read*)", '(import "dyld-support.sb")',
        "(allow file-read-metadata)",
        f"(allow file-read* file-map-executable {read_forms})",
        f"(allow file-read* (literal {json.dumps(str(research_root))}) (regex {json.dumps(acquisitions)}))",
        f"(deny file-read* {hidden_forms})",
        "(deny file-write*)", f"(allow file-write* (subpath {json.dumps(str(workspace))}) (literal \"/dev/null\"){extra_writes})",
        f"(deny file-write* (literal {json.dumps(str(workspace / '.git'))}) {hidden_forms})",
        "(deny network*)",
    ))


def python_bin_dir(executable: str | None = None) -> Path:
    raw = Path(executable or sys.executable)
    resolved = raw.resolve()
    for base in (raw, resolved):
        for candidate in (base.parent.parent / "libexec/bin", base.parent):
            python3 = candidate / "python3"
            if python3.is_file() and python3.resolve() == resolved:
                return candidate
    return resolved.parent


def toolchain_tools() -> dict:
    tools = {}
    for name in ("nm", "otool"):
        path = run_once(["/usr/bin/xcrun", "--find", name]).strip()
        if not Path(path).is_file():
            raise SystemExit(f"run: resolved {name} is unavailable: {path}")
        tools[f"EU4_{name.upper()}"] = path
    return tools


def compiler_environment(py_bin: Path | None = None) -> dict:
    clang, clangxx, real_git = (run_once(["/usr/bin/xcrun", "--find", name]).strip()
                                for name in ("clang", "clang++", "git"))
    sdk = run_once(["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"]).strip()
    env = {"CC": clang, "CXX": clangxx, "OBJCXX": clangxx, "SDKROOT": sdk, "GIT": real_git,
           **toolchain_tools()}
    if py_bin is not None:
        env["PYTHON_BIN"] = str(py_bin)
    return env


def sandbox_worker(workspace: str, profile: str, compiler_env: str, arguments: list[str]) -> None:
    expected = [*RUNNER_ARGS, "--tmpfs", "/tmp", "--bind", workspace, workspace, "--"]
    if arguments[:len(expected)] != expected or len(arguments) == len(expected):
        raise SystemExit(f"{RUNNER_ERROR} unexpected DSH sandbox arguments")
    build = Path(workspace) / ".build"
    sandbox_home, sandbox_tmp = build / ".sandbox-home", build / ".sandbox-tmp"
    sandbox_home.mkdir(parents=True, exist_ok=True)
    sandbox_tmp.mkdir(parents=True, exist_ok=True)
    safe = {key: ENV[key] for key in ("PATH", "LC_ALL", "LANG", "JAVA_HOME", "GHIDRA_INSTALL",
            "EU4_EVIDENCE_ROOT", "EU4_RESEARCH_CORPUS", "EU4_SHADER_DEPS_PREFIX",
            "EU4_GHIDRA_TMP") if key in ENV}
    safe.update(HOME=str(sandbox_home), TMPDIR=str(sandbox_tmp),
                GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
    safe.update(HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_ANALYTICS="1")
    compilers = json.loads(compiler_env)
    if compilers:
        py_bin = compilers.pop("PYTHON_BIN", None)
        real_git = compilers.pop("GIT", None)
        bins = list(dict.fromkeys([
            *([py_bin] if py_bin else []),
            *(str(Path(p).parent) for p in (compilers.get("CC"), real_git) if p),
        ]))
        safe.update(compilers, PATH=":".join([*bins, safe.get("PATH", "/bin:/usr/bin")]))
    safe["EU4_AGENT_EVIDENCE"] = json.dumps([ACQUISITION, *DIAGNOSTICS])
    try:
        os.execve(SANDBOX, [SANDBOX, "-p", profile, *arguments[len(expected):]], safe)
    except OSError as error:
        raise SystemExit(f"{RUNNER_ERROR} {error}") from None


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


def research_corpus(candidate: Path, roots: set[Path]) -> Path:
    try:
        corpus = protect(evidence_store.research_corpus(), candidate, roots, overlap=True)
        connection, _ = research.open_corpus(research.load_target(), corpus)
        connection.close()
    except (evidence_store.EvidenceError, research.ResearchError, OSError, ValueError) as exc:
        raise SystemExit(f"run: {exc}") from None
    return corpus


def launch_record(stop: Path) -> Path:
    """Sanitized launch facts beside the unique stop marker in the dedicated home."""
    return stop.with_name(f"launch-{stop.name.removeprefix('stopped-')}.json")


def recover_science(paths: dict, identity: dict) -> dict | None:
    history = set(git(paths["candidate"], "rev-list", "--first-parent", identity["head"]).splitlines())
    records = sorted((paths["home"] / "state").glob("launch-*.json"),
                     key=lambda path: path.stat().st_mtime_ns, reverse=True)
    for path in records:
        try:
            record = json.loads(path.read_text())
            candidate, science = record["candidate"], record["science"]
            if (candidate["path"] == str(paths["candidate"])
                    and candidate["branch"] == identity["branch"]
                    and candidate["anchor"] == identity["anchor"]
                    and record.get("settled", candidate["head"]) in history
                    and science["version"] == 2):
                return science
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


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
    evidence = evidence_store.root()
    if not evidence.is_dir():
        raise SystemExit(f"run: the evidence root is missing: {evidence}")
    return {"candidate": candidate, "validator": validator, "git_dir": git_dir,
            "git_common": common, "home": home, "profile": home / "profiles" / PROFILE,
            "evidence": evidence}


def validate(paths: dict) -> dict:
    roots = writable_roots()
    candidate = paths["candidate"]
    protected = ((ROOT, True), (paths["validator"], True), (paths["home"], False),
                 (paths["profile"], False), (Path(paths["git_dir"]), False),
                 (paths["git_common"], True), (paths["evidence"], True),
                 (Path(sys.executable), False), (Path(sys.prefix), False),
                 (paths["home"] / "state/launcher.lock", False),
                 (Path(paths["git_dir"]) / "eu4-dsh.lock", False))
    for path, overlap in protected:
        protect(path, candidate, roots, overlap=overlap)
    report_link = paths["evidence"] / "qualification"
    if report_link.is_symlink():
        raise SystemExit(f"run: qualification report directory is a symlink: {report_link}")
    protect(report_link, candidate, roots, overlap=True)
    retained = paths["evidence"] / "research"
    if retained.is_symlink() or not retained.is_dir():
        raise SystemExit(f"run: retained research destination is not a directory: {retained}")
    protect(retained, candidate, roots, overlap=False)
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
            "path": path, "dsh": dsh, "research_corpus": research_corpus(candidate, roots),
            "emulation": emulation_binding(paths, roots)}


def verify_migration_instructions(candidate: Path) -> None:
    brief = candidate / MIGRATION_INSTRUCTIONS
    fd = -1
    try:
        fd = os.open(brief, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SystemExit(f"run: candidate {MIGRATION_INSTRUCTIONS} must be a regular file")
        with os.fdopen(fd, "rb") as stream:
            fd = -1
            raw = stream.read(MAX_INSTRUCTION_BYTES + 1)
    except OSError as exc:
        raise SystemExit(f"run: candidate {MIGRATION_INSTRUCTIONS} must be a readable regular non-symlink file: {exc}") from None
    finally:
        if fd >= 0:
            os.close(fd)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise SystemExit(f"run: candidate {MIGRATION_INSTRUCTIONS} must be valid UTF-8") from None
    if not text.strip() or len(raw) > MAX_INSTRUCTION_BYTES:
        raise SystemExit(f"run: candidate {MIGRATION_INSTRUCTIONS} must be non-empty and <= {MAX_INSTRUCTION_BYTES} bytes")
    entry = git(candidate, "ls-tree", "HEAD", "--", MIGRATION_INSTRUCTIONS).strip()
    if not (entry.startswith(("100644 blob ", "100755 blob "))
            and entry.endswith(f"\t{MIGRATION_INSTRUCTIONS}")):
        raise SystemExit(f"run: candidate {MIGRATION_INSTRUCTIONS} must be tracked as a regular file")
    try:
        integration = (ROOT / MIGRATION_INSTRUCTIONS).read_bytes()
    except OSError as exc:
        raise SystemExit(f"run: integration {MIGRATION_INSTRUCTIONS} is unreadable: {exc}") from None
    if raw != integration:
        raise SystemExit(
            f"run: candidate {MIGRATION_INSTRUCTIONS} differs from integration checkout; "
            "reconcile the brief on the existing branch as described in dsh/README.md")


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
    verify_migration_instructions(candidate)
    if not SHA.fullmatch(args.validator_commit):
        raise SystemExit("run: --validator-commit must be a full 40-character SHA")
    if git(validator, "rev-parse", "HEAD").strip() != args.validator_commit:
        raise SystemExit("run: validator HEAD is not the approved validator commit")
    if git(validator, "status", "--porcelain").strip():
        raise SystemExit("run: validator checkout must be clean")
    drift = verify_validator_abi(validator, candidate, args.validator_commit)
    anchor = isolated_repository(paths, branch, head)
    return {"branch": branch.removeprefix("refs/heads/"), "head": head, "anchor": anchor,
            "validator_drift": drift}


def dump_rows(text: str) -> dict[str, str]:
    return dict(re.findall(r"(?ms)^- id: ([^\n]+)\n(.*?)(?=^- id: |\Z)", text))


def standard_preset_patch(default_config: str) -> str:
    body = re.sub(r"(?m)^#.*\n?", "", dump_rows(default_config).get("preset-standard", ""))
    matches = list(PRESET_PLUGINS.finditer(body))
    if not matches:
        raise SystemExit("run: default standard preset has no plugin entries")
    seen: list[str] = []
    parts = [f"- id: preset-standard\n{body[:matches[0].start()]}"]
    for match in matches:
        pid, block = match.group(1), match.group(2)
        seen.append(pid)
        if pid == "agent-instructions":
            if ("        name: '@deepseek-ai/dsh-agent-instructions'\n" not in block
                    or f"          maxBytes: {MAX_INSTRUCTION_BYTES}\n" not in block
                    or re.search(r"(?m)^        disabled: (?!false\s*$)", block)):
                raise SystemExit("run: default standard preset has an unexpected agent-instructions row")
            block = PRESET_INSTRUCTIONS_BLOCK
        elif pid == "tool-fs":
            if ("        name: '@deepseek-ai/dsh-tool-fs'\n" not in block
                    or re.search(r"(?m)^        disabled: (?!false\s*$)", block)):
                raise SystemExit("run: default standard preset has an unexpected tool-fs row")
            block = PRESET_TOOL_FS_BLOCK
        elif pid in PRESET_DISABLED:
            block = (re.sub(r"(?m)^        disabled:.*$", "        disabled: true", block)
                     if re.search(r"(?m)^        disabled:", block)
                     else block.rstrip("\n") + "\n        disabled: true\n")
        elif pid == "compaction":
            for pattern, row_id, pkg, replacement in (
                (PRESET_COMPACTION_BASIC, "compaction-basic",
                 "@deepseek-ai/dsh-compaction-basic", COMPACTION_BASIC_BLOCK),
                (PRESET_TOOL_RESULT_PRUNER, "tool-result-pruner",
                 "@deepseek-ai/dsh-compaction-tool-result-pruner", TOOL_RESULT_PRUNER_BLOCK),
            ):
                found = list(pattern.finditer(block))
                if len(found) != 1 or pkg not in found[0].group(1):
                    raise SystemExit(f"run: default standard preset has an unexpected {row_id} row")
                block = (f"{block[:found[0].start()]}          - id: {row_id}\n"
                         f"{replacement}{block[found[0].end():]}")
        parts.append(f"      - id: {pid}\n{block}")
    if seen.count("agent-instructions") != 1:
        raise SystemExit("run: default standard preset has an unexpected agent-instructions row")
    missing = [name for name in (*PRESET_DISABLED, "compaction", "tool-fs") if name not in seen]
    if missing:
        raise SystemExit(f"run: default standard preset is missing expected plugins: {', '.join(missing)}")
    return "".join(parts).rstrip("\n") + "\n"


def compose(paths: dict, environment: dict) -> None:
    profile = paths["profile"]
    if not profile.is_dir():
        raise SystemExit("run: the dedicated profile is absent; run dsh/provision.sh")
    link = profile / "node_modules/@eu4/dsh"
    if not link.exists() or link.resolve() != PLUGIN:
        raise SystemExit("run: the EU4 plugin is not linked from the trusted checkout")
    if run_once([str(paths["dsh"]), "--version"], env=environment).strip() != DSH:
        raise SystemExit(f"run: install the pinned DSH {DSH}")
    default_config = run_once([str(paths["dsh"]), "--profile", PROFILE,
                               "--dump-default-config"], env=environment)
    overlay = PATCH.read_text(encoding="utf-8").rstrip() + "\n" + standard_preset_patch(default_config)
    profile.joinpath("cordis.patch.yml").write_text(overlay, encoding="utf-8")
    rows = dump_rows(run_once([str(paths["dsh"]), "--profile", PROFILE,
                               "--dump-config"], env=environment))
    for name in REQUIRED:
        row = rows.get(name, "")
        if not row or re.search(r"(?m)^  disabled: (?!false\s*$)", row):
            raise SystemExit(f"run: {name} is unavailable in the composed profile")
    for name in DISABLED:
        if not re.search(r"(?m)^  disabled: true\s*$", rows.get(name, "")):
            raise SystemExit(f"run: {name} must be disabled in the composed profile")
    for name, row in rows.items():
        if (name != "preset-standard"
                and re.search(r"(?m)^  name: ['\"]?@deepseek-ai/dsh-agent-(?:preset|instructions)['\"]?\s*$", row)
                and not re.search(r"(?m)^  disabled: true\s*$", row)):
            raise SystemExit(f"run: {name} must be disabled in the composed profile")
    if "config: !!js JSON.parse(process.env.EU4_DSH_BINDINGS)" not in rows.get("eu4", ""):
        raise SystemExit("run: unexpected EU4 plugin configuration binding")
    sandbox = rows.get("sandbox", "")
    if ("@deepseek-ai/dsh-sandbox-local" not in sandbox
            or "runnerCommand: !!js JSON.parse(process.env.EU4_DSH_RUNNER)" not in sandbox
            or f"runnerFailureSignatures:\n      - '{RUNNER_ERROR}'\n      - 'sandbox-exec: '\n" not in sandbox
            or "dsh-bash-sandbox" not in rows.get("bash-sandbox", "")
            or "disabled: true" in rows.get("bash-sandbox", "")):
        raise SystemExit("run: the composed profile must use the bound Seatbelt runner")
    if "policy: never" not in rows.get("approval", ""):
        raise SystemExit("run: the bounded profile must not wait for interactive approval")
    if "defaultPreset: autonomous" not in rows.get("permission", ""):
        raise SystemExit("run: the bounded permission preset is not configured")
    registry = rows.get("agent-preset-registry", "")
    selected = re.search(r"(?m)^    selectedDefault:\s*(\S+)", registry)
    if (not re.search(rf"(?m)^    default: {PRESET}\s*$", registry)
            or (selected and selected.group(1) != PRESET)):
        raise SystemExit(f"run: agent-preset-registry must default to {PRESET}")
    if "surfaceContext: false" not in rows.get("web-runtime", ""):
        raise SystemExit("run: web-runtime must disable surfaceContext in the composed profile")
    if f"maxInlineTokens: {MAX_INLINE_TOKENS}" not in rows.get("spill-policy", ""):
        raise SystemExit(f"run: spill-policy must cap maxInlineTokens at {MAX_INLINE_TOKENS}")
    standard = re.sub(r"(?m)^#.*\n?", "", rows.get("preset-standard", ""))
    preset_rows = PRESET_PLUGINS.findall(standard)
    instr = [block for pid, block in preset_rows if pid == "agent-instructions"]
    if (not re.search(rf"(?m)^    id: {PRESET}\s*$", standard)
            or standard.count("@deepseek-ai/dsh-agent-instructions") != 1
            or len(instr) != 1 or instr[0].rstrip("\n") + "\n" != PRESET_INSTRUCTIONS_BLOCK):
        raise SystemExit(f"run: preset-standard must load only {MIGRATION_INSTRUCTIONS} "
                         "with project-local overlays disabled")
    preset_map = dict(preset_rows)
    for name in PRESET_DISABLED:
        if not re.search(r"(?m)^        disabled: true\s*$", preset_map.get(name, "")):
            raise SystemExit(f"run: preset-standard.{name} must be disabled in the composed profile")
    if preset_map.get("tool-fs", "").rstrip("\n") + "\n" != PRESET_TOOL_FS_BLOCK:
        raise SystemExit("run: preset-standard.tool-fs must cap readLimit and readMaxBytes")
    comp = PRESET_COMPACTION_BASIC.findall(preset_map.get("compaction", ""))
    if len(comp) != 1 or comp[0].rstrip("\n") + "\n" != COMPACTION_BASIC_BLOCK:
        raise SystemExit("run: preset-standard.compaction must configure bounded compaction-basic policy")
    pruner = PRESET_TOOL_RESULT_PRUNER.findall(preset_map.get("compaction", ""))
    if len(pruner) != 1 or not re.search(r"(?m)^            disabled: true\s*$", pruner[0]):
        raise SystemExit("run: preset-standard.compaction must disable tool-result-pruner")


def verify_integration_gl_host(host: Path | None = None) -> None:
    binary = (host or (ROOT / ".build/arm64/eu4-gl-host")).resolve()
    if not binary.is_file() or not artifacts.build_current(binary):
        state = "stale" if binary.is_file() else "missing"
        raise SystemExit(f"run: integration eu4-gl-host is {state}: {binary}; rebuild .build/arm64")
    fixture = ROOT / "tests/fixtures/tiny-gl"
    try:
        with tempfile.TemporaryDirectory(prefix="eu4-host-preflight-") as output:
            status = replay_tool.replay("gl", fixture, Path(output), binary=binary,
                                        timeout=10, workload_admission=True)
    except (evidence_store.EvidenceError, OSError, TimeoutError, ValueError) as error:
        raise SystemExit(f"run: integration eu4-gl-host validate-workload preflight failed: {error}") from None
    if not status.get("ok"):
        detail = status.get("reason") or status.get("stderr") or f"exit {status.get('exit_code')}"
        raise SystemExit(f"run: integration eu4-gl-host validate-workload failed ({detail}); rebuild .build/arm64")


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
    if argv and argv[0] == "--sandbox-worker":
        sandbox_worker(argv[1], argv[2], argv[3], argv[4:])
    if argv and argv[0] == "seed":
        preparation = argparse.ArgumentParser(prog="dsh.run seed")
        preparation.add_argument("destination", type=Path)
        preparation.add_argument("--revision", required=True)
        selection = preparation.parse_args(argv[1:])
        seed_candidate(selection.destination.expanduser().resolve(), selection.revision)
        return 0
    parser = argparse.ArgumentParser(description="Launch one bounded EU4 native DSH session.")
    parser.add_argument("--workspace", required=True, help="linked candidate worktree")
    parser.add_argument("--validator", required=True, help="separate trusted validator checkout")
    parser.add_argument("--validator-commit", required=True, help="approved full validator SHA")
    parser.add_argument("--minutes", type=int, default=120,
                        help=f"1..{MAX_MINUTES}, default 120 (shorter for diagnostics)")
    parser.add_argument("--port", type=int, default=0, help="web port; 0 selects dynamically")
    parser.add_argument("--offline", action="store_true",
                        help="launch an offline-only diagnostic session without live EU4 bindings")
    parser.add_argument("--live-exe", help="operator-authorized original executable")
    parser.add_argument("--live-placement-lib", help="approved placement library")
    parser.add_argument("--live-isolate-lib", help="approved isolation library")
    parser.add_argument("--live-window-probe", help="operator-built placement probe")
    parser.add_argument("--live-timeout", type=float, default=None,
                        help="15..120 seconds (default: 120 when live)")
    parser.add_argument("--live-capture-lib", type=Path, help="approved original rendering interposer")
    parser.add_argument("--live-capture-mode", choices=("gl", "metal-live"), default=None,
                        help="operator-authorized rendering acquisition mode (default: gl when live)")
    parser.add_argument("--live-candidate-metal", type=Path,
                        help="candidate-relative authorized Metal output for evolving artifacts")
    parser.add_argument("--live-candidate-gl", type=Path,
                        help="candidate-relative authorized reconstructed-GL output")
    parser.add_argument("--live-gl-shadow", action="store_true",
                        help="explicitly authorize reconstructed-GL shadow execution with --live-candidate-gl")
    parser.add_argument("--live-game-argument", action="append", default=[],
                        help="argument passed to the pinned executable (repeatable; "
                             "use --live-game-argument=--flag for leading-dash values)")
    parser.add_argument("--live-continue-save",
                        help="operator-pinned EU4 save loaded with --continuelastsave")
    args = parser.parse_args(argv)
    if not 1 <= args.minutes <= MAX_MINUTES or not 0 <= args.port <= 65535:
        raise SystemExit(f"run: --minutes must be 1..{MAX_MINUTES} and --port 0..65535")
    live_required = ("--live-exe", "--live-placement-lib", "--live-isolate-lib",
                     "--live-window-probe", "--live-capture-lib")
    live_requested = (any(getattr(args, flag[2:].replace("-", "_")) for flag in live_required)
                      or args.live_capture_mode is not None or args.live_timeout is not None
                      or args.live_candidate_metal is not None or args.live_candidate_gl is not None
                      or args.live_gl_shadow
                      or bool(args.live_game_argument) or args.live_continue_save is not None)
    if args.offline and live_requested:
        raise SystemExit("run: --offline cannot be combined with --live-* bindings")
    if not args.offline and not live_requested:
        raise SystemExit("run: supply --live-* bindings for a live session or pass --offline explicitly for an offline-only session")
    live_timeout = 120.0 if args.live_timeout is None else args.live_timeout
    live_capture_mode = "gl" if args.live_capture_mode is None else args.live_capture_mode
    paths = resolve(args)
    trusted = validate(paths)
    paths["dsh"] = trusted["dsh"]
    _locks = [hold_lock(paths["home"] / "state/launcher.lock"),
              hold_lock(Path(paths["git_dir"]) / "eu4-dsh.lock")]
    identity = admit(paths, args)
    if git(ROOT, "status", "--porcelain", "--", "tools", "validation").strip():
        raise SystemExit("run: reviewed comparison requires committed tools and validation sources")
    integration_commit = git(ROOT, "rev-parse", "HEAD").strip()
    science = recover_science(paths, identity)
    trusted["qualification_tmp"].mkdir(parents=True, exist_ok=True)
    python = sys.executable
    py_bin = protect(python_bin_dir(python), paths["candidate"], writable_roots(), overlap=False)
    run_once([python, "-E", "-s", "-c", "import numpy"], timeout=30)
    paths["candidate"].joinpath(".build").mkdir(exist_ok=True)
    if trusted.get("emulation") is not None:
        trusted["emulation"]["scratch"] = Path(
            tempfile.mkdtemp(prefix="eu4-ghidra-", dir="/private/tmp")).resolve()
    workspace = str(paths["candidate"])
    compiler_env = compiler_environment(py_bin)
    runner = [python, "-I", "-B", str(Path(__file__).resolve()), "--sandbox-worker",
              workspace, sandbox_profile(paths, trusted), json.dumps(compiler_env)]
    probe = ("import os,pathlib,subprocess,sys\n"
             "assert pathlib.Path('AGENTS.migration.md').read_bytes()\n"
             "assert len(subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip())==40\n"
             "assert os.path.realpath(subprocess.check_output(['python3','-c','import sys; print(sys.executable)'],text=True).strip())==os.path.realpath(sys.executable)\n"
             "try: pathlib.Path(sys.argv[1]).read_bytes()\n"
             "except PermissionError: pass\n"
             "else: sys.exit('operator checkout was readable')\n"
             "for hidden in sys.argv[2:]:\n"
             "  try: pathlib.Path(hidden).read_bytes()\n"
             "  except (FileNotFoundError,PermissionError): pass\n"
             "  else: sys.exit(f'harness doc was readable: {hidden}')")
    run_once([*runner, *RUNNER_ARGS, "--tmpfs", "/tmp", "--bind", workspace, workspace,
              "--", python, "-I", "-B", "-c", probe, str(Path(__file__).resolve()),
              *(str(paths["candidate"] / p) for p in HARNESS_DOC_FILES)],
             cwd=paths["candidate"], timeout=30)
    deadline = time.time() + args.minutes * 60
    stop = paths["home"] / "state" / f"stopped-{uuid.uuid4().hex}"
    live = continue_save = None
    if live_requested:
        missing = [flag for flag in live_required
                   if not getattr(args, flag[2:].replace("-", "_"))]
        if missing:
            raise SystemExit("run: live bindings require " + ", ".join(missing))
        try:
            live_session.require_settings()
        except live_session.SessionError as error:
            raise SystemExit(f"run: live settings prerequisite missing: {error}") from None
        verify_integration_gl_host()
        if not 15 <= live_timeout <= 120:
            raise SystemExit("run: --live-timeout must be 15..120 seconds")
        if live_capture_mode == "metal-live" and args.live_candidate_metal is not None:
            raise SystemExit("run: --live-candidate-metal cannot be combined with the fixed Metal mode")
        if live_capture_mode == "metal-live" and args.live_candidate_gl is not None:
            raise SystemExit("run: --live-candidate-gl requires the original GL observer binding, "
                             "not the fixed Metal capture mode")
        if args.live_gl_shadow and args.live_candidate_gl is None:
            raise SystemExit("run: --live-gl-shadow requires --live-candidate-gl")
        executable = Path(args.live_exe).expanduser().resolve()
        try:
            executable_digest = sha256_file(executable)
        except OSError:
            executable_digest = None
        if executable_digest != json.loads(TARGET.read_text())["sha256"]:
            raise SystemExit("run: --live-exe is not the pinned original executable")
        bound = {key: protect(Path(value), paths["candidate"], writable_roots(), overlap=False)
                 for key, value in dict(exe=executable, library=args.live_capture_lib,
                     placement=args.live_placement_lib, isolate=args.live_isolate_lib,
                     window_probe=args.live_window_probe).items()}
        game_arguments = launch_arguments(args.live_game_argument)
        if args.live_continue_save is not None:
            save = protect(Path(args.live_continue_save), paths["candidate"],
                           writable_roots(), overlap=False)
            if not save.is_file():
                raise SystemExit("run: --live-continue-save is not a file")
            continue_save = {"path": str(save), "sha256": sha256_file(save)}
            if "--continuelastsave" not in game_arguments:
                game_arguments.append("--continuelastsave")
            game_arguments = launch_arguments(game_arguments)
        capture = dict(deadline=deadline, limit=live_timeout,
                       workspace=str(paths["candidate"]),
                       files={key: [str(path), sha256_file(path)] for key, path in bound.items()},
                       mode=live_capture_mode,
                       **({"gameArguments": game_arguments} if game_arguments else {}),
                       **({"continueSave": continue_save} if continue_save is not None else {}))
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
            authorized = [*modes, "gl-live"]
            if args.live_gl_shadow:
                authorized.append("gl-shadow")
            capture["modes"] = list(dict.fromkeys(authorized))
            capture.pop("mode", None)
        live = {"capture": capture, **({} if candidate_gl is None else {"candidateGl": candidate_gl})}
    emulation = trusted.get("emulation")
    session = {
        "python": python, "infra": str(ROOT), "live": live,
        "validator": str(paths["validator"]), "validatorCommit": args.validator_commit,
        "evidenceRoot": str(paths["evidence"]),
        "researchCorpus": str(trusted["research_corpus"]),
        "emulateAvailable": emulation is not None,
        "diagnostics": list(DIAGNOSTICS), "acquisitionPattern": ACQUISITION,
        "qualifierEnvironment": {"PATH": trusted["path"], "HOME": str(trusted["home"]),
                                 "TMPDIR": str(trusted["qualification_tmp"]), "LC_ALL": "C",
                                 **{key: compiler_env[key] for key in ("EU4_NM", "EU4_OTOOL")
                                    if key in compiler_env}},
        "native": {"workspace": str(paths["candidate"]), "branch": identity["branch"],
                   "gitDir": paths["git_dir"], "head": identity["head"],
                   "anchor": identity.get("anchor", identity["head"]),
                   "integrationCommit": integration_commit, "science": science,
                   "reviewedContract": sha256_file(ROOT / "validation/function_compare.py"),
                   "reviewedEffects": reviewed_effects(),
                   **({"validatorDrift": identity["validator_drift"]}
                      if (drift := identity.get("validator_drift") or {}).get("integration")
                      or drift.get("candidate") else {}),
                   **({"liveLibs": [p for p in (
                       (live["capture"].get("candidate") or {}).get("path"),
                       (live.get("candidateGl") or {}).get("path")) if p]} if live else {}),
                   "deadline": str(deadline), "stopPath": str(stop)},
    }
    environment = {**ENV, "PATH": trusted["path"], "DSH_HOME": str(paths["home"]),
                   "DSH_PERMISSION_MODE": "workspace-write",
                   "EU4_DSH_RUNNER": json.dumps(runner),
                   "EU4_DSH_BINDINGS": json.dumps(session),
                   "EU4_EVIDENCE_ROOT": str(paths["evidence"]),
                   "EU4_RESEARCH_CORPUS": str(trusted["research_corpus"])}
    if emulation is not None:
        environment["GHIDRA_INSTALL"] = str(emulation["ghidra"])
        environment["JAVA_HOME"] = str(emulation["java"])
        environment["EU4_GHIDRA_TMP"] = str(emulation["scratch"])
    if (shader_deps := shader_deps_prefix()) is not None:
        environment["EU4_SHADER_DEPS_PREFIX"] = str(shader_deps)
    environment.pop("RIPGREP_CONFIG_PATH", None)
    compose(paths, environment)
    register_workspace(paths["home"], paths["candidate"])
    utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(deadline))
    expired = time.time() >= deadline
    record = {
        "candidate": {"path": workspace, **{k: v for k, v in identity.items() if k != "validator_drift"}},
        "validator": {"path": str(paths["validator"]), "commit": args.validator_commit},
        "envelope": {"minutes": args.minutes, "deadline": utc, "live": live is not None,
                     "pinned_save_sha256": continue_save["sha256"] if continue_save else None,
                     "source_policy": SOURCE_POLICY},
        "locations": {"evidence": str(paths["evidence"]), "home": str(paths["home"]), "sessions": str(paths["home"] / "sessions")},
        "disposition": "expired" if expired else "awaiting_submission",
    }
    if science is not None:
        record["science"] = science
    write_json(launch_record(stop), {"id": stop.name.removeprefix("stopped-"), **record})
    summary = (
        f"Candidate {record['candidate']['path']} on {record['candidate']['branch']} at {record['candidate']['head']}\n"
        f"Validator {record['validator']['path']} at {record['validator']['commit']}\n"
        f"Envelope {record['envelope']['minutes']} minutes, deadline {record['envelope']['deadline']}, "
        f"{'live-enabled' if live else 'offline-only'}, pinned save SHA-256 {record['envelope']['pinned_save_sha256'] or 'absent'}\n"
        f"Source policy {record['envelope']['source_policy']}\n"
        f"Locations evidence {record['locations']['evidence']}, DSH_HOME {record['locations']['home']}, sessions {record['locations']['sessions']}")
    if expired:
        print(f"{summary}\nWindow expired before launch; no fresh goal is offered.", flush=True)
        raise SystemExit("run: the authorized session window has expired")
    priority = (GAMEPLAY_PRIORITY if continue_save and live_capture_mode == "gl"
                else "With no pinned original-GL scenario bound, ") + REPLAY_PRIORITY
    print(f"{summary}\nOperator open the URL reported by DSH, start a fresh session in "
          f"workspace {paths['candidate'].name} ({paths['candidate']}), and submit once:"
          f"\n{GOAL.format(utc=utc, priority=priority)}", flush=True)
    os.execvpe(str(paths["dsh"]), [str(paths["dsh"]), "--profile", PROFILE,
                                  "--port", str(args.port)], environment)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
