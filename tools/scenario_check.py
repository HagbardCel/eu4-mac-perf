"""Trusted check of one candidate against recorded first issues.

The checker builds the shadow library and its offline hosts from this checkout,
overlaid with the candidate's editable files only, so hooks, recording and
comparison are never candidate content. A Metal candidate is compared with the
original like G, and G from the same build locates and qualifies its
differences. Compilation and execution are confined to the check directory
without network. A pass is written as a receipt beside the assignment; nothing
else can establish one.

    python3 -m tools.scenario_check check ASSIGNMENT
    python3 -m tools.scenario_check inspect ASSIGNMENT REQUEST_JSON
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

from tools import assignment, candidate as artifacts, process, replay, scenario
from tools.evidence import EvidenceError, sha256_file, verified_file

TRUSTED = Path(__file__).resolve().parents[1]
# Everything CMake configures. Only the editable files below come from the candidate.
BUILD_TREES = ("CMakeLists.txt", "renderer", "validation", "tools", "tests/direct_workload.mm")
HOSTS = ("eu4-scenario-host", "eu4-live-host")
SHADOWS = {"g": "eu4-gl-live", "m": "eu4-metal-shadow"}
SANDBOX = "/usr/bin/sandbox-exec"
SYSTEM = ("/bin", "/usr", "/System", "/Library/Developer", "/Library/Apple", "/dev",
          "/private/etc", "/private/var/db", "/private/var/select", "/opt/homebrew",
          "/Applications/Xcode.app", "/Library/Preferences/com.apple.dt.Xcode.plist")
SHADER_DEPS = Path(os.environ.get("EU4_SHADER_DEPS_PREFIX", "~/.local/share/eu4-shader-deps"))
CHECKS = "checks"


class Blocked(RuntimeError):
    """A check could not run. Weakening it cannot resolve that."""


def library(work: Path, mode: str) -> Path:
    """The shadow library of one candidate in its check directory."""
    return work / "build" / f"lib{SHADOWS[mode]}.dylib"


def _sources(root: Path) -> dict[str, Path]:
    found = {}
    for entry in BUILD_TREES:
        path = root / entry
        for item in (path.rglob("*") if path.is_dir() else [path]):
            if item.is_file() and not item.is_symlink() and "__pycache__" not in item.parts:
                found[item.relative_to(root).as_posix()] = item
    return found


def snapshot(edits: Path, destination: Path, mode: str, trusted: Path = TRUSTED) -> dict:
    """Bring `destination` to the trusted sources plus the editable files of `edits`."""
    files = _sources(trusted)
    candidate = assignment.access(edits, mode)["editable"]
    for relative in {*assignment.access(trusted, mode)["editable"], *candidate}:
        files.pop(relative, None)
    files.update({relative: edits / relative for relative in candidate})
    digests = {}
    for relative, source in files.items():
        data = source.read_bytes()
        digests[relative] = hashlib.sha256(data).hexdigest()
        target = destination / relative
        # Unchanged files keep their time, so the next build stays incremental.
        if not target.is_file() or target.read_bytes() != data:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    for stale in _sources(destination).keys() - files.keys():
        (destination / stale).unlink()
    identity = hashlib.sha256("".join(
        f"{name}\0{digest}\n" for name, digest in sorted(digests.items())).encode()).hexdigest()
    return {"sha256": identity, "editable": {name: digests[name] for name in candidate}}


def unbuilt(workspace: Path, mode: str, trusted: Path = TRUSTED) -> list[str]:
    """Candidate renderer files that differ from trusted and are never built."""
    editable = set(assignment.access(workspace, mode)["editable"])
    ours, theirs = _sources(trusted), _sources(workspace)
    return sorted(
        name for name in {*ours, *theirs} - editable
        if name.startswith("renderer/") and (
            name not in ours or name not in theirs
            or ours[name].read_bytes() != theirs[name].read_bytes()))


def confinement(writable: Path, reads: tuple[Path, ...], *, execute: bool) -> tuple[str, ...]:
    """A Seatbelt prefix for building (`execute` false) or running candidate code.

    Either reads the toolchain and `reads`, writes `writable` and has no network.
    Running code also starts no program outside `reads` and reaches no other process.
    """
    def paths(items) -> str:
        return " ".join(f"(subpath {json.dumps(str(Path(item).resolve()))})" for item in items)

    rules = ["(version 3)", "(allow default)", "(deny file-read*)",
             '(import "dyld-support.sb")', "(allow file-read-metadata)",
             f"(allow file-read* file-map-executable {paths((*SYSTEM, writable, *reads))})",
             "(deny file-write*)",
             f'(allow file-write* {paths((writable,))} (literal "/dev/null"))',
             "(deny network*)"]
    if execute:
        rules += ["(deny process-exec*)", f"(allow process-exec* {paths(reads)})",
                  "(deny appleevent-send)", "(deny lsopen)", "(deny signal (target others))",
                  "(allow signal (target children))"]
    return (SANDBOX, "-p", "\n".join(rules))


def _bounded(command: list, deadline: float, **options):
    remaining = deadline - time.time()
    if remaining <= 0:
        raise Blocked("the assignment deadline has passed")
    return process.run(command, timeout=min(remaining, 900), **options)


def build(source: Path, work: Path, mode: str, deadline: float) -> str | None:
    """Build the check targets; return the compiler's diagnostics if they fail."""
    build_dir, temporary = work / "build", work / "tmp"
    temporary.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, "TMPDIR": str(temporary)}
    confine = confinement(work, (SHADER_DEPS.expanduser(),), execute=False)
    targets = [*dict.fromkeys((SHADOWS["g"], SHADOWS[mode])), *HOSTS]
    commands = [["cmake", "--build", build_dir, "--target", *targets]]
    if not (build_dir / "build.ninja").is_file():
        commands.insert(0, ["cmake", "-S", source, "-B", build_dir, "-G", "Ninja",
                            "-DCMAKE_OSX_ARCHITECTURES=x86_64", "-DCMAKE_BUILD_TYPE=Release"])
    for command in commands:
        completed = _bounded([*confine, *command], deadline, cwd=work, env=environment)
        if completed.returncode != 0:
            if "sandbox_apply" in completed.stderr:
                raise Blocked(completed.stderr.strip())
            # Apple's compiler wrapper complains about its cache in the sandbox.
            return "\n".join(line for line in (completed.stdout + completed.stderr).splitlines()
                             if "couldn't create cache file" not in line)[-6000:]
    return None


