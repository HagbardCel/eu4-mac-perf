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

from tools.compare import compare_observations, compare_pixels
from tools.evidence import (EvidenceError, admit_output,
                            admitted_output_file, root,
                            legacy_gl_context, sha256_bytes, sha256_file, workload_record, workload_resource)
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
        "evidence_tier": "synthetic",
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
        "evidence_tier": "original-eu4",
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
    "offscreen-isolated-capture": {
        "kind": "gl-draw",
        "evidence_tier": "original-eu4",
        "workload": "offscreen-isolated-capture",
        "input_sha256": "4ca5a49d72b5ad17935e96d06c4eab6465bfdf4a818e844127e209106fbe2b7d",
        "architecture": "x86_64",
        "reference": {"member": "post.bgra", "layout": "BGRA8",
                      "origin": "lower_left",
                      "sha256": "c1ea2b48a041d2397c4c250691877afe10837c32c8fa2cff004705bb3e3736f6"},
        "seed": {"sha256": "e139eeac793146caccdfa4f6735bc1d16e81a96c57916084e501ffec5acd1c2a",
                 "layout": "BGRA8", "origin": "lower_left"},
        "pixels": 482112,
        "contribution": 482112,
        "environment": {"vendor": "Apple", "renderer": "Apple M5 Max",
                        "version": "2.1 Metal - 91.7",
                        "context_profile": "4096"},
        "macos_build": "26A434",
        "import_sha256": "eb8b3bb99f24a6b36112aff5f083215c32905c2e50c9509c94c16be0abec8c1f",
    },
    "sprite": {
        "kind": "metal-draw",
        "evidence_tier": "original-eu4",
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
        "evidence_tier": "synthetic",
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
    "translated-bindings": {
        "kind": "metal-draw",
        "evidence_tier": "synthetic",
        "workload": "translated-bindings",
        "translated": True,
        "input_sha256": "c44f1cb49a9c07ddcddfdeadcb978cf230b45bd427d44bcc3334513b32e711de",
        "architecture": "arm64",
        "reference": {"member": "expected.rgba", "layout": "RGBA8",
                      "origin": "top_left",
                      "sha256": "00f7532d2d084494ae2d18c6fe71d2cf98b00281b0cd8f79a0346af60297fce8"},
        "seed": {"sha256": "f5a5fd42d16a20302798ef6ed309979b43003d2320d9f0e8ea9831a92759fb4b",
                 "layout": "BGRA8", "origin": "lower_left"},
        "pixels": 16,
        "contribution": 16,
    },
    "constant-buffer": {
        "kind": "function",
        "evidence_tier": "emulated-original",
        "scenarios_sha256": function_compare.PINNED_SCENARIOS_SHA256,
        "reference_sha256": function_compare.PINNED_REFERENCE_SHA256,
        "cases": 414,
    },
}

# One authoritative authentic workload, executed by the Metal backend from an
# automatically translated program. The OpenGL driver/context expectation does
# not apply to the Metal execution.
ORDERED_CONTINUITY = {   'architecture': 'arm64',
    'contribution': None,
    'draws': 7,
    'ends_with_output': True,
    'evidence_tier': 'synthetic',
    'import_sha256': '04104769bbabf4f60b640f9f8d610ac6e19877d3b288591869e0008f2cce92b0',
    'input_sha256': '1d4893d2607e1b9c79c2a5d62e04da5cde9bd87a21e3e5281cbb539e51030327',
    'omission_reference': {   'layout': 'RGBA8',
                              'member': 'omission.rgba',
                              'origin': 'top_left',
                              'sha256': '577c18e7087501cba4e970698977f9f1ec6bca15aa3b0b31e64f35bd725e3e5f'},
    'omit_sha256': [   '20e65596fe7c15642996b35ef3054f8c93a772fc0e91f66b3174ae8ff26a2921',
                       '577c18e7087501cba4e970698977f9f1ec6bca15aa3b0b31e64f35bd725e3e5f',
                       '20e65596fe7c15642996b35ef3054f8c93a772fc0e91f66b3174ae8ff26a2921',
                       '577c18e7087501cba4e970698977f9f1ec6bca15aa3b0b31e64f35bd725e3e5f',
                       '20e65596fe7c15642996b35ef3054f8c93a772fc0e91f66b3174ae8ff26a2921',
                       '577c18e7087501cba4e970698977f9f1ec6bca15aa3b0b31e64f35bd725e3e5f',
                       '577c18e7087501cba4e970698977f9f1ec6bca15aa3b0b31e64f35bd725e3e5f'],
    'operations': 11,
    'pixels': 16,
    'post_sha256': [   '07efb94c9e43e742883175e2105dbba8d41776018ff0ad4e625cc69423b6f12f',
                       '8fc3bf4930b82e7412b405ba1ef897e9fae4ac75f213a0f32af0a40c2a79892a',
                       '0d941fd633410068ed2051dcaca81f44d889cbbbc279eeddd0ec66b083b915e9',
                       '0e0cd7bc1e46e00c241a6817c54d1d952950fc311a23dec5b43a81023e8cc59c',
                       'fa5a6c4e3c6b913fab637f15616edc332592e20db6ce05f585071e9c570e580d',
                       '22885a34dcf16cd256542569011d2aa7f59ec7c58481c8b4765724187c1c6d2d',
                       '4be79574ea81347fc89d5e842974ce72dd659b760e7e6f10e39fde8de0aedb8e'],
    'reference': {   'layout': 'RGBA8',
                     'member': 'final.rgba',
                     'origin': 'top_left',
                     'sha256': '4be79574ea81347fc89d5e842974ce72dd659b760e7e6f10e39fde8de0aedb8e'},
    'restore_sha256': [   '20e65596fe7c15642996b35ef3054f8c93a772fc0e91f66b3174ae8ff26a2921',
                          '577c18e7087501cba4e970698977f9f1ec6bca15aa3b0b31e64f35bd725e3e5f',
                          '07efb94c9e43e742883175e2105dbba8d41776018ff0ad4e625cc69423b6f12f',
                          '8fc3bf4930b82e7412b405ba1ef897e9fae4ac75f213a0f32af0a40c2a79892a',
                          '0d941fd633410068ed2051dcaca81f44d889cbbbc279eeddd0ec66b083b915e9',
                          '0e0cd7bc1e46e00c241a6817c54d1d952950fc311a23dec5b43a81023e8cc59c',
                          '22885a34dcf16cd256542569011d2aa7f59ec7c58481c8b4765724187c1c6d2d'],
    'workload': 'ordered-resource-continuity'}

