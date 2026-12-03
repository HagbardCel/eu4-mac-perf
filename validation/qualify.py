"""Independent qualification of one immutable candidate commit.

Runs from an approved, clean validator checkout that is not the candidate
checkout. This revision owns case selection, evidence identities, the workload
loader, adapters, observer, comparison, compiler invocation and verdict; the
candidate supplies only ALLOWLIST. Trusted and candidate code share an address
space, so this is practical independence, not adversarial isolation. A
self-test never produces an aggregate pass.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from tools.compare import canonical_pixels, compare_pixels
from tools.evidence import (EvidenceError, admit_output,
                            admitted_output_file, root,
                            sha256_bytes, sha256_file, workload_resource)
from validation import function_compare
from validation import worker

REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST = (
    "renderer/engine/gfx_set_constant_buffer.cpp",
    "renderer/engine/gfx_set_constant_buffer.hpp",
    "renderer/gl/backend.c",
    "renderer/gl/backend.h",
    "renderer/metal/backend.mm",
    "renderer/metal/backend.h",
    "renderer/metal/shaders.metal",
    "renderer/draw_semantics.h",
    "tools/shader_translate.py",
)

# The engine declaration is a trusted ABI: a candidate may implement it but may
# not redefine it without review.
TRUSTED_ABI = (
    "renderer/engine/gfx_set_constant_buffer.hpp",
    "renderer/gl/backend.h",
    "renderer/metal/backend.h",
)

CASES = {
    "synthetic-gl": {
        "kind": "gl-draw",
        "workload": "synthetic-gl",
        "input_sha256": "ccbf446a41174405ad90053209dea06ce4b5f5186c585336d65ad5a64bbda452",
        "architecture": "arm64",
        "reference": {"member": "expected.bgra", "layout": "BGRA8",
                      "origin": "lower_left",
                      "sha256": "e5f58358cc2305886bae06af04a2c55098b36d97e2e9eb01dbd9e4cef885b0a7"},
        "seed": {"sha256": "fec0f57de0b19bc7dacb5b0fc3de7b56fc68dfdbeeebc8f9f4c506bf6e821c77",
                 "layout": "BGRA8", "origin": "lower_left"},
        "pixels": 16,
        "contribution": None,
        "environment": {"vendor": "Apple", "renderer": "Apple M5 Max",
                        "version": "2.1 Metal - 91.7", "context_profile": "4096"},
    },
    "offscreen": {
        "kind": "gl-draw",
        "workload": "offscreen",
        "input_sha256": "798a38e6de22e30541ea225f0242af72c943209cf1734eed805a7303ac693f08",
        "architecture": "x86_64",
        "reference": {"member": "post.bgra", "layout": "RGBA8",
                      "origin": "lower_left",
                      "sha256": "63c6d8c04571f84843ead7f8326b441ce85dcbc98ca9d6625003fdfdb593aad0"},
        "seed": {"sha256": "e139eeac793146caccdfa4f6735bc1d16e81a96c57916084e501ffec5acd1c2a",
                 "layout": "RGBA8", "origin": "lower_left"},
        "pixels": 482112,
        "contribution": 482112,
        "environment": {"vendor": "Apple", "renderer": "Apple M5 Max",
                        "version": "2.1 Metal - 91.7", "context_profile": "4096"},
        "macos_build": "26A434",
    },
    "sprite": {
        "kind": "metal-draw",
        "workload": "sprite",
        "input_sha256": "dc39bae2ea9d5304f4ce164a52f2ee0c572d30d8a67e3d9dfdf7404575d235d4",
        "architecture": "arm64",
        "reference": {"member": "post.bgra", "layout": "BGRA8",
                      "origin": "lower_left",
                      "sha256": "9cff01cae22e91013b715bf59cb392ee0c9b33450d1497dc1e1c16482403784c"},
        "seed": {"sha256": "c25baa6812776eeead3be5ef3c9a5fd265575f71fe10bb1419b464f307dee86a",
                 "layout": "BGRA8", "origin": "lower_left"},
        "pixels": 1930176,
        "contribution": 157254,
        "assumption": ("For this pinned isolated Sprite workload, rendering with "
                       "culling disabled reproduces the captured reference exactly. "
                       "The original cull mode remains unknown. Equivalence is not "
                       "established for changed geometry or state."),
    },
    "translated-geometry": {
        "kind": "metal-draw",
        "workload": "translated-geometry",
        "translated": True,
        "input_sha256": "04964cdff689cdcb0530c4390b99c8fefd394229ad093488c6a4454eac1c50c0",
        "architecture": "arm64",
        "reference": {"member": "expected.rgba", "layout": "RGBA8",
                      "origin": "top_left",
                      "sha256": "9f09b27a66d95deca3651b6ad18ff9e6759bbe0535831ab153c7adf7849952dd"},
        "seed": {"sha256": "f5a5fd42d16a20302798ef6ed309979b43003d2320d9f0e8ea9831a92759fb4b",
                 "layout": "BGRA8", "origin": "lower_left"},
        "pixels": 16,
        "contribution": 8,
    },
    "constant-buffer": {
        "kind": "function",
        "scenarios_sha256": function_compare.PINNED_SCENARIOS_SHA256,
        "reference_sha256": function_compare.PINNED_REFERENCE_SHA256,
        "cases": 414,
    },
}

MANDATORY = tuple(CASES)


class QualificationProblem(RuntimeError):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


def admitted_observation(path: Path, directory: Path) -> Path:
    """Admit one candidate-generated file before trusted consumption."""
    try:
        return admitted_output_file(Path(path), Path(directory))
    except EvidenceError as refused:
        raise QualificationProblem("execution_error", str(refused)) from refused


def admit_qualification_output(path: Path | str) -> Path:
    """Admit the fresh report root; a symlinked root is never followed."""
    requested = Path(path)
    if requested.is_symlink():
        raise QualificationProblem(
            "execution_error", f"qualification output is a symlink: {requested}")
    try:
        return admit_output(requested)
    except EvidenceError as refused:
        raise QualificationProblem("execution_error", str(refused)) from refused


def git(candidate: Path, *arguments: str) -> str:
    completed = subprocess.run(["git", "-C", str(candidate), *arguments],
                               capture_output=True, text=True)
    if completed.returncode:
        raise QualificationProblem("execution_error", completed.stderr.strip())
    return completed.stdout


def macos_build() -> str:
    return subprocess.check_output(["/usr/sbin/sysctl", "-n", "kern.osversion"],
                                   text=True).strip()


def toolchain() -> dict:
    clang = subprocess.check_output(["/usr/bin/xcrun", "--find", "clang"],
                                    text=True).strip()
    clangxx = subprocess.check_output(["/usr/bin/xcrun", "--find", "clang++"],
                                      text=True).strip()
    linker = subprocess.check_output(["/usr/bin/xcrun", "--find", "ld"],
                                     text=True).strip()
    sdk = subprocess.check_output(
        ["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"],
        text=True).strip()
    resource = subprocess.check_output(
        [clang, "-print-resource-dir"], text=True).strip()
    sanitizer = subprocess.check_output(
        [clang, "-print-file-name=libclang_rt.ubsan_osx_dynamic.dylib"],
        text=True).strip()
    sdk_version = subprocess.check_output(
        ["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-version"],
        text=True).strip()
    settings = Path(sdk) / "SDKSettings.json"
    return {"clang": clang, "clangxx": clangxx, "linker": linker, "sdk": sdk,
            "resource": resource, "sanitizer": sanitizer,
            "clang_sha256": sha256_file(Path(clang)),
            "clangxx_sha256": sha256_file(Path(clangxx)),
            "linker_sha256": sha256_file(Path(linker)),
            "sdk_version": sdk_version,
            "sdk_settings_sha256": sha256_file(settings) if settings.is_file() else None}


def materialise(candidate: Path, commit: str, destination: Path) -> dict:
    """Copy the reviewed candidate source closure out of immutable Git objects."""
    head = git(candidate, "rev-parse", "HEAD").strip()
    if head != commit:
        raise QualificationProblem(
            "invalid_provenance",
            f"candidate HEAD {head} is not the requested commit {commit}")
    if git(candidate, "status", "--porcelain").strip():
        raise QualificationProblem("invalid_provenance", "candidate worktree is dirty")
    digests = {}
    for relative in ALLOWLIST:
        try:
            body = subprocess.run(
                ["git", "-C", str(candidate), "show", f"{commit}:{relative}"],
                capture_output=True, check=True).stdout
        except subprocess.CalledProcessError as error:
            raise QualificationProblem(
                "invalid_provenance",
                f"candidate has no {relative}: {error.stderr.decode().strip()}") from error
        if relative in TRUSTED_ABI:
            trusted = (REPO_ROOT / relative).read_bytes()
            if body != trusted:
                raise QualificationProblem(
                    "invalid_provenance",
                    f"candidate redefines the trusted interface {relative}")
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        digests[relative] = sha256_bytes(body)
    return digests


def compiler_flags(tools: dict, architecture: str) -> list[str]:
    return [tools["clang"], "-arch", architecture, "-O2",
            "-Wno-deprecated-declarations", "-isysroot", tools["sdk"]]


def compiler_inputs(candidate_sources: Path, tools: dict) -> tuple[Path, ...]:
    """Everything the trusted compiler may read besides its own build directory."""
    return (candidate_sources, REPO_ROOT / "renderer", REPO_ROOT / "validation",
            REPO_ROOT / "tools", Path(tools["sdk"]), Path(tools["resource"]),
            Path(tools["clang"]).resolve().parent.parent)


def build(command: list[str], *, directory: Path, readable=(), linker: Path) -> dict:
    completed = worker.compile(command, readable=readable, writable=directory,
                               linker=linker)
    if completed.returncode:
        raise QualificationProblem(
            "execution_error", "trusted build failed: " + completed.stderr[-3000:])
    return {"command": [str(argument) for argument in command]}


def compile_host(candidate_sources: Path, build_dir: Path, architecture: str,
                 tools: dict, name: str, define: str, sources: list[str],
                 framework: str) -> tuple:
    """Link the trusted host/loader/adapter with backend-specific inputs."""
    readable = compiler_inputs(candidate_sources, tools)
    executable = build_dir / name
    recipe = build([tools["clangxx"], *compiler_flags(tools, architecture)[1:],
                    "-fobjc-arc",
                    "-I", str(REPO_ROOT / "renderer"),
                    "-I", str(candidate_sources / "renderer"),
                    *sources, "-D" + define,
                    "-framework", framework, "-framework", "Foundation",
                    "-o", str(executable)],
                   directory=build_dir, readable=readable,
                   linker=Path(tools["linker"]))
    return executable, recipe


def compile_gl(candidate_sources: Path, build_dir: Path, architecture: str,
               tools: dict) -> tuple:
    readable = compiler_inputs(candidate_sources, tools)
    common = [*compiler_flags(tools, architecture),
              "-I", str(REPO_ROOT / "renderer"),
              "-I", str(candidate_sources / "renderer")]
    redirects = ["-DglDrawArrays=eu4_observed_draw_arrays",
                 "-DglDrawElements=eu4_observed_draw_elements"]
    object_path = build_dir / "candidate-backend.o"
    recipe = [build([*common, *redirects, "-c",
                     str(candidate_sources / "renderer/gl/backend.c"),
                     "-o", str(object_path)],
                    directory=build_dir, readable=readable,
                    linker=Path(tools["linker"]))]
    observation = build_dir / "observation.o"
    recipe.append(build([*compiler_flags(tools, architecture),
                         "-I", str(REPO_ROOT / "renderer"),
                         "-I", str(REPO_ROOT / "tools"), "-c",
                         str(REPO_ROOT / "tools/capture/gl_observation.c"),
                         "-o", str(observation)],
                        directory=build_dir, readable=readable,
                        linker=Path(tools["linker"])))
    observer = build_dir / "observer.o"
    recipe.append(build([tools["clangxx"], *compiler_flags(tools, architecture)[1:],
                         "-fobjc-arc",
                         "-I", str(REPO_ROOT / "renderer"),
                         "-I", str(REPO_ROOT / "tools"), "-c",
                         str(REPO_ROOT / "validation/gl_observer.mm"),
                         "-o", str(observer)],
                        directory=build_dir, readable=readable,
                        linker=Path(tools["linker"])))
    serializer = build_dir / "serializer.o"
    recipe.append(build([tools["clangxx"], *compiler_flags(tools, architecture)[1:],
                         "-fobjc-arc",
                         "-I", str(REPO_ROOT / "renderer"),
                         "-I", str(REPO_ROOT / "tools"), "-c",
                         str(REPO_ROOT / "tools/capture/gl_serialize.mm"),
                         "-o", str(serializer)],
                        directory=build_dir, readable=readable,
                        linker=Path(tools["linker"])))
    executable, link = compile_host(
        candidate_sources, build_dir, architecture, tools, "gl-host", "EU4_HOST_GL",
        [str(observation), str(observer), str(serializer),
         str(REPO_ROOT / "validation/host.mm"),
         str(REPO_ROOT / "renderer/adapter_gl.mm"),
         str(REPO_ROOT / "renderer/workload.mm"), str(object_path)], "OpenGL")
    recipe.append(link)
    return executable, recipe


def compile_metal(candidate_sources: Path, build_dir: Path, architecture: str,
                  tools: dict) -> tuple:
    executable, recipe = compile_host(
        candidate_sources, build_dir, architecture, tools, "metal-host",
        "EU4_HOST_METAL",
        [str(REPO_ROOT / "validation/host.mm"),
         str(REPO_ROOT / "renderer/adapter_metal.mm"),
         str(candidate_sources / "renderer/metal/backend.mm"),
         str(REPO_ROOT / "renderer/workload.mm")], "Metal")
    return executable, [recipe]


def compile_function(candidate_sources: Path, build_dir: Path,
                     architecture: str, tools: dict) -> tuple:
    readable = compiler_inputs(candidate_sources, tools)
    executable = build_dir / "function-host"
    recipe = build([tools["clangxx"], "-arch", architecture,
                    "-isysroot", tools["sdk"], "-std=c++20", "-O0", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    str(REPO_ROOT / "validation/function_host.cpp"),
                    str(candidate_sources / "renderer/engine/gfx_set_constant_buffer.cpp"),
                    "-fsanitize=undefined", "-o", str(executable)],
                   directory=build_dir, readable=readable,
                   linker=Path(tools["linker"]))
    return executable, [recipe]


def import_binding(name: str, required: set[str]) -> dict:
    """Bind the reviewed import record to the identities the case pins."""
    path = root() / "import" / f"{name}.json"
    if not path.is_file():
        raise QualificationProblem("missing_evidence", f"no import record for {name}")
    record = json.loads(path.read_text())
    if record.get("verified") is not True:
        raise QualificationProblem("invalid_provenance",
                                   f"import record for {name} is not verified")
    declared = {entry["sha256"] for entry in record.get("reference_members", [])}
    declared |= {entry["sha256"] for entry in record.get("source_members", [])}
    if set(required) - declared:
        raise QualificationProblem(
            "invalid_provenance",
            f"import record for {name} does not bind the pinned observation identities")
    return {"path": path.name, "sha256": sha256_file(path),
            "source_revision": record.get("source_revision"),
            "evidence_tier": record.get("evidence_tier")}


def input_dir(name: str) -> Path:
    path = root() / "workloads" / name / "input"
    if not path.is_dir():
        raise QualificationProblem("missing_evidence", f"no workload input for {name}")
    return path


def resource_sha256(workload: dict, identity: str) -> str:
    for resource in workload["resources"]:
        if resource["id"] == identity:
            return resource["sha256"]
    raise QualificationProblem("invalid_provenance", f"unknown resource {identity}")


def blob_bytes(workload: dict, identity: str) -> bytes:
    try:
        return workload_resource(workload, input_dir(workload["name"]), identity)
    except EvidenceError as refused:
        raise QualificationProblem("invalid_provenance", str(refused)) from refused


def reference_bytes(name: str, entry: dict) -> bytes:
    path = root() / "workloads" / name / "reference" / entry["member"]
    if not path.is_file():
        raise QualificationProblem(
            "missing_evidence", f"no reference {entry['member']} for {name}")
    data = path.read_bytes()
    if sha256_bytes(data) != entry["sha256"]:
        raise QualificationProblem(
            "invalid_provenance",
            f"reference {entry['member']} for {name} does not match its pinned identity")
    return data


def verified_case_inputs(case: dict) -> tuple[dict, Path, bytes, bytes, str]:
    """Pin the manifest, reference and seed; the manifest is read exactly once."""
    name = case["workload"]
    directory = input_dir(name)
    try:
        manifest = (directory / "workload.json").read_bytes()
    except OSError as error:
        raise QualificationProblem(
            "missing_evidence", f"workload input for {name} is unreadable") from error
    identity = sha256_bytes(manifest)
    if identity != case["input_sha256"]:
        raise QualificationProblem("invalid_provenance",
                                   "workload input is not the pinned one")
    workload = dict(json.loads(manifest), name=name)
    reference = reference_bytes(name, case["reference"])
    seed = seed_from_workload(workload)
    declared = workload["target"]["initial_color"]
    if (sha256_bytes(seed) != case["seed"]["sha256"] or
            declared["layout"] != case["seed"]["layout"] or
            declared["origin"] != case["seed"]["origin"]):
        raise QualificationProblem(
            "invalid_provenance",
            "the normalized seed is not the original pre-draw observation")
    return workload, directory, reference, seed, identity


def compare_native(reference: bytes, actual: bytes, case: dict, width: int,
                   height: int, actual_origin: str) -> dict:
    return compare_pixels(reference, actual, width=width, height=height,
                          reference_layout=case["reference"]["layout"],
                          reference_origin=case["reference"]["origin"],
                          actual_layout="BGRA8", actual_origin=actual_origin)


def _expected_state(workload: dict) -> dict:
    state = workload["state"]
    gl = state["gl_state"]
    expected = {
        "blend": bool(state["blend"]["enabled"]),
        "depth_test": bool(state["depth"]["test"]),
        "stencil_test": bool(state["stencil"]["test"]),
        "cull": bool(state["cull"]["enabled"]),
        "dither": bool(gl["dither"]),
        "scissor": bool(state["scissor"]["enabled"]),
        "color_mask": state["color_mask"],
        "viewport": state["viewport"],
        "polygon_mode": gl["polygon"]["mode"],
        "polygon_offset_fill": bool(gl["polygon"]["offset_fill"]),
        "logic_op": bool(gl["logic_op"]["enabled"]),
        "multisample": bool(gl["multisample"]),
        "framebuffer_srgb": bool(gl["framebuffer_srgb"]),
        "alpha_test": bool(gl["alpha_test"]["enabled"]),
    }
    if expected["scissor"]:
        expected["scissor_box"] = state["scissor"]["box"]
    if expected["cull"]:
        expected["cull_mode"] = gl["cull"]["mode"]
        expected["front_face"] = gl["cull"]["front"]
    if expected["logic_op"]:
        expected["logic_mode"] = gl["logic_op"]["mode"]
    return expected


def gl_expectations(workload: dict) -> dict:
    """The canonical restored-state contract derived from typed input."""
    target = workload["target"]
    attributes = {}
    buffer_labels = resource_labels({
        item["name"]: item["buffer"]
        for item in workload["attributes"] if item.get("enabled")})
    for item in workload["attributes"]:
        if not item.get("enabled"):
            continue
        attributes[item["name"]] = {
            "location": item["location"],
            "enabled": 1,
            "components": item["components"],
            "type": item["gl_type"],
            "stride": item["stride"],
            "offset": item["offset"],
            "normalized": int(item["normalized"]),
            "integer": int(item.get("integer", 0)),
            "divisor": item.get("divisor", 0),
            "resource": buffer_labels[item["name"]],
            "sha256": resource_sha256(workload, item["buffer"]),
        }
    uniforms = {
        item["name"]: {
            "components": item["components"],
            "elements": item["elements"],
            "sha256": resource_sha256(workload, item["buffer"]),
        }
        for item in workload["uniforms"]
    }
    samplers = {item["name"]: item["unit"] for item in workload["samplers"]}
    textures = {}
    bindings = {}
    for texture in workload["textures"]:
        level = texture["levels"][0]
        gl_sampler = texture["gl_sampler"]
        label = f"texture-at-{texture['unit']}"
        textures[label] = {
            "target": texture["target"],
            "base_level": gl_sampler["base_level"],
            "max_level": gl_sampler["max_level"],
            "level": level["level"],
            "width": level["width"],
            "height": level["height"],
            "internal_format": level["internal_format"],
            "row_stride": level["row_stride"],
            "sha256": resource_sha256(workload, level["data"]),
        }
        bindings[str(texture["unit"])] = {
            "texture": label,
            "sampler": {
                "min_filter": texture["min_filter"],
                "mag_filter": texture["mag_filter"],
                "wrap_s": texture["wrap_s"],
                "wrap_t": texture["wrap_t"],
                "wrap_r": gl_sampler["wrap_r"],
                "min_lod": gl_sampler["min_lod"],
                "max_lod": gl_sampler["max_lod"],
                "lod_bias": gl_sampler["lod_bias"],
                "compare_mode": gl_sampler["compare_mode"],
                "compare_func": gl_sampler["compare_func"],
                "anisotropy": gl_sampler["anisotropy"],
            },
        }
    base = {
        "draw": {"mode": workload["draw"]["mode"],
                 "first": workload["draw"]["first"],
                 "count": workload["draw"]["count"]},
        "state": _expected_state(workload),
        "target": {
            "width": target["width"], "height": target["height"],
            "internal_format": target["internal_format"],
            "samples": target["samples"], "srgb": bool(target.get("srgb", False)),
            "color_bits": target["color_bits"],
        },
        "counts": {"attributes": len(attributes),
                   "uniforms": len(uniforms) + len(samplers)},
        "attributes": attributes,
        "uniforms": uniforms,
        "samplers": samplers,
        "textures": textures,
        "texture_bindings": bindings,
        "framebuffer_status": 0x8CD5,
        "draw_buffer": 0x8CE0,
        "linked": 1,
        "gl_error": 0,
        "shaders": gl_shader_identities(workload),
    }
    if target["depth_bits"] == 0 and target["stencil_bits"] == 0:
        base["read_buffer"] = 0x8CE0
        base["attachment"] = {
            "color_type": 0x1702, "color_level": 0,
            "depth_type": 0, "stencil_type": 0,
            "format": target["internal_format"],
            "width": target["width"], "height": target["height"],
            "samples": 0 if target["samples"] <= 1 else target["samples"],
        }
    return {"restore": {**base, "submitted": 0},
            "post": {**base, "submitted": 1}}


def resource_labels(bindings: dict) -> dict:
    """Pure canonicalization: first name per identity, None stays unbound."""
    representatives = {}
    return {
        name: (None if identity is None
               else representatives.setdefault(identity, name))
        for name, identity in sorted(bindings.items())
    }


def compare_gl_rows(comparison: dict, expectations: dict) -> list[str]:
    """Compare restored/post rows and complete omission agreement."""
    problems = []
    draw = comparison["draw"]
    for phase in ("restore", "post"):
        index = 0 if phase == "restore" else 1
        for field, expected in expectations[phase].items():
            actual = draw[index].get(field)
            if field == "state":
                observed = actual if isinstance(actual, dict) else {}
                if any(observed.get(key) != value
                       for key, value in expected.items()):
                    problems.append(f"{phase}.state differs: expected {expected!r} "
                                    f"observed {actual!r}")
            elif actual != expected:
                problems.append(f"{phase}.{field} differs: expected {expected!r} "
                                f"observed {actual!r}")
    if comparison["omit"] != [{**draw[0], "submitted": 0},
                              {**draw[1], "submitted": 0}]:
        problems.append("the omission control observed restored state that the "
                        "normal control did not")
    return problems


def normalized_attributes(record: dict) -> dict:
    """Normalize one record's native attribute buffer identities."""
    resources = record.get("resources")
    attributes = record.get("attributes")
    if not isinstance(resources, dict) or not isinstance(attributes, dict):
        raise ValueError("record has no attribute or resource observation")
    labels = resource_labels({
        name: attribute["buffer"] for name, attribute in attributes.items()})
    normalized = {}
    for name, attribute in attributes.items():
        identity = attribute.get("buffer")
        if not isinstance(identity, str) or identity not in resources:
            raise ValueError(f"attribute {name} has a malformed buffer identity")
        normalized[name] = {
            "location": attribute["location"],
            "enabled": attribute["enabled"],
            "components": attribute["components"],
            "type": attribute["gl_type"],
            "stride": attribute["stride"],
            "offset": attribute["offset"],
            "normalized": int(attribute["normalized"]),
            "integer": int(attribute["integer"]),
            "divisor": attribute["divisor"],
            "resource": labels[name],
            "sha256": resources[identity]["sha256"],
        }
    return normalized