def _toolchain(work: Path) -> dict:
    cache = {}
    for line in (work / "build/CMakeCache.txt").read_text().splitlines():
        name, _, value = line.partition("=")
        cache[name.partition(":")[0]] = value
    compiler = cache.get("CMAKE_CXX_COMPILER", "")
    version = process.run([compiler, "--version"], timeout=30).stdout.splitlines()
    return {"compiler": compiler, "version": version[0] if version else "",
            "sdk": cache.get("CMAKE_OSX_SYSROOT", ""), "arch": "x86_64"}


def controls(work: Path, deadline: float) -> list[str] | None:
    """The native controls of the reconstructed bodies; failing lines, or None."""
    scratch = work / "controls"
    scratch.mkdir(exist_ok=True)
    confine = confinement(scratch, (work / "build",), execute=True)
    try:
        completed = _bounded([*confine, work / "build/eu4-live-host"], deadline,
                             cwd=scratch, env={**os.environ, "TMPDIR": str(scratch)})
    except TimeoutError as error:
        return [f"the native controls do not end: {error}"]
    if completed.returncode == 0:
        return None
    lines = (completed.stdout + completed.stderr).splitlines()
    failed = [line for line in lines if line.startswith("FAIL")]
    return (failed or lines[-20:])[:20]


def replayed(required: dict, work: Path, name: str, mode: str, deadline: float) -> dict:
    """Replay one scenario, up to its `until` if it has one, on the built candidate."""
    out, scratch = work / "replay" / name, work / "scratch" / name
    for directory in (out, scratch):
        shutil.rmtree(directory, ignore_errors=True)
    scratch.mkdir(parents=True)
    try:
        return replay.replay_scenario(
            Path(required["acquisition"]), library(work, mode), out,
            binary=work / "build/eu4-scenario-host",
            timeout=max(1.0, min(600.0, deadline - time.time())),
            confine=lambda inputs: confinement(scratch, (inputs,), execute=True),
            scratch=scratch, issue=required.get("issue"), until=required.get("until"),
            reference=library(work, "g") if mode != "g" else None)
    except TimeoutError:
        raise
    except (EvidenceError, OSError) as error:
        raise Blocked(f"the scenario cannot be replayed: {error}") from None


