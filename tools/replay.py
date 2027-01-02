"""Offline replay: load one workload and run one backend.

Development tool. Its result is not independent qualification; qualification
compiles the same backend sources into its own trusted host.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import struct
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


def _scenario_result(recorded: dict, host: dict, calls: list, present: int) -> str:
    """Judge a host report against the verified issue and the calls it had to replay."""
    reached = host.get("replayed"), host.get("matched_presents")
    presents = [call.site == present for call in calls]
    if host.get("status") == "clean":
        return "passed" if reached == (len(calls), sum(presents)) else "incomplete"
    if host.get("status") != "issue":
        return "incomplete"
    issue = host.get("issue", {})
    at = next((index for index, call in enumerate(calls)
               if call.invocation in (recorded.get("invocation"), recorded.get("parent"))), None)
    # Presentations before the issue must have matched their originals again.
    same = at is not None and reached == (at + 1, sum(presents[:at])) and all(
        issue.get(key) == recorded.get(key) for key in ("kind", "selector", "invocation"))
    # The observation keeps at most 4096 bytes of the detail.
    if not same or issue.get("detail", "")[:4096] != recorded.get("detail", "")[:4096]:
        return "different"
    # Another issue may cut a call short; the same one leaves nothing unused.
    return "incomplete" if host.get("reason") else "reproduced"


def _leaves(value: object, path: str = ""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _leaves(item, f"{path}.{key}" if path else key)
    else:
        yield path, value


def compare_draws(candidate: dict, other: dict, selectors: dict[int, str],
                  name: str = "original") -> dict:
    """What the candidate's drawing calls left differently from another run of the
    same calls: the first such call and how often each value differs."""
    first, differing = None, Counter()
    for invocation, ours in candidate.items():  # it may stop before the other does
        theirs = dict(other.get(invocation, {}))
        # A Metal candidate has no GL state; the other's explains the differing pixels.
        state = theirs.pop("gl", None) if "gl" not in ours else None
        if ours == theirs:
            continue
        ours, theirs = dict(_leaves(ours)), dict(_leaves(theirs))
        # A digest covers which pixels changed and to what.
        found = {key.removeprefix("gl."): {"candidate": ours.get(key), name: value}
                 for key, value in {**dict.fromkeys(ours), **theirs}.items()
                 if key != "changed" and ours.get(key) != value}
        if found.pop("digest", None):
            found["pixels_changed"] = {"candidate": ours.get("changed"),
                                       name: theirs.get("changed")}
        differing.update(found.keys())
        if found and first is None:
            first = {"invocation": int(invocation), "selector": selectors.get(int(invocation)),
                     "differences": found, **({f"{name}_state": state} if state else {})}
    return {"compared": len(candidate), "first": first,
            "differing": dict(differing.most_common(20))}


def compare_pixels(candidate: bytes, other: bytes, name: str = "original") -> dict:
    """How two BGRA targets, each followed by its extent, differ. Rows count upwards."""
    (width, height), theirs = (struct.unpack("<II", data[-8:]) for data in (candidate, other))
    if (width, height) != theirs:
        return {"extent": {"candidate": [width, height], name: [*theirs]}}
    pairs = zip(memoryview(candidate).cast("I"), memoryview(other).cast("I"))
    found = [(index % width, index // width, *(
        [pixel >> shift & 255 for shift in (16, 8, 0, 24)] for pixel in pair))
        for index, pair in enumerate(pairs) if pair[0] != pair[1]]
    if not found:
        return {"differing": 0}
    columns, rows = [item[0] for item in found], [item[1] for item in found]
    return {"differing": len(found), "box": [min(columns), min(rows), max(columns), max(rows)],
            "largest_rgba": [max(abs(ours[channel] - their[channel])
                                 for _, _, ours, their in found) for channel in range(4)],
            "examples": [{"at": [x, y], "candidate": ours, name: their}
                         for x, y, ours, their in found[::max(1, len(found) // 4)][:4]]}


def replay_scenario(acquisition: Path, library: Path, out_dir: Path,
                    binary: Path | None = None, *, timeout: float = 120,
                    confine=lambda _inputs: (), scratch: Path | None = None,
                    issue: dict | None = None, until: int | None = None,
                    reference: Path | None = None) -> dict:
    """Run a recording against a candidate library, whole or `until` one of its calls.

    `issue` is the one to reproduce, by default the recorded one. `confine` maps the
    directory of everything the host reads to a sandbox prefix. With `scratch`, which
    the host may write, a divergence of contents or frames is replayed again with the
    original's own state and drawing functions and every drawing call is compared.
    `reference` is G's library when the candidate is Metal: it takes the original's
    place there, and has to replay the frame of any issue itself.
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

        ran, provenance = {}, {}
        for role, path in (("host", binary or SCENARIO_HOST), ("library", library),
                           ("reference", reference)):
            if path is not None:
                ran[role] = copied(role, path.resolve())
                provenance[role] = {"path": str(path.resolve()), "sha256": sha256_file(ran[role])}
        try:
            observation = json.loads((acquisition / "observation.json").read_text())
            row, = [row for row in observation["artifacts"] if row["path"] == scenario.FILE]
            recording = copied(scenario.FILE, acquisition / scenario.FILE)
            calls = scenario.parse(verified_file(
                recording.parent, recording.name, row["bytes"], row["sha256"]))
            problem = scenario.problem(calls, observation["gl_shadow"])
            if problem:
                raise ValueError(problem)
            issue = issue or observation["gl_shadow"]["issue"]
            calls = [call for call in calls if until is None or call.invocation <= until]
            recorded = json.loads((acquisition / "request.json").read_text())["executable"]
            executable = copied("executable", Path(recorded["path"]))
            if sha256_file(executable) != recorded["sha256"]:
                raise ValueError("the recorded executable is no longer installed")
        except (OSError, KeyError, TypeError, ValueError) as error:
            raise EvidenceError(
                f"the acquisition has no usable replay scenario: {error}") from error
        out_dir.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout
        selectors = artifacts.gl_live_selectors()
        present = selectors.index("present")

        def replayed(role: str, last: int, *drawing) -> tuple[int, dict]:
            for placement in range(1, _PLACEMENTS + 1):
                completed = process.run(
                    [*confine(Path(private)), ran["host"], recording, ran[role], executable,
                     str(calls[last].invocation), *drawing],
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

        placement, host = replayed("library", -1)
        report = {"result": _scenario_result(issue, host, calls, present),
                  "recorded_issue": issue, "replay": host, "recorded_calls": len(calls),
                  "placements": placement, "scenario_sha256": row["sha256"],
                  "scenario_bytes": row["bytes"], **provenance, "source": source}
        found = host.get("issue")
        if found:
            at = max(index for index, call in enumerate(calls)
                     if call.invocation <= found["invocation"])
            end = next((index for index in range(at, len(calls))
                        if calls[index].site == present), len(calls) - 1)
            report["frame_end"] = calls[end].invocation
        # What stands in for the original, and how far it has to replay itself.
        other, upto = (("reference",), end) if found and reference else \
            (("library", "original"), at) if found else (None, None)

        def diagnosis(role: str, last: int, *drawing) -> dict:
            try:
                return replayed(role, last, *drawing)[1]
            except TimeoutError as error:  # a diagnosis never costs the verdict
                return {"status": "incomplete", "reason": str(error)}

        def drawing(last: int, role: str, *mode) -> tuple[dict, dict, bytes]:
            path = scratch / f"{'-'.join((role, *mode))}.json"
            host = diagnosis(role, last, path, *mode)
            pixels = path.with_name(path.name + ".pixels")
            return (host, json.loads(path.read_text()), pixels.read_bytes()) \
                if host["status"] != "incomplete" else (host, {}, b"")

        if scratch and found and found["kind"] in _CONTENT_ISSUES:
            with ThreadPoolExecutor(2) as both:
                (candidate, ours, _), (host, theirs, _) = both.map(
                    lambda run: drawing(*run), [(at, "library"), (upto, *other)])
                # Only a run that reproduces the recording can serve for comparison.
                if host["status"] != "clean" or candidate["status"] == "incomplete":
                    report["draws"] = {"unavailable": host if host["status"] != "clean"
                                       else candidate}
                else:
                    draws = report["draws"] = compare_draws(ours, theirs, {
                        call.invocation: selectors[call.site] for call in calls}, other[-1])
                    first = draws["first"]
                    if first and "pixels_changed" in first["differences"]:
                        last = next(index for index, call in enumerate(calls)
                                    if call.invocation == first["invocation"])
                        images = [run[2] for run in both.map(
                            lambda run: drawing(last, *run), [("library",), other])]
                        if all(images):
                            first["pixels"] = compare_pixels(*images, other[-1])
        elif found and reference:
            host = diagnosis("reference", end)
        if found and reference and host["status"] != "clean":
            report["reference_failed"] = host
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