def canonical_rows(rows: list) -> list:
    """Normalize native identifiers into the canonical comparison record.

    Native buffer, texture and uniform names are transaction-local. They are
    replaced by sharing labels or resource digests so draw and omission rows can
    be compared exactly, including across separate processes.
    """
    canonical = []
    for record in rows:
        resources = record["resources"]
        attributes = normalized_attributes(record)
        uniforms = {
            name: {"components": uniform["components"],
                   "elements": uniform["elements"],
                   "sha256": resources[uniform["resource"]]["sha256"]}
            for name, uniform in record["uniforms"].items()
        }
        texture_labels = {}
        bindings = {}
        for unit in sorted(record["texture_bindings"], key=int):
            binding = record["texture_bindings"][unit]
            label = texture_labels.setdefault(
                binding["texture"], f"texture-at-{unit}")
            bindings[unit] = {
                "texture": label,
                "sampler": {
                    field: binding["sampler"][field] for field in
                    ("min_filter", "mag_filter", "wrap_s", "wrap_t", "wrap_r",
                     "min_lod", "max_lod", "lod_bias", "compare_mode",
                     "compare_func", "anisotropy")},
            }
        textures = {}
        for identity, texture in record["textures"].items():
            label = texture_labels.setdefault(identity, f"texture-at-{identity}")
            textures[label] = {
                field: texture[field] for field in
                ("target", "base_level", "max_level", "level", "width",
                 "height", "internal_format", "row_stride")}
            textures[label]["sha256"] = resources[identity]["sha256"]
        continuity = record["continuity"]
        canonical.append({
            "draw": {"mode": record["draw"]["mode"],
                     "first": record["draw"]["first"],
                     "count": record["draw"]["count"]},
            "state": record["state"],
            "target": record["target"],
            "counts": record["counts"],
            "attributes": attributes,
            "uniforms": uniforms,
            "samplers": record["samplers"],
            "textures": textures,
            "texture_bindings": bindings,
            "framebuffer_status": continuity["framebuffer_status"],
            "draw_buffer": continuity["draw_buffer"],
            "read_buffer": continuity["read_buffer"],
            "attachment": {
                "color_type": continuity["attachment_type"],
                "color_level": continuity["attachment_level"],
                "depth_type": continuity["depth_type"],
                "stencil_type": continuity["stencil_type"],
                "format": continuity["format"],
                "width": continuity["width"],
                "height": continuity["height"],
                "samples": continuity["samples"],
            },
            "linked": record["linked"],
            "gl_error": record["gl_error"],
            "submitted": record["submitted"],
            "shaders": {
                "vertex": resources["shader-vertex"]["sha256"],
                "pixel": resources["shader-fragment"]["sha256"],
            },
        })
    return canonical