def difference(report: dict) -> dict:
    """The first actionable difference of one replay."""
    host = report["replay"]
    issue = host.get("issue")
    recorded = report["recorded_issue"]
    return {"result": report["result"],
            "replayed_calls": host.get("replayed"), "recorded_calls": report["recorded_calls"],
            "reached": issue if issue is not None else {"reason": host.get("reason")},
            "recorded": {key: recorded.get(key) for key in
                         ("kind", "selector", "invocation", "detail")},
            **{key: report[key] for key in ("draws", "reference_failed") if key in report}}


def prepare(workspace: Path, edits: Path, mode: str,
            deadline: float) -> tuple[Path, dict, str | None]:
    """Snapshot and build one candidate in its check directory.

    `workspace` owns the directory; `edits` holds the editable files to build.
    """
    work = workspace / ".build/checked"
    work.mkdir(parents=True, exist_ok=True)
    identity = snapshot(edits, work / "source", mode)
    return work, identity, build(work / "source", work, mode, deadline)


def verify_library(built: Path) -> None:
    try:
        artifacts.verify_dependencies(built)
        artifacts.verify_snapshot(built, mode="gl-shadow")
    except (artifacts.Refused, ValueError) as error:
        raise Blocked(f"the built library is not admissible: {error}") from None


def evaluate(document: dict, work: Path, deadline: float) -> tuple[str, dict, dict | None]:
    """Controls, then the active scenario, then every earlier pass on the same build."""
    verify_library(library(work, document["mode"]))
    failed = controls(work, deadline)
    if failed is not None:
        return "controls", {"failures": failed}, None
    results = {}
    for name, required in [("active", document["active"]),
                           *((f"regression-{index}", item)
                             for index, item in enumerate(document["regressions"]))]:
        stage = name.partition("-")[0]
        try:
            report = replayed(required, work, name, document["mode"], deadline)
        except TimeoutError as error:
            return stage, {"scenario": required["acquisition"], "result": "incomplete",
                           "reached": {"reason": f"the replay does not end: {error}"}}, None
        if report["scenario_sha256"] != required["scenario_sha256"]:
            raise Blocked(f"the retained scenario changed: {required['acquisition']}")
        if report["result"] != "passed":
            return stage, {"scenario": required["acquisition"], **difference(report)}, None
        results[name] = report
    return "passed", {}, results


def check(path: Path) -> dict:
    """One bounded check of the bound candidate against the bound scenarios."""
    document = assignment.load(path)
    directory = Path(document["directory"])
    workspace, deadline = Path(document["candidate"]), document["deadline"]
    checks = directory / CHECKS
    checks.mkdir(exist_ok=True)
    number = len(list(checks.glob("*.json"))) + 1
    summary = {"check": number, "remaining_checks": max(0, document["checks"] - number)}
    if (directory / "receipt.json").exists():
        return {**summary, "result": "refused", "detail": "this assignment already passed"}
    if number > document["checks"]:
        return {**summary, "result": "refused", "detail": "the check budget is spent"}
    # An interrupted check is spent too.
    assignment.write(checks / f"{number}.json", {**summary, "result": "interrupted"})
    try:
        work, source, diagnostics = prepare(
            workspace, Path(document["view"]), document["mode"], deadline)
        summary["source"] = source["sha256"]
        if diagnostics is not None:
            summary.update(result="failed", stage="build", difference={"diagnostics": diagnostics})
        else:
            stage, first, results = evaluate(document, work, deadline)
            if results is None:
                summary.update(result="failed", stage=stage, difference=first)
            else:
                summary.update(result="passed",
                               receipt=str(_receipt(document, number, work, source, results)))
    except (Blocked, assignment.AssignmentError, OSError, ValueError, KeyError) as error:
        summary.update(result="blocked", detail=str(error))
    summary["seconds_left"] = max(0, int(deadline - time.time()))
    assignment.write(checks / f"{number}.json", summary)
    return summary


def _receipt(document: dict, number: int, work: Path, source: dict, results: dict) -> Path:
    active = results.pop("active")
    path = Path(document["directory"]) / "receipt.json"
    trusted_head = assignment.git(TRUSTED, "rev-parse", "HEAD").strip()
    assignment.write(path, {
        "format": 1, "mode": document["mode"], "check": number, "completed": int(time.time()),
        "source": {**source, "candidate_head": document["head"], "trusted_head": trusted_head,
                   "trusted_dirty": bool(assignment.git(TRUSTED, "status", "--porcelain").strip())},
        "toolchain": _toolchain(work),
        "library": {"path": str(library(work, document["mode"])),
                    "sha256": active["library"]["sha256"]},
        "host": active["host"], "reference": active.get("reference"),
        "active": {**document["active"], "result": active["result"]},
        "regressions": [{**required, "result": results[f"regression-{index}"]["result"]}
                        for index, required in enumerate(document["regressions"])]})
    return path


