"""Capture preparation, raw-acquisition verification and evidence staging.

Prepare or acquire an operator-bound request, admit a completed acquisition
against its retained identities and resources, and stage a verified original
acquisition into the protected input/reference layout. Verification is
raw-acquisition admission; neither operation is qualification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

from tools.evidence import (EvidenceError, admit_output, admitted_output_file, legacy_gl_context, sha256_bytes,
                            sha256_file, verified_file)
from tools import candidate as artifacts
from tools import live_session, original_process, scenario
from tools.replay import ReplayUnavailable, executable as replay_executable, replay
from tools.workload_view import view, _relations

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_PATH = REPO_ROOT / "docs/knowledge/target.json"
DEFAULT_LIBRARY = REPO_ROOT / ".build/x86_64/libeu4-gl-capture.dylib"
DEFAULT_METAL_LIBRARY = REPO_ROOT / ".build/x86_64/libeu4-metal-live.dylib"
DEFAULT_GL_LIVE_LIBRARY = REPO_ROOT / ".build/x86_64/libeu4-gl-live.dylib"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
CONTEXT = re.compile(r"^0x[0-9a-fA-F]+$")
CASE_NAME = re.compile(r"[a-z0-9][a-z0-9._-]*")
RESOURCE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
REVISION = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
SELECTORS = {"caller_rva": (0, 2**63 - 1), "mode": (0, 0xFFFF),
             "first": (0, 0x7FFFFFFF), "count": (1, 0x7FFFFFFF),
             "expected_width": (1, 8192), "expected_height": (1, 8192),
             "submissions": (1, 100000), "max_operations": (1, 100000),
             "max_bytes": (1, 2**31), "duration_ms": (1, 120000), "start_clear": (1, 1),
             "uniform_probe": (0, 511), "frames": (1, 16), "startup": (1, 1),
             "skip_presentations": (1, 100000), "transfer": (1, 3)}
BLIT_KINDS = ("glBlitFramebufferEXT", "glBlitFramebuffer")
TRANSFER_KINDS = (("glCopyTexSubImage2D",), BLIT_KINDS, ("glCopyTexImage2D",))
DESTINATION_IMAGE = "destination-post.bgra"
CONTINUITY_FIELDS = (
    "draw_framebuffer", "read_framebuffer", "draw_buffer", "read_buffer",
    "attachment_type", "attachment_level", "attachment_name", "format", "width",
    "height", "samples", "depth_type", "stencil_type", "framebuffer_status",
    "context",
)


class CaptureError(RuntimeError):
    """The capture request is not admissible."""


class CaptureRequestError(CaptureError):
    """The candidate supplied request is invalid and can be corrected."""


CAPTURE_RECORD_ERRORS = (CaptureError, EvidenceError, OSError, TimeoutError,
                         KeyError, TypeError, ValueError, AttributeError)


def target() -> dict:
    return json.loads(TARGET_PATH.read_text())


def _bounded(name: str, value: int, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise CaptureError(f"{name} {value!r} is outside [{low}, {high}]")
    return value


def prepare(out: Path | str, *, executable: Path | str | None = None,
            library: Path | str | None = None, require_target: bool = False,
            metal: bool = False, gl_live: bool = False, gl_shadow: bool = False,
            site: str | None = None,
            prepared_programs: Path | str | None = None,
            **selectors: object) -> dict:
    if metal and (gl_live or gl_shadow):
        raise CaptureError("a request cannot be both metal-live and reconstructed GL")
    if gl_shadow and gl_live:
        raise CaptureError("gl-live replacement and gl-shadow execution are distinct")
    if gl_shadow:
        if site is not None and site != "all":
            raise CaptureError("gl-shadow requires the complete gl-live site selection")
        site = "all"
    elif site is not None and (not gl_live or not isinstance(site, str) or
                              artifacts.SITE_SELECTOR.fullmatch(site) is None):
        raise CaptureError("site is a bounded gl-live installation selector")
    destination = admit_output(out)
    pinned = target()
    binary = Path(executable or pinned["default_executable"]).expanduser().resolve()
    if not binary.is_file():
        raise CaptureError(f"executable {binary} is not a file")
    default_lib = (DEFAULT_METAL_LIBRARY if metal else
                   DEFAULT_GL_LIVE_LIBRARY if (gl_live or gl_shadow) else DEFAULT_LIBRARY)
    interposer = Path(library or default_lib).expanduser().resolve()
    if not interposer.is_file():
        raise CaptureError(f"interception library {interposer} is not a file")
    executable_digest = sha256_file(binary)
    if require_target and executable_digest != pinned["sha256"]:
        raise CaptureError(f"executable {binary} is not the pinned {pinned['target']}")
    request = {
        "format": 1,
        "executable": {"path": str(binary), "sha256": executable_digest},
        "library": {"path": str(interposer), "sha256": sha256_file(interposer)},
    }
    if gl_shadow:
        shadow_selectors = dict(selectors)
        shadow_selectors.setdefault("duration_ms", 30000)
        shadow_selectors.setdefault("max_bytes", 256 * 2**20)
        selection = _shadow_selection(shadow_selectors)
    else:
        selection = (_direct_selection(selectors, metal=metal) if not metal or any(
            value is not None for value in selectors.values()) else {})
    if metal:
        request["mode"] = "metal-live"
        if selection:
            request["selection"] = selection
        if prepared_programs is not None:
            root, research = authorized_prepared_root(
                str(prepared_programs), Path.cwd(), artifacts.evidence_root())
            info = _association_closure(root, None, report_root=research)
            request["prepared_programs"] = {
                "directory": str(root),
                "association_sha256": info["association_sha256"],
            }
        destination.mkdir(parents=True, exist_ok=True)
    else:
        if prepared_programs is not None:
            raise CaptureError("prepared programs apply only to metal-live execution")
        request["selection"] = selection
        if gl_live or gl_shadow:
            request["mode"] = "gl-shadow" if gl_shadow else "gl-live"
            if site is not None:
                request["site"] = site
        (destination / "blobs").mkdir(parents=True)
    with (destination / "request.json").open("x") as file:
        file.write(json.dumps(request, indent=2, sort_keys=True) + "\n")
    return request


def _relative(value: object) -> str:
    if not isinstance(value, str) or not value or Path(value).is_absolute() or \
            ".." in Path(value).parts:
        raise CaptureError("a prepared path is not a confined relative file")
    return value


def _retain_bytes(files: dict[str, bytes], relative: str, data: bytes, digest: str) -> None:
    """Collect one verified file; identical shared references are retained once."""
    if sha256_bytes(data) != digest:
        raise CaptureError(f"prepared file {relative} does not match its declared digest")
    if relative in files and files[relative] != data:
        raise CaptureError(f"prepared file {relative} has conflicting identities")
    files.setdefault(relative, data)


def _association_closure(root: Path, association_sha256: str | None, *,
                         report_root: Path | None = None,
                         destination: Path | None = None) -> dict:
    """The one validated traversal of a prepared executable closure.

    Every required file is read and verified exactly once. With a destination,
    the verified bytes are written once per relative path, so shared stage
    files are retained without exclusive-create collisions.
    """
    root = root.resolve()
    try:
        association_bytes = admitted_output_file(root / "association.json", root).read_bytes()
    except (EvidenceError, OSError) as error:
        raise CaptureError(f"the prepared association is unavailable: {error}") from error
    actual = sha256_bytes(association_bytes)
    if association_sha256 is not None and actual != association_sha256:
        raise CaptureError("the prepared association is missing or differs")
    try:
        association = json.loads(association_bytes)
    except ValueError as error:
        raise CaptureError(f"the prepared association is unreadable: {error}") from error
    if not isinstance(association, dict) or \
            not _integer(association.get("format_version")) or \
            association.get("format_version") != 1 or \
            association.get("synthetic") is not False or \
            not isinstance(association.get("programs"), list) or \
            not association["programs"] or len(association["programs"]) > 16:
        raise CaptureError("the prepared association is not a non-synthetic v1 input")
    observation = association.get("observation")
    if not isinstance(observation, dict) or \
            not isinstance(observation.get("directory"), str) or \
            not _digest(observation.get("report_sha256")):
        raise CaptureError("the prepared association has no observation identity")
    report_dir = Path(observation["directory"])
    try:
        if report_dir.is_symlink():
            raise CaptureError("the prepared association observation is a symlink")
        report_dir = report_dir.resolve(strict=True)
    except (OSError, ValueError, TypeError) as error:
        raise CaptureError(f"the prepared association observation is unavailable: {error}") from error
    if report_root is not None and not artifacts.inside(report_root, report_dir):
        raise CaptureError("the prepared association observation is not retained evidence")
    report = report_dir / "milestone-report.json"
    if not report.is_file() or report.is_symlink() or \
            sha256_file(report) != observation["report_sha256"]:
        raise CaptureError("the prepared association observation report differs")
    files = {"association.json": association_bytes}
    seen = set()
    programs = 0
    for entry in association["programs"]:
        if not isinstance(entry, dict) or \
                not all(_digest(entry.get(key)) for key in (
                    "engine_attributes_sha256", "document_sha256",
                    "vertex_sha256", "fragment_sha256")) or \
                not _integer(entry.get("storage_uniform_bound")) or \
                not 0 <= entry["storage_uniform_bound"] <= 6:
            raise CaptureError("a prepared association entry is invalid")
        artifact = Path(_relative(entry.get("artifact")))
        document = admitted_output_file(root / artifact, root)
        document_bytes = document.read_bytes()
        _retain_bytes(files, str(artifact), document_bytes, entry.get("document_sha256"))
        try:
            program = json.loads(document_bytes)
        except ValueError as error:
            raise CaptureError(f"a prepared program document is unreadable: {error}") from error
        if not isinstance(program, dict) or \
                not _integer(program.get("format_version")) or \
                program.get("format_version") != 2:
            raise CaptureError("a prepared program document is not format 2")
        stages = program.get("stages")
        if not isinstance(stages, dict) or not isinstance(stages.get("vertex"), dict) or \
                not isinstance(stages.get("fragment"), dict):
            raise CaptureError("a prepared program document is missing a stage")
        key = (stages["vertex"].get("original_sha256"),
               stages["fragment"].get("original_sha256"))
        if key != (entry.get("vertex_sha256"), entry.get("fragment_sha256")):
            raise CaptureError("a prepared program stage identity differs")
        if key in seen:
            raise CaptureError("a prepared program stage identity repeats")
        seen.add(key)
        for stage in stages.values():
            if not isinstance(stage, dict) or not _digest(stage.get("original_sha256")) or \
                    not _digest(stage.get("msl_sha256")):
                raise CaptureError("a prepared program stage is invalid")
            stage_source = Path(_relative(stage.get("source")))
            relative = str(artifact.parent / stage_source)
            if relative not in files:
                files[relative] = admitted_output_file(
                    document.parent / stage_source, document.parent).read_bytes()
            _retain_bytes(files, relative, files[relative], stage.get("msl_sha256"))
        uniforms = program.get("uniforms")
        if uniforms is None:
            members = []
        elif not isinstance(uniforms, dict):
            raise CaptureError("a prepared uniform declaration is not an object")
        else:
            members = uniforms.get("members")
            if not isinstance(members, list) or not members:
                raise CaptureError("a prepared uniform member declaration is invalid")
        if entry.get("storage_uniform_bound") != len(members):
            raise CaptureError("a prepared storage bound differs from its document")
        programs += 1
    if destination is not None:
        destination.mkdir(parents=True, exist_ok=True)
        for relative, data in files.items():
            _write_file(destination / relative, data)
    return {"association_sha256": association_sha256 or actual, "programs": programs}


def _confined_prepared_root(root: Path, relative: Path) -> Path:
    if (relative.is_absolute() or not relative.parts
            or any(part in ("", "..") for part in relative.parts)):
        raise CaptureRequestError("the prepared association reference is malformed")
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise CaptureRequestError(
                "the prepared association root contains a symlink component")
    try:
        source = current.resolve(strict=True)
    except (OSError, ValueError, TypeError) as error:
        raise CaptureError(f"the prepared association root is unavailable: {error}") from error
    if not source.is_dir():
        raise CaptureError("the prepared association root is not a directory")
    if root not in source.parents:
        raise CaptureRequestError("the prepared association root is not authorized")
    return source


def authorized_prepared_root(directory: object, workspace: Path | str,
                             evidence: Path) -> tuple[Path, Path]:
    """Resolve one prepared association reference below its chosen root.

    Syntax, traversal, symlink and root-selection violations are correctable
    request errors; an otherwise permitted missing or unreadable directory is
    an operational prerequisite failure.
    """
    if isinstance(directory, Path):
        directory = str(directory)
    if (not isinstance(directory, str) or not directory
            or directory.startswith("~") or "\0" in directory):
        raise CaptureRequestError("the prepared association root is malformed")
    try:
        workspace_root = Path(workspace).expanduser().resolve(strict=True)
        research_path = Path(evidence).expanduser() / "research"
        research = research_path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError, TypeError) as error:
        raise CaptureError(f"the prepared association roots are unavailable: {error}") from error
    if not workspace_root.is_dir():
        raise CaptureError("the candidate workspace is unavailable")
    if research_path.is_symlink() or not research.is_dir():
        raise CaptureError("the retained research root is unavailable")
    if directory.startswith("evidence:"):
        relative = Path(directory.removeprefix("evidence:"))
        return _confined_prepared_root(research, relative), research
    raw = Path(directory)
    if not raw.is_absolute():
        return _confined_prepared_root(workspace_root, raw), research
    for root in (workspace_root, research):
        if raw.is_relative_to(root):
            return _confined_prepared_root(root, raw.relative_to(root)), research
    raise CaptureRequestError("the prepared association root is not authorized")


def prepared_association(root: Path | str, *, destination: Path | None = None,
                         report_root: Path | None = None) -> dict:
    """Validate and optionally retain one prepared association closure.

    ``_association_closure`` remains the one admission owner; this wrapper only
    preserves a direct root's symlink check and forwards the retention destination.
    """
    root = Path(root).expanduser()
    if root.is_symlink():
        raise CaptureRequestError("the prepared association root is a symlink")
    try:
        root = root.resolve(strict=True)
    except (OSError, ValueError, TypeError) as error:
        raise CaptureError(f"the prepared association root is unavailable: {error}") from error
    return _association_closure(root, None, report_root=report_root,
                                destination=destination)


def load_request(directory: Path | str) -> dict:
    return json.loads((Path(directory) / "request.json").read_text())


def runtime_environment(directory: Path | str) -> dict:
    request = load_request(directory)
    if "mode" in request:
        raise CaptureError("candidate captures use operator-owned acquire, not runtime_environment")
    return {"DYLD_INSERT_LIBRARIES": request["library"]["path"],
            "EU4_GL_CAPTURE_REQUEST":
                str((Path(directory) / "request.json").resolve())}


def _integer(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _digest(value) -> bool:
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def _address(value) -> int | None:
    if not isinstance(value, str) or CONTEXT.fullmatch(value) is None:
        return None
    number = int(value, 16)
    return number if number <= 0xFFFFFFFFFFFFFFFF else None


def _mapping(value, name: str, problems: list[str]) -> dict:
    if not isinstance(value, dict):
        problems.append(f"{name} is missing or malformed")
        return {}
    return value


def _confined_reference(base: Path, name: object) -> str | None:
    if not isinstance(name, str) or not name:
        return None
    try:
        return str(admitted_output_file(base / name, base))
    except (EvidenceError, OSError, ValueError):
        return None


def acquisition_references(root: Path, request: dict | None, *,
                           trace: bool = False, admission: dict | None = None) -> dict:
    """Locations in the verified layout and mode. Only admitted snapshots have provenance."""
    candidate_root = root if trace else root.parent
    metal = isinstance(request, dict) and request.get("mode") == "metal-live"
    report = None
    if metal:
        binding = request.get("metal")
        if not trace:
            report = "milestone-report.json"
        elif isinstance(binding, dict):
            report = binding.get("report_path")
    observation = "native/observation.json" if trace else "observation.json"
    receipt = "acquisition.json" if trace else "launch-receipt.json"
    artifact = None
    if admission is not None:
        library = admission["library"]
        if path := _confined_reference(candidate_root, library["snapshot_path"]):
            artifact = {"path": path, "sha256": library["sha256"]}
    return {
        "acquisition": str(root),
        "request": _confined_reference(root, "native/request.json" if trace else "request.json"),
        "observation": _confined_reference(root, observation) if trace or not metal else None,
        "report": _confined_reference(root, report),
        "receipt": _confined_reference(root, receipt),
        "lifecycle": _confined_reference(root, "native/lifecycle.json") if trace else None,
        "restoration": _confined_reference(root, "display-restoration.json"),
        "source": admission.get("source") if admission is not None else None,
        "artifact": artifact,
        "submitted_request": _confined_reference(candidate_root, "submitted-request.json")
        if admission is not None else None,
        "artifact_admission": _confined_reference(candidate_root, "artifact-admission.json")
        if admission is not None else None,
    }


def verify(directory: Path | str, *, current: bool = False) -> dict:
    """Validate one completed raw acquisition against its own request.

    `current` additionally re-verifies the installed executable and library
    files; retained evidence is otherwise bound by the prepared digests only.
    """
    return _verify(directory, current=current)[0]


def _verify(directory: Path | str, *, current: bool = False, frame: dict | None = None
            ) -> tuple[dict, dict, bytes]:
    """The one acquisition admission operation.

    Returns the summary, parsed request and exact verified observation bytes so
    staging consumes the same record. The source must be quiescent.
    """
    directory = Path(directory).resolve()
    try:
        request_bytes = admitted_output_file(directory / "request.json", directory).read_bytes()
        retained = sha256_bytes(request_bytes)
        request = json.loads(request_bytes)
        if not isinstance(request, dict):
            raise CaptureError("capture evidence request is not an object")
    except (EvidenceError, OSError, ValueError) as error:
        raise CaptureError(f"capture evidence is unreadable: {error}") from error
    operational: list[str] = []
    scientific: list[str] = []
    current_problems: list[str] = []
    launch, restoration_seen, restoration_ok = None, False, False
    mode = request.get("mode")
    candidate_mode = mode in ("gl-live", "metal-live", "gl-shadow")
    admission = None
    try:
        _verify_request(request, operational)
        if current:
            _verify_installed(request, current_problems)
        if candidate_mode:
            admission = _verify_admission(directory, request, retained, operational)
    except CAPTURE_RECORD_ERRORS as error:
        operational.append(f"malformed acquisition record: {type(error).__name__}: {error}")
    references = acquisition_references(directory, request, admission=admission)
    if mode == "metal-live":
        if frame is not None and (admission is None or request["executable"]["sha256"] != target()["sha256"]):
            operational.append("the Metal frame has no authentic acquisition binding")
        result = _verify_metal(directory, request, retained, operational, frame=frame)
        result["current"] = {"checked": current, "ok": not current_problems,
                             "problems": current_problems}
        if current_problems:
            result["ok"] = False
        result.update(references=references, source=references["source"])
        return result, request, b""
    tier = "candidate" if candidate_mode else "synthetic"
    observation = None
    observation_bytes = b""
    observation_digest = None
    shadow_coverage = None
    observation_path = directory / "observation.json"
    observation_absent = not (observation_path.exists() or observation_path.is_symlink())
    if not observation_absent:
        try:
            observation_bytes = admitted_output_file(
                observation_path, directory).read_bytes()
            observation_digest = sha256_bytes(observation_bytes)
            parsed = json.loads(observation_bytes)
            if isinstance(parsed, dict):
                observation = parsed
            else:
                scientific.append("the retained observation is not an object")
                observation_bytes = b""
        except (EvidenceError, OSError, ValueError) as error:
            scientific.append(f"the retained observation is unreadable: {error}")
            observation_bytes = b""
    else:
        scientific.append("the retained observation is missing")
    status = observation.get("status") if observation is not None else "missing"
    projection = observation.get("projection") if observation is not None else None
    prefix = projection == "prefix" and status == "unsupported"
    process_outcome = None
    refusal = isinstance(observation, dict) and "gl_refusal" in observation
    if observation is not None:
        try:
            shadow_coverage = _verify_observation(request, observation, retained,
                                                   operational, scientific,
                                                   directory=directory,
                                                   observation_size=len(observation_bytes))
            if status == "failed" and (candidate_mode or request["executable"]["sha256"] == target()["sha256"]):
                operational.append(f"the trusted GL observer failed: {observation.get('reason', '')}")
            if sum(len(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode()) + 1
                   for field in ("submissions", "lifecycle")
                   for row in observation.get(field, [])) > 16 * 2**20:
                raise EvidenceError("the retained submission and lifecycle metadata exceeds its limit")
            selection = request["selection"]
            indices = _present_indices(selection)
            transfer = "transfer" in selection or "function" in selection
            workload_requested = _workload_requested(selection)
            direct_capture = (mode != "gl-shadow" and not indices and
                              "frames" not in selection and not transfer and
                              "intent" not in selection and bool(selection))
            if transfer:
                if status == "complete":
                    _verify_transfer(directory, request, observation, frame)
                elif frame is not None:
                    raise EvidenceError("the acquisition has no complete destination observation")
            elif frame is not None or (indices and status == "complete"):
                if not direct_capture:
                    supported = (("complete", "unavailable") if indices and not workload_requested
                                 else ("complete", "complete"))
                    if (not (indices or "frames" in selection) or (status, projection) not in {
                            supported, ("unsupported", "prefix"), ("unsupported", "unavailable")}):
                        raise EvidenceError("the acquisition has no supported framebuffer observation")
                    expected_start = _frame_start(selection)
                    if observation.get("start") != expected_start:
                        raise EvidenceError("the framebuffer lacks its requested presentation anchor")
                    records = [row for row in observation["artifacts"] if FRAME_IMAGE.fullmatch(row["path"])]
                    names = {record["path"] for record in records}
                    witnesses = [row for row in observation["submissions"] if row.get("image") in names]
                    if indices and (len(records) != len(indices) or
                                    [row.get("engine_present_index") for row in witnesses] != indices or
                                    any(not _address(row.get("engine_caller_rva")) for row in witnesses)):
                        raise EvidenceError("engine presentation images do not satisfy the requested selection")
                    _verify_diagnostic(directory, observation, records,
                                       selection.get("max_bytes", 256 * 2**20), frame=frame)
            image_only = bool(indices and not workload_requested or transfer)
            if frame is not None or (image_only and status == "complete"):
                images = {row["path"] for row in observation["artifacts"]}
                controls = {"request.json", "observation.json"}
                if frame is not None or candidate_mode or request["executable"]["sha256"] == target()["sha256"] or \
                        (directory / "launch-receipt.json").exists():
                    controls.update(("launch-receipt.json", "display-restoration.json"))
                if (len(images) != len(observation["artifacts"]) or images & controls or
                        len(_identities(directory, images | controls)) != len(images) + len(controls)):
                    raise EvidenceError("image artifacts alias acquisition records")
            if frame is not None:
                if frame.get("bytes") is None and not direct_capture:
                    raise EvidenceError("the selected live image is missing")
                frame.update(request_sha256=retained, observation_sha256=observation_digest,
                             projection=projection, status=status, run_pid=observation.get("pid"),
                             executable_sha256=request["executable"]["sha256"],
                             library_sha256=(request.get("library") or {}).get("sha256"),
                             start=observation.get("start"), start_presentation=observation.get("start_presentation"))
            if mode != "gl-shadow" and not image_only and (status == "complete" or prefix) and (
                    frame is None or workload_requested or direct_capture):
                if "submissions" in observation and projection != (
                        "prefix" if prefix else "complete"):
                    raise EvidenceError("the acquisition has no canonical projection witness")
                _verify_workload(directory, request, observation, scientific, prefix=prefix,
                                 frame=frame)
            elif mode != "gl-shadow" and frame is None and not image_only and not refusal and (
                    "frames" in selection or observation.get("artifacts")):
                _verify_diagnostic(directory, observation, observation.get("artifacts", []),
                                   selection.get("max_bytes", 256 * 2**20))
        except ReplayUnavailable as error:
            operational.append(f"GL capture verification host unavailable: {error}")
        except CAPTURE_RECORD_ERRORS as error:
            scientific.append(f"malformed acquisition record: {type(error).__name__}: {error}")
    process = observation.get("process") if isinstance(observation, dict) and \
        isinstance(observation.get("process"), dict) else {}
    executable = request.get("executable")
    authentic = (isinstance(executable, dict) and
                 executable.get("sha256") == target()["sha256"] and not candidate_mode)
    if observation is not None and (candidate_mode or authentic):
        tier = "candidate" if candidate_mode else "original-eu4"
        _verify_original_process(process, operational)
    require_launch = candidate_mode or authentic
    launch_path = directory / "launch-receipt.json"
    if require_launch or launch_path.is_file():
        launch, launch_error = _launch_document(launch_path, directory)
        if launch_error:
            operational.append(launch_error)
        else:
            probes = launch.get("window_probes") or []
            try:
                receipt_problems: list[str] = []
                pid = observation.get("pid") if observation is not None else None
                original_process.verify_launch_receipt(
                    launch, request, retained, pid, receipt_problems,
                    require_observed=observation is not None)
                if mode == "gl-shadow" and launch.get("mode") != "gl-shadow":
                    receipt_problems.append("the launch receipt mode is not gl-shadow")
                _digest_binding(launch, "observation_sha256", observation_digest,
                                "observation", operational)
                if receipt_problems:
                    operational.append(
                        "the acquisition has no matching verified isolation receipt: " +
                        "; ".join(receipt_problems))
                process_outcome, outcome_problems = \
                    original_process.launch_process_outcome(launch, gl_refused=refusal and not operational)
                if refusal and (launch.get("gl_refusal") is not True or admission is None):
                    operational.append("the G refusal has no matching admitted launch")
                operational.extend(outcome_problems)
            except (KeyError, TypeError, ValueError, AttributeError) as error:
                operational.append(
                    f"the launch receipt is malformed: {type(error).__name__}: {error}")
            if observation is not None and "submissions" in observation and mode != "gl-shadow":
                try:
                    placed_probes = [p for p in probes if p.get("ok") is True]
                    windows = {p["game_window"]["window_id"] for p in placed_probes}
                    expected_sizes = {
                        tuple(p["expected"]["size"]) for p in placed_probes
                        if isinstance(p.get("expected"), dict) and
                        isinstance(p["expected"].get("size"), list)
                    }
                    if any(event["view_region"]["window"] not in windows
                           for event in observation["submissions"]
                           if "view_region" in event):
                        scientific.append(
                            "the diagnostic drawable was outside the verified window")
                    for event in observation["submissions"]:
                        if "surface" not in event:
                            continue
                        surf = event["surface"]
                        if surf["window_number"] not in windows or (
                                expected_sizes and tuple(surf["content"]) not in expected_sizes):
                            scientific.append(
                                "the drawable surface witness disagrees with the verified window")
                            break
                except (KeyError, TypeError, ValueError, AttributeError) as error:
                    scientific.append(
                        f"the retained drawable witness is malformed: {error}")
        restoration_path = directory / "display-restoration.json"
        if require_launch or restoration_path.is_file():
            restoration_seen = True
            restoration_ok, restoration_problems = _restoration_state(
                restoration_path, directory)
            operational.extend(restoration_problems)
    if isinstance(launch, dict):
        if frame is not None:
            frame["launch_sha256"] = sha256_bytes(live_session.json_bytes(launch))
        state = original_process.direct_launch_state(launch)
        if state == "terminated":
            settled = restoration_seen and restoration_ok
        elif state == "not_started":
            settled = not restoration_seen or restoration_ok
        else:
            settled = False
    else:
        settled = (not require_launch and not launch_path.exists()
                   and not restoration_seen)
    if (observation_absent and settled and isinstance(launch, dict)
            and launch.get("stopping_reason") in ("deadline", "exited")
            and not operational):
        status = "incomplete"
        scientific.append(
            f"the requested GL capture boundary was not reached before {launch['stopping_reason']}")
    problems = operational + scientific
    prefix_admitted = frame is None and prefix and not problems
    if frame is not None and (not isinstance(executable, dict) or executable.get("sha256") != target()["sha256"] or
                              (candidate_mode and (admission is None or not observation or
                                                   not observation.get("gl_installation")))):
        operational.append("the framebuffer has no authentic acquisition binding")
    if (frame is None and observation is not None and status != "complete"):
        scientific.append(f"status is {status!r}: {observation.get('reason', '')}")
    if operational and process_outcome in ("failed", "crash"):
        if preview := _stderr_preview(directory):
            operational.append(f"game.stderr: {preview}")
    summary = {
        "ok": (frame is None and not operational and not scientific and status == "complete" and
               not current_problems),
        "status": status, "prefix_admitted": prefix_admitted,
        "mode": mode, "evidence_tier": tier,
        "evidence_class": ("candidate" if candidate_mode else
                           "original" if tier == "original-eu4" else "synthetic"),
        "operational": {"ok": not operational, "problems": operational,
                        "process_outcome": process_outcome, "settled": settled},
        "scientific": {"status": status, "problems": scientific},
        "current": {"checked": current, "ok": not current_problems,
                    "problems": current_problems},
        "artifacts": len(observation.get("artifacts", []))
        if isinstance(observation, dict) and
        isinstance(observation.get("artifacts"), list) else 0,
    }
    if summary["ok"] and request.get("selection", {}).keys() & {"transfer", "function"}:
        summary["destination"] = str(directory / DESTINATION_IMAGE)
    if summary["ok"] and (indices := _present_indices(request.get("selection", {}))):
        summary["frame"] = str(directory / "frame-0-pre.bgra")
        summary["frames"] = [dict(record, index=ordinal, file=record["path"])
                             for ordinal, record in zip(indices, (
                                 row for row in observation["artifacts"]
                                 if FRAME_IMAGE.fullmatch(row["path"])))]
        if _workload_requested(request["selection"]):
            summary["workload"] = str(directory)
    if observation is not None and observation.get("gl_installation") is not None:
        summary["gl_installation"] = observation["gl_installation"]
    if mode == "gl-shadow" and isinstance(observation, dict) and \
            isinstance(observation.get("gl_shadow"), dict):
        shadow = observation["gl_shadow"]
        summary["shadow"] = {
            "outcome": shadow.get("outcome"),
            "issue": shadow.get("issue"),
            "presentations": None if shadow_coverage is None
                else shadow_coverage["presentations"],
            "sites": None if shadow_coverage is None else shadow_coverage["sites"],
        }
    if refusal:
        summary["scientific"]["refusing_site"] = observation["gl_refusal"]
    summary.update(references=references, source=references["source"])
    return summary, request, observation_bytes


def _verify_original_process(process: dict, problems: list[str]) -> None:
    """The small authentic-process predicate set; caller selection is separate."""
    if process.get("architecture") != "x86_64":
        problems.append("the pinned original must be observed as x86_64")
    if process.get("main_image_matched") is not True:
        problems.append(
            "the original acquisition does not identify its main executable image")
    if not _address(process.get("image_base")):
        problems.append("the original acquisition records no image base")
    if "caller_rva" in process and _address(process["caller_rva"]) is None:
        problems.append("the original acquisition records a malformed caller identity")


def _present_indices(selection: dict) -> list[int]:
    return selection.get("present_indices", [])


def _workload_requested(selection: dict) -> bool:
    return selection.get("intent") == "workload"


def _selection_problem(selection: dict, *, metal: bool = False) -> str | None:
    if "function" in selection:
        if (selection.keys() - {"function", "caller_rva", "occurrence", "resource", "phase",
                                "duration_ms", "max_bytes"} or
                selection["function"] != "_GfxResolve" or selection.get("resource") != "destination" or
                selection.get("phase") != "after" or not _integer(selection.get("caller_rva")) or
                not 0 < selection["caller_rva"] <= 2**32 - 1 or
                not _integer(selection.get("occurrence")) or not 1 <= selection["occurrence"] <= 100000):
            return "select the caller and occurrence of the _GfxResolve destination after the effect"
    elif "present_indices" in selection:
        indices = selection["present_indices"]
        if (not isinstance(indices, list) or not 1 <= len(indices) <= 16 or
                any(not _integer(n) or not 1 <= n <= 100000 for n in indices) or
                indices != sorted(set(indices))):
            return "present_indices must contain 1–16 distinct increasing indices from 1 to 100000"
        if selection.get("intent", "observation") not in ("observation", "workload"):
            return "intent must be observation or workload"
        if selection.keys() - {"present_indices", "duration_ms", "max_bytes", "intent", "max_operations"}:
            return "unsupported selected presentation option"
        if _workload_requested(selection):
            if not indices:
                return "workload acquisition needs at least one engine presentation"
        elif "max_operations" in selection:
            return "max_operations is only applicable to workload acquisition"
    elif metal and selection:
        if original_process.metal_experiment(selection) != "direct":
            return "a Metal selection must be presentation, resolve, direct or empty"
        if selection.keys() - {"start_clear", "mode", "first", "count", "caller_rva",
                               "submissions", "duration_ms", "max_bytes", "max_operations"}:
            return "Metal direct selection supports draw or clear selectors only"
    if "transfer" in selection and selection.keys() & {
            "frames", "start_clear", "mode", "first", "count", "uniform_probe"}:
        return "transfer acquisition cannot use draw, clear, frame or uniform selectors"
    if "startup" in selection and "frames" not in selection:
        return "startup needs a frame boundary"
    if "skip_presentations" in selection and ("frames" not in selection or "startup" in selection):
        return "skipped presentations need a non-startup frame request"
    if "frames" in selection and selection.keys() & {
            "submissions", "caller_rva", "start_clear", "mode", "first", "count",
            "expected_width", "expected_height"}:
        return "frame acquisition cannot use draw or clear selectors"
    if "start_clear" in selection and selection.keys() & {"mode", "first", "count"}:
        return "a clear start cannot use draw selectors"
    if ("function" in selection or "present_indices" in selection) and (
            not _integer(selection.get("duration_ms", 1000)) or selection.get("duration_ms", 1000) < 1000):
        return "bounded live image selection needs at least 1000 ms"
    for key, value in selection.items():
        if key == "intent" and "present_indices" in selection:
            continue
        if key in {"present_indices", "function", "occurrence", "resource", "phase"} and (
                key == "present_indices" or "function" in selection):
            continue
        if key not in SELECTORS:
            return f"unknown capture selector: {key}"
        if not _integer(value) or not SELECTORS[key][0] <= value <= SELECTORS[key][1]:
            return f"the request selector {key} is malformed"
    return None


def _direct_selection(selection: object, *, metal: bool) -> dict:
    if not isinstance(selection, dict):
        raise CaptureRequestError("capture selection must be an object")
    parsed = {k: int(v, 0) if k == "caller_rva" and isinstance(v, str) else v
              for k, v in selection.items() if v is not None}
    if problem := _selection_problem(parsed, metal=metal):
        raise CaptureRequestError(problem)
    return parsed


SHADOW_SELECTORS = {"duration_ms": (1000, 120000), "max_bytes": (1, 2**31)}


def _shadow_selection(selection: object, *, verify: bool = False) -> dict:
    if not isinstance(selection, dict):
        raise CaptureRequestError("shadow selection must be an object")
    parsed = dict(selection)
    if set(parsed) != set(SHADOW_SELECTORS):
        raise CaptureRequestError(
            "shadow selection requires explicit duration_ms and max_bytes limits")
    for key, value in parsed.items():
        low, high = SHADOW_SELECTORS[key]
        if not _integer(value) or not low <= value <= high:
            raise CaptureRequestError(f"the shadow selector {key} is malformed")
    return parsed


def _frame_start(selection: dict) -> str:
    if _present_indices(selection) and not _workload_requested(selection):
        return "engine_present"
    if _workload_requested(selection):
        return "context_activation"
    return "context_activation" if selection.get("startup") else "after_present"


def _derive_effective(submitted: dict, admission: dict) -> dict:
    """The one permitted candidate transformation of a submitted request."""
    library = admission["library"]
    effective = {key: value for key, value in submitted.items() if key != "scenario"}
    effective["library"] = {"path": library["snapshot_path"],
                            "sha256": library["sha256"]}
    if isinstance(admission.get("scenario"), dict):
        effective["scenario"] = admission["scenario"]
    if submitted.get("mode") in ("gl-live", "gl-shadow"):
        effective["observer"] = admission.get("observer")
        return effective
    prepared = admission.get("prepared_programs")
    if prepared is not None:
        effective["prepared_programs"] = {
            "directory": prepared["directory"],
            "association_sha256": prepared["association_sha256"]}
    return effective


def _verify_admission(directory: Path, request: dict, retained: str,
                      problems: list[str]) -> dict | None:
    """Verify retained submitted/effective provenance; return valid admission only."""
    mode = request.get("mode")
    if mode not in ("metal-live", "gl-live", "gl-shadow"):
        return None
    root = directory.parent
    before = len(problems)
    admitted = artifacts.verify(root, request, retained, problems,
                                modes=(mode,), derive=_derive_effective)
    if admitted is None:
        return None
    admission, submitted = admitted
    submitted_prepared = submitted.get("prepared_programs")
    effective_prepared = request.get("prepared_programs")
    admitted = admission.get("prepared_programs")
    if (submitted_prepared is None) != (effective_prepared is None):
        problems.append("the prepared association presence changed")
    elif effective_prepared is not None:
        if not all(isinstance(item, dict) for item in
                   (submitted_prepared, effective_prepared, admitted)):
            problems.append("the prepared association binding is malformed")
        elif submitted_prepared.get("association_sha256") != \
                effective_prepared.get("association_sha256") or \
                admitted.get("association_sha256") != \
                submitted_prepared.get("association_sha256"):
            problems.append("the prepared association identity changed")
        else:
            retained_root = (root / "artifacts" / "prepared-programs").resolve()
            if admitted.get("reused") is True:
                if effective_prepared.get("directory") != submitted_prepared.get("directory"):
                    problems.append("a reused prepared association changed its directory")
            elif not isinstance(effective_prepared.get("directory"), str) or \
                    not artifacts.inside(retained_root,
                                         Path(effective_prepared["directory"]).resolve()):
                problems.append(
                    "the retained prepared association is outside the acquisition")
    elif admitted is not None:
        problems.append("the admission prepared association presence disagrees")
    return admission if len(problems) == before else None


def _launch_document(path: Path, directory: Path) -> tuple[dict | None, str | None]:
    if not path.is_file():
        return None, "the acquisition launch receipt is missing"
    try:
        document = json.loads(admitted_output_file(path, directory).read_bytes())
    except (CaptureError, EvidenceError, OSError, ValueError) as error:
        return None, f"launch-receipt.json is unreadable: {error}"
    return (document, None) if isinstance(document, dict) else \
        (None, "launch-receipt.json is not an object")


def _digest_binding(launch: dict | None, key: str, actual: str | None,
                    label: str, problems: list[str]) -> None:
    claimed = launch.get(key) if isinstance(launch, dict) else None
    if actual != claimed and (actual is not None or claimed is not None):
        problems.append(f"the retained {label} does not match its launch receipt")


def _restoration_state(path: Path, directory: Path) -> tuple[bool, list[str]]:
    try:
        document = json.loads(admitted_output_file(path, directory).read_bytes())
    except (EvidenceError, OSError, ValueError, AttributeError):
        return False, ["display or settings restoration was not verified"]
    problems = []
    restored = live_session.restoration_ok(document)
    if not restored:
        problems.append("display or settings restoration was not verified")
    if isinstance(document, dict) and document.get("cancelled") is True:
        problems.append(live_session.CANCELLED_OUTCOME)
    return restored, problems


def _stderr_preview(directory: Path, limit: int = 512) -> str | None:
    path = directory / "game.stderr"
    try:
        resolved = admitted_output_file(path, directory)
        with resolved.open("rb") as stream:
            raw = stream.read(limit)
    except (EvidenceError, OSError):
        return None
    text = " ".join(raw.decode("utf-8", errors="replace").split())
    return text or None


def _capture_failure(acquisition: Path | None, mode: str | None,
                     problems: list[str], *, outcome: str,
                     settled: bool = False, request_error: bool = False) -> dict:
    """Structured negative result retaining the canonical capture or recovery location."""
    result = {
        "ok": False, "status": "failed", "mode": mode or "gl",
        "acquisition": str(acquisition) if acquisition is not None else None,
        "operational": {"ok": False, "problems": list(problems),
                        "process_outcome": outcome, "settled": settled},
        "scientific": {"status": "unestablished", "problems": [], "diagnostics": []},
        "current": {"checked": False, "ok": True, "problems": []},
        "artifacts": 0,
    }
    if request_error:
        result["request_error"] = True
    return result


def _verify_metal(directory: Path, request: dict, retained: str,
                  operational: list[str], *, frame: dict | None = None) -> dict:
    """Offline inspection for one metal-live launch directory."""
    prepared = request.get("prepared_programs")
    if isinstance(prepared, dict):
        try:
            location = Path(str(prepared.get("directory", ""))).resolve(strict=True)
            research = (artifacts.evidence_root() / "research").resolve(strict=True)
        except (OSError, TypeError, ValueError):
            operational.append("the retained prepared association root is unavailable")
        else:
            if directory.parent.resolve() not in location.parents and \
                    research not in location.parents:
                operational.append(
                    "the retained prepared association is outside the authorized roots")
    launch, restoration_ok = None, False
    report = report_sha = config_sha = None
    scientific: list[str] = []
    diagnostics: list[str] = []
    try:
        config_bytes = admitted_output_file(directory / "metal-live-config.json", directory).read_bytes()
        config_sha = sha256_bytes(config_bytes)
        config = json.loads(config_bytes)
        if not isinstance(config, dict) or config.get("schema") != "eu4-metal-live/v1" or \
                config.get("executable_sha256") != request["executable"]["sha256"] or \
                config.get("library_sha256") != request["library"]["sha256"] or \
                not isinstance(config.get("report_path"), str) or not config["report_path"]:
            operational.append("metal-live-config.json is malformed or unbound to the request")
        else:
            expected = original_process._metal_live_config(
                Path(config["report_path"]), request)
            if config != expected or any(type(config[key]) is not type(value)
                                         for key, value in expected.items()):
                operational.append(
                    "metal-live-config.json differs from the derived configuration")
        launch, launch_error = _launch_document(directory / "launch-receipt.json", directory)
        if launch_error:
            raise ValueError(launch_error)
        restoration_ok, restoration_problems = _restoration_state(
            directory / "display-restoration.json", directory)
        operational.extend(restoration_problems)
        report_file = directory / "milestone-report.json"
        if report_file.exists():
            admitted_output_file(report_file, directory)
            report_bytes = report_file.read_bytes()
            report_sha = sha256_bytes(report_bytes)
            try:
                report = json.loads(report_bytes)
                if not isinstance(report, dict):
                    scientific.append("milestone-report.json is not an object")
                    report = None
            except ValueError:
                scientific.append("milestone-report.json is not valid JSON")
    except (CaptureError, EvidenceError, OSError, ValueError, KeyError, TypeError) as error:
        operational.append(f"malformed metal-live record: {type(error).__name__}: {error}")

    _digest_binding(launch, "metal_report_sha256", report_sha, "Metal report", operational)
    evaluation = None
    if launch is not None:
        evaluation = original_process.evaluate_metal_observation(
            request, launch, report, request_sha256=retained, config_sha256=config_sha)
        operational.extend(evaluation["operational"]["problems"])
        scientific.extend(evaluation["scientific"]["problems"])
        diagnostics.extend(evaluation["scientific"].get("diagnostics", []))
    frames = []
    selection = request.get("selection", {}) if not operational else {}
    experiment = original_process.metal_experiment(selection) if not operational else None
    selected = _present_indices(selection) if experiment == "presentation" else []
    effect = experiment == "resolve"
    direct = experiment == "direct"
    destination = workload = None
    if not operational and not scientific and (frame is not None or selected or effect or direct):
        try:
            if not isinstance(report, dict) or report.get("handoff_verified") is not True:
                raise EvidenceError("Metal presentation has no verified layer handoff")
            if effect:
                destination = _verify_metal_destination(directory, report, selection, frame)
            elif direct:
                workload = _verify_metal_workload(directory, report, selection, [],
                                                  frame=frame, direct=True)
            else:
                frames = _verify_metal_frames(directory, report, selection, frame)
                if _workload_requested(selection):
                    workload = _verify_metal_workload(directory, report, selection, frames,
                                                      frame=frame)
            if frame is not None:
                frame.update(run_pid=launch["pid"], request_sha256=retained,
                             observation_sha256=report_sha, status=report.get("status"),
                             executable_sha256=request["executable"]["sha256"],
                             library_sha256=(request.get("library") or {}).get("sha256"),
                             launch_sha256=sha256_bytes(live_session.json_bytes(launch)))
        except ReplayUnavailable as error:
            operational.append(f"Metal presentation verification host unavailable: {error}")
        except CAPTURE_RECORD_ERRORS as error:
            scientific.append(f"Metal presentation evidence: {error}")
    scientific_status = evaluation["scientific"]["status"] if evaluation else "missing_receipt"
    process_outcome = evaluation["operational"].get("process_outcome") if evaluation else None
    observed = evaluation["observed"] if evaluation else {}
    launch_state = (original_process.direct_launch_state(launch)
                    if isinstance(launch, dict) else "uncertain")
    settled = (launch_state in ("terminated", "not_started")
               and restoration_ok)
    selected_image = bool((selected and frames or effect and destination or direct and workload) and settled)
    ok = bool(evaluation and (evaluation["ok"] or selected_image) and not operational and not scientific)
    if (selected or effect) and scientific:
        scientific_status = "incomplete"
    elif selected_image:
        scientific_status = ("destination_observed" if effect else "workload_observed"
                             if workload else "frame_observed")
    if operational and process_outcome in ("failed", "crash"):
        if preview := _stderr_preview(directory):
            operational.append(f"game.stderr: {preview}")
    return {
        "ok": ok, "status": (report or {}).get("status", "missing"),
        "frames": frames, "mode": "metal-live",
        **({"destination": str(directory / DESTINATION_IMAGE)} if destination else {}),
        **({"workload": workload} if workload else {}), "prefix_admitted": False,
        "operational": {"ok": not operational, "problems": operational,
                        "process_outcome": process_outcome, "settled": settled},
        "scientific": {"status": scientific_status, "problems": scientific,
                       "diagnostics": diagnostics, "observed_boundary": observed},
        "artifacts": len(frames) + bool(destination) + bool(direct and workload),
        "evidence_tier": "candidate", "evidence_class": "candidate",
    }


def _request_roles(request: dict) -> tuple[str, ...]:
    return (("executable", "library", "observer")
            if request.get("mode") in ("gl-live", "gl-shadow")
            else ("executable", "library"))


def _verify_installed(request: dict, problems: list[str]) -> None:
    """Additional check of currently installed files, separate from retained records."""
    for role in _request_roles(request):
        entry = _mapping(request.get(role), f"request {role}", problems)
        path = entry.get("path")
        digest = entry.get("sha256")
        if not isinstance(path, str) or not path or not _digest(digest):
            problems.append(f"the request {role} identity is malformed")
            continue
        try:
            actual = sha256_file(Path(path))
        except OSError:
            actual = None
        if actual != digest:
            problems.append(f"the installed {role} does not match its retained digest")


def _verify_request(request: dict, problems: list[str], *,
                    verify_prepared: bool = True, effective: bool = True) -> None:
    if request.get("format") != 1 or not _integer(request.get("format")):
        problems.append("the request format is not supported")
    mode = request.get("mode")
    for role in _request_roles(request):
        if role == "observer" and not effective:
            continue
        entry = _mapping(request.get(role), f"request {role}", problems)
        path = entry.get("path")
        digest = entry.get("sha256")
        if not isinstance(path, str) or not path or not _digest(digest):
            problems.append(f"the request {role} identity is malformed")
    if mode is not None:
        if mode == "metal-live":
            if "site" in request or "observer" in request:
                problems.append("a metal-live request carries no GL site or observer")
            if "selection" in request:
                selection = _mapping(request["selection"], "request selection", problems)
                if problem := _selection_problem(selection, metal=True):
                    problems.append(problem)
            if "prepared_programs" in request:
                prepared = request.get("prepared_programs")
                if not isinstance(prepared, dict) or set(prepared) != {
                        "directory", "association_sha256"} or \
                        not isinstance(prepared.get("directory"), str) or \
                        not prepared["directory"] or \
                        not _digest(prepared.get("association_sha256")):
                    problems.append("the prepared program binding is malformed")
                elif verify_prepared:
                    try:
                        _association_closure(Path(prepared["directory"]),
                                             prepared["association_sha256"])
                    except (CaptureError, EvidenceError, OSError, ValueError) as error:
                        problems.append(f"the prepared association closure is invalid: {error}")
            return
        if mode not in ("gl-live", "gl-shadow"):
            problems.append("the request mode is not supported")
            return
        if "prepared_programs" in request:
            problems.append("a reconstructed-GL request cannot bind prepared Metal programs")
        if "site" in request and (not isinstance(request["site"], str) or
                                  artifacts.SITE_SELECTOR.fullmatch(request["site"]) is None):
            problems.append("the installation site selector is malformed")
        if mode == "gl-shadow":
            if request.get("site") != "all":
                problems.append("a gl-shadow request requires the complete site selection")
            try:
                _shadow_selection(request.get("selection"), verify=True)
            except CaptureRequestError as error:
                problems.append(str(error))
        if not effective and "observer" in request:
            problems.append("a submitted gl-live request carries no operator observer")
    else:
        if "observer" in request or "site" in request:
            problems.append("an original GL capture carries no candidate observer or site")
        if "prepared_programs" in request:
            problems.append("an original GL capture cannot bind prepared Metal programs")
    selection = _mapping(request.get("selection"), "request selection", problems)
    if mode != "gl-shadow" and (selector_problem := _selection_problem(selection)):
        problems.append(selector_problem)


def _verify_observation(request: dict, observation: dict,
                        retained: str, integrity: list[str],
                        scientific: list[str], directory: Path | None = None,
                        observation_size: int = 0) -> dict | None:
    if observation.get("request_sha256") != retained:
        integrity.append("the observation is not bound to the retained request")
    process = _mapping(observation.get("process"), "process", integrity)
    if request.get("mode") in ("gl-live", "gl-shadow"):
        observer = _mapping(request.get("observer"), "request observer", integrity)
        library = _mapping(request.get("library"), "request library", integrity)
        executable = _mapping(request.get("executable"), "request executable", integrity)
        if process.get("sha256") != executable.get("sha256"):
            integrity.append("the observed executable is not the requested executable")
        if process.get("library_sha256") != observer.get("sha256"):
            integrity.append("the observed GL observer is not the requested observer")
        if process.get("candidate_library_sha256") != library.get("sha256") or \
                process.get("candidate_loaded") is not True:
            integrity.append("the reconstructed GL candidate was not verified as loaded")
        if (request.get("site") == "all" or "gl_installation" in observation or
                observation.get("reason") == "candidate_installation_unverified"):
            try:
                artifacts.gl_installation(observation.get("gl_installation"), request.get("site"))
            except ValueError as error:
                integrity.append(str(error))
    else:
        for role, key in (("executable", "sha256"), ("library", "library_sha256")):
            entry = _mapping(request.get(role), f"request {role}", integrity)
            if process.get(key) != entry.get("sha256"):
                integrity.append(f"the observed {role} is not the requested {role}")
    if not isinstance(process.get("architecture"), str) or \
            not isinstance(process.get("macos_build"), str) or \
            not process.get("macos_build"):
        integrity.append("the process provenance is incomplete")
    if request.get("mode") == "gl-shadow":
        return _verify_shadow_observation(request, observation, integrity, scientific,
                                           directory, observation_size)
    if "gl_refusal" in observation:
        try:
            if (request.get("mode") != "gl-live" or observation.get("status") != "unsupported" or
                    observation.get("projection") != "unavailable" or
                    any(key in observation for key in ("artifacts", "submissions", "frame_count"))):
                raise ValueError("the observation is not an exclusive G refusal")
            artifacts.gl_refusal(observation, request.get("site"))
        except ValueError as error:
            integrity.append(str(error))
        return
    selection = request.get("selection") or {}
    if "caller_rva" in selection and _integer(selection["caller_rva"]):
        if process.get("caller_rva") != f"0x{selection['caller_rva']:x}":
            scientific.append("the observed caller does not satisfy the request")

    indices = _present_indices(selection)
    if indices or "frames" in selection:
        expected_count = len(indices) or selection["frames"]
        events = observation["submissions"]
        present = [(i, e) for i, e in enumerate(events) if e["kind"] == "NSOpenGLContext.flushBuffer"]
        selected = [(i, e) for i, e in present if e.get("selected", True)]
        count = len(selected)
        thread = observation["thread"]
        contexts = {w["context"] for e in events for w in (e, e.get("before", {}), e.get("after", {}))
                    if "context" in w}
        if count > expected_count or observation["frame_count"] != count or \
                observation["requested_boundary_reached"] is not (count == expected_count) or \
                len(contexts) > 1 or any(not _address(context) for context in contexts) or \
                any(e.get("thread", thread) != thread for e in events) or any(
                    e["sequence"] != i or e["frame"] != frame or e["thread"] != thread
                    or e["side"] != "before_swap" or e["forwarded"] is not True
                    or not _address(e.get("context", e.get("before", {}).get("context")))
                    for frame, (i, e) in enumerate(selected)):
            scientific.append("the observed presentations disagree with the requested boundary or context")
        if any(e["image"] != f"frame-{frame}-pre.bgra" if "image" in e else
               not isinstance(e.get("image_failure"), str) or not e["image_failure"]
               for frame, (_, e) in enumerate(selected)):
            scientific.append("the presentation image attribution or observation failure is missing")
        if _workload_requested(selection) and any(
                "image" in e or "image_failure" in e for _, e in present
                if not e.get("selected", True)):
            scientific.append("an unselected presentation retained a selected image witness")
        if indices:
            if (observation.get("start") != _frame_start(selection) or
                    [e.get("engine_present_index") for _, e in selected] != indices[:count] or
                    any(not _address(e.get("engine_caller_rva")) for _, e in selected)):
                scientific.append("the engine presentation witness disagrees with the request")
        elif not selection.get("startup"):
            skipped = selection.get("skip_presentations", 0)
            ordinal = observation.get("start_presentation", None if skipped else 1)
            if not _integer(ordinal) or ordinal != skipped + 1:
                scientific.append("the observed starting presentation disagrees with the request")

    if observation.get("status") == "complete" or observation.get("projection") == "prefix":
        legacy_gl_context(observation.get("context"))


SHADOW_DISCREPANCY_KINDS = {
    "missing_producer", "missing_implementation", "cpu_divergence",
    "resource_divergence", "frame_divergence", "candidate_refusal",
}
SHADOW_ISSUE_KINDS = SHADOW_DISCREPANCY_KINDS | {
    "missing_harness_input", "unsupported_observation",
    "unsupported_dependency", "isolation_failure", "restoration_failure",
}
SHADOW_EFFECT_KEYS = {
    "clear": (("target",), ("mask", "color", "depth", "stencil", "state")),
    "transfer": (("source", "destination"),
                 ("src_rect", "dst_rect", "mask", "filter", "scissor",
                  "framebuffer_srgb", "destination_level")),
}
SHADOW_OUTCOMES = {
    "dispatched", "dispatch_failed", "nested", "unimplemented",
    "preparation_failed", "missing_producer", "pending",
}
SHADOW_OWNERSHIP = artifacts.gl_shadow_ownership_rules()
SHADOW_STARTUP_PATHS = SHADOW_OWNERSHIP["startup_paths"]
SHADOW_APPKIT_STARTUP = SHADOW_OWNERSHIP["appkit_startup"]
SHADOW_STARTUP_NAMES = frozenset(
    [name for _first, _last, name in SHADOW_STARTUP_PATHS] + [SHADOW_APPKIT_STARTUP])
SHADOW_DELEGATED_CHILDREN = SHADOW_OWNERSHIP["delegated_children"]


def _shadow_detail(detail: object) -> dict[str, str] | None:
    """Decode the bounded issue detail evidence fields."""
    if not isinstance(detail, str) or not detail:
        return None
    pieces = detail.split(";")
    fields: dict[str, str] = {}
    for piece in pieces:
        if "=" not in piece:
            continue
        key, value = piece.split("=", 1)
        fields[key] = value
    args = fields.get("args", "")
    if not re.fullmatch(r"0x[0-9a-f]{1,16}(?:,0x[0-9a-f]{1,16}){5}", args) or \
            "inputs" not in fields:
        return None
    arg_types = fields.get("arg_types", "")
    if not re.fullmatch(
            r"(?:none|ptr|signed|unsigned|float)(?:,(?:none|ptr|signed|unsigned|float)){5}",
            arg_types):
        return None
    values = [int(item, 16) for item in args.split(",")]
    types = arg_types.split(",")
    if any(kind == "float" and value > 0xFFFFFFFF for kind, value in zip(types, values)):
        return None
    inputs = fields["inputs"]
    if inputs != "none" and not re.fullmatch(
            r"\d+:[0-9a-f]{64}(?:,\d+:[0-9a-f]{64}){0,3}", inputs):
        return None
    return fields


SHADOW_BOUNDARY_INPUT_LIMIT = 16 * 1024 * 1024


def _shadow_int32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def _shadow_input_extents(fields: dict[str, str]) -> list[int]:
    inputs = fields.get("inputs", "none")
    if inputs == "none":
        return []
    return [int(part.split(":", 1)[0]) for part in inputs.split(",")]


def _shadow_input_entries(fields: dict[str, str]) -> list[tuple[int, str]]:
    inputs = fields.get("inputs", "none")
    if inputs == "none":
        return []
    entries: list[tuple[int, str]] = []
    for part in inputs.split(","):
        size, digest = part.split(":", 1)
        entries.append((int(size), digest))
    return entries


def _shadow_boundary_sizes(boundary: dict, values: list[int]) -> list[int] | None:
    """Return the expected retained input extents for one typed missing boundary."""
    sizes: list[int] = []
    spans = boundary.get("spans")
    if not isinstance(spans, list):
        return None
    for span in spans:
        try:
            if span["kind"] == "header":
                if not _integer(span["arg"]) or not 0 <= span["arg"] < 6:
                    return None
                size = span["size"]
                if not _integer(size) or size <= 0 or values[span["arg"]] == 0:
                    return None
                sizes.append(size)
            elif span["kind"] == "counted":
                arg, count_arg, stride = span["arg"], span["count_arg"], span["stride"]
                if not _integer(arg) or not 0 <= arg < 6 or \
                        not _integer(count_arg) or not 0 <= count_arg < 6 or \
                        not _integer(stride) or stride <= 0:
                    return None
                count = _shadow_int32(values[count_arg])
                if count > 0:
                    if values[arg] == 0 or count * stride > SHADOW_BOUNDARY_INPUT_LIMIT:
                        return None
                    sizes.append(count * stride)
            else:
                return None
        except (IndexError, KeyError, TypeError):
            return None
    return sizes

SHADOW_CONTRACT_RULES = {
    "create_render_target_texture": {
        "required_on_discrepancy": True,
        "missing_message": "the render-target issue lacks its contract identity",
        "wrong_selector_message": "a render-target contract is attached to a different selector"},
    "update_vertex_buffer": {
        "required_on_discrepancy": False,
        "missing_message": "the upload issue lacks its contract identity",
        "wrong_selector_message": "an upload contract is attached to a different selector"},
}


def _verify_shadow_contract_evidence(selector: str, issue: dict,
                                     fields: dict[str, str],
                                     integrity: list[str]) -> bool:
    contract = fields.get("contract")
    rule = SHADOW_CONTRACT_RULES.get(selector)
    if contract is None:
        if rule is not None and rule["required_on_discrepancy"] and \
                issue.get("kind") in SHADOW_DISCREPANCY_KINDS:
            integrity.append(rule["missing_message"])
            return False
        return True
    rule = SHADOW_CONTRACT_RULES.get(contract)
    if rule is None:
        integrity.append(f"the shadow issue names an unknown contract {contract!r}")
        return False
    if selector != contract:
        integrity.append(rule["wrong_selector_message"])
        return False
    from validation.function_compare import (
        CREATE_RENDER_TARGET_TEXTURE_COMPARE, CREATE_RENDER_TARGET_TEXTURE_INPUT_SIZE,
        LIVE_SHADOW_MASTER_SIZE, UPDATE_VERTEX_BUFFER_COMPARE,
        UPDATE_VERTEX_BUFFER_HEADER_SIZE)
    if contract == "create_render_target_texture":
        values = [int(item, 16) for item in fields["args"].split(",")]
        expected_sizes = [CREATE_RENDER_TARGET_TEXTURE_INPUT_SIZE]
        if (values[5] & 0xFFFFFFFF) >= 2:
            expected_sizes.append(LIVE_SHADOW_MASTER_SIZE)
        if _shadow_input_extents(fields) != expected_sizes:
            integrity.append("the render-target issue lacks its named input snapshot")
            return False
        inputs = b"".join((values[index] & 0xFFFFFFFF).to_bytes(4, "little")
                          for index in range(1, 6))
        entries = _shadow_input_entries(fields)
        if not entries or entries[0] != (CREATE_RENDER_TARGET_TEXTURE_INPUT_SIZE,
                                          sha256_bytes(inputs)):
            integrity.append("the render-target input snapshot disagrees with its arguments")
            return False
        expected = fields.get("expected", "")
        actual = fields.get("actual", "")
        if expected == actual:
            integrity.append("the render-target issue states identical placeholder effects")
            return False
        if not expected.startswith("return: "):
            match = re.search(r"field=([a-z_]+)", expected)
            if match is None or match.group(1) not in frozenset(
                    CREATE_RENDER_TARGET_TEXTURE_COMPARE):
                integrity.append("the render-target issue does not use its contract projection")
                return False
            original = re.search(r"original=([^;]+)", expected)
            candidate = re.fullmatch(r"candidate=(.*)", actual)
            if original is None or candidate is None or \
                    original.group(1) == candidate.group(1):
                integrity.append("the render-target issue states identical placeholder effects")
                return False
        return True
    known = frozenset(UPDATE_VERTEX_BUFFER_COMPARE)
    if not {"byte_count", "effective_count", "stride"} <= known:
        integrity.append("the upload issue names no known contract projection")
        return False
    try:
        byte_count = int(fields["byte_count"])
        effective_count = int(fields["effective_count"])
        stride = int(fields["stride"])
    except (KeyError, ValueError):
        integrity.append("the upload issue lacks its contract projection")
        return False
    sizes = _shadow_input_extents(fields)
    if byte_count <= 0 or effective_count <= 0 or stride <= 0 or \
            byte_count != effective_count * stride or len(sizes) < 3 or \
            sizes[0] != byte_count or sizes[-2] != UPDATE_VERTEX_BUFFER_HEADER_SIZE or \
            sizes[-1] != LIVE_SHADOW_MASTER_SIZE:
        integrity.append("the upload issue lacks its named input snapshot")
        return False
    return True

def _verify_shadow_missing_boundary(selector: str, fields: dict[str, str],
                                    boundary: dict, integrity: list[str]
                                    ) -> bool:
    arguments = boundary.get("arguments")
    if not isinstance(arguments, list) or len(arguments) != 6 or \
            any(kind not in ("ptr", "signed", "unsigned", "float", "none")
                for kind in arguments):
        integrity.append("the authoritative shadow-boundary ABI is malformed")
        return False
    if boundary.get("kind") != "missing":
        integrity.append(f"the callable boundary {selector} is not a missing boundary")
        return False
    expected_types = ",".join(arguments)
    if fields.get("arg_types") != expected_types:
        integrity.append(
            f"the callable boundary {selector} argument types disagree with its ABI")
        return False
    values = [int(item, 16) for item in fields["args"].split(",")]
    for kind, value in zip(arguments, values):
        if kind == "none":
            fits = value == 0
        elif kind == "signed":
            fits = value <= 0x7FFFFFFF or 0xFFFFFFFF80000000 <= value <= 0xFFFFFFFFFFFFFFFF
        elif kind in ("unsigned", "float"):
            fits = value <= 0xFFFFFFFF
        else:
            fits = True
        if not fits:
            integrity.append(
                f"the callable boundary {selector} argument widths or unused slots "
                "disagree with its ABI")
            return False
    expected_sizes = _shadow_boundary_sizes(boundary, values)
    if expected_sizes is None:
        integrity.append(
            f"the authoritative callable boundary {selector} has no valid span descriptor")
        return False
    actual_sizes = _shadow_input_extents(fields)
    if not expected_sizes or actual_sizes != expected_sizes:
        integrity.append(
            f"the callable boundary {selector} lacks its complete typed input evidence")
        return False
    return True


def _shadow_active_parent(record_id: int, parent: int, thread: int,
                          by_id: dict[int, dict],
                          stacks: dict[int, list[int]]) -> str | None:
    stack = stacks.setdefault(thread, [])
    if parent == 0:
        stack.clear()
        stack.append(record_id)
        return None
    parent_record = by_id.get(parent)
    if parent_record is None or parent_record["thread"] != thread:
        return "a nested shadow invocation has no active same-thread parent"
    while stack and stack[-1] != parent:
        stack.pop()
    if not stack or stack[-1] != parent:
        return "a nested shadow invocation parent is not the active call"
    stack.append(record_id)
    return None


def _shadow_present_projection(sequence: list[dict], post: list[dict]) -> dict:
    present = [record for record in sequence if record["selector"] == "present"]
    return {
        "present": present,
        "post": [record for record in post if record["selector"] == "present"],
        "compared": [record for record in present if record["comparison"] is not None],
        "matched": [record for record in present if record["comparison"] == "matched"],
        "mismatched": [record for record in present if record["comparison"] == "mismatched"],
        "missing": [record for record in present if record["comparison"] == "missing"],
    }


def _shadow_compacted(value: object, missing: int,
                      hook_order: list[str]) -> list[dict] | None:
    """Validate the per-site counters that replace clean matched frames."""
    if value is None:
        return [] if missing == 0 else None
    if not isinstance(value, dict) or set(value) != {"count", "sites"} or \
            value["count"] != missing or not isinstance(value["sites"], list):
        return None
    keys = {"site", "reached", "nested", "first_invocation", "first_thread",
            "first_caller_rva", "first_parent"}
    rows, seen, total = [], set(), 0
    for row in value["sites"]:
        if not isinstance(row, dict) or set(row) != keys or \
                not all(_integer(row[key]) for key in keys - {"first_caller_rva"}) or \
                _address(row["first_caller_rva"]) is None or \
                not 0 <= row["site"] < len(hook_order) or row["site"] in seen or \
                not 0 <= row["nested"] <= row["reached"] or row["first_invocation"] < 1:
            return None
        seen.add(row["site"])
        total += row["reached"]
        rows.append({**row, "selector": hook_order[row["site"]]})
    return rows if total == missing else None


def _shadow_verified_coverage(sequence: list[dict], post: list[dict],
                              hooks: dict[str, dict], compacted: list[dict]) -> dict:
    """Derive the public coverage summary from the verified invocation sequence."""
    sites: dict[str, dict] = {}
    for record in sequence:
        selector = record["selector"]
        site = sites.get(selector)
        if site is None:
            hook = hooks[selector]
            site = sites[selector] = {
                "reached": 0,
                "nested": 0,
                "delegated": 0,
                "dispatched": 0,
                "dispatch_failures": 0,
                "unimplemented": 0,
                "preparation_failures": 0,
                "missing_producers": 0,
                "first_entry_rva": f"0x{hook['entry']:x}",
                "first_hook_rva": f"0x{hook['hook']:x}",
                "first_invocation": record["id"],
                "first_thread": record["thread"],
                "first_caller_rva": record["caller"],
                "first_parent": record["parent"],
            }
        site["reached"] += 1
        if record["nested"]:
            site["nested"] += 1
            if record.get("delegated") is True:
                site["delegated"] += 1
        outcome = record["outcome"]
        if outcome == "dispatched":
            site["dispatched"] += 1
        elif outcome == "dispatch_failed":
            site["dispatched"] += 1
            site["dispatch_failures"] += 1
        elif outcome == "unimplemented":
            site["unimplemented"] += 1
        elif outcome == "preparation_failed":
            site["preparation_failures"] += 1
        elif outcome == "missing_producer":
            site["preparation_failures"] += 1
            site["missing_producers"] += 1
    for row in compacted:
        hook = hooks[row["selector"]]
        site = sites.setdefault(row["selector"], {
            "reached": 0, "nested": 0, "delegated": 0, "dispatched": 0,
            "dispatch_failures": 0, "unimplemented": 0, "preparation_failures": 0,
            "missing_producers": 0, "first_entry_rva": f"0x{hook['entry']:x}",
            "first_hook_rva": f"0x{hook['hook']:x}",
            "first_invocation": row["first_invocation"] + 1,
        })
        if row["first_invocation"] < site["first_invocation"]:
            site.update(first_invocation=row["first_invocation"],
                        first_thread=row["first_thread"],
                        first_caller_rva=row["first_caller_rva"],
                        first_parent=row["first_parent"])
        site["reached"] += row["reached"]
        site["nested"] += row["nested"]
        site["delegated"] += row["nested"]
        site["dispatched"] += row["reached"] - row["nested"]
    projection = _shadow_present_projection(sequence, post)
    return {
        "sites": sites,
        "presentations": {
            "observed": len(projection["present"]) + len(projection["post"]),
            "compared": len(projection["compared"]),
            "matched": len(projection["matched"]),
            "mismatched": len(projection["mismatched"]),
            "missing": len(projection["missing"]),
            "observed_invocations": [record["id"] for record in
                                     projection["present"] + projection["post"]],
        },
    }


def _shadow_startup_valid(event: dict) -> bool:
    path = event.get("startup_path")
    if not isinstance(path, str) or path not in SHADOW_STARTUP_NAMES:
        return False
    if path == SHADOW_APPKIT_STARTUP:
        image = event.get("startup_image")
        caller = event.get("caller_rva")
        return isinstance(image, str) and "AppKit.framework" in image and \
            (caller is None or _address(caller) in (None, 0))
    caller = _address(event.get("caller_rva"))
    return caller is not None and any(
        first <= caller < last for first, last, name in SHADOW_STARTUP_PATHS
        if name == path)


def _shadow_event_ownership_problem(event: dict, engine_context: int | None,
                                    issue: dict | None, outcome: str,
                                    prefix_ids: set[int], post_ids: set[int]) -> tuple[str, str] | None:
    """Return the first ownership/ordering defect for one shadow-effect event."""
    if not _integer(event.get("thread")) or event["thread"] < 1:
        return ("integrity", "a shadow effect lacks its thread ownership")
    if not _integer(event.get("invocation")) or event["invocation"] < 0:
        return ("integrity", "a shadow effect lacks its invocation ownership")
    context = _address(event.get("context"))
    if context in (None, 0):
        return ("integrity", "a shadow effect lacks its engine-context identity")
    invocation = event["invocation"]
    post_issue = event.get("post_issue")
    if post_issue is not None and post_issue is not True:
        return ("integrity", "a shadow effect has a malformed post-issue marker")
    startup_path = event.get("startup_path")
    if startup_path is not None:
        if not _shadow_startup_valid(event):
            return ("integrity", "a shadow effect names no documented startup path")
        if engine_context is not None and context == engine_context:
            return ("integrity", "a startup effect is bound to the engine context")
        if invocation != 0:
            return ("integrity", "a startup effect is bound to a shadow invocation")
    if post_issue is True:
        if issue is None:
            return ("integrity", "post-issue O work is present without an issue")
        if engine_context is None or context != engine_context:
            return ("integrity", "post-issue O work is outside the engine context")
        if invocation and invocation not in post_ids:
            return ("integrity", "post-issue O work names no post-issue invocation")
    else:
        if invocation:
            if engine_context is None or context != engine_context:
                return ("integrity", "a pre-issue shadow effect is outside the engine context")
            if invocation not in prefix_ids:
                return ("integrity", "a pre-issue shadow effect names no owned invocation")
        elif startup_path is None:
            category = "integrity" if outcome in ("clean_coverage", "discrepancy") else "scientific"
            return (category, "an unowned pre-issue O effect has no invocation or startup path")
        if event.get("unowned") is not None:
            category = "integrity" if outcome in ("clean_coverage", "discrepancy") else "scientific"
            return (category, "an unowned pre-issue O effect was retained")
    return None


def _shadow_append_problem(problem: tuple[str, str] | None, integrity: list[str],
                           scientific: list[str]) -> bool:
    if problem is None:
        return False
    category, message = problem
    (integrity if category == "integrity" else scientific).append(message)
    return category == "integrity"


def _verify_shadow_events(observation: dict, key: str, label: str, order_field: str,
                          engine_context: int | None, issue: dict | None, outcome: str,
                          prefix_ids: set[int], post_ids: set[int], integrity: list[str],
                          scientific: list[str], before_submission: bool = False
                          ) -> list[dict] | None:
    events = observation.get(key, [])
    if not isinstance(events, list):
        integrity.append(f"the shadow {label} evidence is malformed")
        return None
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            integrity.append(f"a shadow {label} record is malformed")
            return None
        if event.get(order_field) != index or (
                before_submission and
                (not _integer(event.get("before_submission")) or
                 event["before_submission"] < 0)):
            integrity.append(
                f"a shadow {label.replace('-', ' ')} has no consecutive order")
            return None
        if _shadow_append_problem(
                _shadow_event_ownership_problem(
                    event, engine_context, issue, outcome, prefix_ids, post_ids),
                integrity, scientific):
            return None
    return events


def _verify_shadow_scenario(artifacts_list: list, issue: dict | None, sequence: list,
                            directory: Path | None, integrity: list[str],
                            scientific: list[str]) -> None:
    """The retained replay inputs are whole and end at the issue they explain."""
    rows = [row for row in artifacts_list if row.get("path") == scenario.FILE]
    if not rows:
        return
    if len(rows) != 1 or not isinstance(issue, dict):
        integrity.append("a replay scenario was retained without one issue")
        return
    if directory is None:
        return
    try:
        calls = scenario.parse(verified_file(directory, scenario.FILE, rows[0]["bytes"],
                                             rows[0].get("sha256")))
    except (EvidenceError, OSError, ValueError) as error:
        scientific.append(f"the replay scenario is unreadable: {error}")
        return
    if calls[-1].invocation not in (issue.get("invocation"), issue.get("parent")):
        integrity.append("the replay scenario does not end at the first issue")
        return
    sites = {record["id"]: record["site"] for record in sequence}
    if any(sites.get(call.invocation, call.site) != call.site for call in calls):
        integrity.append("the replay scenario disagrees with the observed calls")


def _verify_shadow_observation(request: dict, observation: dict, integrity: list[str],
                               scientific: list[str], directory: Path | None,
                               observation_size: int = 0) -> dict | None:
    """Validate compiled coverage, corresponding presentations and the first issue."""
    library = request.get("library")
    if not isinstance(library, dict) or not isinstance(library.get("path"), str):
        integrity.append("the shadow request has no admitted candidate snapshot")
        return
    try:
        compiled = artifacts.gl_shadow_sites(Path(library["path"]))
    except (ValueError, artifacts.InspectionError, OSError) as error:
        integrity.append(f"the compiled shadow site index is unreadable: {error}")
        return
    if compiled is None:
        integrity.append("the admitted candidate has no compiled shadow site index")
        return
    try:
        expected_shadow = artifacts.gl_shadow_expected_inventory()
        inventory = artifacts.gl_live_registration_inventory()
        boundaries = inventory["boundaries"]
        missing_boundaries = {selector for selector, row in boundaries.items()
                              if row["kind"] == "missing"}
        expected_live = {
            selector: (row["live_wrapper"], row["entry"])
            for selector, row in inventory["live"].items()
        }
        live_index = artifacts.gl_live_sites(Path(library["path"]))
    except (artifacts.InspectionError, OSError, KeyError) as error:
        integrity.append(f"the authoritative GL registration inventory is unavailable: {error}")
        return
    if compiled != expected_shadow:
        integrity.append("the compiled shadow inventory disagrees with the authoritative rows")
        return
    if list(compiled) != list(expected_shadow):
        integrity.append("the compiled shadow inventory order disagrees with the authoritative rows")
        return
    if live_index != expected_live:
        integrity.append("the compiled replacement inventory disagrees with the authoritative rows")
        return
    try:
        installed = artifacts.gl_installation_entries(
            observation.get("gl_installation"), "all")
    except ValueError as error:
        integrity.append(str(error))
        return
    if set(installed) != set(compiled):
        integrity.append("the committed installation disagrees with the compiled shadow inventory")
        return
    for selector, entry in compiled.items():
        if installed[selector]["entry"] != entry["entry"] or \
                installed[selector]["symbol"] != entry["symbol"]:
            integrity.append(f"the installed identity for {selector} disagrees with the compiled index")
            return
    report = observation.get("gl_shadow")
    if not isinstance(report, dict):
        scientific.append("the shadow coverage report is missing")
        return
    outcome = report.get("outcome")
    try:
        hooks = artifacts.gl_shadow_hooks(report.get("installed"), compiled)
    except ValueError as error:
        integrity.append(str(error))
        return
    hook_order = [line.split()[0] for line in report.get("installed", "").splitlines()
                  if line.split()]
    if hook_order != list(compiled):
        integrity.append("the committed hook table order disagrees with the compiled index")
        return
    if observation.get("projection") != "not_requested":
        integrity.append("a shadow acquisition cannot claim a workload projection")
        return
    selection = request.get("selection")
    try:
        limits_requested = _shadow_selection(selection)
    except CaptureRequestError as error:
        integrity.append(str(error))
        return
    limits = report.get("limits")
    if not isinstance(limits, dict) or any(
            not _integer(limits.get(key)) or limits[key] < 0
            for key in ("duration_ms", "max_bytes", "elapsed_ms", "retained_bytes")):
        integrity.append("the shadow limits report is missing or malformed")
        return
    if limits["duration_ms"] != limits_requested["duration_ms"] or \
            limits["max_bytes"] != limits_requested["max_bytes"]:
        integrity.append("the shadow limits report disagrees with the request")
        return
    if limits["elapsed_ms"] > limits["duration_ms"] + 1000:
        integrity.append("the shadow elapsed time exceeds its requested duration")
        return
    artifact_bytes = 0
    artifacts_list = observation.get("artifacts", [])
    if not isinstance(artifacts_list, list):
        integrity.append("the shadow artifact byte accounting is malformed")
        return
    for row in artifacts_list:
        if not isinstance(row, dict) or not _integer(row.get("bytes")) or row["bytes"] < 0:
            integrity.append("the shadow artifact byte accounting is malformed")
            return
        artifact_bytes += row["bytes"]
    retained_total = artifact_bytes + observation_size
    if limits["retained_bytes"] != retained_total:
        integrity.append(
            "the shadow retained bytes disagree with the serialized observation and artifacts")
        return
    if limits["retained_bytes"] > limits["max_bytes"]:
        integrity.append("the shadow retained bytes exceed the requested byte limit")
        return
    if "retained_bytes" in observation and (
            not _integer(observation.get("retained_bytes")) or
            observation["retained_bytes"] != limits["retained_bytes"]):
        integrity.append("the shadow retained byte reports disagree")
        return
    if report.get("receipt_truncated") is True:
        if outcome != "incomplete" or observation.get("status") != "incomplete" or \
                observation.get("reason") != "byte_limit":
            integrity.append("a truncated shadow receipt does not identify its byte limit")
            return
        scientific.append("the shadow receipt was truncated by its byte limit")
        return None
    if outcome != "incomplete" and report.get("receipt_truncated") is not None:
        integrity.append("a shadow receipt has a malformed truncation marker")
        return
    issue = report.get("issue")
    frame = report.get("frame")
    if outcome not in ("clean_coverage", "discrepancy", "incomplete"):
        integrity.append("the shadow outcome is missing or unsupported")
        return
    engine_context = _address(report.get("engine_context"))
    if outcome in ("clean_coverage", "discrepancy") and engine_context in (None, 0):
        integrity.append("the shadow report has no engine context witness")
        return
    if report.get("invocation_truncated") is True:
        integrity.append("the shadow invocation sequence was truncated")
        return
    raw_invocations = report.get("invocations")
    if not isinstance(raw_invocations, list) or not raw_invocations or \
            len(raw_invocations) > 65536:
        integrity.append("the shadow invocation sequence is missing, empty or unbounded")
        return
    sequence: list[dict] = []
    by_id: dict[int, dict] = {}
    stacks: dict[int, list[int]] = {}
    record_id = 0
    for raw in raw_invocations:
        if not isinstance(raw, dict):
            integrity.append("the shadow invocation record is malformed")
            return
        required = {"site", "parent", "thread", "caller_rva", "outcome", "disposition"}
        allowed = required | {"id", "parent_owned", "delegated", "comparison"}
        if not required <= set(raw) or set(raw) - allowed:
            integrity.append("a shadow invocation record has an unexpected format")
            return
        next_id = raw.get("id", record_id + 1)
        if not _integer(next_id) or next_id <= record_id:
            integrity.append("the shadow invocation identities are not increasing")
            return
        record_id = next_id
        site = raw.get("site")
        parent = raw.get("parent")
        thread = raw.get("thread")
        caller = raw.get("caller_rva")
        record_outcome = raw.get("outcome")
        if not _integer(site) or not 0 <= site < len(hook_order) or \
                not _integer(parent) or parent < 0 or parent >= record_id or \
                not _integer(thread) or thread < 1 or \
                _address(caller) is None or \
                record_outcome not in SHADOW_OUTCOMES or \
                (record_outcome == "pending" and outcome != "incomplete"):
            integrity.append("a shadow invocation attribution is malformed")
            return
        selector = hook_order[site]
        nested = parent != 0
        disposition = raw.get("disposition")
        delegated = raw.get("delegated") is True
        if record_outcome == "unimplemented" and selector not in missing_boundaries:
            integrity.append("an unimplemented outcome names no callable missing boundary")
            return
        if nested:
            parent_record = by_id.get(parent)
            parent_selector = parent_record["selector"] if parent_record is not None else None
            if disposition != "delegated" or not delegated or raw.get("parent_owned") is not True:
                integrity.append(
                    "a nested shadow invocation is not explicitly parent-owned")
                return
            if parent_selector is None or selector not in \
                    SHADOW_DELEGATED_CHILDREN.get(parent_selector, frozenset()):
                integrity.append(
                    "a nested shadow invocation is outside the recorded parent-owned route")
                return
            if record_outcome != "nested":
                integrity.append("a parent-owned nested invocation has a non-nested outcome")
                return
        elif disposition != "independent" or delegated or raw.get("parent_owned") is True:
            integrity.append(
                "a top-level shadow invocation is not independently dispatched")
            return
        if not nested and parent == 0 and _address(caller) == 0:
            integrity.append("a top-level shadow invocation has no caller identity")
            return
        comparison = raw.get("comparison")
        if "comparison" in raw and (
                selector != "present" or
                comparison not in {"matched", "mismatched", "missing"}):
            integrity.append("a shadow presentation comparison result is malformed")
            return
        error = _shadow_active_parent(record_id, parent, thread, by_id, stacks)
        if error is not None:
            integrity.append(error)
            return
        record = {
            "id": record_id, "site": site, "selector": selector,
            "parent": parent, "thread": thread, "caller": caller,
            "outcome": record_outcome, "comparison": comparison,
            "raw": raw, "nested": nested, "post": False,
            "delegated": delegated,
        }
        sequence.append(record)
        by_id[record_id] = record
    last_id = sequence[-1]["id"]
    compacted = _shadow_compacted(report.get("compacted"), last_id - len(sequence),
                                  hook_order)
    if compacted is None:
        integrity.append("the compacted shadow frames do not account for the missing invocations")
        return
    post: list[dict] = []
    raw_post = report.get("post_issue")
    if raw_post is not None:
        if issue is None or not isinstance(raw_post, list) or not raw_post or \
                len(raw_post) > 65536:
            integrity.append("the post-issue shadow coverage is malformed")
            return
        for index, raw in enumerate(raw_post):
            record_id = last_id + index + 1
            if not isinstance(raw, dict) or not (
                    {"site", "parent", "thread", "caller_rva"} <= set(raw) and
                    set(raw) <= {"id", "site", "parent", "thread", "caller_rva",
                                 "disposition", "parent_owned", "delegated"}):
                integrity.append("a post-issue shadow invocation is malformed")
                return
            site = raw.get("site")
            parent = raw.get("parent")
            thread = raw.get("thread")
            caller = raw.get("caller_rva")
            if not _integer(site) or not 0 <= site < len(hook_order) or \
                    not _integer(parent) or parent < 0 or parent >= record_id or \
                    not _integer(thread) or thread < 1 or \
                    _address(caller) is None:
                integrity.append("a post-issue shadow invocation is malformed")
                return
            error = _shadow_active_parent(record_id, parent, thread, by_id, stacks)
            if error is not None:
                integrity.append(error)
                return
            record = {
                "id": record_id, "site": site, "selector": hook_order[site],
                "parent": parent, "thread": thread, "caller": caller,
                "outcome": None, "comparison": None, "raw": raw,
                "nested": parent != 0, "post": True,
                "delegated": raw.get("delegated") is True,
            }
            post.append(record)
            by_id[record_id] = record
    issue_id = None
    issue_record = None
    detail_fields = None
    expected_issue_outcome = None
    if issue is not None:
        if not isinstance(issue, dict) or issue.get("kind") not in SHADOW_ISSUE_KINDS:
            integrity.append("the first shadow issue is malformed")
            return
        selector = issue.get("selector")
        if selector == "shadow":
            if issue.get("kind") in SHADOW_DISCREPANCY_KINDS:
                integrity.append("a shadow discrepancy names no installed site")
                return
            expected_entry = 0
        elif selector in hooks:
            expected_entry = hooks[selector]["entry"]
        else:
            integrity.append("the first shadow issue names an uninstalled site")
            return
        detail_fields = _shadow_detail(issue.get("detail"))
        invocation = issue.get("invocation")
        if issue.get("entry_rva") != f"0x{expected_entry:x}" or \
                not _integer(invocation) or not 1 <= invocation <= last_id or \
                not _integer(issue.get("parent")) or issue["parent"] < 0 or \
                not _integer(issue.get("thread")) or issue["thread"] < 1 or \
                _address(issue.get("caller_rva")) in (None, 0) or \
                not isinstance(issue.get("reason"), str) or \
                not 1 <= len(issue["reason"]) <= 511 or \
                not _integer(issue.get("site_presentation")) or issue["site_presentation"] < 0 or \
                not _integer(issue.get("issue_ms")) or issue["issue_ms"] < 0 or \
                issue["issue_ms"] > limits["elapsed_ms"] + 1000 or \
                type(issue.get("frame")) is not bool:
            integrity.append("the first shadow issue attribution is malformed")
            return
        if detail_fields is None:
            integrity.append("the first shadow issue lacks input or effect evidence")
            return
        if issue["kind"] in SHADOW_DISCREPANCY_KINDS and \
                detail_fields.get("expected") == detail_fields.get("actual"):
            integrity.append("the first shadow issue states identical placeholder effects")
            return
        if issue["kind"] in ("cpu_divergence", "resource_divergence") and not \
                _verify_shadow_contract_evidence(selector, issue, detail_fields, integrity):
            return
        if issue["kind"] == "missing_implementation" and selector not in missing_boundaries:
            integrity.append(
                "a missing-implementation issue names no callable missing boundary")
            return
        if issue["kind"] in SHADOW_DISCREPANCY_KINDS and (
                "expected" not in detail_fields or not detail_fields["expected"] or
                "actual" not in detail_fields or not detail_fields["actual"]):
            integrity.append("the first shadow issue lacks effect evidence")
            return
        if issue["kind"] == "missing_implementation" and selector in hooks:
            expected = "implementation: reconstructed G function"
            actual = f"missing callable boundary for {hooks[selector]['symbol']}"
            if detail_fields.get("expected") != expected or \
                    detail_fields.get("actual") != actual:
                integrity.append("a missing-implementation issue lacks its callable boundary evidence")
                return
            if not _verify_shadow_missing_boundary(
                    selector, detail_fields, boundaries[selector], integrity):
                return
        if issue["kind"] in SHADOW_DISCREPANCY_KINDS and \
                detail_fields.get("inputs") == "none":
            integrity.append("a shadow discrepancy has no retained input evidence")
            return
        if selector in hooks:
            issue_id = invocation
            issue_record = by_id.get(issue_id, {"selector": None})
            if issue_record["selector"] != selector or \
                    issue_record["parent"] != issue["parent"] or \
                    issue_record["thread"] != issue["thread"] or \
                    issue_record["caller"] != issue["caller_rva"]:
                integrity.append("the first shadow issue contradicts its invocation record")
                return
            if issue_id != last_id:
                integrity.append("the first shadow issue does not end the invocation prefix")
                return
            kind = issue["kind"]
            if kind == "missing_producer":
                expected_issue_outcome = "missing_producer"
            elif kind == "missing_implementation":
                expected_issue_outcome = "unimplemented"
            elif kind in SHADOW_DISCREPANCY_KINDS:
                expected_issue_outcome = "dispatch_failed"
            if expected_issue_outcome is not None and \
                    issue_record["outcome"] != expected_issue_outcome:
                integrity.append("the first shadow issue outcome contradicts its invocation")
                return
            if expected_issue_outcome is None and issue_record["outcome"] in (
                    "dispatched", "nested", "pending"):
                integrity.append("the first shadow issue has no settled disposition")
                return
    if issue is not None:
        for record in sequence:
            if issue_record is not None and record["id"] < issue_id:
                if record["nested"]:
                    if record["outcome"] != "nested":
                        integrity.append("a pre-issue nested invocation has no nested disposition")
                        return
                elif record["outcome"] != "dispatched":
                    integrity.append("a pre-issue top-level invocation did not complete successfully")
                    return
            elif issue_record is not None and record["id"] == issue_id:
                if record["selector"] != issue_record["selector"]:
                    integrity.append("the first shadow issue record changed selector")
                    return
            elif not record["nested"] and record["outcome"] != "dispatched":
                integrity.append("an invocation before the issue invocation did not complete successfully")
                return
        if post and issue_record is None:
            integrity.append("post-issue coverage has no issue invocation")
            return
    else:
        for record in sequence:
            if record["nested"]:
                if record["outcome"] != "nested":
                    integrity.append("a nested invocation in the coverage has no valid disposition")
                    return
            elif record["outcome"] not in (
                    {"dispatched"} if outcome == "clean_coverage"
                    else {"dispatched", "pending"}):
                integrity.append("a coverage invocation did not complete successfully")
                return
        if post:
            integrity.append("post-issue coverage is present without a first issue")
            return
    if engine_context is not None:
        prefix_ids = {record["id"] for record in sequence}
        post_ids = {record["id"] for record in post}
        submissions = _verify_shadow_events(
            observation, "submissions", "submission", "sequence", engine_context,
            issue, outcome, prefix_ids, post_ids, integrity, scientific)
        if submissions is None:
            return
        if _verify_shadow_events(
                observation, "lifecycle", "resource-mutation", "order", engine_context,
                issue, outcome, prefix_ids, post_ids, integrity, scientific,
                before_submission=True) is None:
            return
        effects = report.get("effects", [])
        if not isinstance(effects, list):
            integrity.append("the shadow effect evidence is malformed")
            return
        pair_by_key: dict[tuple[str, int, str, int], dict] = {}
        for index, event in enumerate(effects):
            if not isinstance(event, dict):
                integrity.append("a shadow effect record is malformed")
                return
            role = event.get("role")
            kind = event.get("kind")
            invocation = event.get("invocation")
            occurrence = event.get("occurrence")
            if role not in ("O", "G") or kind not in ("clear", "transfer") or \
                    not _integer(occurrence) or occurrence < 0 or \
                    event.get("order") != index:
                integrity.append("a shadow effect record has no valid identity or order")
                return
            if role == "O":
                if _shadow_append_problem(
                        _shadow_event_ownership_problem(
                            event, engine_context, issue, outcome, prefix_ids, post_ids),
                        integrity, scientific):
                    return
            elif not _integer(event.get("thread")) or event["thread"] < 1 or \
                    _address(event.get("context")) in (None, 0) or \
                    _address(event.get("context")) == engine_context or \
                    not _integer(invocation) or invocation not in prefix_ids or \
                    event.get("post_issue") is True or event.get("startup_path") is not None:
                integrity.append("a shadow G effect is outside an owned invocation")
                return
            if role == "O" and event.get("startup_path") is not None and \
                    event["startup_path"] not in SHADOW_STARTUP_NAMES:
                integrity.append("a shadow effect names no documented startup path")
                return
            operation = event.get("operation")
            if not isinstance(operation, dict) or not operation:
                integrity.append("a shadow effect has no operation witness")
                return
            roles, required_keys = SHADOW_EFFECT_KEYS[kind]
            if operation.get("kind") != kind or \
                    any(not isinstance(event.get(role), dict) for role in roles) or \
                    any(key not in operation for key in required_keys):
                integrity.append(f"a shadow {kind} effect lacks its {kind} witness")
                return
            key = (role, invocation, kind, occurrence)
            if key in pair_by_key:
                integrity.append("a shadow effect repeats its invocation and occurrence")
                return
            pair_by_key[key] = event
        for key, event in pair_by_key.items():
            role, invocation, kind, _occurrence = key
            other = ("G" if role == "O" else "O", invocation, kind, _occurrence)
            counterpart = pair_by_key.get(other)
            if role == "O" and counterpart is None:
                record = by_id.get(invocation)
                if event.get("post_issue") is True or \
                        (event.get("startup_path") is not None and invocation == 0) or \
                        (record is not None and record["outcome"] != "dispatched"):
                    continue
                integrity.append("an owned O effect has no corresponding G effect")
                return
            if role == "G" and counterpart is None:
                integrity.append("a G effect has no corresponding O effect")
                return
            if role == "O" and counterpart is not None:
                if event["operation"] != counterpart["operation"]:
                    integrity.append("a shadow clear or transfer operation differs between O and G")
                    return
                for field in ("target", "source", "destination"):
                    if (field in event) != (field in counterpart) or \
                            (field in event and event[field] != counterpart[field]):
                        integrity.append(
                            "a shadow clear or transfer target identity differs between O and G")
                        return
    # Unsupported O work is rejected unless pinned research establishes it.
    submissions = observation.get("submissions", [])
    if not isinstance(submissions, list):
        integrity.append("the shadow submission evidence is malformed")
        return
    for event in submissions:
        if not isinstance(event, dict):
            integrity.append("a shadow submission record is malformed")
            return
        if "unsupported" in event:
            if event.get("post_issue") is True:
                continue
            if outcome in ("clean_coverage", "discrepancy"):
                integrity.append("unsupported O work precedes or contradicts the shadow verdict")
                return
            continue
        if "startup_unobserved" in event:
            context = _address(event.get("context"))
            if not _shadow_startup_valid(event) or context in (None, 0) or \
                    engine_context in (None, 0) or context == engine_context or \
                    not event.get("startup_unobserved") or \
                    event.get("invocation") != 0:
                integrity.append("unclassified startup O work is not an independent pinned path")
                return
    if outcome == "clean_coverage" and issue is not None:
        integrity.append("a shadow issue is present without a discrepancy or incomplete outcome")
        return
    # Derive presentation coverage from the invocation comparison results.
    projection = _shadow_present_projection(sequence, post)
    present_sequence = projection["present"]
    present_post = projection["post"]
    mismatched = projection["mismatched"]
    missing_comparisons = projection["missing"]
    matched_present = projection["matched"]
    if outcome == "clean_coverage":
        for record in present_sequence:
            if record["outcome"] != "dispatched" or record["comparison"] != "matched":
                integrity.append("a clean coverage presentation lacks a matching O/G comparison")
                return
        if not present_sequence:
            integrity.append("the clean coverage has no compared presentation")
            return
    if outcome == "discrepancy":
        if not isinstance(issue, dict) or issue_id is None or issue_record is None or \
                not isinstance(frame, dict) or issue.get("kind") not in SHADOW_DISCREPANCY_KINDS or \
                issue.get("frame") is not True:
            integrity.append("the first shadow issue has no completed O frame")
            return
        for record in present_sequence:
            if record["id"] < issue_id and record["comparison"] != "matched":
                integrity.append("a presentation before the first issue lacks its matching comparison")
                return
            if record["id"] > issue_id and record["comparison"] == "mismatched":
                integrity.append("a presentation after the first issue reports a failed comparison")
                return
        if issue["kind"] == "frame_divergence":
            if len(mismatched) != 1 or mismatched[0]["id"] != issue_id or \
                    issue["selector"] != "present" or \
                    issue_record["outcome"] != "dispatch_failed":
                integrity.append("a frame discrepancy is not the failed comparison at its issue")
                return
        elif mismatched:
            integrity.append("a mismatching presentation has no frame discrepancy issue")
            return
        if missing_comparisons:
            integrity.append("a presentation before the credited issue has a missing observation")
            return
        matched_before = sum(1 for record in matched_present if record["id"] < issue_id)
        if issue["selector"] == "present":
            required_presentations = matched_before + 1
        else:
            required_presentations = matched_before
        if issue.get("site_presentation") != required_presentations:
            integrity.append("the issue presentation count disagrees with its compared presentations")
            return
        if issue["selector"] != "present":
            for record in present_sequence:
                if record["comparison"] != "matched":
                    integrity.append("a pre-issue presentation lacks its matching comparison")
                    return
    elif outcome == "incomplete":
        scientific.append("the shadow acquisition outcome is incomplete")
    elif issue is not None:
        integrity.append("a shadow issue is present without a discrepancy or incomplete outcome")
        return
    if outcome == "clean_coverage":
        if issue is not None or observation.get("status") != "complete" or \
                observation.get("stop") != "shadow_duration" or \
                limits["elapsed_ms"] < limits["duration_ms"] or \
                post or frame is not None or report.get("invocation_truncated") is True:
            scientific.append("the shadow coverage report does not establish a clean bounded run")
            return
    # Frame anchor and artifact validation.
    if frame is not None:
        if not isinstance(frame, dict) or frame.get("file") != "frame-0-pre.bgra" or \
                not _digest(frame.get("sha256")) or not _integer(frame.get("width")) or \
                not _integer(frame.get("height")) or frame["width"] <= 0 or \
                frame["height"] <= 0 or frame.get("layout") != "BGRA8" or \
                frame.get("origin") != "lower_left":
            scientific.append("the retained shadow issue frame is malformed")
        else:
            size = frame["width"] * frame["height"] * 4
            if size > limits["max_bytes"]:
                integrity.append("the retained shadow issue frame exceeds the requested byte limit")
                return
            if limits["retained_bytes"] < size:
                integrity.append("the retained shadow frame exceeds the retained byte report")
                return
            if not isinstance(issue, dict) or issue.get("frame") is not True:
                integrity.append("the retained shadow frame has no completed issue anchor")
                return
            frame_invocation = frame.get("presentation_invocation")
            if not _integer(frame_invocation) or frame_invocation <= 0:
                integrity.append("the retained shadow frame has no authoritative presentation identity")
                return
            if issue_id is None:
                integrity.append("the retained shadow frame has no first issue invocation")
                return
            if frame_invocation <= last_id:
                anchor = by_id.get(frame_invocation, {})
                if anchor.get("selector") != "present":
                    integrity.append("the retained shadow frame does not name a present invocation")
                    return
                if frame_invocation == issue_id:
                    if issue.get("selector") != "present":
                        integrity.append("the retained shadow frame does not correspond to its issue invocation")
                        return
                    matched_before = sum(1 for record in matched_present
                                         if record["id"] < issue_id)
                    if issue.get("site_presentation") != matched_before + 1:
                        integrity.append("the retained shadow frame does not correspond to its issue")
                        return
                else:
                    integrity.append("the retained shadow frame is not the issue invocation")
                    return
            else:
                frame_index = frame_invocation - last_id - 1
                if frame_index < 0 or frame_index >= len(post):
                    integrity.append("the retained shadow frame precedes the first issue")
                    return
                anchor = post[frame_index]
                if anchor["selector"] != "present" or issue.get("selector") == "present":
                    integrity.append("the retained shadow frame does not correspond to its issue")
                    return
                if present_post != [anchor] or not post or post[-1]["id"] != frame_invocation:
                    integrity.append("the retained shadow frame is not the next completed presentation")
                    return
                if frame_invocation <= issue_id:
                    integrity.append("the retained shadow frame precedes the first issue")
                    return
                matched_before = sum(1 for record in matched_present
                                     if record["id"] < issue_id)
                if issue.get("site_presentation") != matched_before:
                    integrity.append("the retained shadow frame does not follow the compared prefix")
                    return
            if issue.get("kind") == "frame_divergence":
                if frame_invocation != issue_id or \
                        issue.get("selector") != "present":
                    integrity.append("a frame discrepancy has no corresponding presentation")
                    return
                candidate_file = frame.get("candidate_file")
                candidate_digest = frame.get("candidate_sha256")
                if candidate_file != "frame-0-g.bgra" or not _digest(candidate_digest):
                    integrity.append("a frame discrepancy has no retained candidate frame")
                    return
                expected = (f"completed frame: frame {frame['width']}x{frame['height']} "
                            f"sha256 {frame['sha256']}")
                actual = (f"frame {frame['width']}x{frame['height']} "
                          f"sha256 {candidate_digest}")
                if detail_fields.get("expected") != expected or \
                        detail_fields.get("actual") != actual or \
                        detail_fields.get("inputs") == "none":
                    integrity.append("a frame discrepancy does not use its verified frame records")
                    return
            if directory is not None:
                try:
                    payload = verified_file(directory, frame["file"], size, frame["sha256"])
                    if not any(isinstance(row, dict) and row.get("path") == frame["file"] and
                               row.get("sha256") == frame["sha256"] and
                               row.get("bytes") == size for row in artifacts_list):
                        scientific.append("the retained shadow issue frame has no artifact record")
                    if not payload:
                        scientific.append("the retained shadow issue frame is empty")
                    if issue.get("kind") == "frame_divergence":
                        candidate_file = frame.get("candidate_file")
                        candidate_digest = frame.get("candidate_sha256")
                        candidate_payload = verified_file(directory, candidate_file, size,
                                                          candidate_digest)
                        if not any(isinstance(row, dict) and row.get("path") == candidate_file and
                                   row.get("sha256") == candidate_digest and
                                   row.get("bytes") == size for row in artifacts_list):
                            scientific.append("the candidate shadow issue frame has no artifact record")
                        if not candidate_payload:
                            scientific.append("the candidate shadow issue frame is empty")
                        from tools.compare import compare_pixels
                        comparison = compare_pixels(
                            payload, candidate_payload, width=frame["width"],
                            height=frame["height"], reference_layout="BGRA8",
                            reference_origin="lower_left", actual_layout="BGRA8",
                            actual_origin="lower_left")
                        if comparison.get("exact") is True:
                            integrity.append("the retained frame discrepancy compares exact")
                            return
                except (EvidenceError, OSError, ValueError) as error:
                    scientific.append(f"the retained shadow issue frame is unreadable: {error}")
    elif isinstance(issue, dict) and issue.get("frame") is True:
        integrity.append("the shadow issue claims a completed O frame that was not retained")
        return
    _verify_shadow_scenario(artifacts_list, issue, sequence, directory,
                            integrity, scientific)
    if integrity:
        return None
    return _shadow_verified_coverage(sequence, post, hooks, compacted)


def _verify_continuity_pair(before_continuity: dict, after: dict,
                            selection: dict, problems: list[str], *,
                            check_selection: bool = True) -> None:
    for field in CONTINUITY_FIELDS:
        if field not in before_continuity or field not in after:
            problems.append(f"continuity field {field} is missing")
        elif type(before_continuity[field]) is not type(after[field]) or \
                before_continuity[field] != after[field]:
            problems.append(f"continuity failed on {field}")
    for extra in ("color_bits", "depth_name", "depth_format", "depth_bits",
                  "stencil_name", "stencil_format", "stencil_bits"):
        if extra in before_continuity or extra in after:
            if before_continuity.get(extra) != after.get(extra):
                problems.append(f"continuity failed on {extra}")
    if not _address(before_continuity.get("context")):
        problems.append("the context witness is invalid")
    drawable = before_continuity.get("draw_framebuffer") == 0
    att_type = before_continuity.get("attachment_type")
    valid_att = (att_type == 0) if drawable else (att_type in (0x1702, 0x8D41))
    valid_buf = (0x405 if drawable else 0x8CE0)
    if not (_integer(att_type) and valid_att and
            _integer(before_continuity.get("draw_buffer")) and
            before_continuity["draw_buffer"] == valid_buf and
            _integer(before_continuity.get("framebuffer_status")) and
            before_continuity["framebuffer_status"] == 0x8CD5 and
            _integer(before_continuity.get("format")) and
            before_continuity["format"] in (0x8058, 0x8051, 0x8C43, 0x822E) and
            _integer(before_continuity.get("attachment_level")) and
            before_continuity["attachment_level"] == 0 and
            _integer(before_continuity.get("depth_type")) and
            before_continuity["depth_type"] in (0, 0x8D41) and
            _integer(before_continuity.get("stencil_type")) and
            before_continuity["stencil_type"] in (0, 0x8D41)):
        problems.append("unsupported observed attachment configuration")
    if any(not _integer(before_continuity.get(key)) or before_continuity[key] < 0
           for key in ("draw_framebuffer", "read_framebuffer", "read_buffer", "attachment_name")) or \
            before_continuity.get("draw_framebuffer") != before_continuity.get("read_framebuffer") or \
            not (0 if drawable else 1) <= before_continuity.get("attachment_name", -1) <= 0xFFFFFFFF:
        problems.append("the framebuffer or attachment witness is invalid")
    extended = (
        drawable or before_continuity.get("format") != 0x8058 or
        before_continuity.get("samples", 0) > 1 or att_type == 0x8D41 or
        before_continuity.get("depth_type", 0) != 0 or before_continuity.get("stencil_type", 0) != 0 or
        any(k in before_continuity for k in (
            "color_bits", "depth_bits", "depth_name", "depth_format",
            "stencil_bits", "stencil_name", "stencil_format")))
    if extended:
        cbits = before_continuity.get("color_bits")
        if not (isinstance(cbits, list) and len(cbits) == 4 and
                all(_integer(v) and 0 <= v <= 32 for v in cbits)):
            problems.append("the color precision witness is invalid")
        for aspect in ("depth", "stencil"):
            atype = before_continuity.get(f"{aspect}_type")
            bits, name, fmt = (before_continuity.get(f"{aspect}_{k}") for k in ("bits", "name", "format"))
            if not all(_integer(v) and v >= 0 for v in (bits, name, fmt)):
                problems.append(f"the {aspect} attachment witness is incomplete")
            elif (atype == 0x8D41 or bits > 0 or name > 0 or fmt > 0) and (
                    atype != 0x8D41 or not 1 <= bits <= 32 or
                    (drawable and (name != 0 or fmt != 0)) or
                    (not drawable and (not 1 <= name <= 0xFFFFFFFF or fmt <= 0))):
                problems.append(f"the {aspect} attachment witness is inconsistent")
    if not _integer(before_continuity.get("samples")) or not 0 <= before_continuity["samples"] <= 64:
        problems.append("the observed sample count is invalid")
    for field in ("width", "height"):
        value, key = before_continuity.get(field), f"expected_{field}"
        if not _integer(value) or not 1 <= value <= 8192 or (
                check_selection and key in selection and selection[key] != value):
            problems.append(f"the observed {key} does not satisfy the request")


def _verify_continuity(event: dict, selection: dict, problems: list[str]) -> None:
    before_continuity = _mapping(event.get("before"), "before continuity", problems)
    after = _mapping(event.get("after"), "after observation", problems)
    _verify_continuity_pair(before_continuity, after, selection, problems)
    if event.get("kind") in BLIT_KINDS:
        dst_before = _mapping(event.get("dst_before"), "destination before continuity", problems)
        dst_after = _mapping(event.get("dst_after"), "destination after observation", problems)
        _verify_continuity_pair(dst_before, dst_after, selection, problems, check_selection=False)


def _scissor_covers(box: list[int], width: int, height: int) -> bool:
    return box[0] <= 0 and box[1] <= 0 and box[0] + box[2] >= width and box[1] + box[3] >= height


def _effective_clear_aspects(target: dict, op: dict) -> int:
    state = op["state"]
    scissor = state["scissor"]
    if scissor["enabled"] and not _scissor_covers(scissor["box"], target["width"], target["height"]):
        return 0
    mask = op["mask"]
    aspects = 0
    if mask & 0x4000:
        if all(state["color_mask"][i] for i in range(4) if target["color_bits"][i] > 0):
            aspects |= 1
    if (mask & 0x0100) and target["depth_bits"] > 0 and state["depth"]["write"]:
        aspects |= 2
    if (mask & 0x0400) and target["stencil_bits"] > 0 and (
            state.get("gl_state", {}).get("stencil", {}).get("write_mask", 0) & 0xFF) == 0xFF:
        aspects |= 4
    return aspects


def _verify_surface_witness(event: dict, before: dict, problems: list[str]) -> None:
    if "view_region" in event:
        problems.append("diagnostic viewport fallback is not admissible for replay")
    if "surface" not in event:
        return
    surface = _mapping(event.get("surface"), "surface witness", problems)
    scale = surface.get("backing_scale")
    bounds = surface.get("bounds")
    backing = surface.get("backing")
    content = surface.get("content")
    if (not _integer(surface.get("window_number")) or
            isinstance(scale, bool) or not isinstance(scale, (int, float)) or scale <= 0 or
            not all(isinstance(v, list) and len(v) == 2 and all(_integer(x) and x > 0 for x in v)
                    for v in (bounds, backing, content)) or
            bounds != content or
            [round(bounds[0] * scale), round(bounds[1] * scale)] != backing or
            backing != [before.get("width"), before.get("height")]):
        problems.append("surface geometry witness disagrees with the observed drawable")


def _workload_target(manifest: dict, index: object) -> tuple[int, int, int]:
    """Validate one canonical target identity and return its declared extent."""
    targets = manifest.get("targets")
    if (not isinstance(targets, list) or not _integer(index) or
            not 0 <= index < len(targets)):
        raise EvidenceError("an observation names an invalid target")
    target = targets[index]
    if not isinstance(target, dict):
        raise EvidenceError("an observation target descriptor is malformed")
    width, height = target.get("width"), target.get("height")
    internal_format = target.get("internal_format")
    if (not _integer(width) or not _integer(height) or
            not 1 <= width <= 8192 or not 1 <= height <= 8192 or
            not _integer(internal_format) or not internal_format > 0):
        raise EvidenceError("an observation target descriptor has an invalid extent or format")
    return width, height, internal_format


def _workload_texture_level(manifest: dict, index: object,
                            level: object) -> tuple[int, int, int]:
    """Validate one canonical texture-level identity and return its extent."""
    textures = manifest.get("textures")
    if (not isinstance(textures, list) or not _integer(index) or
            not 0 <= index < len(textures) or not _integer(level) or level < 0):
        raise EvidenceError("an observation names an invalid texture or level")
    texture = textures[index]
    if not isinstance(texture, dict):
        raise EvidenceError("an observation texture descriptor is malformed")
    records = texture.get("levels")
    if records is None:
        records = []
    if not isinstance(records, list):
        raise EvidenceError("an observation texture descriptor has invalid levels")
    matches = [row for row in records
               if isinstance(row, dict) and row.get("level") == level]
    if len(matches) > 1:
        raise EvidenceError("an observation texture level is duplicated")
    if matches:
        width, height = matches[0].get("width"), matches[0].get("height")
        internal_format = matches[0].get("internal_format")
        if (not _integer(width) or not _integer(height) or
                not 1 <= width <= 8192 or not 1 <= height <= 8192 or
                not _integer(internal_format) or not internal_format > 0):
            raise EvidenceError("an observation texture level has an invalid extent or format")
        return width, height, internal_format
    owners = [owner for owner in manifest.get("targets", [])
              if isinstance(owner, dict) and owner.get("color_texture") == texture.get("id")]
    if len(owners) != 1 or level != 0:
        raise EvidenceError("an observation texture has no defined level extent")
    target_index = manifest["targets"].index(owners[0])
    width, height, internal_format = _workload_target(manifest, target_index)
    return width, height, internal_format


def _observation_extent(manifest: dict, record: dict) -> tuple[int, int, int]:
    """The one canonical target-or-texture observation identity and extent."""
    if not isinstance(record, dict):
        raise EvidenceError("an observation is not an object")
    has_texture, has_level = "texture" in record, "level" in record
    if has_texture != has_level:
        raise EvidenceError("a texture observation must identify both texture and level")
    if has_texture and "target" in record:
        raise EvidenceError("an observation cannot identify both target and texture")
    if has_texture:
        return _workload_texture_level(manifest, record.get("texture"),
                                       record.get("level"))
    if "target" not in record:
        raise EvidenceError("an observation identifies no destination")
    return _workload_target(manifest, record.get("target"))


def _admit_observation_frame(frame: dict, record: dict, *, payload: bytes,
                             width: int, height: int, layout: str, origin: str,
                             digest: str, internal_format: int,
                             workload_sha256: str, prefix_sha256: str) -> None:
    """Populate the common metadata for every retained selected observation."""
    if "texture" in record:
        destination = {"texture": record["texture"], "level": record["level"]}
    else:
        destination = {"target": record["target"]}
    frame.update(operation=record["operation"], **destination,
                 width=width, height=height, layout=layout, origin=origin,
                 sha256=digest, format=internal_format, bytes=payload,
                 input_sha256=workload_sha256, workload_sha256=workload_sha256,
                 prefix_sha256=prefix_sha256)


ADMITTED_CLEAR_SAMPLES = (1, 4)


def _clear_effect_witness_detail(workload: dict, operation_index: int,
                                 target_index: int) -> tuple[dict | None, str | None]:
    """Build a full-color _GfxClear witness or explain why it is inadmissible."""
    operations = workload.get("operations") or []
    targets = workload.get("targets") or []
    if not (0 <= operation_index < len(operations) and
            0 <= target_index < len(targets)):
        return None, "missing_operation_or_target"
    operation, target = operations[operation_index], targets[target_index]
    if operation.get("kind") != "clear":
        return None, "non_clear_operation"
    if operation.get("target") != target.get("id"):
        return None, "target_mismatch"
    samples = target.get("samples")
    if not _integer(samples) or samples not in ADMITTED_CLEAR_SAMPLES:
        return None, f"unsupported_sample_count:{samples!r}"
    if (_effective_clear_aspects(target, operation) & 1) == 0:
        return None, "color_not_fully_cleared"
    state = operation.get("state") or {}
    scissor = state.get("scissor") or {}
    mask = operation.get("mask")
    color_mask = state.get("color_mask")
    color_bits = target.get("color_bits")
    color = operation.get("color")
    if (not isinstance(color_mask, list) or len(color_mask) != 4 or
            not isinstance(color_bits, list) or len(color_bits) != 4 or
            not all(type(item) is int for item in color_mask) or
            not all(type(item) is int for item in color_bits) or
            not isinstance(color, list) or len(color) != 4 or
            not all(isinstance(item, (int, float)) and not isinstance(item, bool)
                    for item in color)):
        return None, "malformed_clear_state"
    affected = [index for index in range(4) if color_bits[index] > 0]
    if not affected:
        return None, "color_not_fully_cleared"
    gl_state = state.get("gl_state") if isinstance(state.get("gl_state"), dict) else {}
    return {
        "format": "eu4-clear-witness/v1",
        "operation": "full-color-clear",
        "target": {
            "role": "drawable" if target.get("drawable") else "render-target",
            "width": target.get("width"), "height": target.get("height"),
            "internal_format": target.get("internal_format"),
            "samples": samples, "srgb": bool(target.get("srgb")),
            "depth_bits": target.get("depth_bits"),
            "stencil_bits": target.get("stencil_bits"),
            "color_bits": list(color_bits)},
        "affected_channels": [("red", "green", "blue", "alpha")[index]
                              for index in affected],
        "color": [color[index] for index in affected],
        "color_mask": [color_mask[index] for index in affected],
        "mask": mask,
        "depth": operation.get("depth") if mask & 0x100 else None,
        "stencil": operation.get("stencil") if mask & 0x400 else None,
        "scissor": {"enabled": bool(scissor.get("enabled")),
                    **({"box": scissor.get("box")}
                       if scissor.get("enabled") else {})},
        "framebuffer_srgb": bool(gl_state.get("framebuffer_srgb", False)),
    }, None


def _apply_clear_witness(frame: dict, witness: dict | None, rejection: str | None,
                         caller: object, invocation: object) -> None:
    if rejection is None and witness is not None:
        frame.update(kind="clear",
                     anchor={"entry": "_GfxClear",
                             "caller": f"0x{caller:x}",
                             "invocation": invocation},
                     clear_witness=witness)
    else:
        frame["clear_witness_rejection"] = rejection


def _verify_target_continuity(target: dict, before: dict, problems: list[str]) -> None:
    for field in ("width", "height"):
        if target[field] != before[field]:
            problems.append(f"the target {field} disagrees with the attachment")
    expected_samples = max(before["samples"], 1) if _integer(before.get("samples")) else -1
    expected_depth = before.get("depth_bits", 0)
    expected_stencil = before.get("stencil_bits", 0)
    expected_drawable = before.get("draw_framebuffer") == 0
    needs_precision = (expected_drawable or target.get("drawable", False) or
                       target["internal_format"] != 0x8058 or target["samples"] > 1 or
                       target["depth_bits"] > 0 or target["stencil_bits"] > 0 or "color_bits" in before)
    if (target["internal_format"] != before["format"] or
            target["samples"] != expected_samples or
            target["depth_bits"] != expected_depth or
            target["stencil_bits"] != expected_stencil or
            (target["depth_bits"] > 0 and before.get("depth_type") != 0x8D41) or
            (target["stencil_bits"] > 0 and before.get("stencil_type") != 0x8D41) or
            bool(target.get("drawable", False)) != expected_drawable or
            (needs_precision and target.get("color_bits") != before.get("color_bits"))):
        problems.append("the target format, samples or attachments disagree with continuity")


def _semantic_mutable_buffers(workload: dict, through_operation: int) -> set[str]:
    """Resource identities that name mutable buffer allocations.

    The canonical schema has no separate buffer table: a buffer allocation is
    the resource identity used by typed buffer references (draw attributes and
    index buffers, updates, destruction and recreation). Other resource
    references carry immutable payloads (shader sources, uniforms, texture
    levels, seeds and update data) and may merge by content.
    """
    buffers: set[str] = set()

    def add(value: object) -> None:
        if isinstance(value, str) and value:
            buffers.add(value)

    for operation in (workload.get("operations") or [])[:through_operation + 1]:
        if not isinstance(operation, dict):
            continue
        kind = operation.get("kind")
        if kind == "draw":
            draw = operation.get("draw")
            if isinstance(draw, dict):
                add(draw.get("index_buffer"))
            for attribute in operation.get("attributes") or []:
                if isinstance(attribute, dict):
                    add(attribute.get("buffer"))
        elif kind in ("buffer_update", "buffer_destroy", "buffer_recreate"):
            add(operation.get("buffer"))
    return buffers


def _semantic_raster_state(kind: str, state: object, mask: object) -> object:
    """Effective raster inputs for one operation.

    Backends differ in which inactive capability parameters they serialize.
    Disabled capability parameters cannot affect the result and are removed;
    parameters of enabled capabilities and the clear's actual inputs remain.
    """
    if not isinstance(state, dict):
        return state
    clear = kind == "clear"
    depth = state.get("depth") if isinstance(state.get("depth"), dict) else {}
    stencil = state.get("stencil") if isinstance(state.get("stencil"), dict) else {}
    cull = state.get("cull") if isinstance(state.get("cull"), dict) else {}
    blend = state.get("blend") if isinstance(state.get("blend"), dict) else {}
    scissor = state.get("scissor") if isinstance(state.get("scissor"), dict) else {}
    gl_state = state.get("gl_state") if isinstance(state.get("gl_state"), dict) else {}
    result: dict = {}
    if clear:
        result["scissor"] = {"enabled": bool(scissor.get("enabled"))}
        if scissor.get("enabled"):
            result["scissor"]["box"] = scissor.get("box")
        if isinstance(mask, int) and mask & 0x4000:
            result["color_mask"] = state.get("color_mask")
            for key in ("dither", "framebuffer_srgb"):
                if key in gl_state:
                    result[key] = gl_state[key]
        if isinstance(mask, int) and mask & 0x100:
            if "write" in depth:
                result["depth_write"] = depth["write"]
        if isinstance(mask, int) and mask & 0x400:
            gl_stencil = gl_state.get("stencil")
            if isinstance(gl_stencil, dict) and "write_mask" in gl_stencil:
                result["stencil_write_mask"] = gl_stencil["write_mask"]
        return result
    result["blend"] = {"enabled": bool(blend.get("enabled"))}
    if blend.get("enabled"):
        result["blend"].update({key: blend[key] for key in (
            "src_rgb", "dst_rgb", "src_alpha", "dst_alpha", "eq_rgb", "eq_alpha")
            if key in blend})
    result["color_mask"] = state.get("color_mask")
    result["depth"] = {"test": bool(depth.get("test")),
                       "write": depth.get("write")}
    if depth.get("test") and "func" in depth:
        result["depth"]["func"] = depth["func"]
    result["stencil"] = {"test": bool(stencil.get("test"))}
    result["cull"] = {"enabled": bool(cull.get("enabled"))}
    result["scissor"] = {"enabled": bool(scissor.get("enabled"))}
    if scissor.get("enabled"):
        result["scissor"]["box"] = scissor.get("box")
    result["viewport"] = state.get("viewport")
    normalized_gl: dict = {}
    if "depth" in gl_state:
        normalized_gl["depth"] = gl_state["depth"]
    if stencil.get("test") and "stencil" in gl_state:
        normalized_gl["stencil"] = gl_state["stencil"]
    if cull.get("enabled") and "cull" in gl_state:
        normalized_gl["cull"] = gl_state["cull"]
    if "polygon" in gl_state:
        polygon = dict(gl_state["polygon"])
        if not polygon.get("offset_fill"):
            polygon.pop("offset_factor", None)
            polygon.pop("offset_units", None)
        normalized_gl["polygon"] = polygon
    for key in ("alpha_test", "logic_op"):
        if key in gl_state:
            capability = dict(gl_state[key])
            if not capability.get("enabled"):
                capability = {"enabled": False}
            normalized_gl[key] = capability
    for key in ("dither", "multisample", "framebuffer_srgb"):
        if key in gl_state:
            normalized_gl[key] = gl_state[key]
    if normalized_gl:
        result["gl_state"] = normalized_gl
    return result


def _semantic_prefix_sha256(workload: dict, through_operation: int) -> str | None:
    """Digest the causal rendering operations and their semantic resources.

    Serialization identities (resource names, program variants, translation
    metadata) are backend-local and are normalized here. The ordered operation
    prefix, resource descriptors and payloads remain semantic inputs.
    """
    operations = workload.get("operations")
    if (not isinstance(operations, list) or type(through_operation) is not int or
            not 0 <= through_operation < len(operations)):
        return None
    tables = {
        "resource": {row["id"]: row for row in workload.get("resources", [])},
        "program": {row["id"]: row for row in workload.get("programs", [])},
        "target": {row["id"]: row for row in workload.get("targets", [])},
        "texture": {row["id"]: row for row in workload.get("textures", [])},
    }
    id_kind = {identifier: kind for kind, rows in tables.items()
               for identifier in rows}
    mutable_buffers = _semantic_mutable_buffers(workload, through_operation)
    depth_used = stencil_used = False
    for operation in operations[:through_operation + 1]:
        mask = operation.get("mask", 0)
        if isinstance(mask, int):
            depth_used = depth_used or bool(mask & 0x100)
            stencil_used = stencil_used or bool(mask & 0x400)
        if operation.get("kind") != "draw":
            continue
        state = operation.get("state")
        if isinstance(state, dict):
            depth = state.get("depth")
            stencil = state.get("stencil")
            depth_used = depth_used or (isinstance(depth, dict) and bool(
                depth.get("test") or depth.get("write")))
            stencil_used = stencil_used or (isinstance(stencil, dict) and bool(
                stencil.get("test") or stencil.get("write")))
    handles: dict[tuple[str, str], str] = {}
    definitions: dict[str, object] = {}
    occurrences: dict[str, int] = {}

    def normalize(value, table_kind: str | None = None):
        if isinstance(value, dict):
            operation_kind = value.get("kind") if table_kind is None else None
            result = {}
            for key in sorted(value):
                if key == "id":
                    continue
                if table_kind == "resource" and key == "blob":
                    continue
                if table_kind == "program" and key == "translation":
                    continue
                if table_kind == "target" and (
                        (not depth_used and key in ("depth_bits", "depth_name", "depth_format")) or
                        (not stencil_used and key in ("stencil_bits", "stencil_name", "stencil_format"))):
                    continue
                if key == "state" and operation_kind in ("clear", "draw"):
                    result[key] = normalize(_semantic_raster_state(
                        operation_kind, value[key], value.get("mask")))
                    continue
                if operation_kind == "clear":
                    mask = value.get("mask")
                    if isinstance(mask, int) and (
                            (key in ("color", "depth", "stencil") and not (
                                (key == "color" and mask & 0x4000) or
                                (key == "depth" and mask & 0x100) or
                                (key == "stencil" and mask & 0x400)))):
                        continue
                result[key] = normalize(value[key])
            return result
        if isinstance(value, list):
            return [normalize(item) for item in value]
        if isinstance(value, str) and value in id_kind:
            return reference(id_kind[value], value)
        return value

    def reference(kind: str, identifier: str) -> str:
        cached = handles.get((kind, identifier))
        if cached is not None:
            return cached
        definition = normalize(tables[kind].get(identifier), kind)
        key = kind + ":" + sha256_bytes(
            json.dumps(definition, sort_keys=True, separators=(",", ":")).encode())
        mutable = kind == "resource" and identifier in mutable_buffers
        if kind in ("program", "resource") and not mutable:
            handle = key
        else:
            occurrence = occurrences.get(key, 0)
            occurrences[key] = occurrence + 1
            handle = f"{key}:{occurrence}"
        handles[(kind, identifier)] = handle
        definitions.setdefault(handle, definition)
        return handle

    prefix = [normalize(operation) for operation in operations[:through_operation + 1]]
    output = workload.get("output")
    document = {
        "format": "eu4-semantic-prefix/v1",
        "operations": prefix,
        "definitions": definitions,
        "output": reference("target", output) if output in tables["target"] else output,
    }
    return sha256_bytes(json.dumps(document, sort_keys=True,
                                  separators=(",", ":")).encode())


def _verify_copy_destination_witness(witness: object, *, context: object,
                                     native_name: object, level: int,
                                     width: int, height: int,
                                     internal_format: int) -> None:
    """Bind every destination continuity field to the selected texture level."""
    if not isinstance(witness, dict):
        raise EvidenceError("the copy transfer lacks its destination continuity witness")
    expected = {"attachment_type": 0x1702, "attachment_level": level,
                "attachment_name": native_name, "width": width, "height": height,
                "format": internal_format, "samples": 0, "context": context}
    for key, value in expected.items():
        observed = witness.get(key)
        if type(observed) is not type(value) or observed != value:
            raise EvidenceError(
                "the copy transfer destination continuity disagrees with its selected texture level")


def _admit_clear_boundary(boundary, kind, seen):
    """Validate one clear-boundary witness and per-caller invocation order."""
    caller = _address(boundary.get("caller")) if isinstance(boundary, dict) else None
    if (kind != "clear" or not isinstance(boundary, dict) or
            set(boundary) != {"entry", "implementation", "caller", "invocation"} or
            boundary.get("entry") != "_GfxClear" or
            boundary.get("implementation") not in ("original", "reconstructed") or
            caller is None or not _integer(boundary.get("invocation")) or
            not 1 <= boundary["invocation"] <= 1000000 or
            boundary["invocation"] <= seen.get(caller, 0)):
        raise EvidenceError("the clear boundary witness is malformed")
    seen[caller] = boundary["invocation"]


def _admit_immediate_lines(event: dict, op: dict, program: dict, resources: dict) -> str:
    witness = event.get("immediate_lines")
    draw = op["draw"]
    count = draw["count"]
    buffers = event.get("buffers")
    uniforms = op["uniforms"]
    if (not isinstance(witness, dict) or not _integer(count) or not 0 < count <= 4096 or
            count % 2 or draw["mode"] != 1 or draw["indexed"] is not False or draw["first"] != 0 or
            draw["base_vertex"] != 0 or draw["instance_count"] != 1 or
            event["operation_end"] != event["first_operation"] + 1 or event["updates"] or
            event["native_program"] != 0 or not isinstance(buffers, list) or len(buffers) != 1 or
            event["native_buffers"] or event["native_textures"] or event["textures"] or
            op["texture_bindings"] or op["samplers"] or len(uniforms) != 1):
        raise EvidenceError("the immediate-line witness disagrees with the draw")
    common = dict(buffer=buffers[0], enabled=True, gl_type=0x1406, stride=24,
                  normalized=False, integer=False, divisor=0)
    if op["attributes"] != [
            dict(common, name="LinePosition", location=0, components=2, offset=0),
            dict(common, name="LineColor", location=1, components=4, offset=8)]:
        raise EvidenceError("the immediate-line vertex layout disagrees with the witness")
    uniform = uniforms[0]
    if uniform != dict(name="LineProjection[0]", type="float", rows=4, columns=1,
                       elements=4, buffer=uniform["buffer"]):
        raise EvidenceError("the immediate-line projection layout disagrees with the witness")
    vertices = resources[buffers[0]]
    projection = resources[uniform["buffer"]]
    if not _integer(witness.get("count")) or vertices["bytes"] != count * 24 or \
            projection["bytes"] != 64 or witness != dict(
                count=count, vertices_sha256=vertices["sha256"],
                projection_sha256=projection["sha256"],
                vertex_sha256=resources[program["vertex"]["source"]]["sha256"],
                fragment_sha256=resources[program["fragment"]["source"]]["sha256"]):
        raise EvidenceError("the immediate-line data disagrees with the witness")
    return buffers[0]


def _verify_workload(directory: Path, request: dict, observation: dict,
                     problems: list[str], *, prefix: bool = False,
                     frame: dict | None = None) -> None:
    files, workload, images = _capture_members(directory, observation)
    list(_resource_members(directory, workload, files, read=False))
    with TemporaryDirectory(prefix="eu4-capture-admission-") as output:
        status = replay("gl", directory, Path(output), timeout=30, capture_admission=True)
    if not status["ok"]:
        problems.append("native capture admission failed: " +
                        str(status.get("reason") or status.get("stderr") or status["exit_code"]))
        return
    selection = request["selection"]
    ops = workload["operations"]
    targets = {row["id"]: (i, row) for i, row in enumerate(workload["targets"])}
    frame_request = (len(_present_indices(selection)) if _workload_requested(selection)
                     else selection.get("frames", 0))
    expected_images = []
    drawable = None
    needs_clear = False
    relations = _relations(workload)
    resources = {row["id"]: row for row in workload["resources"]}
    mutated_buffers = {identity for identity, mutations in relations["writes"].items()
                       if any(row["kind"].startswith("buffer_") for row in mutations)}
    immediate_buffers = set()
    programs = {row["id"]: row for row in workload["programs"]}
    selected_operations = {image.get("operation") for image in images
                           if isinstance(image, dict)}
    used = set(relations["consumers"])
    used.update(program[stage]["source"] for program in programs.values()
                for stage in ("vertex", "fragment"))
    used.update(t["initial_color"]["blob"] for t in workload["targets"]
                if "initial_color" in t)
    if used != resources.keys():
        problems.append("acquired resource declarations differ from consumed resources")

    events = observation.get("submissions")
    if events is None:
        # Frozen single-draw acquisitions used a flat continuity witness.
        verdict = _mapping(observation.get("continuity"), "continuity", problems)
        if verdict.get("established") is not True:
            problems.append("a completed acquisition did not establish continuity")
        events = [dict(observation, sequence=0, first_operation=0, operation_end=1,
                       forwarded=True)]
    else:
        bounded = {"duration_ms": selection.get("duration_ms", 30000),
                   "operation_count": selection.get(
                       "max_operations",
                       4096 if frame_request else max(4096, selection.get("submissions", 1))),
                   "retained_bytes": selection.get("max_bytes", 256 * 2**20)}
        for key, maximum in bounded.items():
            value = observation.get(key)
            if not _integer(value) or not 0 <= value <= maximum:
                problems.append(f"the acquisition exceeds or omits {key}")
        retained = sum(row["bytes"] for row in files.values()) + sum(
            row["bytes"] for row in workload["resources"])
        if observation.get("retained_bytes") != retained:
            problems.append("retained byte count disagrees with the artifacts")
        if observation.get("operation_count") != len(ops) or (not prefix and (
                observation.get("stop") != ("frame_count" if frame_request else "submission_count")
                or observation.get("requested_boundary_reached") is not True)):
            problems.append("the operation count or stopping boundary disagrees")
        for field in ("pid", "thread"):
            if not _integer(observation.get(field)) or observation[field] <= 0:
                problems.append(f"invalid acquisition {field}")
    expected = selection.get("submissions", 1)
    if not isinstance(events, list) or not events or \
            not _integer(observation.get("submission_count")) or \
            observation["submission_count"] != len(events) or \
            (not frame_request and (len(events) > expected or (not prefix and len(events) != expected))):
        raise EvidenceError("the submission sequence does not satisfy the requested boundary")

    lifecycle = {}
    edge = 0
    for row in observation.get("lifecycle", []):
        position = row["before_submission"]
        if not _integer(position) or not edge <= position < len(events) or \
                row["kind"] not in ("buffer", "texture", "renderbuffer") or \
                row["action"] not in ("storage", "content", "opaque", "delete") or \
                not _integer(row["name"]) or row["name"] <= 0 or not _integer(row["generation"]):
            raise EvidenceError("the resource lifecycle witness is malformed")
        lifecycle.setdefault(position, []).append(row)
        edge = position
    generations, allocations, inverse, uploads = {}, {}, {}, set()
    opaque_textures, established_textures, gpu_written_textures = set(), set(), set()
    target_attachments, rb_owners = {}, {}

    def allocation(kind, identity, witness):
        if not isinstance(witness, str) or not re.fullmatch(rf"{kind}/[1-9][0-9]*/[0-9]+", witness):
            raise EvidenceError("malformed native allocation witness")
        key, generation = witness.rsplit("/", 1)
        if generations.get(key, 0) != int(generation) or \
                allocations.setdefault((kind, identity), witness) != witness or \
                inverse.setdefault(witness, identity) != identity:
            raise EvidenceError("a resource has conflicting native allocation witnesses")
        return key

    target_allocations = set()
    offset = 0
    context = None
    clear_invocations = {}
    modern = "submissions" in observation

    def rb_alloc(cont: dict, aspect: str) -> str | None:
        name = cont.get(f"{aspect}_name", 0)
        if cont["draw_framebuffer"] != 0 and cont.get(f"{aspect}_type") == 0x8D41 and _integer(name) and name > 0:
            key = f"renderbuffer/{name}"
            return f"{key}/{generations.get(key, 0)}"
        return None

    def attachment_sig(cont: dict) -> tuple:
        drawable_fbo = cont["draw_framebuffer"] == 0
        if drawable_fbo:
            color = ("drawable", 0, 0)
        else:
            kind = "texture" if cont["attachment_type"] == 0x1702 else "renderbuffer"
            ckey = f'{kind}/{cont["attachment_name"]}'
            color = (f"{ckey}/{generations.get(ckey, 0)}", cont["attachment_type"], cont["attachment_level"])
        aspects = tuple(
            ((f"drawable_{a}" if cont.get(f"{a}_bits", 0) > 0 else "none") if drawable_fbo else (rb_alloc(cont, a) or "none"),
             cont.get(f"{a}_type", 0), cont.get(f"{a}_format", 0), cont.get(f"{a}_bits", 0))
            for a in ("depth", "stencil"))
        return (color, *aspects)

    def check_target_binding(target_id: str, witness_str: str | None, cont: dict,
                             *, is_post_swap_clear: bool = False,
                             clear_establishes_color: bool = False) -> None:
        nonlocal drawable, needs_clear
        target_index, target = targets[target_id]
        if cont["draw_framebuffer"] == 0:
            if needs_clear:
                if not is_post_swap_clear or not clear_establishes_color:
                    raise EvidenceError("post-swap drawable contents require a full color clear")
                needs_clear = False
            if drawable is not None and drawable[0] != target_index:
                raise EvidenceError("the canonical drawable target changed")
            drawable = (target_index, cont)
            if modern and witness_str != "drawable":
                raise EvidenceError("contradictory drawable witness")
        elif modern:
            if cont["attachment_type"] == 0x1702:
                if allocation("texture", target["color_texture"], witness_str) != f'texture/{cont["attachment_name"]}':
                    raise EvidenceError("canonical target disagrees with native attachment")
                target_allocations.add(witness_str)
                established_textures.add(witness_str)
                gpu_written_textures.add(witness_str)
            elif cont["attachment_type"] == 0x8D41:
                if allocation("renderbuffer", target_id, witness_str) != f'renderbuffer/{cont["attachment_name"]}':
                    raise EvidenceError("canonical target disagrees with native attachment")
                target_allocations.add(witness_str)
            else:
                raise EvidenceError("unsupported native target attachment type")
        for aspect in ("depth", "stencil"):
            alloc = rb_alloc(cont, aspect)
            if alloc is not None:
                if rb_owners.setdefault(alloc, target_id) != target_id:
                    raise EvidenceError(f"unsupported shared {aspect} attachment")
                target_allocations.add(alloc)
        sig = attachment_sig(cont)
        if target_attachments.setdefault(target_id, sig) != sig:
            raise EvidenceError("target native attachment identity changed across submissions")

    for sequence, event in enumerate(events):
        end = event["operation_end"]
        if not all(_integer(event[k]) for k in ("sequence", "first_operation", "operation_end")) or \
                event["sequence"] != sequence or event["first_operation"] != offset or \
                event["forwarded"] is not True or \
                event.get("thread") != observation.get("thread"):
            raise EvidenceError("the submission sequence has broken operation or thread continuity")
        refusal = prefix and offset == len(ops) and end == offset and event.get("reason")
        for row in lifecycle.get(sequence, ()):
            key = f'{row["kind"]}/{row["name"]}'
            previous = generations.get(key, 0)
            if not refusal and row["action"] != "delete" and f"{key}/{previous}" in target_allocations:
                raise EvidenceError("unrepresented mutation of an established target allocation")
            generation = previous + (row["action"] in ("storage", "delete"))
            if row["generation"] != generation:
                raise EvidenceError("unwitnessed resource generation transition")
            generations[key] = generation
            if row["action"] in ("storage", "delete"):
                uploads.discard(key)
                opaque_textures.discard(key)
            elif row["kind"] == "texture" and row["action"] == "content":
                uploads.add(key)
            elif row["kind"] == "texture" and row["action"] == "opaque":
                opaque_textures.add(key)
        if refusal:
            break
        if not offset < end <= len(ops):
            raise EvidenceError("the submission sequence has broken operation continuity")
        start_selection = selection if sequence == 0 else {}
        before = event["before"]
        op = ops[end - 1]
        if op["kind"] == "frame":
            _verify_surface_witness(event, before, problems)
            selected_frame = event.get("selected", True)
            if not frame_request or end != offset + 1 or drawable is None or \
                    event.get("kind") != "NSOpenGLContext.flushBuffer" or \
                    event.get("side") != "before_swap" or \
                    any(before.get(key) != drawable[1][key] for key in CONTINUITY_FIELDS) or \
                    before.get("color_bits") != drawable[1].get("color_bits") or \
                    target_attachments.get(workload["targets"][drawable[0]]["id"]) != attachment_sig(before):
                raise EvidenceError("the presentation witness has broken continuity")
            if selected_frame:
                if needs_clear or event.get("frame") != len(expected_images) or not event.get("image"):
                    raise EvidenceError("the selected presentation witness has broken continuity")
                expected_images.append((end - 2, drawable[0], event.get("image")))
            elif not _workload_requested(selection):
                raise EvidenceError("an unselected presentation is outside a workload capture")
            elif event.get("image") is not None or event.get("frame") != len(expected_images):
                raise EvidenceError("an unselected presentation retained a selected image witness")
            needs_clear, offset = True, end
            continue
        _verify_continuity(event, start_selection, problems)
        _verify_surface_witness(event, before, problems)
        context = before["context"] if context is None else context
        if before["context"] != context:
            problems.append("submission context disagrees with the transaction")
        event_kind = event.get("kind")
        if event_kind in ("glCopyTexSubImage2D", *BLIT_KINDS):
            if op["kind"] != "transfer" or end != offset + 1:
                raise EvidenceError("canonical transfer disagrees with the native submission")
            if not isinstance(event.get("native"), dict):
                raise EvidenceError("transfer submission lacks native witness")
            native = event["native"]
            src_index, src_target = targets[op["source_target"]]
            _verify_target_continuity(src_target, before, problems)
            check_target_binding(op["source_target"], event.get("native_source_target"), before)
            if event.get("source_target") != op["source_target"] or event.get("updates", []) != []:
                raise EvidenceError("transfer source or updates disagree with native witness")
            if event_kind == "glCopyTexSubImage2D":
                sx, sy, sw, sh = native["source_region"]
                dx, dy = native["destination_offset"]
                dst_texture_id = op.get("destination_texture")
                destination_level = op.get("destination_level")
                texture_indices = [
                    index for index, item in enumerate(workload["textures"])
                    if isinstance(item, dict) and item.get("id") == dst_texture_id]
                if (not isinstance(dst_texture_id, str) or
                        "destination_target" in op or
                        len(texture_indices) != 1 or
                        dst_texture_id != event.get("destination_texture") or
                        not _integer(destination_level) or destination_level < 0 or
                        destination_level != native["level"] or
                        op["src_rect"] != [sx, sy, sx + sw, sy + sh] or
                        op["dst_rect"] != [dx, dy, dx + sw, dy + sh] or
                        op["mask"] != 0x4000 or op["filter"] != 0x2600 or
                        native.get("texture_target") != 0x0DE1 or
                        native.get("read_framebuffer") != before["read_framebuffer"]):
                    raise EvidenceError("copy transfer witness disagrees with canonical operation")
                dst_width, dst_height, dst_format = _workload_texture_level(
                    workload, texture_indices[0], destination_level)
                _verify_copy_destination_witness(
                    event.get("dst_before"), context=before["context"],
                    native_name=native["destination_texture"], level=destination_level,
                    width=dst_width, height=dst_height, internal_format=dst_format)
                if "dst_after" in event:
                    _verify_copy_destination_witness(
                        event.get("dst_after"), context=before["context"],
                        native_name=native["destination_texture"], level=destination_level,
                        width=dst_width, height=dst_height, internal_format=dst_format)
                elif end - 1 in selected_operations:
                    raise EvidenceError("copy transfer lacks its destination continuity observation")
                dst_witness = event.get("native_destination_texture")
                dst_key = allocation("texture", op["destination_texture"], dst_witness)
                if dst_key != f'texture/{native["destination_texture"]}':
                    raise EvidenceError("copy transfer destination texture witness disagrees")
                if dst_witness in established_textures:
                    if dst_key in opaque_textures:
                        raise EvidenceError("unrepresented opaque texture mutation")
                    if dst_key in uploads:
                        raise EvidenceError("unrepresented CPU texture update before copy transfer")
                else:
                    opaque_textures.discard(dst_key)
                    established_textures.add(dst_witness)
                uploads.discard(dst_key)
                gpu_written_textures.add(dst_witness)
            else:
                dst_before = event["dst_before"]
                dst_index, dst_target = targets[op["destination_target"]]
                _verify_target_continuity(dst_target, dst_before, problems)
                if (op.get("destination_target") != event.get("destination_target") or
                        "destination_texture" in op or
                        op["src_rect"] != native["source_region"] or
                        op["dst_rect"] != native["destination_region"] or
                        op["mask"] != native["mask"] or
                        op["filter"] != native["filter"] or
                        native.get("read_framebuffer") != before["read_framebuffer"] or
                        native.get("draw_framebuffer") != dst_before["draw_framebuffer"]):
                    raise EvidenceError("blit transfer witness disagrees with canonical operation")
                full_blit = bool(
                    (op["mask"] & 0x4000) and
                    not (op.get("scissor", {}).get("enabled") and not _scissor_covers(
                        op["scissor"]["box"], dst_target["width"], dst_target["height"])) and
                    min(op["dst_rect"][0], op["dst_rect"][2]) <= 0 and
                    min(op["dst_rect"][1], op["dst_rect"][3]) <= 0 and
                    max(op["dst_rect"][0], op["dst_rect"][2]) >= dst_target["width"] and
                    max(op["dst_rect"][1], op["dst_rect"][3]) >= dst_target["height"])
                check_target_binding(op["destination_target"],
                                     event.get("native_destination_target"), dst_before,
                                     is_post_swap_clear=True,
                                     clear_establishes_color=full_blit)
            offset = end
            continue
        if modern and event_kind not in ("glClear", "glDrawArrays", "glDrawElements",
                                         "glDrawElementsBaseVertex", "glEnd"):
            raise EvidenceError(f"unsupported native submission {event_kind!r}")
        target_index, target = targets[op["target"]]
        kind = "clear" if event_kind == "glClear" else "draw"
        boundary = event.get("clear_boundary")
        if boundary is not None:
            _admit_clear_boundary(boundary, kind, clear_invocations)
        clear_full_color = (kind == "clear" and (_effective_clear_aspects(target, op) & 1) != 0)
        check_target_binding(op["target"], event.get("native_target"), before,
                             is_post_swap_clear=(kind == "clear"),
                             clear_establishes_color=clear_full_color)
        if op["kind"] != kind or any(row["kind"] not in ("buffer_update", "texture_update")
                                    for row in ops[offset:end - 1]):
            raise EvidenceError("canonical operations disagree with the native submission")
        if modern and (event["target"] != op["target"] or event["updates"] != ops[offset:end - 1] or
                       event.get("program") != op.get("program")):
            raise EvidenceError("canonical updates, target or program disagree with the native witness")
        offset = end
        _verify_target_continuity(target, before, problems)
        if sequence == 0 and not frame_request and (kind == "clear") != bool(selection.get("start_clear")):
            problems.append("the observed start does not satisfy the request")
        if kind == "clear":
            if modern and op["mask"] != event["mask"]:
                raise EvidenceError("clear mask disagrees with the native submission")
            continue
        if event_kind == "glEnd":
            identity = _admit_immediate_lines(
                event, op, programs[op["program"]], resources)
            if identity in immediate_buffers:
                raise EvidenceError("an immediate-line buffer is shared across submissions")
            if identity in mutated_buffers or any(
                    name == identity for _, name in allocations):
                raise EvidenceError(
                    "an immediate-line buffer aliases a native or modified buffer")
            immediate_buffers.add(identity)
            continue
        if modern:
            updated = {u.get("buffer", u.get("texture")) for u in event["updates"]}
            buffers = {identity for identity, role, _ in relations["references"][end - 1]
                       if role in ("attribute", "index-buffer")}
            for kind, consumed in (("buffer", buffers),
                                   ("texture", {b["texture"] for b in op["texture_bindings"]})):
                identities, native = event[kind + "s"], event["native_" + kind + "s"]
                if set(identities) != consumed or len(set(identities)) != len(identities):
                    raise EvidenceError("native allocations do not match canonical resources")
                for identity, witness in zip(identities, native, strict=True):
                    key = allocation(kind, identity, witness)
                    if kind == "texture":
                        if witness in established_textures:
                            if key in opaque_textures:
                                raise EvidenceError("unrepresented opaque texture mutation")
                            if key in uploads and witness in gpu_written_textures:
                                raise EvidenceError("CPU texture update after GPU transfer is unrepresented")
                        else:
                            opaque_textures.discard(key)
                            established_textures.add(witness)
                        if identity in updated:
                            if witness in gpu_written_textures:
                                raise EvidenceError("CPU texture update after GPU transfer is unrepresented")
                            if key not in uploads:
                                raise EvidenceError("texture update lacks witnessed CPU upload")
                        uploads.discard(key)
            if updated - set(event["buffers"] + event["textures"]):
                raise EvidenceError("inferred update affects an unconsumed allocation")
        attributes, uniforms, samplers = (op[k] for k in ("attributes", "uniforms", "samplers"))
        for field, count in (("active_attributes", len(attributes)),
                             ("active_uniforms", len(uniforms) + len(samplers))):
            if not _integer(event.get(field)) or event[field] != count:
                problems.append(f"{field} disagrees with acquired descriptors")
        bindings = {item["unit"]: item["texture"] for item in op["texture_bindings"]}
        if bindings.keys() != {item["unit"] for item in samplers}:
            problems.append("captured texture bindings and sampler units disagree")
        elif modern:
            interface = event["interface"]
            program = programs[op["program"]]
            if not _integer(interface["native_program"]) or interface["native_program"] <= 0 or \
                    interface["native_program"] != event["native_program"] or any(
                        interface[f"{stage}_sha256"] != resources[program[stage]["source"]]["sha256"]
                        for stage in ("vertex", "fragment")):
                problems.append("the shader identities disagree with the native interface")
            float_types = (0x1406, 0x8B50, 0x8B51, 0x8B52)
            expected = {u["name"]: (float_types[u["rows"] - 1], u["elements"]) for u in uniforms}
            sampler_types = {0x0DE1: 0x8B5E, 0x8513: 0x8B60}
            units = {s["name"]: s["unit"] for s in samplers}
            expected.update({name: (sampler_types[relations["textures"][bindings[unit]]["target"]], 1)
                             for name, unit in units.items()})
            active = interface["uniforms"]
            if len(active) != len(expected) or any(
                    expected.pop(u["name"], None) != (u["type"], u["extent"]) or
                    len(u["locations"]) != u["extent"] or
                    any(not _integer(location) or location < 0 for location in u["locations"]) or
                    (u["name"] in units and (not _integer(u.get("unit")) or u["unit"] != units[u["name"]]))
                    for u in active):
                problems.append("the active uniform interface disagrees with acquired descriptors")
        for field in ("mode", "first", "count"):
            if field in start_selection and op["draw"][field] != start_selection[field]:
                problems.append(f"the observed {field} does not satisfy the request")
    if any(name in immediate_buffers for _, name in allocations):
        raise EvidenceError("an immediate-line buffer aliases a native buffer")
    if offset != len(ops):
        problems.append("the workload has operations outside the witnessed sequence")
    if not prefix and frame_request:
        start = _frame_start(selection)
        if len(expected_images) != frame_request or ops[-1]["kind"] != "frame" or \
                observation.get("start") != start:
            problems.append("the presentation boundaries disagree with the request")
    elif not prefix:
        last = ops[-1]
        if last.get("kind") == "transfer" and last.get("destination_texture"):
            texture_index = next(index for index, item in enumerate(workload["textures"])
                                 if item["id"] == last["destination_texture"])
            expected_images.append((offset - 1, ("texture", texture_index,
                                    last["destination_level"]), f"observed-{offset - 1}-post.bgra"))
        else:
            last_target = last.get("target") or last.get("destination_target") or workload["output"]
            expected_images.append((offset - 1, targets[last_target][0],
                                    f"observed-{offset - 1}-post.bgra"))
    def image_identity(image):
        if "texture" in image:
            return (image["operation"], ("texture", image["texture"], image["level"]), image["file"])
        return (image["operation"], image["target"], image["file"])
    if [image_identity(image) for image in images] != expected_images:
        problems.append("the observation has the wrong operation or target association or image identity")
    if frame is not None:
        matches = [image for image in images if image["file"] == frame["file"]]
        if len(matches) == 1:
            image = matches[0]
            width, height, internal_format = _observation_extent(workload, image)
            payload = verified_file(directory, image["file"], width * height * 4,
                                    image["sha256"])
            _admit_observation_frame(
                frame, image, payload=payload, width=width, height=height,
                layout=image["layout"], origin=image["origin"],
                digest=image["sha256"], internal_format=internal_format,
                workload_sha256=files["workload.json"]["sha256"],
                prefix_sha256=_semantic_prefix_sha256(workload, image["operation"]))
            if ("target" in image and not frame_request and
                    selection.get("start_clear") and
                    selection.get("submissions", 1) == 1):
                target_index = image["target"]
                witness, rejection = _clear_effect_witness_detail(
                    workload, image["operation"], target_index)
                event = next((row for row in events
                              if row["operation_end"] == image["operation"] + 1), None)
                boundary = event.get("clear_boundary") if isinstance(event, dict) else None
                caller = selection.get("caller_rva")
                if witness is not None:
                    if not isinstance(boundary, dict):
                        rejection = "missing_clear_boundary"
                    elif not _integer(caller) or _address(boundary.get("caller")) != caller:
                        rejection = "caller_mismatch"
                    elif observation.get("start") != "selected_clear":
                        rejection = "unexpected_start_kind"
                    elif request.get("mode") == "gl-live":
                        try:
                            installed = artifacts.gl_installation(
                                observation.get("gl_installation"), request.get("site"))
                        except ValueError:
                            installed = {}
                        if (boundary.get("implementation") != "reconstructed" or
                                installed.get("clear") != 0x15ea552):
                            rejection = "uninstalled_clear_implementation"
                    elif boundary.get("implementation") != "original":
                        rejection = "unexpected_clear_implementation"
                _apply_clear_witness(
                    frame, witness, rejection, caller,
                    boundary["invocation"] if isinstance(boundary, dict) else None)


FRAME_IMAGE = re.compile(r"frame-[0-9]+-pre\.bgra")
DIRECT_IMAGE = re.compile(r"observed-[0-9]+-post\.bgra")
METAL_IMAGES = ("checkpoint-present.bgra", "checkpoint-present-later.bgra")
METAL_FRAME = re.compile(r"frame-[0-9]+-present\.bgra")


def _verify_metal_frames(directory: Path, report: dict, selection: dict,
                         frame: dict | None) -> list:
    present_count = _bounded("Metal present count", report["present_count"], 1, 2**32 - 1)
    selected = _present_indices(selection)
    expected = [(n, METAL_IMAGES[0] if n == 1 else f"frame-{n}-present.bgra")
                for n in selected or [1]]
    records = report["presented_frames"]
    if not isinstance(records, list) or len(records) != len(expected) or expected[-1][0] > present_count:
        raise EvidenceError("the requested Metal presentations were not retained")
    controls = {"request.json", "metal-live-config.json", "milestone-report.json",
                "launch-receipt.json", "display-restoration.json", *(item[1] for item in expected)}
    if len(_identities(directory, controls)) != len(controls):
        raise EvidenceError("Metal presentation artifacts alias acquisition records")
    retained = 0
    for record, (ordinal, name) in zip(records, expected):
        if (type(record["index"]) is not int or record["index"] != ordinal or record["file"] != name or
                not _digest(record["sha256"]) or
                record["layout"] != "BGRA8" or record["origin"] != "top_left" or
                not _address(record["caller_rva"])):
            raise EvidenceError("Metal frame has an invalid presentation witness")
        width = _bounded("Metal frame width", record["width"], 1, 8192)
        height = _bounded("Metal frame height", record["height"], 1, 8192)
        size = width * height * 4
        retained += size
        if retained > selection.get("max_bytes", 256 * 2**20):
            raise EvidenceError("Metal presentation images exceed the retained byte limit")
        payload = verified_file(directory, name, size, record["sha256"])
        if frame is not None and name == frame["file"]:
            frame.update(record, bytes=payload, format=0x8058, samples=1, kind="frame",
                         anchor={"entry": "_GfxPresent", "caller": record["caller_rva"],
                                 "invocation": ordinal})
    if frame is not None and "bytes" not in frame:
        raise EvidenceError("the selected Metal image is missing")
    return records


def _resolve_anchor(selection: dict) -> dict:
    return {"entry": "_GfxResolve", "caller": hex(selection["caller_rva"]),
            "occurrence": selection["occurrence"], "resource": "destination", "phase": "after"}


def _verify_metal_workload(directory: Path, report: dict, selection: dict, frames: list,
                           *, frame: dict | None = None, direct: bool = False) -> str:
    if report.get("workload_problem") or not _digest(report.get("workload_sha256")):
        problem = report.get("workload_problem", "missing digest")
        hint = " (increase selection.max_bytes, up to 2147483648)" if problem == "byte_limit" else ""
        raise EvidenceError(f"the candidate workload was not retained: {problem}{hint}")
    path = admitted_output_file(directory / "workload.json", directory)
    maximum = selection.get("max_bytes", 256 * 2**20)
    size = _bounded("workload extent", path.stat().st_size, 1, maximum)
    manifest = json.loads(verified_file(directory, path.name, size, report["workload_sha256"]))
    window_limit = selection.get(
        "max_operations", max(4096, selection.get("submissions", 1)) if direct else 4096)
    count_limit = SELECTORS["max_operations"][1] if direct else window_limit
    count = _bounded("Metal workload operation count", report["workload_operations"],
                     1, count_limit)
    operations = manifest["operations"]
    frame_operations = [index for index, operation in enumerate(operations)
                        if operation["kind"] == "frame"]
    if direct:
        expected_submissions = selection.get("submissions", 1)
        record = report.get("direct_observation")
        window = report.get("direct_window")
        if (not _integer(expected_submissions) or not 1 <= expected_submissions <= 100000 or
                len(operations) != count or not operations or
                operations[-1]["kind"] not in ("draw", "clear", "transfer") or
                not isinstance(record, dict) or not isinstance(window, dict) or
                type(window.get("start")) is not int or window["start"] < 0 or
                type(window.get("submissions")) is not int or
                window["submissions"] != expected_submissions or
                _address(window.get("caller_rva")) is None or
                ("caller_rva" in selection and
                 _address(window.get("caller_rva")) != selection["caller_rva"])):
            raise EvidenceError("the candidate direct observation window is malformed")
        records = [record]
    else:
        if (len(operations) != count or not operations or operations[-1]["kind"] != "frame" or
                len(frame_operations) < len(frames)):
            raise EvidenceError("the candidate workload has the wrong presentation or operation scope")
        records = frames
    target = next((target for target in manifest["targets"] if target["id"] == manifest["output"]), None)
    if not target or (not direct and not target.get("drawable")):
        raise EvidenceError("the candidate workload output is not a defined target")
    if not direct and any((frame["width"], frame["height"]) != (target["width"], target["height"])
                          for frame in frames):
        raise EvidenceError("the candidate workload output disagrees with the verified presentations")
    if not direct:
        for frame_record in frames:
            ordinal = frame_record["index"]
            if (not _integer(ordinal) or not 1 <= ordinal <= len(frame_operations) or
                    frame_operations[ordinal - 1] < 1):
                raise EvidenceError("a verified Metal presentation is outside the retained workload")
    observations_path = admitted_output_file(directory / "observations.json", directory)
    observations_bytes = observations_path.read_bytes()
    observations = json.loads(observations_bytes)
    if (not isinstance(observations, dict) or observations.get("format_version") != 1 or
            observations.get("execution") != "reference" or
            observations.get("input_sha256") != report["workload_sha256"] or
            not isinstance(observations.get("observations"), list) or
            len(observations["observations"]) != len(records)):
        raise EvidenceError("the candidate workload observation manifest is invalid")
    by_file = {record.get("file"): record for record in observations["observations"]
               if isinstance(record, dict)}
    if len(by_file) != len(records):
        raise EvidenceError("the candidate workload observations are duplicated")
    output_index = next(index for index, item in enumerate(manifest["targets"]) if item is target)
    if direct:
        record = records[0]
        operation = record.get("operation")
        width, height = record.get("width"), record.get("height")
        layout = record.get("layout")
        file = record.get("file")
        if (not _integer(operation) or not 0 <= operation < len(operations) or
                not _integer(width) or not _integer(height) or
                width < 1 or height < 1 or width > 8192 or height > 8192 or
                layout not in ("BGRA8", "RGBA8") or
                record.get("origin") not in ("top_left", "lower_left") or
                not isinstance(file, str) or file != f"observed-{operation}-post.bgra" or
                not _digest(record.get("sha256")) or _address(record.get("caller_rva")) is None):
            raise EvidenceError("a direct Metal observation record has invalid fields")
        expected_width, expected_height, internal_format = _observation_extent(
            manifest, record)
        if (width, height) != (expected_width, expected_height):
            raise EvidenceError("a direct Metal observation disagrees with its declared extent")
        texture_observation = "texture" in record
        target_index = record.get("target")
        texture_index = record.get("texture")
        level = record.get("level")
        payload = verified_file(directory, file, width * height * 4, record["sha256"])
        observed = by_file.get(file)
        if (not isinstance(observed, dict) or observed.get("operation") != operation or
                (observed.get("width"), observed.get("height")) != (width, height) or
                observed.get("layout") != layout or observed.get("origin") != record["origin"] or
                observed.get("sha256") != record["sha256"]):
            raise EvidenceError("a direct Metal observation disagrees with its manifest")
        operation_row = operations[operation]
        kind = operation_row.get("kind")
        if kind not in ("draw", "clear", "transfer") or operation != len(operations) - 1:
            raise EvidenceError("a direct Metal observation disagrees with its selected operation")
        if texture_observation:
            if (observed.get("texture") != texture_index or observed.get("level") != level or
                    "target" in observed):
                raise EvidenceError("a direct Metal texture observation disagrees with its manifest")
            if (kind != "transfer" or
                    operation_row.get("destination_texture") != manifest["textures"][texture_index]["id"] or
                    operation_row.get("destination_level") != level or
                    "destination_target" in operation_row):
                raise EvidenceError("a direct Metal transfer disagrees with its selected destination")
        else:
            if (observed.get("target") != target_index or "texture" in observed or
                    "level" in observed):
                raise EvidenceError("a direct Metal target observation disagrees with its manifest")
            target_id = manifest["targets"][target_index]["id"]
            if target_index != output_index:
                raise EvidenceError("a direct Metal observation disagrees with its selected operation")
            if kind == "transfer":
                if (operation_row.get("destination_target") != target_id or
                        "destination_texture" in operation_row or
                        "destination_level" in operation_row):
                    raise EvidenceError("a direct Metal transfer disagrees with its selected destination")
            elif operation_row.get("target") != target_id:
                raise EvidenceError("a direct Metal observation disagrees with its selected operation")
        start = window["start"]
        if not 0 <= start <= operation:
            raise EvidenceError("the direct Metal observation window start is invalid")
        window_rows = operations[start:operation + 1]
        submissions = sum(row.get("kind") in ("draw", "clear", "transfer")
                          for row in window_rows)
        if (any(row.get("kind") == "frame" for row in window_rows) or
                submissions != window["submissions"] or
                len(window_rows) > window_limit):
            raise EvidenceError("the direct Metal observation window differs from the requested submissions")
        first = operations[start]
        if selection.get("start_clear"):
            if first.get("kind") != "clear":
                raise EvidenceError("a direct Metal clear selection began on another operation")
        else:
            if first.get("kind") != "draw":
                raise EvidenceError("a direct Metal draw selection began on another operation")
            draw = first.get("draw", {})
            for field in ("mode", "count"):
                if field in selection and draw.get(field) != selection[field]:
                    raise EvidenceError("a direct Metal draw disagrees with the requested selector")
            if "first" in selection and (draw.get("indexed") is not False or
                                         draw.get("first") != selection["first"]):
                raise EvidenceError("a direct Metal draw disagrees with the requested selector")
        if frame is not None and frame.get("file") == file:
            _admit_observation_frame(
                frame, record, payload=payload, width=width, height=height,
                layout=layout, origin=record["origin"], digest=record["sha256"],
                internal_format=internal_format,
                workload_sha256=report["workload_sha256"],
                prefix_sha256=_semantic_prefix_sha256(manifest, operation))
            if (not texture_observation and selection.get("start_clear") and
                    selection.get("submissions", 1) == 1):
                witness, rejection = _clear_effect_witness_detail(
                    manifest, operation, target_index)
                caller = selection.get("caller_rva")
                invocation = record.get("clear_invocation")
                if witness is not None:
                    if (not _integer(caller) or
                            _address(record.get("caller_rva")) != caller or
                            _address(window.get("caller_rva")) != caller):
                        rejection = "caller_mismatch"
                    elif not _integer(invocation) or not 1 <= invocation <= 1000000:
                        rejection = "missing_clear_invocation"
                _apply_clear_witness(frame, witness, rejection, caller, invocation)
    else:
        for frame_record in frames:
            record = by_file.get(frame_record["file"])
            if not isinstance(record, dict):
                raise EvidenceError("a verified Metal presentation has no live observation")
            operation = record.get("operation")
            target_index = frame_operations[frame_record["index"] - 1] - 1
            if (not _integer(operation) or operation != target_index or
                    record.get("target") != output_index or
                    (record.get("width"), record.get("height")) !=
                    (frame_record["width"], frame_record["height"]) or
                    record.get("layout") != "BGRA8" or record.get("origin") != "top_left" or
                    record.get("sha256") != frame_record["sha256"]):
                raise EvidenceError("the candidate workload live observation disagrees with its frame")
    from tools import shader_translate as translator
    try:
        programs = {program["id"]: program for program in manifest["programs"]}
        by_program: dict[str, list[dict]] = {}
        for operation in operations:
            if operation.get("kind") == "draw":
                by_program.setdefault(operation.get("program"), []).append(operation)
        for identifier, program_operations in by_program.items():
            interface = translator._program_interface(manifest, program_operations)
            if interface is None:
                continue
            translator._validate_recorded_translation(
                programs.get(identifier), interface, required=True)
    except translator.TranslationError as error:
        raise EvidenceError(f"Metal workload translation identity is invalid: {error}") from error
    image_files = ({record["file"]} if direct else {frame["file"] for frame in frames})
    paths = {path.name, "observations.json", "request.json", "metal-live-config.json",
             "milestone-report.json", "display-restoration.json", "launch-receipt.json"} | image_files
    retained = size + len(observations_bytes) + (
        record["width"] * record["height"] * 4 if direct else
        sum(frame["width"] * frame["height"] * 4 for frame in frames))
    for resource in manifest["resources"]:
        expected = f'blobs/{resource["id"]}.bin'
        if (not RESOURCE_ID.fullmatch(resource["id"]) or resource["blob"] != expected or
                expected in paths):
            raise EvidenceError("a candidate workload resource has an invalid or duplicate path")
        retained += _bounded("candidate resource extent", resource["bytes"], 1, maximum)
        if retained > maximum:
            raise EvidenceError("the candidate workload exceeds the retained byte limit")
        paths.add(expected)
    if retained > maximum:
        raise EvidenceError("the candidate workload exceeds the retained byte limit")
    if len(_identities(directory, paths)) != len(paths):
        raise EvidenceError("candidate workload artifacts alias an acquisition record")
    if not direct and frame is not None:
        record = by_file.get(frame["file"])
        if record is not None:
            frame.update(operation=record["operation"], target=record["target"],
                         input_sha256=report["workload_sha256"],
                         workload_sha256=report["workload_sha256"],
                         prefix_sha256=_semantic_prefix_sha256(
                             manifest, record["operation"]))
    with TemporaryDirectory(prefix="eu4-workload-admission-") as output:
        status = replay("gl", directory, Path(output), timeout=30, workload_admission=True)
    if not status["ok"]:
        raise EvidenceError(f'native workload admission failed: {status.get("reason") or status.get("exit_code")}')
    return str(directory)

def _verify_metal_destination(directory: Path, report: dict, selection: dict,
                              frame: dict | None) -> dict:
    record = report.get("destination")
    if (not isinstance(record, dict) or record.get("file") != DESTINATION_IMAGE or
            any(record.get(k) != selection[k] for k in ("function", "resource", "phase", "caller_rva", "occurrence")) or
            record.get("samples") != 1 or record.get("level") != 0 or
            record.get("native") != "metal_incremental_resolve_texture" or
            record.get("format") not in (0x8051, 0x8058, 0x8C43) or
            record.get("layout") not in ("RGBA8", "BGRA8") or
            type(record.get("target_backed")) is not bool or
            record.get("origin") != ("top_left" if record["target_backed"] else "lower_left") or
            not _integer(record.get("texture")) or record["texture"] < 0):
        raise EvidenceError("the requested Metal destination has no matching resource witness")
    size = 4 * _bounded("destination width", record["width"], 1, 8192) * \
        _bounded("destination height", record["height"], 1, 8192)
    if size > selection.get("max_bytes", 256 * 2**20):
        raise EvidenceError("the Metal destination exceeds the retained byte limit")
    controls = {"request.json", "metal-live-config.json", "milestone-report.json",
                "launch-receipt.json", "display-restoration.json", DESTINATION_IMAGE}
    if len(_identities(directory, controls)) != len(controls):
        raise EvidenceError("the Metal destination aliases acquisition records")
    payload = verified_file(directory, DESTINATION_IMAGE, size, record["sha256"])
    witness = _metal_resolve_witness(record)
    if frame is not None and frame["file"] == DESTINATION_IMAGE:
        frame.update(record, bytes=payload, kind="destination",
                     anchor=_resolve_anchor(selection))
        if witness is not None:
            frame["resolve_witness"] = witness
    return record


def verified_frame(path: Path, *, role: str) -> tuple[bytes, dict]:
    """Admit one retained live image independently of replay projection."""
    research = artifacts.evidence_root().resolve() / "research"
    parts = path.relative_to(research).parts
    if len(parts) != 3 or path.resolve() != path:
        raise EvidenceError("expected a retained live image path")
    acquisition, raw, _ = parts
    if raw == "acquisition" and re.fullmatch(r"dsh-capture-[\w-]+", acquisition):
        mode = "gl"
    elif raw == "gl-live" and re.fullmatch(r"dsh-gl-[\w-]+", acquisition) and role != "original":
        mode = raw
    elif raw == "metal-live" and re.fullmatch(r"dsh-metal-[\w-]+", acquisition) and role == "actual":
        mode = raw
    else:
        raise EvidenceError("expected an admitted live image for the selected role")
    direct_image = DIRECT_IMAGE.fullmatch(path.name) is not None
    if (mode == "metal-live" and path.name not in (*METAL_IMAGES, DESTINATION_IMAGE) and
            not METAL_FRAME.fullmatch(path.name) and not direct_image or
            mode != "metal-live" and path.name != DESTINATION_IMAGE and
            not FRAME_IMAGE.fullmatch(path.name) and not direct_image):
        raise EvidenceError("unrecognized live image filename")
    frame = {"file": path.name}
    result, request, _ = _verify(path.parent, frame=frame)
    operational = result["operational"]
    if ((result["mode"] or "gl") != mode or not (operational["ok"] and operational["settled"]) or
            result["scientific"]["problems"] or "bytes" not in frame):
        raise EvidenceError("image admission failed: " + "; ".join(
            operational["problems"] + result["scientific"]["problems"]))
    if direct_image:
        kind = frame.get("kind")
        if kind == "clear":
            if (not isinstance(frame.get("anchor"), dict) or
                    not isinstance(frame.get("clear_witness"), dict)):
                raise EvidenceError("direct observation has an incomplete clear effect")
        elif (kind is not None or frame.get("anchor") is not None or
              frame.get("clear_witness") is not None):
            raise EvidenceError("direct observation has an unsupported effect witness")
    return frame.pop("bytes"), dict(frame, acquisition=acquisition, mode=mode,
                                    site=request.get("site"))


def _witness_digest(value: object) -> str | None:
    return value if isinstance(value, str) and SHA256.fullmatch(value) else None


def _witness_address(value: object) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return f"0x{value:x}"
    if isinstance(value, str):
        address = _address(value)
        if address is not None:
            return f"0x{address:x}"
        if re.fullmatch(r"0x[0-9a-fA-F]+", value) and int(value, 16) > 0:
            return f"0x{int(value, 16):x}"
    return None


def _gl_resolve_witness(observation: dict, event: dict) -> dict | None:
    source = event.get("source_before")
    destination = event.get("dst_after")
    native = event.get("native")
    if not isinstance(source, dict) or not isinstance(destination, dict) or \
            not isinstance(native, dict):
        return None
    kind = event.get("kind")
    if kind in BLIT_KINDS:
        source_region = native.get("source_region")
        destination_region = native.get("destination_region")
        mask, filter_ = native.get("mask"), native.get("filter")
        fully = bool(
            isinstance(source_region, list) and len(source_region) == 4 and
            isinstance(destination_region, list) and len(destination_region) == 4 and
            mask is not None and mask & 0x4000 and
            destination_region[0] <= 0 and destination_region[1] <= 0 and
            destination_region[2] >= destination.get("width", 0) and
            destination_region[3] >= destination.get("height", 0))
    else:
        source_rect = native.get("source_region")
        offset = native.get("destination_offset")
        if (not isinstance(source_rect, list) or len(source_rect) != 4 or
                not isinstance(offset, list) or len(offset) != 2):
            return None
        sx, sy, sw, sh = source_rect
        dx, dy = offset
        source_region = [sx, sy, sx + sw, sy + sh]
        destination_region = [dx, dy, dx + sw, dy + sh]
        mask, filter_ = 0x4000, 0x2600
        fully = bool(dx <= 0 and dy <= 0 and dx + sw >= destination.get("width", 0) and
                     dy + sh >= destination.get("height", 0))
    if not all(isinstance(value, int) and not isinstance(value, bool)
               for value in (*source_region, *destination_region)):
        return None
    attachment_type = destination.get("attachment_type")
    destination_kind = ("texture-level" if attachment_type == 0x1702 else
                        "drawable" if destination.get("draw_framebuffer") == 0 else
                        "renderbuffer-level" if attachment_type == 0x8D41 else "unknown")
    return {
        "format": "eu4-resolve-witness/v1",
        "operation": "resolve-destination",
        "source": {
            "kind": "drawable" if source.get("draw_framebuffer") == 0 else "render-target",
            "width": source.get("width"), "height": source.get("height"),
            "format": source.get("format"),
            "samples": max(1, source.get("samples") or 0),
            "content_sha256": _witness_digest(event.get("source_before_sha256")),
        },
        "destination": {
            "kind": destination_kind, "level": destination.get("attachment_level"),
            "width": destination.get("width"), "height": destination.get("height"),
            "format": destination.get("format"),
            "samples": max(1, destination.get("samples") or 0),
            "previous_sha256": _witness_digest(event.get("dst_before_sha256")),
            "fully_overwritten": fully,
        },
        "source_region": source_region, "destination_region": destination_region,
        "mask": mask, "filter": filter_,
        "effect": {
            "caller": _witness_address(observation.get("process", {}).get("caller_rva")),
            "occurrence": event.get("transfer_index"),
            "resource": "destination", "phase": "after",
        },
    }


def _metal_resolve_witness(record: dict) -> dict | None:
    keys = ("source_width", "source_height", "source_format", "source_samples",
            "resolve_width", "resolve_height", "source_drawable",
            "source_before_sha256", "destination_before_sha256")
    if not any(key in record for key in keys):
        return None
    if any(key not in record for key in keys):
        raise EvidenceError("the Metal resolve witness is incomplete")
    values = [record[key] for key in keys[:6]]
    if any(not _integer(value) or value <= 0 for value in values):
        raise EvidenceError("the Metal resolve witness has an invalid extent or format")
    if type(record["source_drawable"]) is not bool:
        raise EvidenceError("the Metal resolve witness has an invalid source kind")
    for key in ("source_before_sha256", "destination_before_sha256"):
        value = record.get(key)
        if value is not None and _witness_digest(value) is None:
            raise EvidenceError("the Metal resolve witness has an invalid content digest")
    width, height = record["resolve_width"], record["resolve_height"]
    return {
        "format": "eu4-resolve-witness/v1",
        "operation": "resolve-destination",
        "source": {
            "kind": "drawable" if record["source_drawable"] else "render-target",
            "width": record["source_width"], "height": record["source_height"],
            "format": record["source_format"], "samples": record["source_samples"],
            "content_sha256": _witness_digest(record.get("source_before_sha256")),
        },
        "destination": {
            "kind": "texture-level", "level": 0,
            "width": record["width"], "height": record["height"],
            "format": record["format"], "samples": record["samples"],
            "previous_sha256": _witness_digest(record.get("destination_before_sha256")),
            "fully_overwritten": bool(width == record["width"] and height == record["height"]),
        },
        "source_region": [0, 0, width, height],
        "destination_region": [0, 0, width, height],
        "mask": 0x4000, "filter": 0x2600,
        "effect": {
            "caller": _witness_address(record.get("caller_rva")),
            "occurrence": record.get("occurrence"),
            "resource": "destination", "phase": "after",
        },
    }


def _verify_transfer(directory: Path, request: dict, observation: dict, frame: dict | None) -> None:
    event, = observation["submissions"]
    record, = observation["artifacts"]
    selection = request["selection"]
    index = selection.get("occurrence", selection.get("submissions", 1))
    kind = event["kind"]
    expected_kinds = TRANSFER_KINDS[selection.get("transfer", 1) - 1]
    if (observation["projection"] != "unavailable" or observation["start"] != "selected_transfer" or
            observation["requested_boundary_reached"] is not True or observation["stop"] != "transfer_index" or
            observation["submission_count"] != 1 or observation["operation_count"] != 0 or
            observation["frame_count"] != 0 or event["sequence"] != 0 or kind not in expected_kinds or
            event["transfer_index"] != index or event["thread"] != observation["thread"] or
            event["side"] != "after_transfer" or event["forwarded"] is not True or
            event["image"] != DESTINATION_IMAGE or record["path"] != DESTINATION_IMAGE):
        raise EvidenceError("the destination lacks its immediate post-transfer witness")
    before, after = event["dst_before"], event["dst_after"]
    native = event["native"]
    allocation = kind == "glCopyTexImage2D"
    fields = ("context", "attachment_name", "attachment_type", "attachment_level",
              "draw_framebuffer", "draw_buffer")
    if not allocation:
        fields += ("width", "height", "format", "samples")
    if (before["phase"] != "before" or after["phase"] != "after" or
            not _address(after["context"]) or any(before[key] != after[key] for key in fields)):
        raise EvidenceError("the transfer destination changed before readback")
    if kind in BLIT_KINDS:
        if (after["draw_framebuffer"] != native["draw_framebuffer"] or
                after["draw_buffer"] != native["draw_buffer"] or
                after["framebuffer_status"] != 0x8CD5 or not native["mask"] & 0x4000 or
                (after["attachment_type"], bool(after["attachment_name"])) not in
                ({(0x1702, True), (0x8D41, True)} if after["draw_framebuffer"] else {(0, False)})):
            raise EvidenceError("the readback does not identify the blit's color destination")
        role = "color_attachment" if after["draw_framebuffer"] else "back_buffer"
        arguments = ("source_region", "destination_region", "read_buffer", "draw_buffer", "mask", "filter")
    else:
        if (native["texture_target"] != 0x0DE1 or after["attachment_type"] != 0x1702 or
                after["attachment_name"] != native["destination_texture"] or not after["attachment_name"] or
                after["attachment_level"] != native["level"] or after["samples"] != 0):
            raise EvidenceError("the readback does not identify the copy's destination texture level")
        role = "texture_level"
        arguments = ("source_region", "destination_offset", "level", "read_buffer")
    width = _bounded("destination width", after["width"], 1, 8192)
    height = _bounded("destination height", after["height"], 1, 8192)
    samples = max(1, _bounded("destination samples", after["samples"], 0, 1))
    if any(selection.get(f"expected_{key}", after[key]) != after[key] for key in ("width", "height")):
        raise EvidenceError("the destination extent does not satisfy the request")
    size = width * height * 4
    if (after["format"] not in (0x8051, 0x8058, 0x8C43) or size != record["bytes"] or
            size != observation["retained_bytes"] or size > selection.get("max_bytes", 256 * 2**20)):
        raise EvidenceError("the destination format or byte extent disagrees with the readback")
    payload = verified_file(directory, DESTINATION_IMAGE, size, record["sha256"])
    if frame is not None and frame["file"] == DESTINATION_IMAGE:
        caller = observation["process"].get("caller_rva")
        anchor = (dict(operation=expected_kinds[0], caller=caller, invocation=index, role=role,
                       source_drawable=native["read_framebuffer"] == 0,
                       arguments={key: native[key] for key in arguments})
                  if "caller_rva" in selection and _address(caller) else None)
        if "function" in selection:
            anchor = _resolve_anchor(selection)
        frame.update(bytes=payload, sha256=record["sha256"], width=width, height=height,
                     samples=samples, format=after["format"], layout="BGRA8", origin="lower_left",
                     kind="destination", anchor=anchor, destination=after, operation=kind,
                     transfer_index=index, side=event["side"])
        witness = _gl_resolve_witness(observation, event)
        if witness is not None:
            frame["resolve_witness"] = witness


def _verify_diagnostic(directory: Path, observation: dict, records: list, limit: int,
                       *, frame: dict | None = None) -> None:
    witnessed = [event for event in observation["submissions"] if "image" in event]
    images = {event["image"]: event for event in witnessed}
    files = {record["path"]: record for record in records}
    if len(images) != len(witnessed) or len(files) != len(records) or images.keys() != files.keys():
        raise EvidenceError("diagnostic image attribution is missing or duplicated")
    retained = 0
    for name, record in files.items():
        event = images[name]
        before = event["before"]
        if event["kind"] != "NSOpenGLContext.flushBuffer" or name != f'frame-{event["frame"]}-pre.bgra' or \
                event["forwarded"] is not True or event["side"] != "before_swap" or \
                record["bytes"] != before["width"] * before["height"] * 4:
            raise EvidenceError("diagnostic presentation witness disagrees with the image")
        if "view_region" in event:
            view = event["view_region"]
            if view["viewport"] != [0, 0, before["width"], before["height"]] or view["scale"] != 1 or \
                    before["draw_framebuffer"] != 0 or before["draw_buffer"] != 0x405:
                raise EvidenceError("diagnostic view region disagrees with the back-buffer read")
        retained += record["bytes"]
        if retained > limit:
            raise EvidenceError("diagnostic evidence exceeds the retained byte limit")
        if frame is not None:
            _bounded("frame width", before["width"], 1, 8192)
            _bounded("frame height", before["height"], 1, 8192)
            _bounded("frame samples", before["samples"], 0, 256)
            if (before["context"] != event["context"] or
                    tuple(before[key] for key in ("draw_framebuffer", "read_framebuffer",
                          "draw_buffer", "format", "framebuffer_status")) !=
                    (0, 0, 0x405, 0x8058, 0x8cd5)):
                raise EvidenceError("the framebuffer has no verified back-buffer witness")
        payload = verified_file(directory, name, record["bytes"], record["sha256"])
        if frame is not None and name == frame["file"]:
            ordinal, caller = event.get("engine_present_index"), event.get("engine_caller_rva")
            anchor = None
            if ordinal is not None or caller is not None:
                _bounded("engine present index", ordinal, 1, 100000)
                if not _address(caller):
                    raise EvidenceError("the framebuffer has no engine presentation caller")
                anchor = {"entry": "_GfxPresent", "caller": caller, "invocation": ordinal}
            frame.update(bytes=payload, sha256=record["sha256"], index=event["frame"], anchor=anchor,
                         sequence=event["sequence"], side=event["side"], layout="BGRA8", origin="lower_left",
                         kind="frame", **{key: before[key] for key in ("width", "height", "samples", "format")})
    controls = files.keys() | {"request.json", "observation.json"}
    if len(_identities(directory, controls)) != len(controls):
        raise EvidenceError("diagnostic evidence aliases a control artifact")


def _capture_members(directory: Path, observation: dict) -> tuple[dict, dict, list]:
    records = observation["artifacts"]
    files = {row["path"]: row for row in records}
    if len(files) != len(records):
        raise EvidenceError("capture artifacts have duplicate paths")
    manifest = files["workload.json"]
    workload = view(json.loads(verified_file(directory, "workload.json",
                                           manifest["bytes"], manifest["sha256"])))
    if "observations.json" in files:
        record = files["observations.json"]
        images_doc = json.loads(verified_file(directory, "observations.json",
                                              record["bytes"], record["sha256"]))
        if images_doc.get("format_version") != 1 or images_doc.get("execution") != "reference" or \
                images_doc.get("input_sha256") != manifest["sha256"]:
            raise EvidenceError("the reference manifest has the wrong workload identity")
        images = images_doc["observations"]
    else:
        target = workload["targets"][0]
        images = [dict(files["observed-0-post.bgra"], file="observed-0-post.bgra", operation=0,
                       target=0, width=target["width"], height=target["height"],
                       layout="BGRA8", origin="lower_left")]
    paths = {image["file"] for image in images}
    required = paths | {"workload.json"} | ({"observations.json"} & files.keys())
    if len(paths) != len(images) or paths & {"request.json", "observation.json", "workload.json", "observations.json"}:
        raise EvidenceError("capture observation artifacts are aliased")
    if observation.get("projection") == "prefix":
        frames = {name for name in files if re.fullmatch(r"frame-[0-9]+-pre\.bgra", name)}
        _verify_diagnostic(directory, observation, [files[name] for name in frames], observation["retained_bytes"])
        required |= frames
    if files.keys() != required:
        raise EvidenceError("capture observation artifacts are incomplete or aliased")
    controls = _identities(directory, set(files) | {"request.json", "observation.json"})
    if len(controls) != len(files) + 2:
        raise EvidenceError("control artifacts alias each other")
    for image in images:
        file = files[image["file"]]
        expected_width, expected_height, _ = _observation_extent(workload, image)
        extent = expected_width * expected_height * 4
        if file["bytes"] != extent or image["sha256"] != file["sha256"] or any(
                image[key] != value for key, value in
                (("width", expected_width), ("height", expected_height))):
            raise EvidenceError("observation has the wrong semantic extent or digest")
        if image["layout"] != "BGRA8" or image["origin"] != "lower_left":
            raise EvidenceError("observation has the wrong layout or origin")
        verified_file(directory, image["file"], extent, image["sha256"])
    return files, workload, images


def _identities(directory: Path, paths) -> set:
    statuses = [admitted_output_file(directory / path, directory).stat() for path in paths]
    return {(status.st_dev, status.st_ino) for status in statuses}


def _resource_members(directory: Path, workload: dict, files: dict, *, read: bool = True):
    controls = _identities(directory, set(files) | {"observation.json", "request.json"})
    seeds = [row.get("initial_color", {}).get("blob") for row in workload["targets"]]
    seen = set()
    for record in workload["resources"]:
        identity, relative = record["id"], record["blob"]
        expected = ("observed-0-restore.bgra" if identity == seeds[0]
                    else f"blobs/{identity}.bin")
        if not isinstance(identity, str) or RESOURCE_ID.fullmatch(identity) is None or \
                relative != expected or relative in seen:
            raise CaptureError(f"resource {identity!r} is not at its native acquisition path")
        seen.add(relative)
        if _identities(directory, (relative,)) & controls:
            raise CaptureError(f"resource {relative} aliases a control artifact")
        if read:
            yield record, verified_file(directory, relative, record["bytes"], record["sha256"])


def stage_evidence(directory: Path | str, out: Path | str, *, name: str,
                   acquisition_revision: str) -> dict:
    """Stage one verified original acquisition into the protected layout.

    Argument and output admission happen once, before native verification, and
    the same verified observation bytes are used for staging. The staged record
    is never marked verified: operator review owns admission.
    """
    if not isinstance(name, str) or CASE_NAME.fullmatch(name) is None:
        raise CaptureError(f"case name {name!r} is not a single safe path component")
    if not isinstance(acquisition_revision, str) or \
            REVISION.fullmatch(acquisition_revision) is None:
        raise CaptureError(
            f"acquisition revision {acquisition_revision!r} is not a full commit identity")
    source = Path(directory).resolve()
    destination = Path(out).expanduser().resolve()
    if destination == source or source in destination.parents or \
            destination in source.parents:
        raise CaptureError("the staging destination overlaps the acquisition")
    destination = admit_output(destination)
    if destination == artifacts.evidence_root():
        raise CaptureError("staging destination must not be the evidence root")
    summary, request, observation = _verify(source)
    if "mode" in request:
        raise CaptureError("candidate acquisitions are excluded from protected workload staging")
    if not summary["ok"]:
        problems = (summary.get("operational", {}).get("problems", []) +
                    summary.get("scientific", {}).get("problems", []) +
                    summary.get("current", {}).get("problems", []))
        raise CaptureError("the acquisition is not admissible: " + "; ".join(problems))
    if summary["evidence_tier"] != "original-eu4":
        raise CaptureError("only an original-EU4 acquisition can become protected evidence")
    if (_present_indices(request["selection"]) and not _workload_requested(request["selection"]) or
            request["selection"].keys() & {"transfer", "function"}):
        raise CaptureError("an image-only acquisition has no replay workload to stage")
    if not request["selection"].keys() & {"caller_rva", "frames", "present_indices"}:
        raise CaptureError("the acquisition request does not select an explicit caller")
    return _stage(source, destination, name=name,
                  acquisition_revision=acquisition_revision,
                  evidence_tier=summary["evidence_tier"], observation=observation)


def _stage(source: Path, destination: Path, *, name: str,
           acquisition_revision: str, evidence_tier: str,
           observation: bytes) -> dict:
    """Separate verified bytes into the native input/reference layout.

    Provenance and the destination are admitted; the native layout and control
    aliases are enforced here. No scientific provenance is manufactured.
    """
    document = json.loads(observation)
    files, workload, images = _capture_members(source, document)
    manifest_record = files["workload.json"]
    input_dir = destination / "workloads" / name / "input"
    reference_dir = destination / "workloads" / name / "reference"
    manifest = verified_file(source, "workload.json", manifest_record["bytes"],
                             manifest_record["sha256"])
    _write_file(input_dir / "workload.json", manifest)
    members = []
    for record, data in _resource_members(source, workload, files):
        relative = record["blob"]
        _write_file(input_dir / relative, data)
        members.append({"id": record["id"], "path": relative,
                        "bytes": record["bytes"], "sha256": record["sha256"]})
    references = []
    for image in images:
        source_name = image["file"]
        name_in_reference = "post.bgra" if len(images) == 1 and not document.get("frame_count") else source_name
        artifact = files[source_name]
        data = verified_file(source, source_name, artifact["bytes"], artifact["sha256"])
        _write_file(reference_dir / name_in_reference, data)
        references.append(dict(image, file=name_in_reference, bytes=len(data)))
    if document.get("frame_count"):
        data = verified_file(source, "observations.json", files["observations.json"]["bytes"],
                             files["observations.json"]["sha256"])
        _write_file(reference_dir / "observations.json", data)
    process = document.get("process") or {}
    record = {
        "source_revision": acquisition_revision,
        "evidence_tier": evidence_tier,
        "source_manifest_sha256": manifest_record["sha256"],
        "source_members": members,
        "reference_members": references,
        "derived_members": [],
        "transformations": [
            "copied the canonical workload manifest and every declared input resource unchanged",
            "separated the authentic post-draw observation as the validator-only reference"],
        "request_sha256": document.get("request_sha256"),
        "observation_sha256": sha256_bytes(observation),
        "executable_sha256": process.get("sha256"),
        "library_sha256": process.get("library_sha256"),
        "verified": False,
    }
    if evidence_tier == "original-eu4" and "submissions" in document:
        record["launch_receipt_sha256"] = sha256_file(source / "launch-receipt.json")
    import_dir = destination / "import"
    _write_file(import_dir / f"{name}.json", live_session.json_bytes(record))
    return {"name": name, "source": str(source), "output": str(destination),
            "workload_sha256": manifest_record["sha256"],
            "reference_sha256": references[-1]["sha256"],
            "resources": len(members), "import_record": f"import/{name}.json"}


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(data)


def _retain_prepared(prepared: dict, binding: dict, evidence: Path,
                     root: Path) -> dict:
    """Admit and retain the prepared association closure for one acquisition."""
    prepared_binding = prepared.get("prepared_programs")
    if not prepared_binding:
        return {}
    source, research = authorized_prepared_root(
        prepared_binding.get("directory"), binding.get("workspace") or binding["root"],
        evidence)
    if research in source.parents:
        _association_closure(source, prepared_binding["association_sha256"],
                             report_root=research)
        return {"directory": str(source),
                "association_sha256": prepared_binding["association_sha256"],
                "reused": True}
    destination = root / "artifacts" / "prepared-programs"
    _association_closure(source, prepared_binding["association_sha256"],
                         report_root=research, destination=destination)
    return {"directory": str(destination),
            "association_sha256": prepared_binding["association_sha256"],
            "reused": False}


def _candidate_snapshot(prepared: dict, binding: dict, submitted: bytes,
                        root: Path, mode: str, *, observer: dict | None = None,
                        cancelled=None) -> tuple[dict, bytes, dict]:
    """Admit one authorized candidate output and closure as a per-run artifact."""
    _, admission = artifacts.snapshot(binding, prepared, submitted, root, mode=mode,
                                      cancelled=cancelled)
    if mode == "metal-live" and prepared.get("prepared_programs"):
        admission["prepared_programs"] = _retain_prepared(
            prepared, binding, artifacts.evidence_root(), root)
    if mode in ("gl-live", "gl-shadow"):
        admission["observer"] = observer
    if isinstance(prepared.get("scenario"), dict):
        admission["scenario"] = prepared["scenario"]
    effective = _derive_effective(prepared, admission)
    effective_bytes = live_session.json_bytes(effective)
    return effective, effective_bytes, artifacts.finalize(admission, effective_bytes)


def _acquire(directory: Path, operator: dict) -> dict:
    try:
        deadline, limit = operator["deadline"], min(120, operator["limit"])
        paths = {key: Path(pair[0]) for key, pair in operator["files"].items()}
    except (KeyError, TypeError, ValueError) as error:
        return _capture_failure(None, None, [f"the operator binding is malformed: {error}"],
                                outcome="not_started", settled=True)
    try:
        request = admitted_output_file(directory / "request.json", directory).read_bytes()
        try:
            prepared = json.loads(request)
        except ValueError as error:
            raise CaptureRequestError(f"capture request is not valid JSON: {error}") from error
        if not isinstance(prepared, dict):
            raise CaptureRequestError("capture request is not an object")
    except (CaptureRequestError, EvidenceError, ValueError, TypeError,
            FileNotFoundError, IsADirectoryError) as error:
        return _capture_failure(None, None, [str(error)], outcome="not_started",
                                settled=True, request_error=True)
    except OSError as error:
        return _capture_failure(None, None, [f"capture request is unreadable: {error}"],
                                outcome="not_started", settled=True)
    mode = prepared.get("mode") if isinstance(prepared.get("mode"), str) else None
    is_metal = mode == "metal-live"
    if is_metal and operator.get("scientificMetal") is False:
        return _capture_failure(None, mode,
            ["normal Metal captures require the direct request interface; advance current O/G "
             "or supply an exploratory question"],
            outcome="not_started", settled=True, request_error=True)
    is_gl_live = mode == "gl-live"
    is_gl_shadow = mode == "gl-shadow"
    is_candidate = is_metal or is_gl_live or is_gl_shadow
    candidate = operator.get("candidate")
    candidate_gl = operator.get("candidateGl")
    authorized = operator.get("modes") or [operator.get("mode") or "gl"]
    problems: list[str] = []

    cancelled, restore_signal = live_session.watch_sigterm()
    root = None
    raw = None
    session = {"launch_state": "not_started", "restored": False,
               "settings_owned": False}
    launch = None
    failure = None
    failure_request = False
    try:
        if live_session.close_to(deadline, limit, 15):
            raise CaptureRequestError(
                "the bounded session deadline closed before artifact preparation")
        scenario = live_session.scenario_metadata(operator)
        sanitized = {key: value for key, value in prepared.items() if key != "scenario"}
        if scenario:
            sanitized["scenario"] = scenario
        prepared_changed = sanitized != prepared
        prepared = sanitized
        _verify_request(prepared, problems, verify_prepared=False, effective=False)
        if problems:
            raise CaptureRequestError(", ".join(problems))
        selection = prepared.get("selection", {})
        if "duration_ms" in selection and (
                is_gl_shadow or selection.keys() & {"function", "present_indices"}):
            remaining, _ = live_session.budget(deadline, limit)
            if remaining < selection["duration_ms"] / 1000 + 12:
                raise CaptureRequestError(
                    "the requested capture duration cannot complete within the "
                    "remaining session budget")
        executable = operator["files"]["exe"]
        executable_binding = {"path": executable[0], "sha256": executable[1]}
        library = prepared.get("library") if isinstance(prepared.get("library"), dict) else {}
        fixed = operator["files"]["library"]
        observer = {"path": fixed[0], "sha256": fixed[1]}
        binding = None
        if is_gl_live or is_gl_shadow or (is_metal and candidate):
            role = ("gl-shadow" if is_gl_shadow else
                    "gl-live" if is_gl_live else "metal-live")
            if role not in authorized:
                raise CaptureRequestError(
                    f"the operator binding does not authorize {role} execution")
            selected = candidate_gl if (is_gl_live or is_gl_shadow) else candidate
            label = ("reconstructed-GL" if (is_gl_live or is_gl_shadow)
                     else "exclusive-Metal")
            if not isinstance(selected, dict) or not selected.get("path"):
                raise CaptureError(f"the operator binding has no {label} candidate output")
            binding, expected_library = selected, selected["path"]
            library_problem = ("the prepared library is not the authorized "
                               f"{'GL ' if (is_gl_live or is_gl_shadow) else ''}candidate output")
        else:
            if (is_metal and "metal-live" not in authorized) or \
                    (not is_metal and "gl" not in authorized):
                raise CaptureRequestError(
                    "the operator binding does not authorize " +
                    ("metal-live execution" if is_metal
                     else "GL capture execution"))
            expected_library = fixed[0]
            library_problem = "the prepared library differs from the operator binding"
        request_problems = []
        if prepared.get("executable") != executable_binding:
            request_problems.append("the prepared executable differs from the operator binding")
        if binding is not None:
            if library.get("path") != expected_library:
                request_problems.append(library_problem)
        elif library != observer:
            request_problems.append(library_problem)
        if request_problems:
            raise CaptureRequestError(", ".join(request_problems))
        try:
            requires_gl_host = (not is_metal or _workload_requested(selection) or
                                original_process.metal_experiment(selection) == "direct")
            if (requires_gl_host and not replay_executable("gl").is_file()) or \
                    any(sha256_file(path) != operator["files"][key][1]
                        for key, path in paths.items()):
                raise live_session.SessionError(
                    "the trusted GL host or approved file identity is unavailable")
        except OSError as error:
            raise live_session.SessionError(
                f"the trusted GL host or approved file identity is unavailable: {error}") from None
        if cancelled() or live_session.close_to(deadline, limit, 15):
            raise CaptureRequestError("the bounded session closed before artifact preparation")
        workspace = (operator.get("workspace") or (binding or {}).get("workspace"))
        if not workspace:
            raise CaptureError(
                "the operator binding names no candidate workspace boundary")
        prefix = ("dsh-metal-" if is_metal else
                  "dsh-gl-" if (is_gl_live or is_gl_shadow) else "dsh-capture-")
        root = artifacts.retained_root(prefix, workspace)
        raw = root / (mode if is_candidate else "acquisition")
        admission = None
        if binding is not None:
            try:
                effective, effective_bytes, admission = _candidate_snapshot(
                    prepared, binding, request, root, mode,
                    observer=observer if (is_gl_live or is_gl_shadow) else None,
                    cancelled=cancelled)
            except artifacts.InspectionError:
                raise
            except artifacts.Refused as error:
                raise CaptureRequestError(str(error)) from None
        elif is_metal and prepared.get("prepared_programs"):
            binding_record = _retain_prepared(
                prepared, {"workspace": workspace}, artifacts.evidence_root(), root)
            effective = {**prepared, "prepared_programs": {
                "directory": binding_record["directory"],
                "association_sha256": binding_record["association_sha256"]}}
            effective_bytes = live_session.json_bytes(effective)
        else:
            effective = prepared
            effective_bytes = live_session.json_bytes(effective) if prepared_changed else request
        if is_gl_live or is_gl_shadow:
            try:
                artifacts.verify_snapshot(
                    Path(effective["library"]["path"]), mode=mode,
                    site=prepared.get("site"), cancelled=cancelled,
                    deadline=live_session.budget(deadline, limit)[1])
            except ValueError as error:
                raise CaptureRequestError(str(error)) from error
        if is_metal:
            raw.mkdir(parents=True)
        else:
            (raw / "blobs").mkdir(parents=True)
        if binding is not None:
            (root / "submitted-request.json").write_bytes(request)
            (root / "artifact-admission.json").write_bytes(live_session.json_bytes(admission))
        (raw / "request.json").write_bytes(effective_bytes)
        with live_session.bounded(operator, root=root,
                                  cancelled=cancelled, state=session):
            launch_request = session["launch_request"]
            with live_session.settings(session, cancelled=cancelled, receipt_root=raw):
                session["launch_state"] = "uncertain"
                launch = None
                try:
                    if is_metal:
                        launch = original_process.run_metal_live(
                            effective, launch_request, raw, executable=paths["exe"],
                            library=Path(effective["library"]["path"]),
                            duration=live_session.budget(deadline, limit)[0],
                            lease_fds=session["lease_fds"], cancelled=cancelled)
                    else:
                        launch = original_process.run_capture(
                            launch_request, raw, executable=paths["exe"],
                            library=paths["library"],
                            candidate=(Path(effective["library"]["path"])
                                       if (is_gl_live or is_gl_shadow) else None),
                            duration=live_session.budget(deadline, limit)[0],
                            lease_fds=session["lease_fds"], cancelled=cancelled)
                except original_process.PrelaunchRefusal:
                    session["launch_state"] = "not_started"
                    raise
                finally:
                    if launch is not None:
                        session["launch_state"] = original_process.direct_launch_state(launch)
    except (CaptureRequestError, CaptureError, EvidenceError, OSError, ValueError,
            TypeError, KeyError, artifacts.Refused) as error:
        failure = error
        failure_request = isinstance(error, CaptureRequestError)
    except (live_session.SessionError, original_process.LaunchError) as error:
        failure = CaptureError(str(error))
    finally:
        restore_signal()
    if failure is not None:
        return _settled_failure(failure, mode, request_error=failure_request,
                                root=root, raw=raw, session=session)
    try:
        result = verify(raw, current=True)
    except CAPTURE_RECORD_ERRORS as error:
        return _settled_failure(error, mode, request_error=False,
                                root=root, raw=raw, session=session)
    if binding is not None:
        for key in ("submitted_request", "artifact_admission"):
            result[key] = result["references"][key]
    return live_session.display_result(dict(result, acquisition=str(raw)), session)


def _acquire_direct(operator: dict, mode: str, *,
                    prepared_association: str | None = None,
                    selection: object = None, site: str | None = None) -> dict:
    """Prepare and execute one operator-bound capture directly."""
    try:
        exe = operator["files"]["exe"]
        fixed = operator["files"].get("library")
        authorized = operator.get("modes") or [operator.get("mode") or "gl"]
        candidate = operator.get("candidate")
        workspace = operator.get("workspace") or (candidate or {}).get("workspace")
        if not workspace or (mode == "gl" and (not isinstance(fixed, (list, tuple)) or len(fixed) != 2)):
            raise CaptureError("the operator binding is incomplete")
    except (KeyError, TypeError, ValueError, CaptureError) as error:
        return _capture_failure(None, mode, [f"the operator binding is malformed: {error}"],
                                outcome="not_started", settled=True)
    if mode not in authorized:
        return _capture_failure(None, mode,
                                [f"the operator binding does not authorize {mode} execution"],
                                outcome="not_started", settled=True, request_error=True)
    try:
        if site is not None and (mode not in ("gl-live", "gl-shadow") or
                                 not isinstance(site, str) or
                                 not artifacts.SITE_SELECTOR.fullmatch(site)):
            raise CaptureRequestError("site requires a valid gl-live selector")
        request: dict = {"format": 1, "executable": {"path": exe[0], "sha256": exe[1]}}
        if mode == "gl-shadow" and site not in (None, "all"):
            raise CaptureRequestError("gl-shadow requires the complete site selection")
        if mode == "metal-live":
            lib_path = (candidate["path"] if isinstance(candidate, dict) and candidate.get("path")
                        else fixed[0])
            lib = Path(lib_path).expanduser().resolve()
            if not lib.is_file():
                raise CaptureRequestError(f"metal candidate library is absent: {lib}")
            request["mode"] = "metal-live"
            if selection is not None:
                request["selection"] = _direct_selection(selection, metal=True)
            request["library"] = {"path": str(lib), "sha256": sha256_file(lib)}
            if prepared_association is not None:
                root, research = authorized_prepared_root(
                    prepared_association, workspace, artifacts.evidence_root())
                info = _association_closure(root, None, report_root=research)
                request["prepared_programs"] = {
                    "directory": str(root),
                    "association_sha256": info["association_sha256"],
                }
        else:
            if mode == "gl-shadow":
                shadow_selection = dict({} if selection is None else selection)
                shadow_selection.setdefault("duration_ms", 30000)
                shadow_selection.setdefault("max_bytes", 256 * 2**20)
                parsed = _shadow_selection(shadow_selection)
            else:
                parsed = _direct_selection({} if selection is None else selection, metal=False)
            if mode in ("gl-live", "gl-shadow"):
                gl = operator.get("candidateGl")
                if not isinstance(gl, dict) or not gl.get("path"):
                    raise CaptureError("the operator binding has no reconstructed-GL candidate output")
                lib = Path(gl["path"])
                if not lib.is_file():
                    raise CaptureRequestError(f"GL candidate library is absent: {lib}")
                request.update(mode=mode, library={"path": str(lib), "sha256": sha256_file(lib)})
                if mode == "gl-shadow":
                    request["site"] = "all"
                elif site is not None:
                    request["site"] = site
            else:
                request["library"] = {"path": fixed[0], "sha256": fixed[1]}
            request["selection"] = parsed
    except (CaptureRequestError, CaptureError, EvidenceError, ValueError, TypeError) as error:
        is_req = not (isinstance(error, CaptureError) and not isinstance(error, CaptureRequestError) and mode in ("gl-live", "gl-shadow", "metal-live"))
        return _capture_failure(None, mode, [str(error)], outcome="not_started",
                                settled=True, request_error=is_req)
    except OSError as error:
        return _capture_failure(None, mode, [str(error)], outcome="not_started",
                                settled=True)
    with TemporaryDirectory(prefix=f"eu4-{mode}-req-") as temporary:
        req_dir = Path(temporary)
        (req_dir / "request.json").write_bytes(live_session.json_bytes(request))
        return _acquire(req_dir, operator)


def _settled_failure(error: BaseException, mode: str | None, *,
                     request_error: bool, root: Path | None, raw: Path | None,
                     session: dict) -> dict:
    preserve, outcome, settled, uncertain = live_session.failure_settlement(session)
    if preserve or settled:
        problems = [str(error), *(
            [live_session.UNVERIFIED_RESTORATION] if uncertain else [])]
        acquisition = ((raw if raw is not None and raw.is_dir() else root)
                       if preserve else None)
        result = _capture_failure(acquisition, mode, problems, outcome=outcome,
                                  settled=settled, request_error=request_error)
        if root is not None and settled and not preserve:
            shutil.rmtree(root, ignore_errors=True)
        return live_session.display_result(result, session)
    if root is not None:
        shutil.rmtree(root, ignore_errors=True)
    raise error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser("prepare", help="write a bounded request")
    prepare_parser.add_argument("--out", required=True, type=Path)
    prepare_parser.add_argument("--executable", type=Path)
    prepare_parser.add_argument("--library", type=Path)
    for key in SELECTORS:
        flag = "--" + key.replace("_", "-")
        if key in ("start_clear", "startup"):
            prepare_parser.add_argument(flag, action="store_const", const=1)
        else:
            prepare_parser.add_argument(flag, type=(lambda text: int(text, 0)) if key == "caller_rva" else int)
    prepare_parser.add_argument("--selection", type=json.loads, help="shared JSON observation selection")
    prepare_parser.add_argument("--require-target", action="store_true")
    prepare_parser.add_argument("--metal", action="store_true",
                                help="prepare a bounded exclusive-Metal launch request")
    prepare_parser.add_argument("--gl-live", action="store_true",
                                help="prepare an authenticated reconstructed-GL acquisition request")
    prepare_parser.add_argument("--gl-shadow", action="store_true",
                                help="prepare a reconstructed-GL shadowing-O request")
    prepare_parser.add_argument("--site", help="bounded installation selector for gl-live")
    prepare_parser.add_argument("--prepared-programs", type=Path,
                                help="bind a prepared program index to Metal execution")
    acquire_parser = commands.add_parser("acquire", help="run a prepared request with operator bindings")
    acquire_parser.add_argument("request", type=Path)
    acquire_parser.add_argument("operator", type=json.loads)
    metal_parser = commands.add_parser("acquire-metal", help="run exclusive-Metal capture directly with operator bindings")
    metal_parser.add_argument("operator", type=json.loads)
    metal_parser.add_argument("--selection", type=json.loads)
    metal_parser.add_argument("--prepared-association",
                              help="admitted prepared program association (evidence:<path> or candidate-relative)")
    gl_parser = commands.add_parser("acquire-gl", help="run original GL capture directly with operator bindings")
    gl_parser.add_argument("operator", type=json.loads)
    gl_parser.add_argument("--selection", type=json.loads, default={})
    gl_parser.add_argument("--mode", choices=("gl", "gl-live", "gl-shadow"), default="gl")
    gl_parser.add_argument("--site")
    verify_parser = commands.add_parser("verify", help="validate a completed capture")
    verify_parser.add_argument("--out", required=True, type=Path)
    verify_parser.add_argument("--current", action="store_true",
                               help="also re-verify the installed executable and library")
    stage_parser = commands.add_parser(
        "stage", help="stage a verified original acquisition for evidence admission")
    stage_parser.add_argument("--input", required=True, type=Path)
    stage_parser.add_argument("--out", required=True, type=Path)
    stage_parser.add_argument("--name", required=True)
    stage_parser.add_argument("--acquisition-revision", required=True)
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "prepare":
            selectors = {key: getattr(arguments, key) for key in SELECTORS
                         if getattr(arguments, key) is not None}
            if arguments.selection is not None:
                if selectors or not isinstance(arguments.selection, dict):
                    raise CaptureRequestError("--selection requires one object and no individual selector flags")
                selectors = arguments.selection
            result = prepare(arguments.out, executable=arguments.executable,
                             library=arguments.library, require_target=arguments.require_target,
                             metal=arguments.metal, gl_live=arguments.gl_live,
                             gl_shadow=arguments.gl_shadow, site=arguments.site,
                             prepared_programs=arguments.prepared_programs,
                             **selectors)
            accepted = True
        elif arguments.command == "acquire":
            result = _acquire(arguments.request, arguments.operator)
            accepted = result["ok"]
        elif arguments.command == "acquire-metal":
            result = _acquire_direct(arguments.operator, "metal-live",
                                     prepared_association=arguments.prepared_association,
                                     selection=arguments.selection)
            accepted = result["ok"]
        elif arguments.command == "acquire-gl":
            result = _acquire_direct(arguments.operator, arguments.mode,
                                     selection=arguments.selection, site=arguments.site)
            accepted = result["ok"]
        elif arguments.command == "stage":
            result = stage_evidence(
                arguments.input, arguments.out, name=arguments.name,
                acquisition_revision=arguments.acquisition_revision)
            accepted = True
        else:
            result = verify(arguments.out, current=arguments.current)
            accepted = result["ok"]
    except (CaptureError, EvidenceError) as refused:
        print(f"capture refused: {refused}", file=sys.stderr)
        return 2
    except ValueError as refused:
        print(f"capture refused: {refused}", file=sys.stderr)
        return 2
    except OSError as error:
        print(json.dumps({"status": "unavailable", "detail": str(error)}))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