def gl_shader_identities(workload: dict) -> dict:
    """GL reports shader source with a trailing newline even when none was supplied."""
    identities = {}
    for stage, key in (("vertex", "vertex"), ("fragment", "pixel")):
        body = blob_bytes(workload, workload["program"][stage]["source"])
        if not body.endswith(b"\n"):
            body += b"\n"
        identities[key] = sha256_bytes(body)
    return identities


def _write_diagnostic(path: Path, text: str) -> None:
    """Create one validator-owned diagnostic; never reuse a candidate path."""
    try:
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError as preoccupied:
        raise QualificationProblem(
            "execution_error",
            f"diagnostic destination pre-exists: {path}") from preoccupied


def native_status(directory: Path, completed, label: str, *, jsonl: bool) -> dict:
    """Retain diagnostics, read the report and require a consistent status pair."""
    name = "observations.jsonl" if jsonl else "stdout.txt"
    if jsonl or completed.stdout:
        _write_diagnostic(directory / name, completed.stdout)
    if completed.stderr:
        _write_diagnostic(directory / "stderr.txt", completed.stderr)
    try:
        status = read_status(directory)
    except QualificationProblem as unreadable:
        lines = completed.stderr.strip().splitlines()
        raise QualificationProblem(
            unreadable.status,
            f"{label} {unreadable} (exit {completed.returncode}"
            + (f"; {lines[-1]}" if lines else "") + ")") from unreadable
    check_native_status(status, completed.returncode, label)
    return status


