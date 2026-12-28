"""Offline replay: load one workload and run one backend.

Development tool. Its result is not independent qualification; qualification
compiles the same backend sources into its own trusted host.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from tools import candidate as artifacts, process
from tools.evidence import (EvidenceError, admit_output, sha256_file,
                            unavailable)
from tools.workload_view import (attribute_manifest,
                                 prepare as prepare_workload)

REPO_ROOT = Path(__file__).resolve().parent.parent
HOSTS = {"gl": REPO_ROOT / ".build/arm64/eu4-gl-host",
         "metal": REPO_ROOT / ".build/arm64/eu4-metal-host"}


class ReplayUnavailable(EvidenceError): pass

_OBSERVATION = re.compile(r"([0-9]+):(?:([0-9]+)|texture:([0-9]+):([0-9]+)|(destination))")
_UNSCHEDULED_OBSERVED = re.compile(r"observed-[0-9]+-(?:restore|post)\.bgra")
_MAX_INLINE_STDOUT, _MAX_UNSCHEDULED_OBSERVED, _UINT32_MAX = 128_000, 32, 2**32 - 1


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
        pruned_observed = 0
        if backend == "gl" and not (observations or capture_admission or workload_admission):
            unscheduled = [p for p in out_dir.iterdir() if p.is_file() and _UNSCHEDULED_OBSERVED.fullmatch(p.name)]
            if len(unscheduled) > _MAX_UNSCHEDULED_OBSERVED:
                for p in unscheduled:
                    p.unlink(missing_ok=True)
                pruned_observed = len(unscheduled)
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
    if not isinstance(report, dict) or report.get("execution") not in (
            "completed", "unsupported", "invalid_input", "failed") \
            or not isinstance(report.get("reason"), str):
        raise ReplayUnavailable("the replay host execution report is unrecognizable")
    report["exit_code"] = completed.returncode
    if len(completed.stdout) > _MAX_INLINE_STDOUT:
        stdout_path = out_dir / "observations.jsonl"
        stdout_path.write_text(completed.stdout, encoding="utf-8")
        report["stdout"] = completed.stdout[:4096]
        report["stdout_file"] = str(stdout_path)
        report["stdout_bytes"] = len(completed.stdout)
        report["stdout_truncated"] = True
    else:
        report["stdout"] = completed.stdout
    if pruned_observed:
        report["pruned_unscheduled_observations"] = pruned_observed
    stderr = completed.stderr.strip()
    report["stderr"] = stderr[:8192] if len(stderr) > 8192 else stderr
    report["ok"] = completed.returncode == 0 and report.get("execution") == "completed"
    report.update(provenance)
    if stop_after is not None:
        report["stop_after"] = stop_after
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay one serialized workload.")
    parser.add_argument("--backend", required=True, choices=("gl", "metal"))
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--program", type=Path,
                        help="derived program artifact for the Metal backend")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--stop-after", type=int, help="execute through this zero-based operation")
    parser.add_argument("--observe", action="append", default=[], metavar="OPERATION:RESOURCE",
                        help="select a target index, texture:index:level or destination")
    arguments = parser.parse_args(argv)
    try:
        observations = [parse_observation(value) for value in arguments.observe]
    except ValueError as invalid:
        parser.error(str(invalid))
    try:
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
    except ValueError as invalid:
        print(f"replay: {invalid}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
