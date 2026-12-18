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
from tools.evidence import EvidenceError, admit_output, sha256_file
from tools.workload_view import (attribute_manifest,
                                 prepare as prepare_workload)

REPO_ROOT = Path(__file__).resolve().parent.parent
HOSTS = {"gl": REPO_ROOT / ".build/arm64/eu4-gl-host",
         "metal": REPO_ROOT / ".build/arm64/eu4-metal-host"}


class ReplayUnavailable(EvidenceError): pass

_OBSERVATION = re.compile(r"([0-9]+):([0-9]+)")
_UINT32_MAX = 2**32 - 1


def parse_observation(value: str) -> tuple[int, int]:
    """The native host's exact <operation>:<target> domain.

    The native parser accepts only decimal digits separated by one colon and
    rejects values above UINT32_MAX. Python agrees instead of normalizing signs,
    whitespace, underscores or oversized values into a valid request.
    """
    match = _OBSERVATION.fullmatch(value)
    if match is None:
        raise ValueError(f"invalid --observe {value!r}: expected <operation>:<target>")
    operation, target = (int(group) for group in match.groups())
    if operation > _UINT32_MAX or target > _UINT32_MAX:
        raise ValueError(f"invalid --observe {value!r}: value exceeds the native domain")
    return operation, target


def executable(backend: str) -> Path:
    configured = os.environ.get(f"EU4_{backend.upper()}_HOST")
    return (Path(configured).expanduser() if configured else HOSTS[backend]).resolve()


def replay(backend: str, input_dir: Path, out_dir: Path,
           binary: Path | None = None, program: Path | None = None,
           *, timeout: float = 120, capture_admission: bool = False,
           omit: bool = False,
           observations: list[tuple[int, int]] | None = None) -> dict:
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
    if capture_admission and backend != "gl":
        raise EvidenceError("capture admission applies to the OpenGL backend only")
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ReplayUnavailable(f"the output directory is unavailable: {error}") from error
    mode = "validate-capture" if capture_admission else "omit" if omit else "draw"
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
        for operation, target in observations or ():
            command += ["--observe", f"{operation}:{target}"]
        try:
            completed = process.run(command, timeout=timeout)
        except OSError as error:
            raise ReplayUnavailable(f"host invocation failed: {error}") from error
        manifest_path = out_dir / "observations.json"
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text())
                attributed = attribute_manifest(manifest, input_dir, prepared)
                manifest_path.write_text(
                    json.dumps(attributed, indent=2, sort_keys=True))
            except (EvidenceError, OSError, ValueError, KeyError, TypeError) as error:
                raise ReplayUnavailable(
                    f"the replay host observation manifest is invalid: {error}") from error
    report_path = out_dir / "execution.json"
    if not report_path.is_file():
        raise ReplayUnavailable("the replay host produced no execution report")
    try:
        report = json.loads(report_path.read_text())
    except (OSError, ValueError) as error:
        raise ReplayUnavailable(f"the replay host execution report is invalid: {error}") from error
    if not isinstance(report, dict) or report.get("execution") not in (
            "completed", "unsupported", "invalid_input", "failed") \
            or not isinstance(report.get("reason"), str):
        raise ReplayUnavailable("the replay host execution report is unrecognizable")
    report["exit_code"] = completed.returncode
    report["stdout"] = completed.stdout
    report["stderr"] = completed.stderr.strip()
    report["ok"] = completed.returncode == 0 and report.get("execution") == "completed"
    report.update(provenance)
    if report_path.is_file():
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
    parser.add_argument("--observe", action="append", default=[],
                        metavar="OPERATION:TARGET",
                        help="retain one observed target after the operation")
    arguments = parser.parse_args(argv)
    observations = []
    for value in arguments.observe:
        try:
            observations.append(parse_observation(value))
        except ValueError as invalid:
            parser.error(str(invalid))
    try:
        report = replay(arguments.backend, arguments.input, arguments.out,
                        program=arguments.program, timeout=arguments.timeout,
                        observations=observations)
    except ReplayUnavailable as refused:
        print(json.dumps({"status": "unavailable", "detail": str(refused)}))
        return 1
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