def read_status(directory: Path) -> dict:
    path = admitted_observation(directory / "execution.json", directory)
    try:
        status = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise QualificationProblem(
            "execution_error", f"missing or unreadable execution report: {error}") from error
    if not isinstance(status, dict):
        raise QualificationProblem("execution_error", "execution report is not an object")
    return status


def check_native_status(status: dict, code: int, label: str) -> None:
    """Require a consistent exit code and execution report pair."""
    reported = status.get("execution")
    reason = status.get("reason", "") or "no reason reported"
    if (reported, code) == ("completed", 0):
        return
    if (reported, code) == ("unsupported", 3):
        raise QualificationProblem("unsupported", f"{label}: {reason}")
    if (reported, code) == ("invalid_input", 2):
        # The workload loader is trusted validator code; its refusal of corrupted
        # input is an execution failure, not a renderer divergence.
        raise QualificationProblem("execution_error", f"{label}: invalid input: {reason}")
    raise QualificationProblem(
        "execution_error",
        f"{label} reported {reported!r} with exit {code}: {reason}")


def require_applicable(case: dict) -> None:
    if case.get("macos_build") is not None:
        observed = macos_build()
        if observed != case["macos_build"]:
            raise QualificationProblem(
                "inapplicable_environment",
                f"macOS build {observed} is not the recorded {case['macos_build']}")


