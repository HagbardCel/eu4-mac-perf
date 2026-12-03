"""Capture preparation and raw-acquisition verification for one GL draw.

Operator-side only: validate a bounded request, retain executable and library
identity, establish a fresh output destination, and verify that a completed
acquisition retains every consumed resource and corresponds to its request.
This is raw-acquisition verification, not independent rendering qualification.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys

from tools.evidence import (EvidenceError, admit_output, sha256_bytes,
                            sha256_file, verified_file)

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_PATH = REPO_ROOT / "docs/knowledge/target.json"
DEFAULT_LIBRARY = REPO_ROOT / ".build/x86_64/libeu4-gl-capture.dylib"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
CONTEXT = re.compile(r"^0x[0-9a-fA-F]+$")
SELECTORS = {"caller_rva": (0, 2**63 - 1), "mode": (0, 0xFFFF),
             "first": (0, 0x7FFFFFFF), "count": (1, 0x7FFFFFFF),
             "expected_width": (1, 8192), "expected_height": (1, 8192)}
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
            require_target: bool = False) -> dict:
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
                        ("expected_height", expected_height)):
        if value is not None:
            low, high = SELECTORS[name]
            selection[name] = _bounded(name, value, low, high)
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


def _number(value) -> bool:
    if isinstance(value, int) and not isinstance(value, bool):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _digest(value) -> bool:
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def _mapping(value, name: str, problems: list[str]) -> dict:
    if not isinstance(value, dict):
        problems.append(f"{name} is missing or malformed")
        return {}
    return value


def _vector(count: int, predicate):
    def check(value) -> bool:
        return isinstance(value, list) and len(value) == count and \
            all(predicate(item) for item in value)
    return check


def _require(problems: list[str], record: dict, name: str, *groups) -> None:
    """Check groups of fields against ordinary predicates."""
    for fields, predicate in groups:
        for field in fields:
            if not predicate(record.get(field)):
                problems.append(f"{name} has no valid {field}")


def verify(directory: Path | str, *, current: bool = False) -> dict:
    """Validate one completed raw acquisition against its own request.

    `current` additionally re-verifies the installed executable and library
    files; retained evidence is otherwise bound by the prepared digests only.
    """
    directory = Path(directory).resolve()
    problems: list[str] = []
    try:
        request_bytes = (directory / "request.json").read_bytes()
        retained = sha256_bytes(request_bytes)
        request = json.loads(request_bytes)
        observation = json.loads((directory / "observation.json").read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise CaptureError(f"capture evidence is unreadable: {error}") from error
    if not isinstance(request, dict) or not isinstance(observation, dict):
        raise CaptureError("capture evidence is not an object")
    pinned = target()
    tier = "synthetic"
    try:
        _verify_request(request, problems, current)
        _verify_observation(directory, request, observation, retained, problems)
        process = _mapping(observation.get("process"), "process", problems)
        if process.get("sha256") == pinned["sha256"]:
            tier = "original-eu4"
            if process.get("architecture") != "x86_64":
                problems.append("the pinned original must be observed as x86_64")
    except (KeyError, TypeError, ValueError, IndexError) as error:
        problems.append(f"malformed acquisition record: {type(error).__name__}: {error}")
    return {"ok": not problems, "status": observation.get("status"),
            "evidence_tier": tier,
            "artifacts": len(observation.get("artifacts", []))
            if isinstance(observation.get("artifacts"), list) else 0,
            "problems": problems}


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
    for key, value in selection.items():
        if key not in SELECTORS:
            problems.append(f"the request selector {key} is unknown")
        elif not _integer(value) or \
                not SELECTORS[key][0] <= value <= SELECTORS[key][1]:
            problems.append(f"the request selector {key} is malformed")


def _verify_observation(directory: Path, request: dict, observation: dict,
                        retained: str, problems: list[str]) -> None:
    if observation.get("request_sha256") != retained:
        problems.append("the observation is not bound to the retained request")
    if observation.get("status") != "complete":
        problems.append(f"status is {observation.get('status')!r}: "
                        f"{observation.get('reason', '')}")
    verdict = _mapping(observation.get("continuity"), "continuity", problems)
    if verdict.get("established") is not True:
        problems.append("a completed acquisition did not establish continuity")
    counter = observation.get("submission_count")
    if not _integer(counter) or counter != 1:
        problems.append("the transaction does not record exactly one submission")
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

    before = _mapping(observation.get("before"), "before observation", problems)
    after = _mapping(observation.get("after"), "after observation", problems)
    before_continuity = _mapping(before.get("continuity"),
                                 "before continuity", problems)
    for field in CONTINUITY_FIELDS:
        if field not in before_continuity or field not in after:
            problems.append(f"continuity field {field} is missing")
        elif type(before_continuity[field]) is not type(after[field]) or \
                before_continuity[field] != after[field]:
            problems.append(f"continuity failed on {field}")
    witness = before_continuity.get("context")
    if not isinstance(witness, str) or CONTEXT.fullmatch(witness) is None or \
            int(witness, 16) == 0:
        problems.append("the context witness is invalid")
    if not _integer(before_continuity.get("attachment_name")) or \
            not 1 <= before_continuity["attachment_name"] <= 0xFFFFFFFF:
        problems.append("the attachment witness is invalid")
    for field in ("draw_framebuffer", "read_framebuffer"):
        if not _integer(before_continuity.get(field)) or \
                before_continuity[field] == 0:
            problems.append(f"the continuity witness has no valid {field}")
    if not _integer(before_continuity.get("read_buffer")):
        problems.append("the continuity witness has no valid read_buffer")
    if before_continuity.get("framebuffer_status") != 0x8CD5:
        problems.append("the observed framebuffer is not complete")
    if before_continuity.get("attachment_type") != 0x1702 or \
            before_continuity.get("draw_buffer") != 0x8CE0:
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

    draw = _mapping(before.get("draw"), "draw", problems)
    _require(problems, draw, "draw",
             (("mode", "index_type", "index_buffer", "index_offset",
               "base_vertex", "instance_count"), _integer),
             (("indexed",), lambda value: isinstance(value, bool)))
    if draw.get("mode") not in (4, 5, 6) or \
            not _integer(draw.get("first")) or \
            not _integer(draw.get("count")) or \
            not SELECTORS["first"][0] <= draw["first"] <= SELECTORS["first"][1] or \
            not SELECTORS["count"][0] <= draw["count"] <= SELECTORS["count"][1]:
        problems.append("the observed draw arguments are outside the supported domain")
    if draw.get("indexed") is not False or draw.get("index_type") != 0 or \
            draw.get("base_vertex") != 0 or draw.get("instance_count") != 1:
        problems.append("the observed draw is not a supported non-indexed draw")
    for key in ("mode", "first", "count"):
        if key in selection and selection[key] != draw.get(key):
            problems.append(f"the observed {key} does not satisfy the request")

    state = _mapping(before.get("state"), "state", problems)
    _require(problems, state, "state",
             (("blend", "depth_test", "depth_write", "stencil_test", "cull",
               "dither", "scissor", "multisample", "framebuffer_srgb",
               "logic_op", "alpha_test", "polygon_offset_fill"),
              lambda value: isinstance(value, bool)),
             (("color_mask",), _vector(4, lambda value: _integer(value) and
                                       value in (0, 1))),
             (("depth_range",), _vector(2, _number)),
             (("viewport", "scissor_box"), _vector(4, _integer)),
             (("polygon_mode",), _vector(2, _integer)),
             (("blend_src_rgb", "blend_dst_rgb", "blend_src_alpha",
               "blend_dst_alpha", "blend_eq_rgb", "blend_eq_alpha",
               "depth_func", "stencil_func", "stencil_ref",
               "stencil_value_mask", "stencil_fail", "stencil_zfail",
               "stencil_zpass", "stencil_write_mask", "cull_mode",
               "front_face", "logic_mode", "alpha_func"), _integer),
             (("alpha_ref", "polygon_offset_factor", "polygon_offset_units"),
              _number))
    context = _mapping(observation.get("context"), "context", problems)
    _require(problems, context, "context",
             (("vendor", "renderer", "version"),
              lambda value: isinstance(value, str) and bool(value)),
             (("profile",), _integer))
    if context.get("profile") != 4096:
        problems.append("the observed context is not the legacy profile")
    target_record = _mapping(before.get("target"), "target", problems)
    _require(problems, target_record, "target",
             (("width", "height", "internal_format", "samples"), _integer),
             (("srgb",), lambda value: isinstance(value, bool)),
             (("color_bits",), _vector(4, _integer)))
    if target_record.get("width") != width or target_record.get("height") != height:
        problems.append("the target declaration disagrees with the attachment")
    if target_record.get("internal_format") != 0x8058 or \
            target_record.get("srgb") is not False or \
            target_record.get("color_bits") != [8, 8, 8, 8]:
        problems.append("the target is not the supported RGBA8 non-sRGB format")
    if target_record.get("internal_format") != before_continuity.get("format"):
        problems.append("the target format disagrees with the attachment")
    if target_record.get("samples") != 1:
        problems.append("the target sample count is not single-sample")
    resources = _mapping(before.get("resources"), "resources", problems)
    for identity, record in resources.items():
        record = _mapping(record, f"resource {identity}", problems)
        if not _integer(record.get("bytes")) or record["bytes"] < 1:
            problems.append(f"resource {identity} has no byte extent")
        if not _digest(record.get("sha256")):
            problems.append(f"resource {identity} has no valid identity")
        try:
            verified_file(directory, f"blobs/{identity}.bin", record.get("bytes"),
                          record.get("sha256"))
        except (EvidenceError, OSError, TypeError) as error:
            problems.append(f"resource {identity} is not retained: {error}")
    counts = _mapping(before.get("counts"), "counts", problems)
    attributes = _mapping(before.get("attributes"), "attributes", problems)
    uniforms = _mapping(before.get("uniforms"), "uniforms", problems)
    samplers = _mapping(before.get("samplers"), "samplers", problems)
    if not _integer(counts.get("attributes")) or \
            counts["attributes"] != len(attributes):
        problems.append("the attribute observation count does not match")
    if not _integer(counts.get("uniforms")) or \
            counts["uniforms"] != len(uniforms) + len(samplers):
        problems.append("the uniform observation count does not match")
    referenced = {"shader-vertex", "shader-fragment"}
    for name, attribute in attributes.items():
        attribute = _mapping(attribute, f"attribute {name}", problems)
        identity = attribute.get("buffer")
        if not isinstance(identity, str) or not identity.startswith("buffer-") or \
                identity not in resources:
            problems.append(f"attribute {name} has no retained buffer")
        else:
            referenced.add(identity)
        _require(problems, attribute, f"attribute {name}",
                 (("location", "enabled", "components", "gl_type", "stride",
                   "offset", "normalized", "integer", "divisor"), _integer))
        if attribute.get("enabled") != 1 or attribute.get("integer") != 0 or \
                attribute.get("divisor") != 0 or \
                attribute.get("normalized") not in (0, 1, False, True):
            problems.append(f"attribute {name} is not a supported enabled attribute")
        if not _integer(attribute.get("components")) or \
                not 1 <= attribute["components"] <= 4:
            problems.append(f"attribute {name} has malformed components")
    for name, uniform in uniforms.items():
        uniform = _mapping(uniform, f"uniform {name}", problems)
        identity = uniform.get("resource")
        if not isinstance(identity, str) or not identity.startswith("uniform-") or \
                identity not in resources:
            problems.append(f"uniform {name} has no retained payload")
            continue
        referenced.add(identity)
        if not _integer(uniform.get("components")) or \
                not 1 <= uniform["components"] <= 4 or \
                not _integer(uniform.get("elements")) or uniform["elements"] < 1:
            problems.append(f"uniform {name} has malformed dimensions")
            continue
        extent = uniform["components"] * uniform["elements"] * 4
        if resources[identity]["bytes"] != extent:
            problems.append(f"uniform {name} has the wrong payload extent")
    textures = _mapping(before.get("textures"), "textures", problems)
    bindings = _mapping(before.get("texture_bindings"), "texture bindings",
                        problems)
    used = set()
    for unit, binding in bindings.items():
        binding = _mapping(binding, f"texture binding {unit}", problems)
        identity = binding.get("texture")
        sampler = _mapping(binding.get("sampler"), "sampler state", problems)
        if not isinstance(identity, str) or not identity.startswith("texture-") \
                or identity not in textures or identity not in resources:
            problems.append(f"texture binding {unit} has no retained texture")
            continue
        referenced.add(identity)
        texture = _mapping(textures[identity], f"texture {identity}", problems)
        _require(problems, texture, f"texture {identity}",
                 (("target", "base_level", "max_level", "level", "width",
                   "height", "internal_format", "layout", "row_stride"),
                  _integer))
        if texture.get("target") != 0x0DE1 or texture.get("layout") != 0 or \
                texture.get("level") != 0 or texture.get("base_level") != 0:
            problems.append(f"texture {identity} is not a supported 2D level-0 texture")
        if not _integer(texture.get("width")) or texture["width"] < 1 or \
                not _integer(texture.get("height")) or texture["height"] < 1:
            problems.append(f"texture {identity} has a malformed extent")
            continue
        if texture.get("internal_format") != 0x8058:
            problems.append(f"texture {identity} is not RGBA8")
        if texture.get("row_stride") != texture["width"] * 4:
            problems.append(f"texture {identity} has an inconsistent row stride")
        if resources[identity]["bytes"] != texture["row_stride"] * texture["height"]:
            problems.append(f"texture {identity} has the wrong payload extent")
        _require(problems, sampler, f"sampler {unit}",
                 (("min_filter", "mag_filter", "wrap_s", "wrap_t", "wrap_r",
                   "compare_mode", "compare_func"), _integer),
                 (("min_lod", "max_lod", "lod_bias", "anisotropy"), _number))
        used.add(identity)
    if used != set(textures):
        problems.append("a texture resource is not referenced by a binding")
    sampler_units = set()
    for name, unit in samplers.items():
        if not _integer(unit) or str(unit) not in bindings:
            problems.append(f"sampler {name} has no texture binding")
        else:
            sampler_units.add(str(unit))
    if set(bindings) != sampler_units:
        problems.append("texture bindings and sampler units disagree")
    missing = sorted(referenced - set(resources))
    extra = sorted(set(resources) - referenced)
    if missing:
        problems.append("descriptor references have no retained resource: " +
                        ", ".join(missing))
    if extra:
        problems.append("retained resources have no descriptor reference: " +
                        ", ".join(extra))

    artifacts = observation.get("artifacts")
    if not isinstance(artifacts, list):
        problems.append("no observation artifacts are declared")
        artifacts = []
    declared = {}
    for artifact in artifacts:
        artifact = _mapping(artifact, "artifact", problems)
        relative = artifact.get("path")
        if not isinstance(relative, str) or not relative or relative in declared:
            problems.append("an artifact path is missing or duplicated")
            continue
        declared[relative] = artifact
    required = {
        "observed-0-restore.bgra": width * height * 4 if width and height else None,
        "observed-0-post.bgra": width * height * 4 if width and height else None,
        "observed-context.txt": None,
    }
    if set(declared) != set(required):
        missing = sorted(set(required) - set(declared))
        extra = sorted(set(declared) - set(required))
        if missing:
            problems.append("required artifacts are missing: " + ", ".join(missing))
        if extra:
            problems.append("unexpected artifacts are declared: " + ", ".join(extra))
    for relative, extent in required.items():
        artifact = declared.get(relative)
        if artifact is None:
            continue
        try:
            data = verified_file(directory, relative, artifact.get("bytes"),
                                 artifact.get("sha256"))
        except (EvidenceError, OSError, TypeError) as error:
            problems.append(f"artifact {relative} is not retained: {error}")
            continue
        if _integer(extent) and len(data) != extent:
            problems.append(f"artifact {relative} has the wrong semantic extent")
        if relative == "observed-context.txt":
            lines = data.decode("utf-8", "replace").splitlines()
            observed = context
            if len(lines) != 4 or lines[0] != observed.get("vendor") or \
                    lines[1] != observed.get("renderer") or \
                    lines[2] != observed.get("version") or \
                    lines[3] != str(observed.get("profile")):
                problems.append("the context artifact disagrees with the retained context")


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
    prepare_parser.add_argument("--require-target", action="store_true")
    verify_parser = commands.add_parser("verify", help="validate a completed capture")
    verify_parser.add_argument("--out", required=True, type=Path)
    verify_parser.add_argument("--current", action="store_true",
                               help="also re-verify the installed executable and library")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "prepare":
            result = prepare(
                arguments.out, executable=arguments.executable,
                library=arguments.library, caller_rva=arguments.caller_rva,
                mode=arguments.mode, first=arguments.first, count=arguments.count,
                expected_width=arguments.expected_width,
                expected_height=arguments.expected_height,
                require_target=arguments.require_target)
        else:
            result = verify(arguments.out, current=arguments.current)
    except (CaptureError, EvidenceError) as refused:
        print(f"capture refused: {refused}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if arguments.command == "prepare" or result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