def settled_problems(receipt: dict, document: dict, workspace: Path) -> list[str]:
    """Why a settled checkpoint is not the source the receipt passed."""
    problems = []
    if assignment.git(workspace, "status", "--porcelain").strip():
        problems.append("the candidate has unsettled changes")
    editable = receipt["source"]["editable"]
    if set(editable) != set(assignment.access(workspace, document["mode"])["editable"]):
        problems.append("the settled editable files differ from the checked set")
    problems += [f"{name} changed after the check" for name, digest in editable.items()
                 if not (workspace / name).is_file() or sha256_file(workspace / name) != digest]
    built = Path(receipt["library"]["path"])
    if not built.is_file() or sha256_file(built) != receipt["library"]["sha256"]:
        problems.append("the checked library changed")
    required = [item["scenario_sha256"] for item in document["regressions"]]
    if (receipt["active"]["scenario_sha256"] != document["active"]["scenario_sha256"]
            or [item["scenario_sha256"] for item in receipt["regressions"]] != required):
        problems.append("the receipt does not cover the assigned scenarios")
    return problems


def function(selector: str, mode: str) -> dict:
    """What the issue's function is called, exports and is already known to do."""
    inventory = artifacts.gl_live_registration_inventory()
    row = inventory["live"].get(selector) or inventory["boundaries"].get(selector) or {}
    symbol, declaration = row.get("symbol", ""), row.get("declaration")
    if mode == "m" and declaration:  # M exports the same signatures under its own names
        declaration = declaration.replace("eu4_gl_live_", "eu4_metal_live_")
    return {"symbol": symbol, "entry_rva": f"{row.get('entry', 0):#x}",
            "declaration": declaration,
            "knowledge": sorted(path.relative_to(TRUSTED).as_posix() for path in
                                (TRUSTED / "docs/knowledge/gfx").glob(f"*/{symbol}.md"))}


def inspect(path: Path, request: dict) -> dict:
    """The issue with its offline replay, or a bounded view of a bound scenario."""
    document = assignment.load(path)
    bound = [document["active"], *document["regressions"]]
    selected = request.get("scenario", 0)
    if type(selected) is not int or not 0 <= selected < len(bound):
        raise ValueError(f"scenario must be 0 (active) to {len(bound) - 1}")
    item = bound[selected]
    if request.get("view", "issue") == "issue":
        checks = sorted(Path(document["directory"]).glob(f"{CHECKS}/*.json"),
                        key=lambda check: int(check.stem))
        drawn = item.get("draws")
        return {"view": "issue", "acquisition": item["acquisition"], "issue": item["issue"],
                # Another function than the one it surfaced at drew a difference.
                **({"draws": drawn} if drawn and drawn.get("first") else
                   {"function": function(item["issue"].get("selector"), document["mode"])}),
                "regressions": [other["acquisition"] for other in document["regressions"]],
                "checks_used": len(checks), "check_budget": document["checks"],
                "seconds_left": max(0, int(document["deadline"] - time.time())),
                "latest_check": json.loads(checks[-1].read_text()) if checks else None}
    acquisition = Path(item["acquisition"])
    observation = json.loads((acquisition / "observation.json").read_text())
    row, = [row for row in observation["artifacts"] if row["path"] == scenario.FILE]
    calls = scenario.parse(verified_file(acquisition, scenario.FILE, row["bytes"], row["sha256"]))
    until = item.get("until")
    calls = [call for call in calls if until is None or call.invocation <= until]
    return scenario.view(calls, artifacts.gl_live_selectors(), request)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("operation", choices=("check", "inspect"))
    parser.add_argument("assignment", type=Path)
    parser.add_argument("request", nargs="?", default="{}", help="inspect selection as JSON")
    arguments = parser.parse_args(argv)
    try:
        if arguments.operation == "check":
            report = check(arguments.assignment)
        else:
            report = inspect(arguments.assignment, json.loads(arguments.request))
    except (assignment.AssignmentError, EvidenceError, OSError, ValueError) as error:
        print(f"scenario_check: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report.get("result", "passed") == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