def check_environment(environment: dict, expected: dict | None) -> None:
    if expected is None:
        return
    for key, value in expected.items():
        if str(environment.get(key)) != str(value):
            raise QualificationProblem(
                "inapplicable_environment",
                f"observed GL {key} {environment.get(key)!r} is not the qualified {value!r}")


def seed_from_workload(workload: dict) -> bytes:
    seed = workload["target"]["initial_color"]
    return blob_bytes(workload, seed["blob"])


def run_gl(case: dict, executable: Path, workdir: Path, constants: dict,
           prepared: tuple) -> dict:
    workload, directory, reference, seed, _evidence = prepared
    expectations = gl_expectations(workload)
    width, height = workload["target"]["width"], workload["target"]["height"]
    seed_declaration = workload["target"]["initial_color"]
    translated = case["architecture"] == "x86_64"

    observations = {}
    for mode in ("draw", "omit"):
        mode_dir = workdir / mode
        mode_dir.mkdir()
        completed = worker.run(
            [str(executable), "--input", str(directory), "--out", str(mode_dir),
             "--mode", mode],
            writable=mode_dir, readable=(directory,), graphics="gl",
            translated=translated)
        status = native_status(mode_dir, completed, f"GL {mode}", jsonl=True)
        try:
            rows = [json.loads(line)
                    for line in completed.stdout.splitlines() if line.strip()]
            if not all(isinstance(row, dict) for row in rows):
                raise ValueError("observation rows are not objects")
        except (ValueError, KeyError, TypeError) as malformed:
            raise QualificationProblem(
                "execution_error",
                f"malformed GL observation record: {malformed}") from malformed
        if [(row.get("transition"), row.get("phase")) for row in rows] != [
                (0, "restore"), (0, "post")]:
            raise QualificationProblem(
                "execution_error",
                "the trusted observer did not report exactly one draw boundary")
        restore = admitted_observation(mode_dir / "observed-0-restore.bgra", mode_dir)
        post = admitted_observation(mode_dir / "observed-0-post.bgra", mode_dir)
        result = admitted_observation(mode_dir / "result.bgra", mode_dir)
        environment = rows[0].pop("context", None)
        if not isinstance(environment, dict) or set(environment) != {
                "vendor", "renderer", "version", "profile"}:
            raise QualificationProblem("execution_error", "missing or malformed GL context")
        environment["context_profile"] = str(environment.pop("profile"))
        observed_post = post.read_bytes()
        # The candidate's own readback must agree with the trusted observation;
        # both use BGRA8 lower-left rows.
        if result.read_bytes() != observed_post:
            raise QualificationProblem(
                "execution_error",
                f"GL {mode}: candidate readback differs from the trusted observation")
        observations[mode] = {
            "rows": rows, "environment": environment, "readback_matches": True,
            "restore": restore.read_bytes(),
            "post": observed_post,
        }

    draw, omission = observations["draw"], observations["omit"]
    try:
        comparison = {mode: canonical_rows(observation["rows"])
                      for mode, observation in observations.items()}
    except (ValueError, KeyError, TypeError) as malformed:
        raise QualificationProblem(
            "execution_error", f"malformed GL resource observation: {malformed}") from malformed
    for mode, observation in observations.items():
        check_environment(observation["environment"], case.get("environment"))
    problems = compare_gl_rows(comparison, expectations)

    statistics = {
        "restore_vs_seed": compare_pixels(
            seed, draw["restore"], width=width, height=height,
            reference_layout=seed_declaration["layout"],
            reference_origin=seed_declaration["origin"],
            actual_layout="BGRA8", actual_origin="lower_left"),
        "post_vs_reference": compare_native(reference, draw["post"], case, width,
                                            height, "lower_left"),
        "omitted_restore_vs_seed": compare_pixels(
            seed, omission["restore"], width=width, height=height,
            reference_layout=seed_declaration["layout"],
            reference_origin=seed_declaration["origin"],
            actual_layout="BGRA8", actual_origin="lower_left"),
        "omitted_post_vs_seed": compare_pixels(
            seed, omission["post"], width=width, height=height,
            reference_layout=seed_declaration["layout"],
            reference_origin=seed_declaration["origin"],
            actual_layout="BGRA8", actual_origin="lower_left"),
        "omitted_post_vs_reference": compare_native(reference, omission["post"],
                                                    case, width, height,
                                                    "lower_left"),
    }
    changed = compare_pixels(
        seed, reference, width=width, height=height,
        reference_layout=seed_declaration["layout"],
        reference_origin=seed_declaration["origin"],
        actual_layout=case["reference"]["layout"],
        actual_origin=case["reference"]["origin"])["mismatched_pixels"]
    statistics["draw_changes"] = changed
    if statistics["restore_vs_seed"]["exact"] is False:
        problems.append("the seeded attachment was not restored exactly")
    if statistics["post_vs_reference"]["exact"] is False:
        problems.append("the drawn attachment differs from the original observation")
    if statistics["omitted_restore_vs_seed"]["exact"] is False:
        problems.append("the omission control did not restore the seed image")
    if statistics["omitted_post_vs_seed"]["exact"] is False:
        problems.append("the omission control did not preserve the seed image")
    if statistics["omitted_post_vs_reference"]["mismatched_pixels"] != changed:
        problems.append(
            "the omission control differs from the reference at "
            f"{statistics['omitted_post_vs_reference']['mismatched_pixels']} pixels, "
            f"the draw's own contribution is {changed}")
    if changed == 0:
        problems.append("the draw has no observable attachment effect")
    if case["contribution"] is not None and changed != case["contribution"]:
        problems.append(f"the draw changed {changed} pixels, expected "
                        f"{case['contribution']} in the protected reference")
    if statistics["post_vs_reference"]["pixels"] != case["pixels"]:
        problems.append("the compared extent differs from the pinned case")
    statistics["pixels"] = statistics["post_vs_reference"]["pixels"]
    return {"problems": problems, "statistics": statistics,
            "environment": draw["environment"]}


