"""Capture preparation, raw-acquisition verification and evidence staging.

Operator-side only: prepare a bounded request, admit a completed acquisition
against its retained identities and resources, and stage a verified original
acquisition into the protected input/reference layout. Verification is
raw-acquisition admission; neither operation is qualification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from tools.evidence import (EvidenceError, admit_output, admitted_output_file, legacy_gl_context, sha256_bytes,
                            root as evidence_root, sha256_file, verified_file)
from tools.replay import replay
from tools.workload_view import view, _relations

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_PATH = REPO_ROOT / "docs/knowledge/target.json"
DEFAULT_LIBRARY = REPO_ROOT / ".build/x86_64/libeu4-gl-capture.dylib"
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
             "uniform_probe": (0, 511), "frames": (1, 16), "startup": (1, 1)}
CONTINUITY_FIELDS = (
    "draw_framebuffer", "read_framebuffer", "draw_buffer", "read_buffer",
    "attachment_type", "attachment_level", "attachment_name", "format", "width",
    "height", "samples", "depth_type", "stencil_type", "framebuffer_status",
    "context",
)


class CaptureError(RuntimeError):
    """The capture request is not admissible."""


def target() -> dict:
    return json.loads(TARGET_PATH.read_text())


def _bounded(name: str, value: int, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise CaptureError(f"{name} {value!r} is outside [{low}, {high}]")
    return value


def prepare(out: Path | str, *, executable: Path | str | None = None,
            library: Path | str | None = None, caller_rva: int | None = None,
            mode: int | None = None, first: int | None = None,
            count: int | None = None, expected_width: int | None = None,
            expected_height: int | None = None,
            require_target: bool = False, submissions: int | None = None,
            max_operations: int | None = None, max_bytes: int | None = None,
            duration_ms: int | None = None, start_clear: int | None = None,
            uniform_probe: int | None = None, frames: int | None = None,
            startup: int | None = None) -> dict:
    destination = admit_output(out)
    pinned = target()
    binary = Path(executable or pinned["default_executable"]).expanduser().resolve()
    if not binary.is_file():
        raise CaptureError(f"executable {binary} is not a file")
    interposer = Path(library or DEFAULT_LIBRARY).expanduser().resolve()
    if not interposer.is_file():
        raise CaptureError(f"interception library {interposer} is not a file")
    executable_digest = sha256_file(binary)
    if require_target and executable_digest != pinned["sha256"]:
        raise CaptureError(f"executable {binary} is not the pinned {pinned['target']}")
    selection: dict[str, int] = {}
    for name, value in (("caller_rva", caller_rva), ("mode", mode), ("first", first),
                        ("count", count), ("expected_width", expected_width),
                        ("expected_height", expected_height),
                        ("submissions", submissions), ("max_operations", max_operations),
                        ("max_bytes", max_bytes), ("duration_ms", duration_ms),
                        ("start_clear", start_clear), ("uniform_probe", uniform_probe),
                        ("frames", frames), ("startup", startup)):
        if value is not None:
            low, high = SELECTORS[name]
            selection[name] = _bounded(name, value, low, high)
    if selector_problem := _selection_problem(selection):
        raise CaptureError(selector_problem)
    request = {
        "format": 1,
        "executable": {"path": str(binary), "sha256": executable_digest},
        "library": {"path": str(interposer), "sha256": sha256_file(interposer)},
        "selection": selection,
    }
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "blobs").mkdir()
    with (destination / "request.json").open("x") as file:
        file.write(json.dumps(request, indent=2, sort_keys=True) + "\n")
    return request


def load_request(directory: Path | str) -> dict:
    return json.loads((Path(directory) / "request.json").read_text())


def runtime_environment(directory: Path | str) -> dict:
    request = load_request(directory)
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


def verify(directory: Path | str, *, current: bool = False) -> dict:
    """Validate one completed raw acquisition against its own request.

    `current` additionally re-verifies the installed executable and library
    files; retained evidence is otherwise bound by the prepared digests only.
    """
    return _verify(directory, current=current)[0]


def _verify(directory: Path | str, *, current: bool = False
            ) -> tuple[dict, dict, bytes]:
    """The one acquisition admission operation.

    Returns the summary, parsed request and exact verified observation bytes so
    staging consumes the same record. The source must be quiescent.
    """
    directory = Path(directory).resolve()
    problems: list[str] = []
    try:
        request_bytes = admitted_output_file(directory / "request.json", directory).read_bytes()
        retained = sha256_bytes(request_bytes)
        request = json.loads(request_bytes)
        observation_bytes = admitted_output_file(
            directory / "observation.json", directory).read_bytes()
        observation = json.loads(observation_bytes)
    except (EvidenceError, OSError, ValueError) as error:
        raise CaptureError(f"capture evidence is unreadable: {error}") from error
    if not isinstance(request, dict) or not isinstance(observation, dict):
        raise CaptureError("capture evidence is not an object")
    tier = "synthetic"
    try:
        _verify_request(request, problems, current)
        _verify_observation(request, observation, retained, problems)
        if observation.get("status") == "complete":
            _verify_workload(directory, request, observation, problems)
        elif observation.get("artifacts"):
            _verify_diagnostic(directory, request, observation)
        process = _mapping(observation.get("process"), "process", problems)
        if process.get("sha256") == target()["sha256"]:
            tier = "original-eu4"
            _verify_original_process(process, problems)
            if "submissions" in observation:
                launch = json.loads(admitted_output_file(directory / "launch-receipt.json",
                                                         directory).read_bytes())
                if launch.get("ok") is not True or launch.get("pid") != observation.get("pid") or \
                        launch.get("library_sha256") != process.get("library_sha256"):
                    problems.append("the acquisition has no matching verified isolation receipt")
    except (CaptureError, EvidenceError, OSError, TimeoutError, KeyError, TypeError, ValueError) as error:
        problems.append(f"malformed acquisition record: {type(error).__name__}: {error}")
    summary = {"ok": not problems, "status": observation.get("status"),
               "evidence_tier": tier,
               "artifacts": len(observation.get("artifacts", []))
               if isinstance(observation.get("artifacts"), list) else 0,
               "problems": problems}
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


def _selection_problem(selection: dict) -> str | None:
    if "startup" in selection and "frames" not in selection:
        return "startup needs a frame boundary"
    if "frames" in selection and selection.keys() & {
            "submissions", "caller_rva", "start_clear", "mode", "first", "count",
            "expected_width", "expected_height"}:
        return "frame acquisition cannot use draw or clear selectors"
    if "start_clear" in selection and selection.keys() & {"mode", "first", "count"}:
        return "a clear start cannot use draw selectors"
    return None


def _verify_request(request: dict, problems: list[str], current: bool) -> None:
    if request.get("format") != 1 or not _integer(request.get("format")):
        problems.append("the request format is not supported")
    for role in ("executable", "library"):
        entry = _mapping(request.get(role), f"request {role}", problems)
        path = entry.get("path")
        digest = entry.get("sha256")
        if not isinstance(path, str) or not path or not _digest(digest):
            problems.append(f"the request {role} identity is malformed")
            continue
        if current:
            try:
                actual = sha256_file(Path(path))
            except OSError:
                actual = None
            if actual != digest:
                problems.append(
                    f"the installed {role} does not match its retained digest")
    selection = _mapping(request.get("selection"), "request selection", problems)
    if selector_problem := _selection_problem(selection):
        problems.append(selector_problem)
    for key, value in selection.items():
        if key not in SELECTORS:
            problems.append(f"the request selector {key} is unknown")
        elif not _integer(value) or \
                not SELECTORS[key][0] <= value <= SELECTORS[key][1]:
            problems.append(f"the request selector {key} is malformed")


def _verify_observation(request: dict, observation: dict,
                        retained: str, problems: list[str]) -> None:
    if observation.get("request_sha256") != retained:
        problems.append("the observation is not bound to the retained request")
    if observation.get("status") != "complete":
        problems.append(f"status is {observation.get('status')!r}: "
                        f"{observation.get('reason', '')}")
    process = _mapping(observation.get("process"), "process", problems)
    for role, key in (("executable", "sha256"), ("library", "library_sha256")):
        entry = _mapping(request.get(role), f"request {role}", problems)
        if process.get(key) != entry.get("sha256"):
            problems.append(f"the observed {role} is not the requested {role}")
    if not isinstance(process.get("architecture"), str) or \
            not isinstance(process.get("macos_build"), str) or \
            not process.get("macos_build"):
        problems.append("the process provenance is incomplete")
    selection = request.get("selection") or {}
    if "caller_rva" in selection and _integer(selection["caller_rva"]):
        if process.get("caller_rva") != f"0x{selection['caller_rva']:x}":
            problems.append("the observed caller does not satisfy the request")

    if observation.get("status") == "complete":
        legacy_gl_context(observation.get("context"))


def _verify_continuity(event: dict, selection: dict, problems: list[str]) -> None:
    before_continuity = _mapping(event.get("before"), "before continuity", problems)
    after = _mapping(event.get("after"), "after observation", problems)
    for field in CONTINUITY_FIELDS:
        if field not in before_continuity or field not in after:
            problems.append(f"continuity field {field} is missing")
        elif type(before_continuity[field]) is not type(after[field]) or \
                before_continuity[field] != after[field]:
            problems.append(f"continuity failed on {field}")
    if not _address(before_continuity.get("context")):
        problems.append("the context witness is invalid")
    drawable = before_continuity.get("draw_framebuffer") == 0
    if not _integer(before_continuity.get("attachment_name")) or \
            not (0 if drawable else 1) <= before_continuity["attachment_name"] <= 0xFFFFFFFF:
        problems.append("the attachment witness is invalid")
    for field in ("draw_framebuffer", "read_framebuffer"):
        if not _integer(before_continuity.get(field)) or \
                before_continuity[field] < 0:
            problems.append(f"the continuity witness has no valid {field}")
    if not _integer(before_continuity.get("read_buffer")):
        problems.append("the continuity witness has no valid read_buffer")
    if before_continuity.get("framebuffer_status") != 0x8CD5:
        problems.append("the observed framebuffer is not complete")
    if (before_continuity.get("attachment_type"), before_continuity.get("draw_buffer")) != (
            (0, 0x405) if drawable else (0x1702, 0x8CE0)):
        problems.append("the observed attachment is not the supported colour target")
    if before_continuity.get("draw_framebuffer") != \
            before_continuity.get("read_framebuffer"):
        problems.append("the observed draw and read framebuffers differ")
    if before_continuity.get("format") != 0x8058:
        problems.append("the observed target is not RGBA8")
    if before_continuity.get("attachment_level") != 0:
        problems.append("the observed attachment level is not zero")
    if not _integer(before_continuity.get("samples")) or \
            before_continuity["samples"] not in (0, 1):
        problems.append("the observed sample count is invalid")
    if before_continuity.get("depth_type") != 0 or \
            before_continuity.get("stencil_type") != 0:
        problems.append("the observed target has a depth or stencil attachment")
    width = before_continuity.get("width")
    height = before_continuity.get("height")
    if not _integer(width) or not _integer(height) or \
            not 1 <= width <= 8192 or not 1 <= height <= 8192:
        problems.append("the observed attachment has no usable extent")
        width = height = 0
    for key, value in (("expected_width", width), ("expected_height", height)):
        if key in selection and selection[key] != value:
            problems.append(f"the observed {key} does not satisfy the request")

def _verify_workload(directory: Path, request: dict, observation: dict,
                     problems: list[str]) -> None:
    files, workload, images = _capture_members(directory, observation)
    for _ in _resource_members(directory, workload, files):
        pass
    with TemporaryDirectory(prefix="eu4-capture-admission-") as output:
        status = replay("gl", directory, Path(output), timeout=30, capture_admission=True)
    if not status["ok"]:
        problems.append("native capture admission failed: " +
                        str(status.get("reason") or status.get("stderr") or status["exit_code"]))
        return
    selection = request["selection"]
    ops = workload["operations"]
    target_by_id = {row["id"]: row for row in workload["targets"]}
    frame_request = selection.get("frames", 0)
    frame_keys = []
    drawable = None
    declared = {row["id"] for row in workload["resources"]}
    relations = _relations(workload)
    used = set(relations["consumers"])
    used.update(stage["source"] for program in workload["programs"]
                for stage in (program["vertex"], program["fragment"]))
    used.update(t["initial_color"]["blob"] for t in workload["targets"]
                if "initial_color" in t)
    if used != declared:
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
                   "operation_count": selection.get("max_operations",
                                                    4096 if frame_request else selection.get("submissions", 1)),
                   "retained_bytes": selection.get("max_bytes", 256 * 2**20)}
        for key, maximum in bounded.items():
            value = observation.get(key)
            if not _integer(value) or not 0 <= value <= maximum:
                problems.append(f"the acquisition exceeds or omits {key}")
        retained = sum(row["bytes"] for row in files.values()) + sum(
            row["bytes"] for row in workload["resources"])
        if observation.get("retained_bytes") != retained:
            problems.append("retained byte count disagrees with the artifacts")
        if observation.get("operation_count") != len(ops) or \
                observation.get("stop") != ("frame_count" if frame_request else "submission_count") or \
                observation.get("requested_boundary_reached") is not True:
            problems.append("the operation count or stopping boundary disagrees")
        for field in ("pid", "thread"):
            if not _integer(observation.get(field)) or observation[field] <= 0:
                problems.append(f"invalid acquisition {field}")
    expected = selection.get("submissions", 1)
    if not isinstance(events, list) or not events or \
            not _integer(observation.get("submission_count")) or \
            observation["submission_count"] != len(events) or \
            (not frame_request and len(events) != expected):
        raise EvidenceError("the submission sequence does not satisfy the requested boundary")

    for row in observation.get("lifecycle", []):
        edge = row["before_submission"]
        if not _integer(edge) or not 0 <= edge < len(events) or \
                row["kind"] not in ("buffer", "texture") or \
                row["action"] not in ("storage", "content", "delete") or \
                not _integer(row["name"]) or row["name"] <= 0 or \
                not _integer(row["generation"]) or row["generation"] < 0:
            raise EvidenceError("the resource lifecycle witness is malformed")
    allocations = {"buffers": {}, "textures": {}}
    offset = 0
    context = None
    for sequence, event in enumerate(events):
        end = event["operation_end"]
        if event["sequence"] != sequence or event["first_operation"] != offset or \
                event["forwarded"] is not True or not _integer(end) or not offset < end <= len(ops):
            raise EvidenceError("the submission sequence has broken operation continuity")
        if event.get("thread") != observation.get("thread"):
            problems.append("submission thread disagrees with the transaction")
        start_selection = selection if sequence == 0 else {}
        before = event["before"]
        op = ops[end - 1]
        if op["kind"] == "frame":
            if not frame_request or end != offset + 1 or drawable is None or \
                    event.get("kind") != "NSOpenGLContext.flushBuffer" or \
                    event.get("side") != "before_swap" or event.get("frame") != len(frame_keys) or \
                    before.get("context") != context or before.get("draw_framebuffer") != 0:
                raise EvidenceError("the presentation witness has broken continuity")
            frame_keys.append((end - 1, drawable))
            offset = end
            continue
        _verify_continuity(event, start_selection, problems)
        context = before["context"] if context is None else context
        if before["context"] != context:
            problems.append("submission context disagrees with the transaction")
        if before["draw_framebuffer"] == 0:
            drawable = list(target_by_id).index(op["target"])
        kind = "clear" if event.get("kind") == "glClear" else "draw"
        if op["kind"] != kind or any(row["kind"] not in ("buffer_update", "texture_update")
                                    for row in ops[offset:end - 1]):
            raise EvidenceError("canonical operations disagree with the native submission")
        offset = end
        target = target_by_id[op["target"]]
        for field in ("width", "height"):
            if target[field] != before[field]:
                problems.append(f"the target {field} disagrees with the attachment")
        if target["internal_format"] != before["format"] or target["samples"] != 1 or \
                target["depth_bits"] != 0 or target["stencil_bits"] != 0:
            problems.append("the target format, samples or attachments disagree with continuity")
        if kind == "clear":
            if sequence == 0 and not selection.get("start_clear"):
                problems.append("the observed start does not satisfy the request")
            continue
        for kind, field in (("buffers", "native_buffers"), ("textures", "native_textures")):
            if "submissions" not in observation:
                continue
            identities = event[kind]
            native = event[field]
            if len(identities) != len(native) or len(set(native)) != len(native):
                raise EvidenceError("native allocations do not match canonical resources")
            for identity, witness in zip(identities, native, strict=True):
                if not re.fullmatch(r"(buffer|texture)/[1-9][0-9]*/[0-9]+", witness) or \
                        allocations[kind].setdefault(identity, witness) != witness:
                    raise EvidenceError("a resource has conflicting native allocation witnesses")
        attributes, uniforms, samplers = (op[k] for k in ("attributes", "uniforms", "samplers"))
        for field, count in (("active_attributes", len(attributes)),
                             ("active_uniforms", len(uniforms) + len(samplers))):
            if not _integer(event.get(field)) or event[field] != count:
                problems.append(f"{field} disagrees with acquired descriptors")
        bindings = op["texture_bindings"]
        if {item["unit"] for item in bindings} != {item["unit"] for item in samplers}:
            problems.append("captured texture bindings and sampler units disagree")
        for field in ("mode", "first", "count"):
            if field in start_selection and op["draw"][field] != start_selection[field]:
                problems.append(f"the observed {field} does not satisfy the request")
    if offset != len(ops):
        problems.append("the workload has operations outside the witnessed sequence")
    if frame_request:
        start = "context_activation" if selection.get("startup") else "after_present"
        if len(frame_keys) != frame_request or ops[-1]["kind"] != "frame" or \
                observation.get("start") != start:
            problems.append("the presentation boundaries disagree with the request")
    else:
        frame_keys = [(offset - 1, list(target_by_id).index(ops[-1]["target"]))]
    if [(image["operation"], image["target"]) for image in images] != frame_keys:
        problems.append("the observation has the wrong operation or target association")


def _verify_diagnostic(directory: Path, request: dict, observation: dict) -> None:
    events = observation["submissions"]
    images = {event["image"]: event for event in events if "image" in event}
    records = observation["artifacts"]
    seen = set()
    retained = 0
    for record in records:
        name = record["path"]
        event = images.get(name)
        if name in seen or not event or not re.fullmatch(r"frame-[0-9]+-pre\.bgra", name):
            raise EvidenceError("diagnostic image has no unique presentation witness")
        before = event["before"]
        if event["forwarded"] is not True or event["side"] != "before_swap" or \
                record["bytes"] != before["width"] * before["height"] * 4:
            raise EvidenceError("diagnostic presentation witness disagrees with the image")
        verified_file(directory, name, record["bytes"], record["sha256"])
        retained += record["bytes"]
        seen.add(name)
    controls = seen | {"request.json", "observation.json"}
    if len(_identities(directory, controls)) != len(controls):
        raise EvidenceError("diagnostic evidence aliases a control artifact")
    if retained > request["selection"].get("max_bytes", 256 * 2**20):
        raise EvidenceError("diagnostic evidence exceeds the retained byte limit")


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
    if len(paths) != len(images) or paths & {"request.json", "observation.json",
                                           "workload.json", "observations.json"} or \
            set(files) != paths | {"workload.json"} | ({"observations.json"} & files.keys()):
        raise EvidenceError("capture observation artifacts are incomplete or aliased")
    controls = _identities(directory, set(files) | {"request.json", "observation.json"})
    if len(controls) != len(files) + 2:
        raise EvidenceError("control artifacts alias each other")
    for image in images:
        index = image["target"]
        if not _integer(index) or not 0 <= index < len(workload["targets"]):
            raise EvidenceError("observation has an invalid target")
        target = workload["targets"][index]
        extent = target["width"] * target["height"] * 4
        file = files[image["file"]]
        if file["bytes"] != extent or image["sha256"] != file["sha256"] or any(
                image[key] != target[key] for key in ("width", "height")):
            raise EvidenceError("observation has the wrong semantic extent or digest")
        if image["layout"] != "BGRA8" or image["origin"] != "lower_left":
            raise EvidenceError("observation has the wrong layout or origin")
        verified_file(directory, image["file"], extent, image["sha256"])
    return files, workload, images


def _identities(directory: Path, paths) -> set:
    statuses = [admitted_output_file(directory / path, directory).stat() for path in paths]
    return {(status.st_dev, status.st_ino) for status in statuses}


def _resource_members(directory: Path, workload: dict, files: dict):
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
    if destination == evidence_root():
        raise CaptureError("staging destination must not be the evidence root")
    summary, request, observation = _verify(source)
    if not summary["ok"]:
        raise CaptureError("the acquisition is not admissible: " +
                           "; ".join(summary["problems"]))
    if summary["evidence_tier"] != "original-eu4":
        raise CaptureError("only an original-EU4 acquisition can become protected evidence")
    if not request["selection"].keys() & {"caller_rva", "frames"}:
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
    input_dir.mkdir(parents=True)
    reference_dir.mkdir(parents=True)
    manifest = verified_file(source, "workload.json", manifest_record["bytes"],
                             manifest_record["sha256"])
    _write_file(input_dir / "workload.json", manifest)
    staged = {input_dir / "workload.json": manifest_record["sha256"]}
    members = []
    for record, data in _resource_members(source, workload, files):
        relative = record["blob"]
        path = input_dir / relative
        _write_file(path, data)
        staged[path] = record["sha256"]
        members.append({"id": record["id"], "path": relative,
                        "bytes": record["bytes"], "sha256": record["sha256"]})
    references = []
    for image in images:
        source_name = image["file"]
        name_in_reference = "post.bgra" if len(images) == 1 and not document.get("frame_count") else source_name
        artifact = files[source_name]
        data = verified_file(source, source_name, artifact["bytes"], artifact["sha256"])
        path = reference_dir / name_in_reference
        _write_file(path, data)
        staged[path] = artifact["sha256"]
        references.append(dict(image, file=name_in_reference, bytes=len(data)))
    if document.get("frame_count"):
        data = verified_file(source, "observations.json", files["observations.json"]["bytes"],
                             files["observations.json"]["sha256"])
        _write_file(reference_dir / "observations.json", data)
    for path, identity in staged.items():
        if sha256_file(path) != identity:
            raise CaptureError(f"staged bytes do not match their identity: {path}")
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
    import_dir.mkdir(parents=True)
    _write_file(import_dir / f"{name}.json",
                (json.dumps(record, indent=2, sort_keys=True) + "\n").encode())
    return {"name": name, "source": str(source), "output": str(destination),
            "workload_sha256": manifest_record["sha256"],
            "reference_sha256": references[-1]["sha256"],
            "resources": len(members), "import_record": f"import/{name}.json"}


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as file:
        file.write(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser("prepare", help="write a bounded request")
    prepare_parser.add_argument("--out", required=True, type=Path)
    prepare_parser.add_argument("--executable", type=Path)
    prepare_parser.add_argument("--library", type=Path)
    prepare_parser.add_argument("--caller-rva", type=lambda text: int(text, 0))
    prepare_parser.add_argument("--mode", type=int)
    prepare_parser.add_argument("--first", type=int)
    prepare_parser.add_argument("--count", type=int)
    prepare_parser.add_argument("--expected-width", type=int)
    prepare_parser.add_argument("--expected-height", type=int)
    for bound in ("submissions", "max-operations", "max-bytes", "duration-ms", "uniform-probe", "frames"):
        prepare_parser.add_argument("--" + bound, type=int)
    prepare_parser.add_argument("--start-clear", action="store_const", const=1)
    prepare_parser.add_argument("--startup", action="store_const", const=1)
    prepare_parser.add_argument("--require-target", action="store_true")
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
            result = prepare(
                arguments.out, executable=arguments.executable,
                library=arguments.library, caller_rva=arguments.caller_rva,
                mode=arguments.mode, first=arguments.first, count=arguments.count,
                expected_width=arguments.expected_width,
                expected_height=arguments.expected_height,
                require_target=arguments.require_target, submissions=arguments.submissions,
                max_operations=arguments.max_operations, max_bytes=arguments.max_bytes,
                duration_ms=arguments.duration_ms, start_clear=arguments.start_clear,
                uniform_probe=arguments.uniform_probe, frames=arguments.frames,
                startup=arguments.startup)
            accepted = True
        elif arguments.command == "stage":
            result = stage_evidence(
                arguments.input, arguments.out, name=arguments.name,
                acquisition_revision=arguments.acquisition_revision)
            accepted = True
        else:
            result = verify(arguments.out, current=arguments.current)
            accepted = result["ok"]
    except (CaptureError, EvidenceError, OSError) as refused:
        print(f"capture refused: {refused}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if accepted else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