ORDERED_CONTINUITY["sampled_sha256"] = {
    "1:0": "3a3018e9d3b8632f6804b15bdd7088cfca390b71c2ab56b49db39b763a8193e7",
    "3:0": "6b9f18a0965a1065642f519799eb99563df3c994db4adfa26f55fac46b8134a9",
    "5:0": "d978dae054459228e57ddb939e6719151a90ba468fd13c780880f22f5bc45449",
    "6:0": "385ae4c0533d0b43ba20f550dce029a99c04562eb4d0a90d7368a69ed08adc1e",
}

CASES["ordered-gl"] = {**ORDERED_CONTINUITY, "kind": "ordered-gl"}
CASES["ordered-metal"] = {**ORDERED_CONTINUITY, "kind": "ordered-metal",
                         "translated": True}

CASES["offscreen-metal-translated"] = {
    **{key: CASES["offscreen-isolated-capture"][key] for key in (
        "evidence_tier", "workload", "input_sha256", "import_sha256", "reference",
        "seed", "pixels", "contribution", "macos_build")},
    "kind": "metal-draw",
    "translated": True,
    "architecture": "arm64",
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
    executable, link = compile_host(
        candidate_sources, build_dir, architecture, tools, "gl-host", "EU4_HOST_GL",
        ["-I", str(REPO_ROOT / "tools"), str(observation),
         str(REPO_ROOT / "validation/gl_observer.mm"),
         str(REPO_ROOT / "tools/capture/gl_serialize.mm"),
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

def import_binding(name: str, required: set[str], *,
                   expected_sha256: str | None = None,
                   evidence_tier: str | None = None) -> dict:
    """Bind the reviewed import record to the case's pinned identities.

    An expected identity pins the exact reviewed record; the record is read and
    hashed once. This does not prove that a capture happened.
    """
    path = root() / "import" / f"{name}.json"
    if not path.is_file():
        raise QualificationProblem("missing_evidence", f"no import record for {name}")
    data = path.read_bytes()
    identity = sha256_bytes(data)
    if expected_sha256 is not None and identity != expected_sha256:
        raise QualificationProblem(
            "invalid_provenance",
            f"import record for {name} does not match its pinned identity")
    record = json.loads(data)
    if record.get("verified") is not True:
        raise QualificationProblem("invalid_provenance",
                                   f"import record for {name} is not verified")
    if evidence_tier is not None and record.get("evidence_tier") != evidence_tier:
        raise QualificationProblem(
            "invalid_provenance",
            f"import record for {name} does not declare the case evidence tier")
    declared = {entry["sha256"] for entry in record.get("reference_members", [])}
    declared |= {entry["sha256"] for entry in record.get("source_members", [])}
    if set(required) - declared:
        raise QualificationProblem(
            "invalid_provenance",
            f"import record for {name} does not bind the pinned observation identities")
    return {"path": path.name, "sha256": identity,
            "source_revision": record.get("source_revision"),
            "evidence_tier": record.get("evidence_tier")}

def input_dir(name: str) -> Path:
    path = root() / "workloads" / name / "input"
    if not path.is_dir():
        raise QualificationProblem("missing_evidence", f"no workload input for {name}")
    return path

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

def workload_manifest(case: dict) -> tuple[dict, Path, str]:
    """The one manifest-reading and digest-admission path."""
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
    return dict(json.loads(manifest), name=name), directory, identity

def verified_case_inputs(case: dict) -> tuple[dict, Path, bytes, bytes, str]:
    """Pin the manifest, reference and seed; the manifest is read exactly once."""
    name = case["workload"]
    workload, directory, identity = workload_manifest(case)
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

def workload_output_target(workload: dict) -> dict:
    """Resolve the effective output attachment from either workload form."""
    if "operations" not in workload:
        return workload["target"]
    targets = {item["id"]: item for item in workload["targets"]}
    output = workload.get("output")
    if output not in targets:
        raise QualificationProblem("invalid_provenance",
                                   "the ordered workload output is not a target")
    return targets[output]

def ordered_draws(workload: dict) -> list[dict]:
    return [dict(operation, operation_index=index)
            for index, operation in enumerate(workload["operations"])
            if operation.get("kind") == "draw"]

def ordered_observation_schedule(workload: dict) -> list[tuple[int, int]]:
    """The selected boundaries are the draws' own target operations."""
    targets = {item["id"]: index
               for index, item in enumerate(workload["targets"])}
    return [(draw["operation_index"], targets[draw["target"]])
            for draw in ordered_draws(workload)]

def ordered_observation_reference(case: dict, workload: dict) -> dict:
    """The pinned draw-post images as trusted intermediate observations.

    The manifest points at the protected reference members; no second copy of
    the reference payloads is created.
    """
    targets = {item["id"]: (index, item)
               for index, item in enumerate(workload["targets"])}
    observations = []
    for ordinal, draw in enumerate(ordered_draws(workload)):
        index, target = targets[draw["target"]]
        observations.append({
            "operation": draw["operation_index"], "target": index,
            "width": target["width"], "height": target["height"],
            "layout": "RGBA8", "origin": "top_left",
            "sha256": case["post_sha256"][ordinal],
            "file": f"draw-{ordinal}-post.rgba"})
    return {"format_version": 1, "execution": "reference",
            "observations": observations}

def observation_summary(report: dict) -> dict:
    return {"expected": report["observations"],
            "matched": len(report["matched_observations"]),
            "status": report["status"],
            "first_observed_divergence": report["first_observed_divergence"],
            "first_evidence_gap": report["first_evidence_gap"]}

def effective_buffer_bytes(workload: dict, operation_index: int,
                           identity: str) -> bytes:
    """One buffer resource's bytes as visible to a later ordered operation."""
    body = bytearray(blob_bytes(workload, identity))
    for operation in workload["operations"][:operation_index]:
        if (operation.get("kind") != "buffer_update" or
                operation.get("buffer") != identity):
            continue
        update = blob_bytes(workload, operation["data"])
        offset = operation["offset"]
        body[offset:offset + len(update)] = update
    return bytes(body)

def verified_ordered_inputs(case: dict) -> tuple:
    """Pin one ordered workload, its final reference and its draw images.

    The manifest is read exactly once. Every reference member is verified
    against its pinned identity before any compilation or execution. The input
    directory contains no expected image or intermediate reference.
    """
    name = case["workload"]
    workload, directory, identity = workload_manifest(case)
    output = workload_output_target(workload)
    draws = ordered_draws(workload)
    if len(draws) != case["draws"]:
        raise QualificationProblem(
            "invalid_provenance",
            f"the ordered workload has {len(draws)} draws, expected {case['draws']}")
    if len(workload["operations"]) != case["operations"]:
        raise QualificationProblem(
            "invalid_provenance",
            "the ordered workload operation count is not the pinned one")
    if case.get("ends_with_output"):
        last = workload["operations"][-1]
        if last.get("kind") != "draw" or last.get("target") != workload["output"]:
            raise QualificationProblem(
                "invalid_provenance",
                "the ordered workload does not end in a draw to its output target")
    reference = reference_bytes(name, case["reference"])
    omission = reference_bytes(name, case["omission_reference"])
    draw_images = [
        (reference_bytes(name, {"member": f"draw-{index}-restore.rgba",
                                "sha256": case["restore_sha256"][index]}),
         reference_bytes(name, {"member": f"draw-{index}-post.rgba",
                                "sha256": case["post_sha256"][index]}))
        for index in range(case["draws"])]
    omit_images = [
        reference_bytes(name, {"member": f"omit-{index}-restore.rgba",
                               "sha256": case["omit_sha256"][index]})
        for index in range(case["draws"])]
    extent = output["width"] * output["height"] * 4
    if any(len(item) != extent for item in (reference, omission)):
        raise QualificationProblem("invalid_provenance",
                                   "the ordered reference extent is not the target extent")
    targets = {item["id"]: item for item in workload["targets"]}
    for index, draw in enumerate(draws):
        target = targets[draw["target"]]
        draw_extent = target["width"] * target["height"] * 4
        if any(len(item) != draw_extent for item in draw_images[index]):
            raise QualificationProblem(
                "invalid_provenance",
                f"draw {index} reference extent is not its target extent")
        if len(omit_images[index]) != draw_extent:
            raise QualificationProblem(
                "invalid_provenance",
                f"omission {index} reference extent is not its target extent")
    return workload, directory, reference, omission, draw_images, omit_images, identity

def ordered_import_hashes(case: dict) -> set[str]:
    return ({case["reference"]["sha256"],
             case["omission_reference"]["sha256"]}
            | set(case["restore_sha256"]) | set(case["post_sha256"])
            | set(case["omit_sha256"]))

def compare_native(reference: bytes, actual: bytes, case: dict, width: int,
                   height: int, actual_origin: str) -> dict:
    return compare_pixels(reference, actual, width=width, height=height,
                          reference_layout=case["reference"]["layout"],
                          reference_origin=case["reference"]["origin"],
                          actual_layout="BGRA8", actual_origin=actual_origin)

def resource_labels(bindings: dict) -> dict:
    """Use the first binding as a process-independent resource identity."""
    representatives = {}
    return {name: None if identity is None else representatives.setdefault(identity, name)
            for name, identity in sorted(bindings.items())}

def canonical_rendering(workload: dict, *, expected: bool = False,
                        operation: dict | None = None) -> dict:
    """Normalize descriptors and payload identities from either source.

    With `operation`, the view describes one draw from the ordered contract;
    otherwise it describes the single-draw form. Resource labels are names or
    units, never native names, so an expected manifest and an observed live
    workload compare by role rather than by synthesized identifier.
    """
    def digest(identity):
        return workload_record(workload, identity)["sha256"]

    def bound_resources(records, key, reference):
        return resource_labels({item[key]: item[reference] for item in records})

    operation_index = None if operation is None else operation.get("operation_index")
    if operation is None:
        program = workload["program"]
        target = workload["target"]
        draw = workload["draw"]
        attributes = [item for item in workload["attributes"]
                      if item["enabled"] or "constant_value" in item]
        uniforms = workload["uniforms"]
        samplers = workload["samplers"]
        bindings = workload.get("texture_bindings")
        textures = workload["textures"]
    else:
        programs = {item["id"]: item for item in workload["programs"]}
        targets = {item["id"]: item for item in workload["targets"]}
        program = programs[operation["program"]]
        target = targets[operation["target"]]
        draw = operation["draw"]
        attributes = [item for item in operation["attributes"]
                      if item["enabled"] or "constant_value" in item]
        uniforms = operation.get("uniforms", [])
        samplers = operation.get("samplers", [])
        bindings = operation.get("texture_bindings", [])
        referenced = {item["texture"] for item in bindings}
        textures = [item for item in workload["textures"]
                    if item["id"] in referenced]
    def buffer_digest(identity):
        if operation_index is None:
            return digest(identity)
        return sha256_bytes(effective_buffer_bytes(workload, operation_index,
                                                   identity))

    labels = bound_resources([item for item in attributes if item["enabled"]],
                             "name", "buffer")
    if bindings is None:
        # Frozen manifests represent one distinct texture resource per unit.
        legacy, textures, bindings = textures, [], []
        for item in legacy:
            gl = dict(item["gl_sampler"])
            identity = str(item["unit"])
            textures.append({"id": identity, "target": item["target"],
                             "levels": item["levels"],
                             "base_level": gl.pop("base_level"),
                             "max_level": gl.pop("max_level")})
            sampler = {key: item[key]
                       for key in ("min_filter", "mag_filter", "wrap_s", "wrap_t")}
            bindings.append({"unit": item["unit"], "texture": identity,
                             "sampler": {**sampler, "gl_sampler": gl}})
    units = bound_resources(bindings, "unit", "texture")
    texture_labels = {item["texture"]: units[item["unit"]] for item in bindings}
    texture_ids = {item["id"] for item in textures}
    if texture_ids != set(texture_labels) or len(texture_ids) != len(textures):
        raise ValueError("invalid texture identity or binding observation")

    shader_digests = {}
    for stage in ("vertex", "fragment"):
        identity = program[stage]["source"]
        if expected:
            # The GL compiler adapter supplies a trailing newline to the driver.
            body = blob_bytes(workload, identity)
            shader_digests[stage] = sha256_bytes(
                body if body.endswith(b"\n") else body + b"\n")
        else:
            shader_digests[stage] = digest(identity)

    target_fields = ("width", "height", "internal_format", "samples", "srgb",
                     "color_bits", "depth_bits", "stencil_bits")
    return {
        "draw": {**draw,
                 **({"index_buffer": buffer_digest(draw["index_buffer"])}
                    if draw.get("indexed") and
                    isinstance(draw.get("index_buffer"), str) else {})},
        "target": {field: target[field] for field in target_fields},
        "counts": (len(attributes), len(uniforms), len(samplers),
                   len(bindings)),
        "attributes": {
            item["name"]: ({**item, "buffer": labels[item["name"]],
                            "sha256": buffer_digest(item["buffer"])}
                           if item["enabled"] else {
                               "constant": True, "name": item["name"],
                               "location": item["location"],
                               "constant_value": item["constant_value"]})
            for item in attributes},
        "uniforms": {item["name"]: {
            "type": item["type"],
            "rows": item.get("rows", item.get("components")),
            "columns": item.get("columns", 1), "elements": item["elements"],
            "sha256": digest(item["buffer"])} for item in uniforms},
        "samplers": {item["name"]: item["unit"] for item in samplers},
        "textures": {texture_labels[item["id"]]: {
            "target": item["target"], "base_level": item["base_level"],
            "max_level": item["max_level"],
            "levels": [{
                **level,
                **({"data": digest(level["data"])} if "data" in level else
                   {"faces": [{**face, "data": digest(face["data"])}
                              for face in level["faces"]]})
            } for level in item["levels"]],
        } for item in textures},
        "texture_bindings": {item["unit"]: {"texture": units[item["unit"]],
                                           "sampler": item["sampler"]}
                             for item in bindings},
        "shaders": shader_digests,
    }

def applicable_state(workload: dict, state: dict | None = None) -> dict:
    """Select applicable paths using only the pinned rendering input."""
    state = workload["state"] if state is None else state
    gl = state["gl_state"]
    groups = [
        (("blend",), "enabled", (), ("src_rgb", "dst_rgb", "src_alpha", "dst_alpha",
                                      "eq_rgb", "eq_alpha")),
        (("depth",), "test", (), ("func", "write")),
        (("stencil",), "test", (), ()),
        (("cull",), "enabled", (), ()),
        (("scissor",), "enabled", (), ("box",)),
        (("gl_state", "polygon"), "offset_fill", ("mode",), ("offset_factor", "offset_units")),
        (("gl_state", "alpha_test"), "enabled", (), ("func", "ref")),
        (("gl_state", "logic_op"), "enabled", (), ("mode",)),
    ]
    result = {(key,): state[key] for key in ("viewport", "color_mask")}
    result.update({("gl_state", key): gl[key]
                   for key in ("dither", "multisample", "framebuffer_srgb")})
    for path, enabled, always, active in groups:
        record = state_at(state, path)
        for key in (enabled, *always, *(active if record[enabled] else ())):
            result[(*path, key)] = record[key]
    result.update({("gl_state", "depth", key): gl["depth"][key] for key in ("near", "far")})
    if state["cull"]["enabled"] and not state["cull"].get("effect_unobserved"):
        result.update({("gl_state", "cull", key): gl["cull"][key] for key in ("mode", "front")})
    if state["stencil"]["test"]:
        result.update({("gl_state", "stencil", key): gl["stencil"][key]
                       for key in ("func", "ref", "value_mask", "write_mask", "fail", "zfail", "zpass")})
    return result

def state_at(state: dict, path: tuple):
    for key in path:
        state = state.get(key) if isinstance(state, dict) else None
    return state

def effective_state_value(path: tuple, value, stencil_bits: int):
    # Only the attached stencil bit planes participate in comparison and writes.
    if path[:2] == ("gl_state", "stencil") and isinstance(value, int):
        limit = (1 << stencil_bits) - 1
        if path[-1] in ("value_mask", "write_mask"):
            return value & limit
        if path[-1] == "ref":
            return min(max(value, 0), limit)
    return value

def compare_gl_rows(comparison: dict, workload: dict) -> list[str]:
    """Compare both executions independently to trusted restored state."""
    expected = canonical_rendering(workload, expected=True)
    state = applicable_state(workload)
    target = expected["target"]
    continuity = {"framebuffer_status": 0x8CD5, "draw_buffer": 0x8CE0,
                  "format": target["internal_format"], "width": target["width"],
                  "height": target["height"],
                  "samples": 0 if target["samples"] <= 1 else target["samples"]}
    if target["depth_bits"] == target["stencil_bits"] == 0:
        continuity.update(read_buffer=0x8CE0, attachment_type=0x1702, attachment_level=0,
                          depth_type=0, stencil_type=0)
    problems = []
    observed_attachments = []
    for mode in ("draw", "omit"):
        rows = comparison[mode]
        for key in ("context", "draw_framebuffer", "read_framebuffer", "attachment_name"):
            before = rows[0]["continuity"].get(key)
            if not before or before != rows[1]["continuity"].get(key):
                problems.append(f"{mode} continuity failed on {key}")
        attachments = []
        for row in rows:
            phase = f"{mode}.{row['phase']}"
            rendering = row["rendering"]
            actual = canonical_rendering(rendering)
            for key, value in expected.items():
                if actual[key] != value:
                    problems.append(f"{phase}.{key} differs: expected {value!r} observed {actual[key]!r}")
            bits = target["stencil_bits"]
            for path, value in state.items():
                seen = state_at(rendering.get("state"), path)
                if effective_state_value(path, seen, bits) != effective_state_value(path, value, bits):
                    problems.append(f"{phase}.state.{'.'.join(path)} differs: "
                                    f"expected {value!r} observed {seen!r}")
            witness = row["continuity"]
            for key, value in continuity.items():
                if witness.get(key) != value:
                    problems.append(f"{phase}.{key} differs: expected {value!r} observed {witness.get(key)!r}")
            attachments.append({key: witness[key] for key in
                                ("read_buffer", "attachment_type", "attachment_level",
                                 "depth_type", "stencil_type")})
            if row["submitted"] != int(mode == "draw" and row["phase"] == "post"):
                problems.append(f"{phase} has an incorrect submission witness")
        observed_attachments.append(attachments)
    if observed_attachments[0] != observed_attachments[1]:
        problems.append("the omission control observed a different attachment")
    return problems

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

def execute_gl(case: dict, executable: Path, workdir: Path,
               directory: Path, mode: str,
               observations: list[tuple[int, int]] | None = None) -> tuple:
    """The one GL execution and observation path for both policies."""
    mode_dir = workdir / mode
    mode_dir.mkdir()
    command = [str(executable), "--input", str(directory), "--out", str(mode_dir),
               "--mode", mode]
    for operation, target in observations or ():
        command += ["--observe", f"{operation}:{target}"]
    completed = worker.run(
        command, writable=mode_dir, readable=(directory,), graphics="gl",
        translated=case["architecture"] == "x86_64")
    native_status(mode_dir, completed, f"GL {mode}", jsonl=True)
    try:
        rows = [json.loads(line)
                for line in completed.stdout.splitlines() if line.strip()]
        if not all(isinstance(row, dict) for row in rows):
            raise ValueError("observation rows are not objects")
    except (ValueError, KeyError, TypeError) as malformed:
        raise QualificationProblem(
            "execution_error",
            f"malformed GL observation record: {malformed}") from malformed
    restore = admitted_observation(mode_dir / "observed-0-restore.bgra", mode_dir)
    post = admitted_observation(mode_dir / "observed-0-post.bgra", mode_dir)
    result = admitted_observation(mode_dir / "result.bgra", mode_dir)
    environment = legacy_gl_context(rows[0].pop("context", None))
    manifest = None
    if observations:
        manifest = json.loads(admitted_observation(
            mode_dir / "observations.json", mode_dir).read_text())
    return (mode_dir, rows, restore.read_bytes(), post.read_bytes(),
            result.read_bytes(), environment, manifest)

def run_gl(case: dict, executable: Path, workdir: Path, constants: dict,
           prepared: tuple) -> dict:
    workload, directory, reference, seed, _evidence = prepared
    width, height = workload["target"]["width"], workload["target"]["height"]
    seed_declaration = workload["target"]["initial_color"]
    translated = case["architecture"] == "x86_64"

    observations = {}
    for mode in ("draw", "omit"):
        mode_dir, rows, restore, post, result, environment, _manifest =             execute_gl(case, executable, workdir, directory, mode)
        if [(row.get("transition"), row.get("phase")) for row in rows] != [
                (0, "restore"), (0, "post")]:
            raise QualificationProblem(
                "execution_error",
                "the trusted observer did not report exactly one draw boundary")
        check_environment(environment, case.get("environment"))
        if result != post:
            raise QualificationProblem(
                "execution_error",
                f"GL {mode}: candidate readback differs from the trusted observation")
        observations[mode] = {
            "rows": rows, "environment": environment, "readback_matches": True,
            "restore": restore, "post": post,
        }

    draw, omission = observations["draw"], observations["omit"]
    for observation in observations.values():
        check_environment(observation["environment"], case.get("environment"))
    try:
        problems = compare_gl_rows({mode: item["rows"] for mode, item in observations.items()},
                                   workload)
    except (EvidenceError, ValueError, KeyError, TypeError) as malformed:
        raise QualificationProblem(
            "execution_error", f"malformed GL resource observation: {malformed}") from malformed

    def compare_seed(actual: bytes, layout="BGRA8", origin="lower_left") -> dict:
        return compare_pixels(
            seed, actual, width=width, height=height,
            reference_layout=seed_declaration["layout"],
            reference_origin=seed_declaration["origin"],
            actual_layout=layout, actual_origin=origin)

    statistics = {
        "restore_vs_seed": compare_seed(draw["restore"]),
        "post_vs_reference": compare_native(reference, draw["post"], case, width,
                                            height, "lower_left"),
        "omitted_restore_vs_seed": compare_seed(omission["restore"]),
        "omitted_post_vs_seed": compare_seed(omission["post"]),
        "omitted_post_vs_reference": compare_native(reference, omission["post"],
                                                    case, width, height, "lower_left"),
    }
    changed = compare_seed(reference, case["reference"]["layout"],
                           case["reference"]["origin"])["mismatched_pixels"]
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

def execute_metal(case: dict, executable: Path, workdir: Path,
                  constants: dict, directory: Path,
                  modes: list[str],
                  observations: list[tuple[int, int]] | None = None) -> tuple:
    """The one Metal execution path for single and ordered policies."""
    program = None
    translation = None
    if case.get("translated", False):
        program, translation = translate_case(
            directory, workdir, constants["translator"])
    readable = (directory, program.parent) if program is not None else (directory,)
    results = []
    environment = {}
    draw_index = 0
    for mode in modes:
        name = "omit" if mode == "omit" else f"run-{draw_index}"
        if mode == "draw":
            draw_index += 1
        run_dir = workdir / name
        run_dir.mkdir()
        command = [str(executable), "--input", str(directory),
                   "--out", str(run_dir)]
        if program is not None:
            command += ["--program", str(program)]
        if mode == "omit":
            command += ["--mode", "omit"]
        if mode == "draw":
            for operation, target in observations or ():
                command += ["--observe", f"{operation}:{target}"]
        completed = worker.run(command, writable=run_dir, readable=readable,
                               graphics="metal")
        status = native_status(run_dir, completed, f"Metal {mode}", jsonl=False)
        gpu = status.get("gpu", {})
        if (gpu.get("mode") != mode or gpu.get("prepared") is not True or
                gpu.get("completed") is not (mode == "draw")):
            raise QualificationProblem(
                "execution_error",
                f"the Metal {mode} execution did not report the expected "
                "preparation and completion states")
        if mode == "draw" and not environment:
            environment = gpu
        manifest = None
        if mode == "draw" and observations:
            manifest = json.loads(admitted_observation(
                run_dir / "observations.json", run_dir).read_text())
        results.append(
            (admitted_observation(run_dir / "result.bgra", run_dir).read_bytes(),
             gpu, manifest, run_dir))
    return translation, results, environment

def run_metal(case: dict, executable: Path, workdir: Path, constants: dict,
             prepared: tuple) -> dict:
    workload, directory, reference, seed, _evidence = prepared
    width, height = workload["target"]["width"], workload["target"]["height"]
    translation, results, environment = execute_metal(
        case, executable, workdir, constants, directory,
        ["draw", "draw", "omit"])
    (draw_a, _unused, _manifest_a, _dir_a), (draw_b, _unused, _manifest_b,
     _dir_b), (omission, _unused, _manifest_omission, _dir_omission) = results
    problems = []
    if draw_a != draw_b:
        problems.append("two independent executions produced different raw results")
    seed_declaration = workload["target"]["initial_color"]

    def compare_seed(actual: bytes) -> dict:
        return compare_pixels(
            seed, actual, width=width, height=height,
            reference_layout=seed_declaration["layout"],
            reference_origin=seed_declaration["origin"],
            actual_layout="BGRA8", actual_origin="top_left")

    statistics = {
        "post_vs_reference": compare_native(reference, draw_a, case, width,
                                            height, "top_left"),
        "omitted_post_vs_seed": compare_seed(omission),
        "omitted_post_vs_reference": compare_native(
            reference, omission, case, width, height, "top_left"),
    }
    if statistics["post_vs_reference"]["exact"] is False:
        problems.append("the rendered attachment differs from the original observation")
    statistics["contribution"] = compare_seed(draw_a)["mismatched_pixels"]
    if statistics["contribution"] != case["contribution"]:
        problems.append(f"the draw changed {statistics['contribution']} pixels, "
                        f"expected {case['contribution']}")
    if statistics["omitted_post_vs_seed"]["exact"] is False:
        problems.append("the omission control did not preserve the seed image")
    if statistics["post_vs_reference"]["pixels"] != case["pixels"]:
        problems.append("the compared extent differs from the pinned case")
    statistics["pixels"] = statistics["post_vs_reference"]["pixels"]
    outcome = {"problems": problems, "statistics": statistics,
               "environment": environment}
    if translation is not None:
        outcome["translation"] = translation
    return outcome

def compare_ordered_descriptor(workload: dict, operation: dict,
                               rendering: dict) -> list[str]:
    """Compare one observed draw to the trusted effective operation."""
    problems = []
    expected = canonical_rendering(workload, expected=True, operation=operation)
    actual = canonical_rendering(rendering)
    expected_textures = expected.pop("textures", {})
    actual_textures = actual.pop("textures", {})
    for key, value in expected.items():
        if actual.get(key) != value:
            problems.append(f"draw {operation.get('ordinal')}.{key} differs: "
                            f"expected {value!r} observed {actual.get(key)!r}")
    for key, value in expected_textures.items():
        observed = actual_textures.get(key)
        if observed is None:
            problems.append(f"draw {operation.get('ordinal')}.texture {key} is absent")
            continue
        if value["levels"]:
            if observed != value:
                problems.append(
                    f"draw {operation.get('ordinal')}.texture {key} differs")
        else:
            # Target-backed storage: descriptor fields are compared here and
            # the sampled content/native identity are checked by the runner.
            for field in ("target", "base_level", "max_level"):
                if observed.get(field) != value.get(field):
                    problems.append(
                        f"draw {operation.get('ordinal')}.texture {key}.{field} differs")
    targets = {item["id"]: item for item in workload["targets"]}
    target = targets[operation["target"]]
    state = applicable_state(workload, operation["state"])
    bits = target["stencil_bits"]
    for path, value in state.items():
        seen = state_at(rendering.get("state"), path)
        if (effective_state_value(path, seen, bits) !=
                effective_state_value(path, value, bits)):
            problems.append(f"draw {operation.get('ordinal')}.state."
                            f"{'.'.join(path)} differs")
    return problems

def ordered_continuity_problems(rows: list[dict], draws: list[dict],
                                workload: dict, mode: str) -> list[str]:
    problems = []
    targets = {item["id"]: item for item in workload["targets"]}
    names: dict[str, object] = {}
    for ordinal, draw in enumerate(draws):
        restore, post = rows[ordinal * 2:ordinal * 2 + 2]
        if (restore.get("phase"), post.get("phase")) != ("restore", "post"):
            problems.append(f"{mode} draw {ordinal} has no restore/post pair")
            continue
        for phase, row in (("restore", restore), ("post", post)):
            if row.get("operation") != draw["operation_index"]:
                problems.append(
                    f"{mode} draw {ordinal} {phase} operation identity differs")
            expected_submitted = 0 if mode == "omit" or phase == "restore" else 1
            expected_count = 0 if mode == "omit" else (
                ordinal if phase == "restore" else ordinal + 1)
            if row.get("submitted") != expected_submitted:
                problems.append(
                    f"{mode} draw {ordinal} {phase} submission witness differs")
            if row.get("submitted_draws") != expected_count:
                problems.append(
                    f"{mode} draw {ordinal} {phase} cumulative submission differs")
        for key in ("context", "draw_framebuffer", "read_framebuffer"):
            before = restore["continuity"].get(key)
            if not before or before != post["continuity"].get(key):
                problems.append(f"{mode} draw {ordinal} continuity failed on {key}")
        if post["submitted"] != int(mode == "draw"):
            problems.append(f"{mode} draw {ordinal} has an incorrect submission witness")
        if restore["submitted"] != 0:
            problems.append(f"{mode} draw {ordinal} submitted during restore")
        target = targets[draw["target"]]
        expected_continuity = {
            "framebuffer_status": 0x8CD5, "draw_buffer": 0x8CE0,
            "read_buffer": 0x8CE0, "format": target["internal_format"],
            "width": target["width"], "height": target["height"],
            "samples": 0 if target["samples"] <= 1 else target["samples"]}
        if target["depth_bits"] == target["stencil_bits"] == 0:
            expected_continuity.update(attachment_type=0x1702,
                                       attachment_level=0, depth_type=0,
                                       stencil_type=0)
        witness = post["continuity"]
        for key, value in expected_continuity.items():
            if witness.get(key) != value:
                problems.append(f"{mode} draw {ordinal}.{key} differs: "
                                f"expected {value!r} observed {witness.get(key)!r}")
        name = witness.get("attachment_name")
        if draw["target"] in names and names[draw["target"]] != name:
            problems.append(f"{mode} draw {ordinal} recreated its target")
        names[draw["target"]] = name
    if len(names) != len(set(names.values())):
        problems.append(f"{mode} distinct targets share one attachment")
    return problems

def run_ordered_gl(case: dict, executable: Path, workdir: Path, constants: dict,
                   prepared: tuple) -> dict:
    workload, directory, reference, omission, draw_images, omit_images,         _evidence = prepared
    output = workload_output_target(workload)
    width, height = output["width"], output["height"]
    draws = ordered_draws(workload)
    targets = {item["id"]: item for item in workload["targets"]}
    translated = case["architecture"] == "x86_64"
    problems: list[str] = []
    observations = {}
    schedule = ordered_observation_schedule(workload)
    reference_manifest = ordered_observation_reference(case, workload)
    reference_dir = root() / "workloads" / case["workload"] / "reference"
    for mode in ("draw", "omit"):
        mode_dir, rows, restore, post, result, environment, manifest = \
            execute_gl(case, executable, workdir, directory, mode,
                       observations=schedule if mode == "draw" else None)
        expected_rows = [(ordinal, draw["operation_index"], phase)
                         for ordinal, draw in enumerate(draws)
                         for phase in ("restore", "post")]
        if [(row.get("transition"), row.get("operation"), row.get("phase"))
                for row in rows] != expected_rows:
            raise QualificationProblem(
                "execution_error",
                "the trusted observer did not report the pinned draw boundaries")
        check_environment(environment, case.get("environment"))
        buffer_native = {}
        texture_native = {}
        for ordinal, draw in enumerate(draws):
            operation = dict(draw, ordinal=ordinal)
            target = targets[draw["target"]]
            draw_width, draw_height = target["width"], target["height"]
            restore = admitted_observation(
                mode_dir / f"observed-{ordinal}-restore.bgra", mode_dir)
            post = admitted_observation(
                mode_dir / f"observed-{ordinal}-post.bgra", mode_dir)
            restore_bytes, post_bytes = restore.read_bytes(), post.read_bytes()
            if mode == "draw":
                expected_restore, expected_post = draw_images[ordinal]
                if not compare_pixels(
                        expected_restore, restore_bytes, width=draw_width,
                        height=draw_height, reference_layout="RGBA8",
                        reference_origin="top_left", actual_layout="BGRA8",
                        actual_origin="lower_left")["exact"]:
                    problems.append(f"draw {ordinal} restore differs")
                if not compare_pixels(
                        expected_post, post_bytes, width=draw_width,
                        height=draw_height, reference_layout="RGBA8",
                        reference_origin="top_left", actual_layout="BGRA8",
                        actual_origin="lower_left")["exact"]:
                    problems.append(f"draw {ordinal} post differs")
            else:
                for label, image in (("restore", restore_bytes),
                                     ("post", post_bytes)):
                    if not compare_pixels(
                            omit_images[ordinal], image, width=draw_width,
                            height=draw_height, reference_layout="RGBA8",
                            reference_origin="top_left", actual_layout="BGRA8",
                            actual_origin="lower_left")["exact"]:
                        problems.append(
                            f"omission draw {ordinal} {label} differs")
            for row in (rows[ordinal * 2], rows[ordinal * 2 + 1]):
                problems.extend(compare_ordered_descriptor(
                    workload, operation, row["rendering"]))
            rendering = rows[ordinal * 2 + 1]["rendering"]
            resource_buffers = [record["id"] for record in
                                rendering.get("resources", [])
                                if record["id"].startswith("buffer-")]
            native_buffers = rows[ordinal * 2 + 1].get("native", {}).get(
                "buffers", [])
            if len(resource_buffers) != len(native_buffers):
                problems.append(f"draw {ordinal} native buffer count differs")
            else:
                native_by_resource = dict(zip(resource_buffers, native_buffers))
                observed_attributes = {
                    item["name"]: item.get("buffer")
                    for item in rendering.get("attributes", [])
                    if item.get("enabled")}
                for item in draw["attributes"]:
                    if not item["enabled"]:
                        continue
                    observed = observed_attributes.get(item["name"])
                    if observed not in native_by_resource:
                        problems.append(
                            f"draw {ordinal} attribute buffer identity is missing")
                        continue
                    native = native_by_resource[observed]
                    canonical = item["buffer"]
                    if canonical in buffer_native and buffer_native[canonical] != native:
                        problems.append(f"draw {ordinal} recreated buffer {canonical}")
                    buffer_native[canonical] = native
                if draw["draw"].get("indexed"):
                    observed = rendering["draw"].get("index_buffer")
                    if observed not in native_by_resource:
                        problems.append(
                            f"draw {ordinal} index buffer identity is missing")
                    else:
                        canonical = draw["draw"]["index_buffer"]
                        native = native_by_resource[observed]
                        if (canonical in buffer_native and
                                buffer_native[canonical] != native):
                            problems.append(
                                f"draw {ordinal} recreated index buffer {canonical}")
                        buffer_native[canonical] = native
            for binding in draw.get("texture_bindings", []):
                texture = next(item for item in workload["textures"]
                               if item["id"] == binding["texture"])
                owners = [target for target in targets.values()
                          if target.get("color_texture") == texture["id"]]
                if not owners:
                    observed_binding = next(
                        item for item in rows[ordinal * 2 + 1]["rendering"][
                            "texture_bindings"] if item["unit"] == binding["unit"])
                    try:
                        native_index = int(
                            observed_binding["texture"].rsplit("-", 1)[1])
                    except (IndexError, ValueError):
                        native_index = -1
                    observed_native = rows[ordinal * 2 + 1].get(
                        "native", {}).get("textures", [])
                    native_name = (observed_native[native_index]
                                   if 0 <= native_index < len(observed_native)
                                   else None)
                    if texture["id"] in texture_native and texture_native[
                            texture["id"]] != native_name:
                        problems.append(
                            f"draw {ordinal} recreated sampled texture "
                            f"{texture['id']}")
                    texture_native[texture["id"]] = native_name
                    continue
                owner = owners[0]
                producer = max((prior for prior in range(ordinal)
                                if draws[prior]["target"] == owner["id"]),
                               default=None)
                if producer is None:
                    continue
                observed_binding = next(
                    item for item in rows[ordinal * 2 + 1]["rendering"][
                        "texture_bindings"] if item["unit"] == binding["unit"])
                observed_texture = next(
                    item for item in rows[ordinal * 2 + 1]["rendering"][
                        "textures"] if item["id"] == observed_binding["texture"])
                level = observed_texture["levels"][0]
                record = next(item for item in rows[ordinal * 2 + 1][
                    "rendering"]["resources"] if item["id"] == level["data"])
                if mode == "draw":
                    expected = case.get("sampled_sha256", {}).get(
                        f"{ordinal}:{binding['unit']}")
                    if expected is None:
                        problems.append(
                            f"draw {ordinal}.{binding['unit']} sampled digest is not pinned")
                    elif expected != record["sha256"]:
                        problems.append(
                            f"draw {ordinal} sampled attachment payload differs")
                try:
                    native_index = int(
                        observed_binding["texture"].rsplit("-", 1)[1])
                except (IndexError, ValueError):
                    native_index = -1
                observed_native = rows[ordinal * 2 + 1].get(
                    "native", {}).get("textures", [])
                native_name = (observed_native[native_index]
                               if 0 <= native_index < len(observed_native)
                               else None)
                attachment = rows[producer * 2]["continuity"].get(
                    "attachment_name")
                if native_name != attachment:
                    problems.append(
                        f"draw {ordinal} sampled unit {binding['unit']} native "
                        "identity differs")
        if len(buffer_native) != len(set(buffer_native.values())):
            problems.append("distinct buffers collapsed to one native allocation")
        problems.extend(ordered_continuity_problems(rows, draws, workload, mode))
        if case.get("ends_with_output"):
            last_post = admitted_observation(
                mode_dir / f"observed-{len(draws) - 1}-post.bgra", mode_dir)
            if result != last_post.read_bytes():
                problems.append(
                    f"ordered GL {mode}: candidate readback differs from the "
                    "trusted final observation")
        observations[mode] = {"result": result, "environment": environment,
                              "manifest": manifest, "dir": mode_dir}
    statistics = {
        "post_vs_reference": compare_native(
            reference, observations["draw"]["result"], case, width, height,
            "lower_left"),
        "omission_vs_reference": compare_native(
            omission, observations["omit"]["result"], case, width, height,
            "lower_left"),
        "draws": len(draws),
        "pixels": width * height,
    }
    if statistics["post_vs_reference"]["exact"] is False:
        problems.append("the ordered attachment differs from the pinned reference")
    if statistics["omission_vs_reference"]["exact"] is False:
        problems.append("the omission result differs from the pinned omission image")
    observation_report = None
    if observations["draw"]["manifest"] is not None:
        observation_report = compare_observations(
            reference_manifest, observations["draw"]["manifest"],
            reference_dir=reference_dir,
            candidate_dir=observations["draw"]["dir"],
            first_operation=0, operation_count=len(workload["operations"]))
        if observation_report["status"] != "exact":
            problems.append(
                f"selected GL observations are {observation_report['status']}: "
                f"{observation_report['first_evidence_gap'] or observation_report['first_observed_divergence']}")
    else:
        problems.append("the GL adapter did not retain a selected observation manifest")
    if observation_report is not None:
        statistics["ordered_observations"] = observation_summary(observation_report)
    if observations["draw"]["result"] == observations["omit"]["result"]:
        problems.append("the omission control did not differ from the ordinary result")
    if statistics["post_vs_reference"]["pixels"] != case["pixels"]:
        problems.append("the compared extent differs from the pinned case")
    return {"problems": problems, "statistics": statistics,
            "environment": observations["draw"]["environment"]}

def run_ordered_metal(case: dict, executable: Path, workdir: Path,
                      constants: dict, prepared: tuple) -> dict:
    workload, directory, reference, omission, draw_images, _omit_images,         _evidence = prepared
    output = workload_output_target(workload)
    width, height = output["width"], output["height"]
    schedule = ordered_observation_schedule(workload)
    reference_manifest = ordered_observation_reference(case, workload)
    reference_dir = root() / "workloads" / case["workload"] / "reference"
    translation, executed, environment = execute_metal(
        case, executable, workdir, constants, directory, ["draw", "draw"],
        observations=schedule)
    results = [item[0] for item in executed]
    problems = []
    if results[0] != results[1]:
        problems.append("two independent ordered Metal executions differ")
    observation_reports = []
    for _result, _gpu, manifest, run_dir in executed:
        if manifest is None:
            problems.append("the Metal adapter did not retain a selected observation manifest")
            continue
        report = compare_observations(
            reference_manifest, manifest, reference_dir=reference_dir,
            candidate_dir=run_dir, first_operation=0,
            operation_count=len(workload["operations"]))
        observation_reports.append(report)
        if report["status"] != "exact":
            problems.append(
                f"selected Metal observations are {report['status']}: "
                f"{report['first_evidence_gap'] or report['first_observed_divergence']}")
    statistics = {
        "post_vs_reference": compare_native(
            reference, results[0], case, width, height, "top_left"),
        "pixels": width * height,
    }
    if observation_reports:
        statistics["ordered_observations"] = [
            observation_summary(report) for report in observation_reports]
    if statistics["post_vs_reference"]["exact"] is False:
        problems.append("the ordered Metal attachment differs from the pinned reference")
    if statistics["post_vs_reference"]["pixels"] != case["pixels"]:
        problems.append("the compared extent differs from the pinned case")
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

RUNNERS = {"gl-draw": run_gl, "metal-draw": run_metal,
           "ordered-gl": run_ordered_gl, "ordered-metal": run_ordered_metal,
           "function": run_function}
COMPILERS = {"gl-draw": compile_gl, "metal-draw": compile_metal,
             "ordered-gl": compile_gl, "ordered-metal": compile_metal,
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
            translator = None
            builds: dict[tuple, tuple] = {}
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
                         "evidence_tier": case["evidence_tier"]}
                if "assumption" in case:
                    entry["assumption"] = case["assumption"]
                workdir = output / name
                try:
                    # Evidence identities and applicability precede compiler work.
                    if case["kind"] == "function":
                        entry["import_record"] = import_binding(
                            "constant-buffer",
                            {case["scenarios_sha256"], case["reference_sha256"]},
                            evidence_tier=case["evidence_tier"],
                            expected_sha256=case.get("import_sha256"))
                        prepared = None
                    elif case["kind"] in ("ordered-gl", "ordered-metal"):
                        entry["import_record"] = import_binding(
                            case["workload"], ordered_import_hashes(case),
                            evidence_tier=case["evidence_tier"],
                            expected_sha256=case.get("import_sha256"))
                        prepared = verified_ordered_inputs(case)
                    else:
                        entry["import_record"] = import_binding(
                            case["workload"],
                            {case["reference"]["sha256"], case["seed"]["sha256"]},
                            evidence_tier=case["evidence_tier"],
                            expected_sha256=case.get("import_sha256"))
                        prepared = verified_case_inputs(case)
                    require_applicable(case)
                    if tools is None:
                        tools = toolchain()
                        report["toolchain"] = {key: tools[key] for key in
                                               ("clang", "clangxx", "linker", "sdk",
                                                "clang_sha256", "clangxx_sha256",
                                                "linker_sha256", "sdk_version",
                                                "sdk_settings_sha256")}
                    architecture = case.get("architecture", "arm64")
                    compiler = COMPILERS[case["kind"]]
                    key = (compiler.__name__, architecture)
                    if key not in builds:
                        build_dir = Path(temporary) / f"build-{key[0]}-{key[1]}"
                        build_dir.mkdir()
                        builds[key] = compiler(
                            sources, build_dir, architecture, tools)
                    executable, recipe = builds[key]
                    entry["recipe"] = recipe
                    entry["executable_sha256"] = sha256_file(executable)
                    entry["architecture"] = case.get("architecture", "arm64")
                    entry["evidence_sha256"] = (prepared[-1]
                                                if prepared else case["scenarios_sha256"])
                    entry["reference_sha256"] = (case["reference"]["sha256"]
                                                 if "reference" in case else
                                                 case["reference_sha256"])
                    workdir.mkdir(parents=True, exist_ok=True)
                    if case.get("translated"):
                        # The translator package and its runtime closure are
                        # run-scoped; every case still gets its own artifact
                        # directory and translation.
                        if translator is None:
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
                    runner = {"toolchain": tools, "sanitizer": tools["sanitizer"]}
                    if case.get("translated"):
                        runner["translator"] = translator
                    outcome = RUNNERS[case["kind"]](
                        case, executable, workdir, runner, prepared)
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