def python_executables() -> tuple[Path, ...]:
    """The interpreter and the framework launcher it re-executes through."""
    resolved = Path(sys.executable).resolve()
    paths = [Path(sys.executable), resolved]
    launcher = (resolved.parent.parent /
                "Resources/Python.app/Contents/MacOS/Python")
    if launcher.is_file():
        paths.append(launcher)
    return tuple(paths)


def checked_runtime_inputs(toolchain: dict) -> tuple[Path, ...]:
    """Reject a runtime closure that admits a home, evidence or Homebrew root."""
    inputs = translator_runtime_inputs(toolchain)
    forbidden = (Path("/"), Path.home(), root(), Path("/opt/homebrew"))
    for path in inputs:
        for scope in forbidden:
            if path == scope or path in scope.parents:
                raise QualificationProblem(
                    "execution_error",
                    f"translator runtime input {path} is an over-broad scope")
    return inputs


def translator_toolchain() -> dict:
    """Resolve the narrowly required translator executables once per run."""
    toolchain = {"python": sys.executable}
    for name in ("glslangValidator", "spirv-cross"):
        path = shutil.which(name)
        if path is None:
            raise QualificationProblem(
                "missing_toolchain", f"{name} is not installed for qualification")
        toolchain[name] = path
    return toolchain


def prepare_translator_sources(sources: Path) -> Path:
    """Materialize the candidate translator with trusted shared helpers.

    The package is separate from the candidate source tree so the translator
    can import candidate shader_translate.py with the trusted evidence.py and
    nothing else.
    """
    package = sources.parent / "translator"
    tools = package / "tools"
    tools.mkdir(parents=True, exist_ok=True)
    (tools / "__init__.py").write_text("")
    (tools / "shader_translate.py").write_bytes(
        (sources / "tools/shader_translate.py").read_bytes())
    (tools / "evidence.py").write_bytes((REPO_ROOT / "tools/evidence.py").read_bytes())
    return package


def translator_runtime_inputs(toolchain: dict) -> tuple[Path, ...]:
    """The reviewed runtime closure of the interpreter and both compilers."""
    inputs = {Path(sys.base_prefix), Path(sys.executable).resolve().parent}
    for executable in python_executables():
        inputs.add(executable.resolve().parent)
    for name in ("glslangValidator", "spirv-cross"):
        executable = Path(toolchain[name]).resolve()
        inputs.add(executable.parent)
        inputs.add(executable.parent.parent)
        completed = subprocess.run(["/usr/bin/otool", "-L", str(executable)],
                                   capture_output=True, text=True)
        for line in completed.stdout.splitlines()[1:]:
            library = line.strip().split(" ", 1)[0]
            if library.startswith(("@", "/usr/lib", "/System")):
                continue
            path = Path(library).resolve()
            if path.is_file():
                inputs.add(path.parent)
                inputs.add(path.parent.parent)
    return tuple(sorted(path for path in inputs if path.exists()))


def translate_case(workload_dir: Path, workdir: Path, translator: dict
                   ) -> tuple[Path, dict]:
    """Run the candidate translator in confinement and return its artifact."""
    artifact = workdir / "artifact"
    artifact.mkdir()
    package = translator["package"]
    toolchain = translator["toolchain"]
    command = [
        toolchain["python"], "-m", "tools.shader_translate",
        "--input", str(workload_dir), "--out", str(artifact),
        "--glslang-path", toolchain["glslangValidator"],
        "--spirv-cross-path", toolchain["spirv-cross"]]
    completed = worker.run(
        command, writable=artifact,
        readable=(workload_dir, package, *translator["runtime_inputs"]),
        environment={"PYTHONPATH": str(package)},
        executables=(*python_executables(),
                     Path(toolchain["glslangValidator"]),
                     Path(toolchain["spirv-cross"])),
        tools=True, interpreted=True, timeout=180)
    if completed.returncode != 0:
        raise QualificationProblem(
            "execution_error",
            "candidate translation failed: "
            + (completed.stderr or completed.stdout).strip()[-3000:])
    program = admitted_observation(artifact / "program.json", artifact)
    return program, json.loads(program.read_text())


