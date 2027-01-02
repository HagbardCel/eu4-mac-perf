"""Offline replay: load one workload and run one backend.

Development tool. Its result is not independent qualification; qualification
compiles the same backend sources into its own trusted host.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from tools import candidate as artifacts, process, scenario
from tools.evidence import (EvidenceError, admit_output, sha256_file,
                            unavailable, verified_file)
from tools.workload_view import (attribute_manifest,
                                 prepare as prepare_workload)

REPO_ROOT = Path(__file__).resolve().parent.parent
HOSTS = {"gl": REPO_ROOT / ".build/arm64/eu4-gl-host",
         "metal": REPO_ROOT / ".build/arm64/eu4-metal-host"}
SCENARIO_HOST = REPO_ROOT / ".build/x86_64/eu4-scenario-host"
# The host exits 75 when a recorded address is taken; a new process places its
# own allocations elsewhere.
_OCCUPIED, _PLACEMENTS = 75, 8
# Issues that an earlier drawing call may have caused.
_CONTENT_ISSUES = {"frame_divergence", "resource_divergence"}


class ReplayUnavailable(EvidenceError): pass

_OBSERVATION = re.compile(r"([0-9]+):(?:([0-9]+)|texture:([0-9]+):([0-9]+)|(destination))")
_EXECUTION_EXIT_CODES = {"completed": 0, "invalid_input": 2, "unsupported": 3, "failed": 4}
_MAX_UNSCHEDULED_GL_DRAWS = 16
_MAX_INLINE_STDOUT_BYTES = 2_048
_MAX_INLINE_STDERR_BYTES = 16_000
_PREVIEW_CHARS = 340  # <= 4,082 JSON-serialized bytes even for astral Unicode
_UINT32_MAX = 2**32 - 1


def _store_stream(report: dict, key: str, text: str, out_dir: Path,
                  filename: str, limit: int) -> None:
    if len(json.dumps(text).encode("utf-8")) > limit:
        path = out_dir / filename
        path.write_text(text, encoding="utf-8")
        report.update({key: "", f"{key}_preview": text[:_PREVIEW_CHARS],
                       f"{key}_file": str(path),
                       f"{key}_bytes": len(text.encode("utf-8")),
                       f"{key}_truncated": True})
    else:
        report[key] = text


def _check_unscheduled_gl_draws(workload_path: Path, stop_after: int | None) -> None:
    try:
        doc = json.loads(workload_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    ops = doc.get("operations") if isinstance(doc, dict) else None
    if not isinstance(ops, list):
        return
    if type(stop_after) is int and stop_after >= 0:
        ops = ops[:stop_after + 1]
    draws = [(i, op) for i, op in enumerate(ops) if isinstance(op, dict) and op.get("kind") == "draw"]
    if len(draws) <= _MAX_UNSCHEDULED_GL_DRAWS:
        return
    last_op, last_draw = draws[-1]
    targets = doc.get("targets") if isinstance(doc.get("targets"), list) else []
    target_idx = next((i for i, t in enumerate(targets)
                       if isinstance(t, dict) and t.get("id") == last_draw.get("target")), 0)
    raise EvidenceError(
        f"OpenGL replay of {len(draws)} draws without observations exceeds the unscheduled limit "
        f"({_MAX_UNSCHEDULED_GL_DRAWS}); pass observations (e.g. ['{last_op}:{target_idx}'])")


def parse_observation(value: str) -> tuple:
    match = _OBSERVATION.fullmatch(value)
    if match is None:
        raise ValueError(f"invalid --observe {value!r}: expected operation:target, "
                         "operation:texture:index:level or operation:destination")
    operation, target, texture, level, destination = match.groups()
    if any(int(n) > _UINT32_MAX for n in (operation, target, texture) if n is not None) or (
            level is not None and int(level) > 2**31 - 1):
        raise ValueError(f"invalid --observe {value!r}: value exceeds the native domain")
    if target is not None:
        return int(operation), int(target)
    if destination:
        return int(operation), destination
    return int(operation), "texture", int(texture), int(level)


def executable(backend: str) -> Path:
    configured = os.environ.get(f"EU4_{backend.upper()}_HOST")
    return (Path(configured).expanduser() if configured else HOSTS[backend]).resolve()


def replay(backend: str, input_dir: Path, out_dir: Path,
           binary: Path | None = None, program: Path | None = None,
           *, timeout: float = 120, capture_admission: bool = False,
           workload_admission: bool = False,
           omit: bool = False,
           observations: list[tuple] | None = None,
           stop_after: int | None = None) -> dict:
    """Run one fresh bounded execution and return its report with the status."""
    out_dir = admit_output(out_dir)
    binary = (binary or executable(backend)).resolve()
    if not binary.is_file():
        raise ReplayUnavailable(f"host executable not found: {binary}")
    provenance = {
        "source": artifacts.source(str(REPO_ROOT)),
        "host": {"path": str(binary), "sha256": sha256_file(binary)},
    }
    if program is not None and backend != "metal":
        raise EvidenceError("a derived program artifact applies to the Metal backend only")
    if (capture_admission or workload_admission) and backend != "gl":
        raise EvidenceError("capture admission applies to the OpenGL backend only")
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ReplayUnavailable(f"the output directory is unavailable: {error}") from error
    mode = ("validate-capture" if capture_admission else "validate-workload"
            if workload_admission else "omit" if omit else "draw")
    with tempfile.TemporaryDirectory(prefix="eu4-replay-") as scratch:
        try:
            prepared = prepare_workload(input_dir, Path(scratch) / "input")
        except (EvidenceError, ValueError) as invalid:
            reason = str(invalid)
            report = {"execution": "invalid_input", "reason": reason,
                      "exit_code": 2, "stdout": "", "stderr": reason,
                      "ok": False, **provenance}
            (out_dir / "execution.json").write_text(
                json.dumps(report, indent=2, sort_keys=True))
            return report
        if backend == "gl" and not (observations or capture_admission or workload_admission):
            _check_unscheduled_gl_draws(prepared.path / "workload.json", stop_after)
        command = [str(binary), "--input", str(prepared.path),
                   "--out", str(out_dir), "--mode", mode]
        if program is not None:
            command += ["--program", str(program)]
        if stop_after is not None:
            if type(stop_after) is not int or not 0 <= stop_after <= _UINT32_MAX:
                raise ValueError("stop_after must be an unsigned 32-bit operation index")
            command += ["--stop-after", str(stop_after)]
        for item in observations or ():
            command += ["--observe", ":".join(map(str, item))]
        try:
            completed = process.run(command, timeout=timeout)
        except OSError as error:
            raise ReplayUnavailable(f"host invocation failed: {error}") from error
        manifest_path = out_dir / "observations.json"
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text())
                attributed = attribute_manifest(manifest, input_dir, prepared)
                if attributed.get("stop_after") != stop_after:
                    raise EvidenceError("the native observation has a different replay stop operation")
                manifest_path.write_text(
                    json.dumps(attributed, indent=2, sort_keys=True))
            except (EvidenceError, OSError, ValueError, KeyError, TypeError) as error:
                raise ReplayUnavailable(
                    f"the replay host observation manifest is invalid: {error}") from error
    report_path = out_dir / "execution.json"
    if not report_path.is_file():
        detail = completed.stderr.strip()
        suffix = f" (exit {completed.returncode}" + (f": {detail[:240]}" if detail else "") + ")"
        raise ReplayUnavailable(f"the replay host produced no execution report{suffix}")
    try:
        report = json.loads(report_path.read_text())
    except (OSError, ValueError) as error:
        raise ReplayUnavailable(f"the replay host execution report is invalid: {error}") from error
    execution = report.get("execution") if isinstance(report, dict) else None
    if (not isinstance(execution, str) or execution not in _EXECUTION_EXIT_CODES
            or not isinstance(report.get("reason"), str)):
        raise ReplayUnavailable("the replay host execution report is unrecognizable")
    if completed.returncode < 0:
        raise ReplayUnavailable(
            f"the replay host terminated by signal {-completed.returncode} after reporting {execution}")
    if completed.returncode != _EXECUTION_EXIT_CODES[execution]:
        raise ReplayUnavailable(
            f"the replay host exit code {completed.returncode} disagrees with execution status {execution}")
    if execution == "failed" and (capture_admission or workload_admission):
        detail = report["reason"] or completed.stderr.strip() or "execution failed"
        raise ReplayUnavailable(f"the replay host failed during admission: {detail}")
    report["exit_code"] = completed.returncode
    _store_stream(report, "stdout", completed.stdout, out_dir,
                  "observations.jsonl", _MAX_INLINE_STDOUT_BYTES)
    _store_stream(report, "stderr", completed.stderr.strip(), out_dir,
                  "stderr.txt", _MAX_INLINE_STDERR_BYTES)
    report["ok"] = completed.returncode == 0 and report.get("execution") == "completed"
    report.update(provenance)
    if stop_after is not None:
        report["stop_after"] = stop_after
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def _scenario_result(recorded: dict, host: dict, calls: int) -> str:
    """Judge a host report against the verified issue and call count."""
    presented = recorded.get("site_presentation", 0)
    if host.get("status") == "clean":
        whole = (host.get("replayed"), host.get("matched_presents")) == (calls, presented)
        return "passed" if whole else "incomplete"
    if host.get("status") != "issue":
        return "incomplete"
    issue = host.get("issue", {})
    # Presentations before the issue must have matched their originals again.
    earlier = presented - (recorded.get("selector") == "present")
    same = (host.get("replayed"), host.get("matched_presents")) == (calls, earlier) and all(
        issue.get(key) == recorded.get(key) for key in ("kind", "selector", "invocation"))
    # The observation keeps at most 4096 bytes of the detail.
    if not same or issue.get("detail", "")[:4096] != recorded.get("detail"):
        return "different"
    # Another issue may cut a call short; the same one leaves nothing unused.
    return "incomplete" if host.get("reason") else "reproduced"


def _leaves(value: object, path: str = ""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _leaves(item, f"{path}.{key}" if path else key)
    else:
        yield path, value


def compare_draws(candidate: dict, original: dict, selectors: dict[int, str]) -> dict:
    """What the candidate's drawing calls left differently from the original's own
    functions: the first such call and how often each value differs."""
    first, differing = None, Counter()
    for invocation, ours in candidate.items():  # it may stop before the recording does
        theirs = original.get(invocation, {})
        if ours == theirs:
            continue
        ours, theirs = dict(_leaves(ours)), dict(_leaves(theirs))
        # A digest covers which pixels changed and to what.
        found = {name.removeprefix("gl."): {"candidate": ours.get(name), "original": value}
                 for name, value in {**dict.fromkeys(ours), **theirs}.items()
                 if name != "changed" and ours.get(name) != value}
        if found.pop("digest", None):
            found["pixels_changed"] = {"candidate": ours.get("changed"),
                                       "original": theirs.get("changed")}
        differing.update(found.keys())
        if found and first is None:
            first = {"invocation": int(invocation), "selector": selectors.get(int(invocation)),
                     "differences": found}
    return {"compared": len(candidate), "first": first,
            "differing": dict(differing.most_common(20))}


def replay_scenario(acquisition: Path, library: Path, out_dir: Path,
                    binary: Path | None = None, *, timeout: float = 120,
                    confine=lambda _inputs: (), scratch: Path | None = None) -> dict:
    """Run one recorded first issue against a candidate library.

    `confine` maps the directory of everything the host reads to a sandbox prefix.
    With `scratch`, which the host may write, a divergence of contents or frames is
    replayed again with the original's own state and drawing functions and every
    drawing call is compared.
    """
    out_dir = admit_output(out_dir)
    source = artifacts.source(str(REPO_ROOT))
    with tempfile.TemporaryDirectory(prefix="eu4-scenario-") as private:
        # Everything that runs is a private copy (a clone, for size), checked after
        # copying, so the verdict names what ran whatever replaces the originals.
        def copied(role: str, path: Path) -> Path:
            if process.run(["/bin/cp", "-c", path, f"{private}/{role}"],
                           timeout=timeout).returncode:
                raise ReplayUnavailable(f"cannot copy the {role} {path}")
            return Path(private) / role

        ran, provenance = [], {}
        for role, path in (("host", (binary or SCENARIO_HOST).resolve()),
                           ("library", library.resolve())):
            ran.append(copied(role, path))
            provenance[role] = {"path": str(path), "sha256": sha256_file(ran[-1])}
        try:
            observation = json.loads((acquisition / "observation.json").read_text())
            issue = observation["gl_shadow"]["issue"]
            row, = [row for row in observation["artifacts"] if row["path"] == scenario.FILE]
            recording = copied(scenario.FILE, acquisition / scenario.FILE)
            calls = scenario.parse(verified_file(
                recording.parent, recording.name, row["bytes"], row["sha256"]))
            problem = scenario.problem(calls, observation["gl_shadow"])
            if problem:
                raise ValueError(problem)
            recorded = json.loads((acquisition / "request.json").read_text())["executable"]
            executable = copied("executable", Path(recorded["path"]))
            if sha256_file(executable) != recorded["sha256"]:
                raise ValueError("the recorded executable is no longer installed")
        except (OSError, KeyError, TypeError, ValueError) as error:
            raise EvidenceError(
                f"the acquisition has no usable replay scenario: {error}") from error
        out_dir.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout

        def replayed(*drawing) -> tuple[int, dict]:
            for placement in range(1, _PLACEMENTS + 1):
                completed = process.run([*confine(Path(private)), ran[0], recording, ran[1],
                                         executable, *drawing],
                                        timeout=max(deadline - time.monotonic(), 0.001))
                if completed.returncode != _OCCUPIED:
                    break
            try:
                if completed.returncode == 0:
                    return placement, json.loads(completed.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                pass
            return placement, {"status": "incomplete",
                               "reason": f"host exit {completed.returncode}: "
                                         f"{completed.stderr.strip()[-2000:]}"}

        drawn = [scratch / name for name in ("candidate.json", "original.json")] if scratch else []
        placement, host = replayed(*drawn[:1])
        report = {"result": _scenario_result(issue, host, len(calls)),
                  "recorded_issue": issue, "replay": host, "recorded_calls": len(calls),
                  "placements": placement, "scenario_sha256": row["sha256"],
                  "scenario_bytes": row["bytes"], **provenance, "source": source}
        if drawn and host.get("issue", {}).get("kind") in _CONTENT_ISSUES:
            try:
                _, reference = replayed(drawn[1], "original")
            except TimeoutError as error:  # a diagnosis never costs the verdict
                reference = {"status": "incomplete", "reason": str(error)}
            selectors = artifacts.gl_live_selectors()
            # Only a run that reproduces the recording can serve as reference.
            report["draws"] = compare_draws(
                *(json.loads(path.read_text()) for path in drawn),
                {call.invocation: selectors[call.site] for call in calls}) \
                if reference["status"] == "clean" else {"unavailable": reference}
    (out_dir / "replay.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay one serialized workload.")
    parser.add_argument("--scenario", type=Path,
                        help="acquisition whose recorded first issue to replay")
    parser.add_argument("--library", type=Path, help="candidate library for --scenario")
    parser.add_argument("--backend", choices=("gl", "metal"))
    parser.add_argument("--input", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--program", type=Path,
                        help="derived program artifact for the Metal backend")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--stop-after", type=int, help="execute through this zero-based operation")
    parser.add_argument("--observe", action="append", default=[], metavar="OPERATION:RESOURCE",
                        help="select a target index, texture:index:level or destination")
    arguments = parser.parse_args(argv)
    if arguments.scenario is not None:
        if arguments.library is None or arguments.backend or arguments.input:
            parser.error("--scenario takes --library and no --backend or --input")
    elif not (arguments.backend and arguments.input) or arguments.library:
        parser.error("--backend and --input are required without --scenario")
    try:
        observations = [parse_observation(value) for value in arguments.observe]
    except ValueError as invalid:
        parser.error(str(invalid))
    try:
        if arguments.scenario is not None:
            report = replay_scenario(arguments.scenario, arguments.library, arguments.out,
                                     timeout=arguments.timeout)
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0 if report["result"] in ("reproduced", "passed") else 1
        report = replay(arguments.backend, arguments.input, arguments.out,
                        program=arguments.program, timeout=arguments.timeout,
                        observations=observations, stop_after=arguments.stop_after)
    except ReplayUnavailable as refused:
        return unavailable(refused)
    except EvidenceError as refused:
        print(refused, file=sys.stderr)
        return 2
    except TimeoutError as expired:
        print(json.dumps({"execution": "timeout", "ok": False,
                          "detail": str(expired)}))
        return 1
    except OSError as error:
        return unavailable(error)
    except ValueError as invalid:
        print(f"replay: {invalid}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