def run_metal(case: dict, executable: Path, workdir: Path, constants: dict,
             prepared: tuple) -> dict:
    workload, directory, reference, seed, _evidence = prepared
    width, height = workload["target"]["width"], workload["target"]["height"]
    translated = case.get("translated", False)
    program = None
    translation = None
    if translated:
        program, translation = translate_case(
            directory, workdir, constants["translator"])
    readable = (directory, program.parent) if program is not None else (directory,)

    results = []
    environment = {}
    for run in range(2):
        run_dir = workdir / f"run-{run}"
        run_dir.mkdir()
        command = [str(executable), "--input", str(directory), "--out", str(run_dir)]
        if program is not None:
            command += ["--program", str(program)]
        completed = worker.run(command, writable=run_dir, readable=readable,
                               graphics="metal")
        status = native_status(run_dir, completed, "Metal", jsonl=False)
        environment = status.get("gpu", {})
        if environment.get("completed") is not True:
            raise QualificationProblem("execution_error",
                                       "GPU completion was not observed")
        results.append(
            admitted_observation(run_dir / "result.bgra", run_dir).read_bytes())

    problems = []
    if results[0] != results[1]:
        problems.append("two independent executions produced different raw results")
    statistics = {
        "post_vs_reference": compare_native(reference, results[0], case, width,
                                            height, "top_left"),
    }
    if statistics["post_vs_reference"]["exact"] is False:
        problems.append("the rendered attachment differs from the original observation")
    expected = canonical_pixels(seed, width=width, height=height,
                                layout=workload["target"]["initial_color"]["layout"],
                                origin=workload["target"]["initial_color"]["origin"])
    actual = canonical_pixels(results[0], width=width, height=height,
                              layout="BGRA8", origin="top_left")
    statistics["contribution"] = int((expected != actual).any(axis=2).sum())
    if statistics["contribution"] != case["contribution"]:
        problems.append(f"the draw changed {statistics['contribution']} pixels, "
                        f"expected {case['contribution']}")
    if statistics["post_vs_reference"]["pixels"] != case["pixels"]:
        problems.append("the compared extent differs from the pinned case")
    statistics["pixels"] = statistics["post_vs_reference"]["pixels"]
    outcome = {"problems": problems, "statistics": statistics,
               "environment": environment}
    if translation is not None:
        outcome["translation"] = translation
    return outcome


def run_function(case: dict, executable: Path, workdir: Path, constants: dict,
                 prepared: tuple) -> dict:
    corpus_root = root() / "workloads/constant-buffer"
    scenarios = corpus_root / "input/scenarios.json"
    reference = corpus_root / "reference/reference.json"

    # The sanitizer runtime is the only input a row needs besides its own
    # scenario file, which lives in the row's writable directory.
    readable = (Path(constants["sanitizer"]).parent,)

    def runner(command: list[str], cwd: Path, stdin_text: str | None = None):
        return worker.run(command, writable=cwd, readable=readable,
                          stdin_text=stdin_text)

    try:
        result = function_compare.run_corpus(executable, scenarios, reference,
                                             runner=runner)
    except OSError as error:
        raise QualificationProblem(
            "missing_evidence", f"function corpus is unreadable: {error}") from error
    if result.get("executed") is False:
        raise QualificationProblem("invalid_provenance",
                                   "; ".join(result["identity_failures"]))
    # Retain every row the host did produce, including when other rows failed.
    with (workdir / "rows.jsonl").open("w") as rows:
        for verdict in result["verdicts"]:
            rows.write(json.dumps({"id": verdict["id"], "kind": verdict["kind"],
                                   "failures": verdict["failures"],
                                   "observation": verdict["observation"]},
                                  sort_keys=True) + "\n")
    if result.get("execution_errors"):
        raise QualificationProblem(
            "execution_error",
            f"{len(result['execution_errors'])} rows could not be executed: "
            f"{result['execution_errors'][0]['failures'][0]}")
    problems = []
    if result["failed"]:
        failed = [verdict["id"] for verdict in result["verdicts"] if not verdict["ok"]]
        problems.append(f"{result['failed']} of {result['total']} rows differ "
                        f"(first: {failed[0]})")
    if result["total"] != case["cases"]:
        problems.append(f"the corpus has {result['total']} rows, expected {case['cases']}")
    return {"problems": problems,
            "statistics": {"cases": result["total"], "passed": result["passed"],
                           "failed": result["failed"]},
            "environment": {"architecture": "arm64"}}


def collect_observations(workdir: Path, output: Path) -> dict:
    """Hash retained observations without following candidate symlinks."""
    observations = {}
    for root, directories, files in os.walk(workdir, followlinks=False):
        base = Path(root)
        for name in directories:
            if (base / name).is_symlink():
                raise QualificationProblem(
                    "execution_error",
                    f"observation directory is a symlink: {base / name}")
        for name in files:
            admitted = admitted_observation(base / name, workdir)
            observations[admitted.relative_to(output.resolve()).as_posix()] = {
                "bytes": admitted.stat().st_size,
                "sha256": sha256_file(admitted)}
    return dict(sorted(observations.items()))


RUNNERS = {"gl-draw": run_gl, "metal-draw": run_metal, "function": run_function}
COMPILERS = {"gl-draw": compile_gl, "metal-draw": compile_metal,
             "function": compile_function}


def verdict_for(cases: list[dict], selected: str | None,
                self_test: bool) -> str:
    """The final verdict: a pure function of the observed case entries."""
    failing = [entry for entry in cases if entry["status"] != "exact"]
    if selected is not None:
        if failing or len(cases) != 1 or cases[0]["id"] != selected:
            return "focused-fail"
        return "focused-exact"
    present = [entry["id"] for entry in cases]
    complete = (sorted(present) == sorted(MANDATORY))
    return "pass" if not failing and complete and not self_test else "fail"


def qualify(candidate: Path, commit: str, output: Path, selected: str | None,
            *, validator_commit: str | None = None,
            self_test: bool = False) -> dict:
    candidate = candidate.resolve()
    validator_root = REPO_ROOT.resolve()
    output = admit_qualification_output(output)
    report = {
        "candidate_commit": commit,
        "validator_commit": git(REPO_ROOT, "rev-parse", "HEAD").strip(),
        "validator_clean": not git(REPO_ROOT, "status", "--porcelain").strip(),
        "candidate_checkout": str(candidate),
        "validator_checkout": str(validator_root),
        "independent": not self_test,
        "macos_build": macos_build(),
        "architecture": "arm64",
        "evidence_root": str(root()),
        "execution": "completed",
        "verdict": "fail",
        "cases": [],
    }

    tools = None

    try:
        if not self_test:
            if validator_commit is None:
                raise QualificationProblem(
                    "invalid_provenance",
                    "independent qualification requires an approved --validator-commit")
            if validator_commit != report["validator_commit"]:
                raise QualificationProblem(
                    "invalid_provenance",
                    f"validator HEAD {report['validator_commit']} is not the approved "
                    f"{validator_commit}")
            if not report["validator_clean"]:
                raise QualificationProblem(
                    "invalid_provenance", "validator worktree is dirty")
            if candidate == validator_root:
                raise QualificationProblem(
                    "invalid_provenance",
                    "candidate and validator are the same checkout")
        names = [selected] if selected else list(MANDATORY)
        for name in names:
            if name not in CASES:
                raise QualificationProblem("execution_error", f"unknown case {name}")

        with tempfile.TemporaryDirectory(prefix="qualification-build-") as temporary:
            sources = Path(temporary) / "candidate"
            try:
                digests = materialise(candidate, commit, sources)
            except QualificationProblem as problem:
                report["cases"].append({"id": "candidate", "execution": "failed",
                                        "status": problem.status,
                                        "problems": [str(problem)], "statistics": {}})
                return write_report(report, output)
            report["candidate_sources"] = digests
            for name in names:
                case = CASES[name]
                entry = {"id": name, "kind": case["kind"],
                         "evidence_tier": "synthetic"
                         if name in ("synthetic-gl", "translated-geometry")
                         else "emulated-original"
                         if name == "constant-buffer" else "original-eu4"}
                if "assumption" in case:
                    entry["assumption"] = case["assumption"]
                workdir = output / name
                try:
                    # Evidence identities and applicability precede compiler work.
                    if case["kind"] == "function":
                        entry["import_record"] = import_binding(
                            "constant-buffer",
                            {case["scenarios_sha256"], case["reference_sha256"]})
                        prepared = None
                    else:
                        entry["import_record"] = import_binding(
                            case["workload"],
                            {case["reference"]["sha256"], case["seed"]["sha256"]})
                        prepared = verified_case_inputs(case)
                    require_applicable(case)
                    if tools is None:
                        tools = toolchain()
                        report["toolchain"] = {key: tools[key] for key in
                                               ("clang", "clangxx", "linker", "sdk",
                                                "clang_sha256", "clangxx_sha256",
                                                "linker_sha256", "sdk_version",
                                                "sdk_settings_sha256")}
                    build_dir = Path(temporary) / f"build-{name}"
                    build_dir.mkdir()
                    executable, recipe = COMPILERS[case["kind"]](
                        sources, build_dir, case.get("architecture", "arm64"), tools)
                    entry["recipe"] = recipe
                    entry["executable_sha256"] = sha256_file(executable)
                    entry["architecture"] = case.get("architecture", "arm64")
                    entry["evidence_sha256"] = (prepared[-1]
                                                if prepared else case["scenarios_sha256"])
                    entry["reference_sha256"] = (case["reference"]["sha256"]
                                                 if "reference" in case else
                                                 case["reference_sha256"])
                    workdir.mkdir(parents=True, exist_ok=True)
                    translator = None
                    if case.get("translated"):
                        package = prepare_translator_sources(sources)
                        translator_tools = translator_toolchain()
                        runtime = checked_runtime_inputs(translator_tools)
                        translator = {"package": package,
                                      "toolchain": translator_tools,
                                      "runtime_inputs": runtime}
                        report["translator"] = {
                            "source_sha256": sha256_file(
                                sources / "tools/shader_translate.py"),
                            "toolchain": {
                                name: {"path": path,
                                       "sha256": sha256_file(Path(path))}
                                for name, path in translator_tools.items()},
                            "runtime_inputs": [str(path) for path in runtime]}
                    outcome = RUNNERS[case["kind"]](
                        case, executable, workdir,
                        {"toolchain": tools, "sanitizer": tools["sanitizer"],
                         "translator": translator}, prepared)
                    entry.update(
                        status="exact" if not outcome["problems"] else "different",
                        statistics=outcome["statistics"],
                        environment=outcome["environment"],
                        problems=outcome["problems"])
                    if "translation" in outcome:
                        entry["translation"] = outcome["translation"]
                except QualificationProblem as problem:
                    entry.update(status=problem.status, problems=[str(problem)],
                                 statistics={})
                except (OSError, KeyError, TypeError, ValueError, IndexError) as error:
                    entry.update(status="execution_error",
                                 problems=[f"{type(error).__name__}: {error}"],
                                 statistics={})
                # Observations are retained even when the case failed after
                # producing them; candidate-generated symlinks are refused
                # before the trusted reader touches them.
                if workdir.is_dir():
                    try:
                        entry["observations"] = collect_observations(workdir, output)
                    except QualificationProblem as problem:
                        entry.update(status=problem.status,
                                     problems=[str(problem)], statistics={})
                entry["execution"] = "completed" if entry["status"] in (
                    "exact", "different", "unsupported") else "failed"
                report["cases"].append(entry)
    except QualificationProblem as problem:
        report["verdict"] = "fail"
        report["cases"].append({"id": "qualification", "execution": "failed",
                                "status": problem.status,
                                "problems": [str(problem)], "statistics": {}})
        return write_report(report, output)

    report["mandatory"] = list(MANDATORY)
    report["focused"] = selected is not None
    report["verdict"] = verdict_for(report["cases"], selected, self_test)
    return write_report(report, output)


def write_report(report: dict, output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    (output / "qualification.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def summary(report: dict, selected: str | None = None,
            output: Path | None = None) -> dict:
    """The machine-readable presentation of an existing report.

    It re-states the report's own verdict and case statuses; it is deliberately
    not a second verdict function. Case problems are retained when present
    because they describe observed differences, not protected expected outputs.
    """
    document = {
        "candidate_commit": report["candidate_commit"],
        "validator_commit": report["validator_commit"],
        "independent": report["independent"],
        "focused": report.get("focused", selected is not None),
        "verdict": report["verdict"],
        "cases": [{"id": entry["id"], "status": entry["status"],
                   **({"problems": list(entry["problems"])} if entry.get("problems") else {})}
                  for entry in report["cases"]],
    }
    if output is not None:
        document["report"] = str((Path(output) / "qualification.json").resolve())
    return document


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--case", default=None)
    parser.add_argument("--validator-commit", default=None,
                        help="approved validator revision; required for independent runs")
    parser.add_argument("--self-test", action="store_true",
                        help="development self-test; never reports an aggregate pass")
    parser.add_argument("--json-summary", action="store_true",
                        help="print the existing report as one machine-readable summary")
    arguments = parser.parse_args(argv)
    try:
        report = qualify(arguments.candidate, arguments.commit, arguments.out,
                         arguments.case,
                         validator_commit=arguments.validator_commit,
                         self_test=arguments.self_test)
    except QualificationProblem as problem:
        print(f"qualification refused: {problem.status}: {problem}")
        return 2
    if arguments.json_summary:
        print(json.dumps(summary(report, arguments.case, arguments.out), sort_keys=True))
    else:
        for entry in report["cases"]:
            print(f"{entry['id']}: {entry['status']}")
            for problem in entry["problems"]:
                print(f"  {problem}")
        print(f"verdict: {report['verdict']}")
    return 0 if report["verdict"] in ("pass", "focused-exact") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
