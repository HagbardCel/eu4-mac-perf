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
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from tools.compare import compare_observations, compare_pixels
from tools.workload_view import (Prepared, attribute_manifest,
                                 prepare as prepare_workload)
from tools.workload_view import view as workload_view
from tools.evidence import (EvidenceError, admit_output,
                            admitted_output_file, root,
                            legacy_gl_context, sha256_bytes, sha256_file,
                            verified_file, workload_record, workload_resource)
from validation import function_compare
from validation import worker

REPO_ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST = (
    "renderer/engine/function_adapters.hpp",
    "renderer/engine/gfx_draw.cpp",
    "renderer/engine/gfx_draw.hpp",
    "renderer/engine/gfx_force_wireframe.cpp",
    "renderer/engine/gfx_force_wireframe.hpp",
    "renderer/engine/gfx_set_constant_buffer.cpp",
    "renderer/engine/gfx_set_constant_buffer.hpp",
    "renderer/gl/backend.c",
    "renderer/gl/backend.h",
    "renderer/metal/backend.mm",
    "renderer/metal/backend.h",
    "renderer/metal/shaders.metal",
    "renderer/draw_semantics.h",
    "tools/shader_translate.py",
    "tools/workload_view.py",
)

# The engine declaration is a trusted ABI: a candidate may implement it but may
# not redefine it without review.
TRUSTED_ABI = (
    "renderer/engine/function_adapters.hpp",
    "renderer/engine/gfx_draw.hpp",
    "renderer/engine/gfx_force_wireframe.hpp",
    "renderer/engine/gfx_set_constant_buffer.hpp",
    "renderer/gl/backend.h",
    "renderer/metal/backend.h",
    "tools/workload_view.py",
)

SYNTHETIC_REF_HASHES = {
    "full_blue": "fec0f57de0b19bc7dacb5b0fc3de7b56fc68dfdbeeebc8f9f4c506bf6e821c77",
    "full_green": "83fd42e005dae0b86d822aca42841f845589041c4031397f06f631b814991e1e",
    "full_black": "20e65596fe7c15642996b35ef3054f8c93a772fc0e91f66b3174ae8ff26a2921",
    "centre_blue": "c933ff337c06696e4dbac8e14600be87d7d8afec7f60faf4b2d7aad4cb846805",
    "full_red": "40ec232d5d5d799b4ef08c2459b1109491948123c89ebf704636d85aede601d6",
    "aabb": "c95f07c8991217a06951d6dcaeeb9630197fad59401f549b6e7f857b80567507",
}

ENGINE_VERTEX_GLSL = (
    b"#version 120\nattribute vec2 in_POSITION;\n"
    b"void main(){ gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n"
)
ENGINE_FRAGMENT_GLSL = (
    b"#version 120\nuniform vec4 UNIFORM1[9];\n"
    b"void main(){ gl_FragColor = UNIFORM1[8]; }\n"
)
ENGINE_TRANSLATION_INPUT_SHA256 = (
    "87607e7b680f83916025a0421e29a4014f6610e2cc4371d47a95578d9f449a59"
)

TYPED_FIXTURE_SOURCES = {
    "validation/lifecycle_fixture.h": (
        "92a38eec9d9c6d874fc15da0ff1a73c45ae6ef1173c494ba2f0d5686a48fdd8f"
    ),
    "validation/host.mm": (
        "16fb9bc587c0a48f0d4a2bf8741622a895451974db91caf062bbeeb5d4020589"
    ),
}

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

for _arch in ("x86_64", "arm64"):
    CASES[f"incremental-metal-draw-{_arch}"] = {
        **{key: CASES["offscreen-isolated-capture"][key] for key in (
            "evidence_tier", "workload", "input_sha256", "import_sha256",
            "reference", "seed", "pixels", "contribution", "macos_build")},
        "kind": "incremental-metal-draw",
        "translated": True,
        "architecture": _arch,
    }

CASES["incremental-metal-lifecycle"] = {
    "kind": "incremental-lifecycle",
    "evidence_tier": "synthetic",
    "architecture": "x86_64",
    "fixture_sources": TYPED_FIXTURE_SOURCES,
    "shader_identities": {
        "eu4_lifecycle_vertex_glsl": "b77043118fdf511883b67f9a31bcf2a583330ab804bf25c35f6c21fd7439609f",
        "eu4_lifecycle_fragment_glsl": "03e703479230ceb9e2f32ab1bab2ed6765db912f001cc5b94a19d00ea1f3accc",
        "eu4_lifecycle_vertex_msl": "e4732020b8852a8655051a36c2fded4660f5ba7992588d81c9d53663ad0576c1",
        "eu4_lifecycle_fragment_msl": "21201aba74ce1a84fafeb6e69e221c32f4350d9172814e1123c0da269ae39567",
    },
    "references": tuple(
        {"mode": mode, "phase": phase, "layout": "BGRA8", "origin": "top_left",
         "dimensions": [4, 4], "sha256": SYNTHETIC_REF_HASHES[pattern]}
        for mode, pairs in (
            ("incremental-lifecycle", (
                ("centre-blue.bgra", "centre_blue"),
                ("full-blue.bgra", "full_blue"),
                ("texture-updated.bgra", "full_green"),
                ("index-before.bgra", "full_black"),
                ("index-after.bgra", "full_green"),
                ("result.bgra", "full_red"),
            )),
            ("incremental-lifecycle-omit-update", (
                ("centre-blue.bgra", "centre_blue"),
                ("full-blue.bgra", "full_blue"),
                ("texture-updated.bgra", "full_blue"),
                ("index-before.bgra", "full_black"),
                ("index-after.bgra", "full_blue"),
                ("result.bgra", "full_red"),
            )),
        )
        for phase, pattern in pairs
    ),
    "patterns": {
        ("incremental-lifecycle", "centre-blue.bgra"): "centre_blue",
        ("incremental-lifecycle", "full-blue.bgra"): "full_blue",
        ("incremental-lifecycle", "texture-updated.bgra"): "full_green",
        ("incremental-lifecycle", "index-before.bgra"): "full_black",
        ("incremental-lifecycle", "index-after.bgra"): "full_green",
        ("incremental-lifecycle", "result.bgra"): "full_red",
        ("incremental-lifecycle-omit-update", "centre-blue.bgra"): "centre_blue",
        ("incremental-lifecycle-omit-update", "full-blue.bgra"): "full_blue",
        ("incremental-lifecycle-omit-update", "texture-updated.bgra"): "full_blue",
        ("incremental-lifecycle-omit-update", "index-before.bgra"): "full_black",
        ("incremental-lifecycle-omit-update", "index-after.bgra"): "full_blue",
        ("incremental-lifecycle-omit-update", "result.bgra"): "full_red",
    },
}

CASES["engine-seam-gfx-draw"] = {
    "kind": "engine-seam-gfx-draw",
    "evidence_tier": "synthetic",
    "translated": True,
    "architecture": "x86_64",
    "fixture_sources": TYPED_FIXTURE_SOURCES,
    "shader_identities": {
        "vertex_sha256": "01bd2cae438e9615694305566f6280780638bdfee01f28054a84fe491de62601",
        "fragment_sha256": "3cb88d0307a3fb94bf130279d44ac9d0d3a91e808c622b70cf780a061236f9fa",
        "translation_input_sha256": ENGINE_TRANSLATION_INPUT_SHA256,
    },
    "references": (
        {"mode": "engine-draw", "phase": "result.bgra", "layout": "BGRA8",
         "origin": "top_left", "dimensions": [4, 4],
         "sha256": SYNTHETIC_REF_HASHES["aabb"]},
    ),
    "patterns": {("engine-draw", "result.bgra"): "aabb"},
}

MANDATORY = tuple(CASES)

class QualificationProblem(RuntimeError):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status

def read_observation(directory: Path, name: str) -> bytes:
    """Read one candidate-owned observation payload through the one admission path."""
    return admitted_observation(directory / name, directory).read_bytes()

def read_observation_json(directory: Path, name: str):
    """Decode one admitted candidate-generated JSON document."""
    return json.loads(read_observation(directory, name))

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

def xcrun(*arguments: str) -> str:
    return subprocess.check_output(["/usr/bin/xcrun", *arguments],
                                   text=True).strip()

def toolchain() -> dict:
    clang, clangxx = xcrun("--find", "clang"), xcrun("--find", "clang++")
    linker, sdk = xcrun("--find", "ld"), xcrun("--sdk", "macosx",
                                               "--show-sdk-path")
    resource = subprocess.check_output([clang, "-print-resource-dir"],
                                       text=True).strip()
    sanitizer = subprocess.check_output(
        [clang, "-print-file-name=libclang_rt.ubsan_osx_dynamic.dylib"],
        text=True).strip()
    settings = Path(sdk) / "SDKSettings.json"
    return {"clang": clang, "clangxx": clangxx, "linker": linker, "sdk": sdk,
            "resource": resource, "sanitizer": sanitizer,
            "clang_sha256": sha256_file(Path(clang)),
            "clangxx_sha256": sha256_file(Path(clangxx)),
            "linker_sha256": sha256_file(Path(linker)),
            "sdk_version": xcrun("--sdk", "macosx", "--show-sdk-version"),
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
                 framework: str, extra_flags: tuple[str, ...] = ()) -> tuple:
    """Link the trusted host/loader/adapter with backend-specific inputs."""
    readable = compiler_inputs(candidate_sources, tools)
    executable = build_dir / name
    recipe = build([tools["clangxx"], *compiler_flags(tools, architecture)[1:],
                    *extra_flags, "-fobjc-arc",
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
         str(candidate_sources / "renderer/engine/gfx_set_constant_buffer.cpp"),
         str(candidate_sources / "renderer/engine/gfx_draw.cpp"),
         str(REPO_ROOT / "renderer/workload.mm")],
        "Metal", extra_flags=("-std=c++20",))
    return executable, [recipe]

def compile_function(candidate_sources: Path, build_dir: Path,
                     architecture: str, tools: dict) -> tuple:
    readable = compiler_inputs(candidate_sources, tools)
    executable = build_dir / "function-host"
    recipe = build([tools["clangxx"], "-arch", architecture,
                    "-isysroot", tools["sdk"], "-std=c++20", "-O0", "-Wall", "-Wextra", "-Werror",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all",
                    str(REPO_ROOT / "validation/function_host.cpp"),
                    str(REPO_ROOT / "renderer/engine/function_adapters.cpp"),
                    str(candidate_sources / "renderer/engine/gfx_set_constant_buffer.cpp"),
                    str(candidate_sources / "renderer/engine/gfx_force_wireframe.cpp"),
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
    declared = {entry["sha256"] for entry in record.get("reference_members", [])}
    declared |= {entry["sha256"] for entry in record.get("source_members", [])}
    for agrees, message in (
            (record.get("verified") is True, "is not verified"),
            (evidence_tier is None or record.get("evidence_tier") == evidence_tier,
             "does not declare the case evidence tier"),
            (not set(required) - declared,
             "does not bind the pinned observation identities")):
        if not agrees:
            raise QualificationProblem(
                "invalid_provenance", f"import record for {name} {message}")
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

def reference_member(name: str, member: str, sha256: str, extent: int) -> bytes:
    """Admit one protected reference member and verify its extent and identity."""
    directory = root() / "workloads" / name / "reference"
    try:
        return verified_file(directory, member, extent, sha256)
    except EvidenceError as refused:
        status = ("missing_evidence" if not (directory / member).is_file()
                  else "invalid_provenance")
        raise QualificationProblem(
            status, f"reference {member} for {name} is not admissible: {refused}") from refused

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
    target = workload_view(workload)["targets"][0]
    extent = target["width"] * target["height"] * 4
    reference = reference_member(name, case["reference"]["member"],
                                 case["reference"]["sha256"], extent)
    declared = target["initial_color"]
    seed = blob_bytes(workload, declared["blob"])
    if (sha256_bytes(seed) != case["seed"]["sha256"] or
            declared["layout"] != case["seed"]["layout"] or
            declared["origin"] != case["seed"]["origin"]):
        raise QualificationProblem(
            "invalid_provenance",
            "the normalized seed is not the original pre-draw observation")
    return workload, directory, reference, seed, identity

def verified_ordered_inputs(case: dict) -> dict:
    """Pin one ordered workload, its final reference and its draw images.

    The manifest is read exactly once. Every reference member is admitted and
    verified against its pinned identity before any compilation or execution.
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
    extent = output["width"] * output["height"] * 4
    reference = reference_member(name, case["reference"]["member"],
                                 case["reference"]["sha256"], extent)
    omission = reference_member(name, case["omission_reference"]["member"],
                                case["omission_reference"]["sha256"], extent)
    targets = {item["id"]: item for item in workload_view(workload)["targets"]}
    images = []
    for index, draw in enumerate(draws):
        target = targets[draw["target"]]
        draw_extent = target["width"] * target["height"] * 4
        members = (
            ("restore", f"draw-{index}-restore.rgba", case["restore_sha256"][index]),
            ("post", f"draw-{index}-post.rgba", case["post_sha256"][index]),
            ("omitted", f"omit-{index}-restore.rgba", case["omit_sha256"][index]))
        images.append(tuple(
            (reference_member(name, member, sha256, draw_extent), "RGBA8",
             "top_left", target["width"], target["height"])
            for _phase, member, sha256 in members))
    return {"workload": workload, "directory": directory, "identity": identity,
            "draws": draws, "pinned": True, "reference": reference,
            "omission": omission, "images": images}

def _synthetic_reference_bytes(pattern: str) -> bytes:
    if pattern == "full_blue":
        return bytes([255, 0, 0, 255]) * 16
    if pattern == "full_green":
        return bytes([0, 255, 0, 255]) * 16
    if pattern == "full_black":
        return bytes([0, 0, 0, 255]) * 16
    if pattern == "full_red":
        return bytes([0, 0, 255, 255]) * 16
    if pattern == "centre_blue":
        return b"".join(
            bytes([255, 0, 0, 255] if (1 <= x <= 2 and 1 <= y <= 2) else [0, 0, 0, 255])
            for y in range(4) for x in range(4)
        )
    if pattern == "aabb":
        return bytes([0, 0, 255, 255]) * 8 + bytes([0, 255, 0, 255]) * 8
    raise QualificationProblem("execution_error", f"unknown synthetic pattern {pattern}")

def _extract_c_shader(text: str, name: str) -> bytes:
    body = text.split(f"{name}[] =", 1)[1].lstrip()
    if body.startswith('R"MSL('):
        return body.split('R"MSL(', 1)[1].split(')MSL";', 1)[0].encode()
    lines = [line.strip() for line in body.split(";\n\n", 1)[0].splitlines() if line.strip()]
    return "".join(ast.literal_eval(line) for line in lines).encode()

def _engine_translation_input(destination: Path | None = None) -> bytes:
    seed_bytes = b"\x00\x00\x00\xff" * 16
    vb_bytes = b"\x00" * 148
    doc = {
        "format_version": 1,
        "program": {"vertex": {"source": "shader-vertex"},
                    "fragment": {"source": "shader-pixel"}},
        "resources": [
            {"id": "pre-color", "blob": "blobs/seed.bgra",
             "bytes": len(seed_bytes), "sha256": sha256_bytes(seed_bytes)},
            {"id": "vertex-buffer", "blob": "blobs/vertex.bin",
             "bytes": len(vb_bytes), "sha256": sha256_bytes(vb_bytes)},
            {"id": "shader-vertex", "blob": "blobs/shader.vert",
             "bytes": len(ENGINE_VERTEX_GLSL),
             "sha256": sha256_bytes(ENGINE_VERTEX_GLSL)},
            {"id": "shader-pixel", "blob": "blobs/shader.frag",
             "bytes": len(ENGINE_FRAGMENT_GLSL),
             "sha256": sha256_bytes(ENGINE_FRAGMENT_GLSL)},
        ],
        "attributes": [
            {"buffer": "vertex-buffer", "components": 2, "divisor": 0,
             "enabled": True, "gl_type": 5126, "integer": False, "location": 0,
             "name": "in_POSITION", "normalized": False, "offset": 20, "stride": 32}
        ],
        "uniforms": [
            {"name": "UNIFORM1[0]", "type": "float", "components": 4, "elements": 9}
        ],
        "samplers": [],
        "textures": [],
        "draw": {"mode": 5, "first": 0, "count": 4, "indexed": False,
                 "instance_count": 1, "base_vertex": 0},
        "state": {
            "blend": {"enabled": False, "src_rgb": 1, "dst_rgb": 0,
                      "src_alpha": 1, "dst_alpha": 0,
                      "eq_rgb": 32774, "eq_alpha": 32774},
            "color_mask": [1, 1, 1, 1],
            "cull": {"enabled": False},
            "depth": {"test": False, "func": 515, "write": False},
            "stencil": {"test": False},
            "scissor": {"enabled": False, "box": [0, 0, 4, 4]},
            "viewport": [0, 0, 4, 4],
            "gl_state": {
                "alpha_test": {"enabled": False, "func": 518, "ref": 1.0},
                "cull": {"front": 2305, "mode": 1029},
                "depth": {"near": 0.0, "far": 1.0},
                "dither": False, "framebuffer_srgb": False, "multisample": False,
                "logic_op": {"enabled": False, "mode": 0},
                "polygon": {"mode": [6914, 6914], "offset_factor": 0.0,
                            "offset_fill": False, "offset_units": 0.0},
                "stencil": {"fail": 7680, "func": 519, "ref": 0,
                            "value_mask": 4294967295, "write_mask": 4294967295,
                            "zfail": 7680, "zpass": 7680},
            },
        },
        "target": {
            "width": 4, "height": 4, "internal_format": 32856, "samples": 1,
            "color_bits": [8, 8, 8, 8], "depth_bits": 0, "stencil_bits": 0,
            "srgb": False,
            "initial_color": {"blob": "pre-color", "layout": "BGRA8",
                              "origin": "lower_left"},
        },
    }
    raw = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode()
    if destination is not None:
        blobs = destination / "blobs"
        blobs.mkdir(parents=True, exist_ok=True)
        (blobs / "seed.bgra").write_bytes(seed_bytes)
        (blobs / "vertex.bin").write_bytes(vb_bytes)
        (blobs / "shader.vert").write_bytes(ENGINE_VERTEX_GLSL)
        (blobs / "shader.frag").write_bytes(ENGINE_FRAGMENT_GLSL)
        (destination / "workload.json").write_bytes(raw)
    return raw

def verified_typed_fixture(case: dict) -> dict:
    """Verify synthetic typed-fixture source, shader and reference identities."""
    source_digests = {}
    for relative, expected in case["fixture_sources"].items():
        path = REPO_ROOT / relative
        if not path.is_file():
            raise QualificationProblem(
                "missing_evidence", f"trusted fixture source {relative} is absent")
        actual = sha256_bytes(path.read_bytes())
        if actual != expected:
            raise QualificationProblem(
                "invalid_provenance",
                f"trusted fixture source {relative} does not match pinned identity")
        source_digests[relative] = actual

    shader_digests = {}
    if case["kind"] == "incremental-lifecycle":
        header_text = (REPO_ROOT / "validation/lifecycle_fixture.h").read_text()
        for name, expected in case["shader_identities"].items():
            actual = sha256_bytes(_extract_c_shader(header_text, name))
            if actual != expected:
                raise QualificationProblem(
                    "invalid_provenance",
                    f"lifecycle shader source {name} does not match pinned identity")
            shader_digests[name] = actual
    else:
        raw_input = _engine_translation_input()
        computed = {
            "vertex_sha256": sha256_bytes(ENGINE_VERTEX_GLSL),
            "fragment_sha256": sha256_bytes(ENGINE_FRAGMENT_GLSL),
            "translation_input_sha256": sha256_bytes(raw_input),
        }
        for name, expected in case["shader_identities"].items():
            if computed.get(name) != expected:
                raise QualificationProblem(
                    "invalid_provenance",
                    f"engine fixture {name} does not match pinned identity")
            shader_digests[name] = computed[name]

    canonical_refs = sorted(
        case["references"], key=lambda item: (item["mode"], item["phase"]))
    reference_sha256 = sha256_bytes(
        json.dumps(canonical_refs, sort_keys=True, separators=(",", ":")).encode())
    expected_images = {}
    for item in canonical_refs:
        key = (item["mode"], item["phase"])
        data = _synthetic_reference_bytes(case["patterns"][key])
        if sha256_bytes(data) != item["sha256"]:
            raise QualificationProblem(
                "invalid_provenance",
                f"derived reference bytes for {key} do not match pinned digest")
        width, height = item["dimensions"]
        expected_images[key] = (
            data, item["layout"], item["origin"], width, height)

    digests = {"sources": source_digests, "shaders": shader_digests}
    identity = sha256_bytes(
        json.dumps(digests, sort_keys=True, separators=(",", ":")).encode())
    return {"identity": identity, "digests": digests,
            "references": canonical_refs, "reference_sha256": reference_sha256,
            "images": expected_images}

def verified_draw_inputs(case: dict) -> dict:
    """Pin every image expected at a draw boundary, for one or many draws."""
    if "post_sha256" in case:
        return verified_ordered_inputs(case)
    workload, directory, reference, seed, identity = verified_case_inputs(case)
    target = workload_view(workload)["targets"][0]
    width, height = target["width"], target["height"]
    declared = target["initial_color"]
    restoration = (seed, declared["layout"], declared["origin"], width, height)
    post = (reference, case["reference"]["layout"],
            case["reference"]["origin"], width, height)
    return {"workload": workload, "directory": directory, "identity": identity,
            "draws": ordered_draws(workload), "pinned": False,
            "reference": reference, "omission": None,
            "images": [(restoration, post, restoration)]}

def workload_output_target(workload: dict) -> dict:
    """Resolve the effective output attachment."""
    view = workload_view(workload)
    targets = {item["id"]: item for item in view["targets"]}
    output = view.get("output")
    if output not in targets:
        raise QualificationProblem("invalid_provenance",
                                   "the workload output is not a target")
    return targets[output]

def ordered_draws(workload: dict) -> list[dict]:
    return [dict(operation, operation_index=index)
            for index, operation in enumerate(workload_view(workload)["operations"])
            if operation.get("kind") == "draw"]

def ordered_observation_schedule(workload: dict) -> list[tuple[int, int]]:
    """The selected boundaries are the draws' own target operations."""
    view = workload_view(workload)
    targets = {item["id"]: index for index, item in enumerate(view["targets"])}
    return [(index, targets[operation["target"]])
            for index, operation in enumerate(view["operations"])
            if operation.get("kind") == "draw"]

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
            "input_sha256": case["input_sha256"],
            "observations": observations}

def observation_summary(report: dict) -> dict:
    return {"expected": report["observations"],
            "matched": len(report["matched_observations"]),
            "status": report["status"],
            "correspondence": report["correspondence"],
            "unobserved_intervals": report["unobserved_intervals"],
            "first_observed_divergence": report["first_observed_divergence"],
            "first_evidence_gap": report["first_evidence_gap"]}

def effective_buffer_bytes(workload: dict, operation_index: int,
                           identity: str) -> bytes:
    """One buffer resource's bytes as visible to a later ordered operation."""
    body = bytearray(blob_bytes(workload, identity))
    for operation in workload_view(workload)["operations"][:operation_index]:
        if (operation.get("kind") != "buffer_update" or
                operation.get("buffer") != identity):
            continue
        update = blob_bytes(workload, operation["data"])
        offset = operation["offset"]
        body[offset:offset + len(update)] = update
    return bytes(body)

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

def require_extent(problems: list[str], statistics: dict, case: dict) -> None:
    if statistics["post_vs_reference"]["pixels"] != case["pixels"]:
        problems.append("the compared extent differs from the pinned case")
    statistics["pixels"] = statistics["post_vs_reference"]["pixels"]

def require_exact(problems: list[str], label: str, statistics: dict) -> None:
    if statistics["exact"] is False:
        problems.append(label)

def compare_state(problems: list[str], expected: dict, observed: dict,
                  target: dict, label: str) -> None:
    bits = target["stencil_bits"]
    for path, value in expected.items():
        seen = state_at(observed, path)
        if (effective_state_value(path, seen, bits) !=
                effective_state_value(path, value, bits)):
            problems.append(f"{label}.state.{'.'.join(path)} differs: "
                            f"expected {value!r} observed {seen!r}")

def outcome(problems: list[str], statistics: dict, environment: dict,
            translation: dict | None = None) -> dict:
    result = {"problems": problems, "statistics": statistics,
              "environment": environment}
    if translation is not None:
        result["translation"] = translation
    return result

def resource_labels(bindings: dict) -> dict:
    """Use the first binding as a process-independent resource identity."""
    representatives = {}
    return {name: None if identity is None else representatives.setdefault(identity, name)
            for name, identity in sorted(bindings.items())}

def canonical_rendering(workload: dict, *, expected: bool = False,
                        operation: dict | None = None) -> dict:
    """Normalize descriptors and payload identities from either source.

    With `operation`, the view describes one ordered draw; otherwise the
    workload's canonical first operation. Resource labels are names or units,
    never native names, so an expected manifest and an observed live workload
    compare by role rather than by synthesized identifier.
    """
    single = operation is None
    view = workload_view(workload)
    operation = view["operations"][0] if single else operation
    operation_index = operation.get("operation_index")
    programs = {item["id"]: item for item in view["programs"]}
    targets = {item["id"]: item for item in view["targets"]}
    program = programs[operation["program"]]
    target = targets[operation["target"]]
    attributes = [item for item in operation.get("attributes", [])
                  if item["enabled"] or "constant_value" in item]
    uniforms = operation.get("uniforms", [])
    samplers = operation.get("samplers", [])
    bindings = operation.get("texture_bindings", [])
    referenced = {item["texture"] for item in bindings}
    textures = (view["textures"] if single else
                [item for item in view["textures"] if item["id"] in referenced])

    def digest(identity):
        return workload_record(workload, identity)["sha256"]

    def buffer_digest(identity):
        if operation_index is None:
            return digest(identity)
        return sha256_bytes(effective_buffer_bytes(workload, operation_index,
                                                   identity))

    labels = resource_labels({item["name"]: item["buffer"]
                              for item in attributes if item["enabled"]})
    units = resource_labels({item["unit"]: item["texture"] for item in bindings})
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
    draw = operation["draw"]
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

def target_continuity(target: dict) -> dict:
    """The attachment continuity every execution must report for one target."""
    continuity = {"framebuffer_status": 0x8CD5, "draw_buffer": 0x8CE0,
                  "format": target["internal_format"], "width": target["width"],
                  "height": target["height"],
                  "samples": 0 if target["samples"] <= 1 else target["samples"]}
    if target["depth_bits"] == target["stencil_bits"] == 0:
        continuity.update(read_buffer=0x8CE0, attachment_type=0x1702,
                          attachment_level=0, depth_type=0, stencil_type=0)
    return continuity

def attachment_witness(rows: list[dict]) -> list[dict]:
    """The process-local attachment identities of one execution's rows."""
    keys = ("read_buffer", "attachment_type", "attachment_level",
            "depth_type", "stencil_type")
    return [{key: row["continuity"][key] for key in keys} for row in rows]

def draw_expectations(workload: dict, draws: list[dict] | None = None) -> list[tuple]:
    """The trusted descriptor, target and applicable state of every draw."""
    draws = ordered_draws(workload) if draws is None else draws
    targets = {item["id"]: item for item in workload_view(workload)["targets"]}
    expectations = []
    for ordinal, draw in enumerate(draws):
        operation = dict(draw, ordinal=ordinal)
        expectations.append((
            operation, targets[draw["target"]],
            canonical_rendering(workload, expected=True, operation=operation),
            applicable_state(workload, draw["state"])))
    return expectations

def compare_gl_rows(comparison: dict, workload: dict) -> list[str]:
    """Compare every observed draw boundary in both omission policies.

    Descriptor, applicable state and continuity are compared independently of
    final pixels; the omission control must observe the same attachments.
    """
    draws = ordered_draws(workload)
    expectations = draw_expectations(workload, draws)
    problems = []
    for mode, rows in comparison.items():
        for ordinal, (operation, target, expected, state) in enumerate(expectations):
            for row in rows[ordinal * 2:ordinal * 2 + 2]:
                problems.extend(compare_ordered_descriptor(
                    operation, target, expected, state, row["rendering"]))
        problems.extend(ordered_continuity_problems(rows, draws, workload, mode))
    if attachment_witness(comparison["draw"]) != attachment_witness(
            comparison["omit"]):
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

def canonical_input(directory: Path, workdir: Path,
                    expected_sha256: str) -> Prepared:
    """Prepare the workload and reconcile its source identity with the pinned case."""
    try:
        prepared = prepare_workload(directory, workdir / "prepared-input")
    except EvidenceError as error:
        raise QualificationProblem(
            "invalid_provenance", f"workload preparation failed: {error}") from error
    if prepared.source_sha256 != expected_sha256:
        raise QualificationProblem(
            "invalid_provenance",
            "the prepared workload source identity is not the pinned one")
    return prepared

def attributed_manifest(output_dir: Path, source: Path, prepared: Prepared) -> dict:
    """Admit one native manifest, then bind it to the prepared workload."""
    raw = read_observation_json(output_dir, "observations.json")
    try:
        return attribute_manifest(raw, source, prepared)
    except EvidenceError as error:
        raise QualificationProblem("execution_error", str(error)) from error

def execute_gl(case: dict, executable: Path, workdir: Path,
               directory: Path, mode: str, prepared: Prepared,
               observations: list[tuple[int, int]] | None = None) -> tuple:
    """The one GL execution and observation path for both policies."""
    mode_dir = workdir / mode
    mode_dir.mkdir()
    input_dir = prepared.path
    command = [str(executable), "--input", str(input_dir), "--out", str(mode_dir),
               "--mode", mode]
    for operation, target in observations or ():
        command += ["--observe", f"{operation}:{target}"]
    completed = worker.run(
        command, writable=mode_dir, readable=(directory, input_dir),
        graphics="gl", translated=case["architecture"] == "x86_64")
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
    result = read_observation(mode_dir, "result.bgra")
    environment = legacy_gl_context(rows[0].pop("context", None))
    manifest = None
    if observations:
        manifest = attributed_manifest(mode_dir, directory, prepared)
    return mode_dir, rows, result, environment, manifest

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
    for name in ("shader_translate.py", "workload_view.py", "evidence.py"):
        source = (sources / "tools" / name
                  if name != "evidence.py" else REPO_ROOT / "tools" / name)
        (tools / name).write_bytes(source.read_bytes())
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
                  modes: list[str], prepared: Prepared,
                  observations: list[tuple[int, int]] | None = None) -> tuple:
    """The one Metal execution path for single and ordered policies."""
    program = None
    translation = None
    if case.get("translated", False):
        program, translation = translate_case(
            directory, workdir, constants["translator"])
    input_dir = prepared.path
    readable = ((directory, input_dir, program.parent)
                if program is not None else (directory, input_dir))
    results = []
    environment = {}
    draw_index = 0
    for mode in modes:
        is_omit = mode in ("omit", "incremental-omit")
        is_inc = mode in ("incremental-draw", "incremental-omit")
        name = "omit" if is_omit else f"run-{draw_index}"
        if not is_omit:
            draw_index += 1
        run_dir = workdir / name
        run_dir.mkdir()
        command = [str(executable), "--input", str(input_dir),
                   "--out", str(run_dir)]
        if program is not None:
            command += ["--program", str(program)]
        if mode != "draw":
            command += ["--mode", mode]
        if mode == "draw":
            for operation, target in observations or ():
                command += ["--observe", f"{operation}:{target}"]
        completed = worker.run(command, writable=run_dir, readable=readable,
                               graphics="metal",
                               translated=case.get("architecture") == "x86_64")
        status = native_status(run_dir, completed, f"Metal {mode}", jsonl=False)
        gpu = status.get("gpu", {})
        expected_completed = True if is_inc else (mode == "draw")
        if (gpu.get("mode") != mode or gpu.get("prepared") is not True or
                gpu.get("completed") is not expected_completed or
                (is_inc and (gpu.get("submissions") != 1 or
                             gpu.get("encoded_draws") != (0 if is_omit else 1)))):
            raise QualificationProblem(
                "execution_error",
                f"the Metal {mode} execution did not report the expected "
                "preparation and completion states")
        if mode in ("draw", "incremental-draw") and not environment:
            environment = gpu
        manifest = None
        if mode == "draw" and observations:
            manifest = attributed_manifest(run_dir, directory, prepared)
        results.append(
            (read_observation(run_dir, "result.bgra"), gpu, manifest, run_dir))
    return translation, results, environment

def compare_ordered_descriptor(operation: dict, target: dict, expected: dict,
                               state: dict, rendering: dict) -> list[str]:
    """Compare one observed draw to the trusted effective operation.

    The expected descriptor and applicable state are computed once per draw and
    reused for the restore and post observations.
    """
    problems = []
    expected = dict(expected)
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
    compare_state(problems, state, rendering.get("state"), target,
                  f"draw {operation.get('ordinal')}")
    return problems

def ordered_continuity_problems(rows: list[dict], draws: list[dict],
                                workload: dict, mode: str) -> list[str]:
    problems = []
    targets = {item["id"]: item for item in workload_view(workload)["targets"]}
    names: dict[str, object] = {}
    for ordinal, draw in enumerate(draws):
        restore, post = rows[ordinal * 2:ordinal * 2 + 2]
        for phase, row in (("restore", restore), ("post", post)):
            expected_submitted = 0 if mode == "omit" or phase == "restore" else 1
            expected_count = 0 if mode == "omit" else (
                ordinal if phase == "restore" else ordinal + 1)
            if row.get("submitted") != expected_submitted:
                problems.append(
                    f"{mode} draw {ordinal} {phase} submission witness differs")
            if row.get("submitted_draws") != expected_count:
                problems.append(
                    f"{mode} draw {ordinal} {phase} cumulative submission differs")
        for key in ("context", "draw_framebuffer", "read_framebuffer",
                    "attachment_name"):
            before = restore["continuity"].get(key)
            if not before or before != post["continuity"].get(key):
                problems.append(f"{mode} draw {ordinal} continuity failed on {key}")
        target = targets[draw["target"]]
        witness = post["continuity"]
        for key, value in target_continuity(target).items():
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

def observed_images(directory: Path, draws: list[dict]) -> list[tuple[bytes, bytes]]:
    """The retained restore and post image of every observed draw boundary."""
    return [(read_observation(directory, f"observed-{index}-restore.bgra"),
             read_observation(directory, f"observed-{index}-post.bgra"))
            for index in range(len(draws))]

def compare_declared(expected: tuple, actual: bytes, layout: str,
                     origin: str) -> dict:
    """Compare one payload with the trusted declaration it must reproduce."""
    data, reference_layout, reference_origin, width, height = expected
    return compare_pixels(data, actual, width=width, height=height,
                          reference_layout=reference_layout,
                          reference_origin=reference_origin,
                          actual_layout=layout, actual_origin=origin)

def compare_image(expected: tuple, actual: bytes, actual_origin: str) -> dict:
    """Compare one candidate BGRA8 observation with its trusted image."""
    return compare_declared(expected, actual, "BGRA8", actual_origin)

def ordered_native_problems(rows: list[dict], draws: list[dict],
                            workload: dict, case: dict, mode: str) -> list[str]:
    """Resource identity continuity and sampled content across ordered draws."""
    view = workload_view(workload)
    targets = {item["id"]: item for item in view["targets"]}
    textures_by_id = {item["id"]: item for item in view["textures"]}
    owner_by_texture = {target["color_texture"]: target
                        for target in targets.values()
                        if target.get("color_texture") is not None}
    prior_producers: list[dict[str, int]] = []
    last_producer: dict[str, int] = {}
    buffer_native: dict[str, object] = {}
    texture_native: dict[str, object] = {}
    problems: list[str] = []

    def remember(ordinal: int, identity, native, label: str) -> None:
        if identity in buffer_native and buffer_native[identity] != native:
            problems.append(f"draw {ordinal} recreated {label} {identity}")
        buffer_native[identity] = native

    for ordinal, draw in enumerate(draws):
        prior_producers.append(dict(last_producer))
        last_producer[draw["target"]] = ordinal
        row = rows[ordinal * 2 + 1]
        rendering = row["rendering"]
        resources = [record["id"] for record in rendering.get("resources", [])
                     if record["id"].startswith("buffer-")]
        native_buffers = row.get("native", {}).get("buffers", [])
        if len(resources) != len(native_buffers):
            problems.append(f"draw {ordinal} native buffer count differs")
        else:
            native_by_resource = dict(zip(resources, native_buffers))
            observed_attributes = {
                item["name"]: item.get("buffer")
                for item in rendering.get("attributes", [])
                if item.get("enabled")}
            for item in draw["attributes"]:
                if not item["enabled"]:
                    continue
                buffer = observed_attributes.get(item["name"])
                if buffer not in native_by_resource:
                    problems.append(
                        f"draw {ordinal} attribute buffer identity is missing")
                else:
                    remember(ordinal, item["buffer"],
                             native_by_resource[buffer], "buffer")
            if draw["draw"].get("indexed"):
                buffer = rendering["draw"].get("index_buffer")
                if buffer not in native_by_resource:
                    problems.append(
                        f"draw {ordinal} index buffer identity is missing")
                else:
                    remember(ordinal, draw["draw"]["index_buffer"],
                             native_by_resource[buffer], "index buffer")
        for binding in draw.get("texture_bindings", []):
            texture = textures_by_id[binding["texture"]]
            observed_binding = next(
                item for item in rendering["texture_bindings"]
                if item["unit"] == binding["unit"])
            try:
                native_index = int(
                    observed_binding["texture"].rsplit("-", 1)[1])
            except (IndexError, ValueError):
                native_index = -1
            observed_native = row.get("native", {}).get("textures", [])
            native_name = (observed_native[native_index]
                           if 0 <= native_index < len(observed_native) else None)
            owner = owner_by_texture.get(texture["id"])
            if owner is None:
                if (texture["id"] in texture_native and
                        texture_native[texture["id"]] != native_name):
                    problems.append(
                        f"draw {ordinal} recreated sampled texture {texture['id']}")
                texture_native[texture["id"]] = native_name
                continue
            producer = prior_producers[ordinal].get(owner["id"])
            if producer is None:
                continue
            observed_texture = next(
                item for item in rendering["textures"]
                if item["id"] == observed_binding["texture"])
            level = observed_texture["levels"][0]
            record = next(item for item in rendering["resources"]
                          if item["id"] == level["data"])
            if mode == "draw":
                expected = case.get("sampled_sha256", {}).get(
                    f"{ordinal}:{binding['unit']}")
                if expected is None:
                    problems.append(
                        f"draw {ordinal}.{binding['unit']} sampled digest is not pinned")
                elif expected != record["sha256"]:
                    problems.append(
                        f"draw {ordinal} sampled attachment payload differs")
            attachment = rows[producer * 2]["continuity"].get("attachment_name")
            if native_name != attachment:
                problems.append(
                    f"draw {ordinal} sampled unit {binding['unit']} native "
                    "identity differs")
    if len(buffer_native) != len(set(buffer_native.values())):
        problems.append("distinct buffers collapsed to one native allocation")
    return problems

def ordered_observation_problems(case: dict, workload: dict, manifest,
                                 directory: Path, label: str) -> tuple:
    """Compare one retained selected-observation manifest to its pins."""
    if manifest is None:
        return None, [f"the {label} adapter did not retain a selected "
                      "observation manifest"]
    report = compare_observations(
        ordered_observation_reference(case, workload), manifest,
        reference_dir=root() / "workloads" / case["workload"] / "reference",
        candidate_dir=directory, first_operation=0,
        operation_count=len(workload["operations"]), established=True)
    correspondence = report["correspondence"]
    if report["status"] != "exact":
        return report, [
            f"selected {label} observations are {report['status']}: "
            f"{report['first_evidence_gap'] or report['first_observed_divergence']}"]
    if (correspondence["workload"], correspondence["provenance"]) != (
            "matched", "established"):
        return report, [f"selected {label} observation provenance: {correspondence}"]
    return report, []

def final_output_applies(prepared: dict, case: dict) -> bool:
    """Whether the final readback must equal the last draw's post observation.

    A single-draw case always ends with its one output draw. An ordered case
    only guarantees this when its pinned definition declares that it ends with
    a draw to the output target.
    """
    return (not prepared["pinned"]) or bool(case.get("ends_with_output"))

def run_gl_draws(case: dict, executable: Path, workdir: Path, constants: dict,
                 prepared: dict) -> dict:
    """Execute one GL draw workload under both omission policies.

    The same implementation covers development execution, diagnostic comparison
    and independent qualification; only the trusted inputs differ.
    """
    workload, directory = prepared["workload"], prepared["directory"]
    draws = prepared["draws"]
    output = workload_output_target(workload)
    width, height = output["width"], output["height"]
    schedule = (ordered_observation_schedule(workload)
                if prepared["pinned"] else None)
    expected_rows = [(ordinal, draw["operation_index"], phase)
                     for ordinal, draw in enumerate(draws)
                     for phase in ("restore", "post")]
    executions = {}
    prepared_input = canonical_input(directory, workdir,
                                     case["input_sha256"])
    for mode in ("draw", "omit"):
        mode_dir, rows, result, environment, manifest = execute_gl(
            case, executable, workdir, directory, mode, prepared_input,
            observations=schedule if mode == "draw" else None)
        if [(row.get("transition"), row.get("operation"), row.get("phase"))
                for row in rows] != expected_rows:
            raise QualificationProblem(
                "execution_error",
                "the trusted observer did not report the pinned draw boundaries")
        check_environment(environment, case.get("environment"))
        executions[mode] = {
            "rows": rows, "result": result, "environment": environment,
            "manifest": manifest, "directory": mode_dir,
            "images": observed_images(mode_dir, draws)}
    try:
        problems = compare_gl_rows(
            {mode: item["rows"] for mode, item in executions.items()}, workload)
    except (EvidenceError, ValueError, KeyError, TypeError) as malformed:
        raise QualificationProblem(
            "execution_error",
            f"malformed GL resource observation: {malformed}") from malformed
    report = None
    if prepared["pinned"]:
        for mode in ("draw", "omit"):
            for ordinal, images in enumerate(executions[mode]["images"]):
                restoration, post, omitted = prepared["images"][ordinal]
                for label, expected, image in (
                        ("restore", restoration if mode == "draw" else omitted,
                         images[0]),
                        ("post", post if mode == "draw" else omitted, images[1])):
                    if not compare_image(expected, image, "lower_left")["exact"]:
                        problems.append(
                            f"{'omission ' if mode == 'omit' else ''}"
                            f"draw {ordinal} {label} differs")
            problems.extend(ordered_native_problems(
                executions[mode]["rows"], draws, workload, case, mode))
        report, observation_problems = ordered_observation_problems(
            case, workload, executions["draw"]["manifest"],
            executions["draw"]["directory"], "GL")
        problems.extend(observation_problems)
    if final_output_applies(prepared, case):
        for mode in ("draw", "omit"):
            if executions[mode]["result"] != executions[mode]["images"][-1][1]:
                problems.append(
                    f"ordered GL {mode}: candidate readback differs from the "
                    "trusted final observation")
    if not prepared["pinned"]:
        seed = prepared["images"][0][0]
        reference = prepared["reference"]
        draw_images = executions["draw"]["images"][0]
        omit_images = executions["omit"]["images"][0]
        statistics = {
            "restore_vs_seed": compare_image(seed, draw_images[0], "lower_left"),
            "post_vs_reference": compare_native(
                reference, draw_images[1], case, width, height, "lower_left"),
            "omitted_restore_vs_seed": compare_image(
                seed, omit_images[0], "lower_left"),
            "omitted_post_vs_seed": compare_image(
                seed, omit_images[1], "lower_left"),
            "omitted_post_vs_reference": compare_native(
                reference, omit_images[1], case, width, height, "lower_left")}
        changed = compare_declared(
            seed, reference, case["reference"]["layout"],
            case["reference"]["origin"])["mismatched_pixels"]
        statistics["draw_changes"] = changed
        require_exact(problems, "the seeded attachment was not restored exactly",
                      statistics["restore_vs_seed"])
        require_exact(problems, "the drawn attachment differs from the original "
                      "observation", statistics["post_vs_reference"])
        require_exact(problems, "the omission control did not restore the seed "
                      "image", statistics["omitted_restore_vs_seed"])
        require_exact(problems, "the omission control did not preserve the seed "
                      "image", statistics["omitted_post_vs_seed"])
        if statistics["omitted_post_vs_reference"]["mismatched_pixels"] != changed:
            problems.append(
                "the omission control differs from the reference at "
                f"{statistics['omitted_post_vs_reference']['mismatched_pixels']} "
                f"pixels, the draw's own contribution is {changed}")
        if changed == 0:
            problems.append("the draw has no observable attachment effect")
        if case["contribution"] is not None and changed != case["contribution"]:
            problems.append(f"the draw changed {changed} pixels, expected "
                            f"{case['contribution']} in the protected reference")
    else:
        statistics = {
            "post_vs_reference": compare_native(
                prepared["reference"], executions["draw"]["result"], case,
                width, height, "lower_left"),
            "omission_vs_reference": compare_native(
                prepared["omission"], executions["omit"]["result"], case,
                width, height, "lower_left"),
            "draws": len(draws), "pixels": width * height}
        require_exact(problems, "the ordered attachment differs from the pinned "
                      "reference", statistics["post_vs_reference"])
        require_exact(problems, "the omission result differs from the pinned "
                      "omission image", statistics["omission_vs_reference"])
        if report is not None:
            statistics["ordered_observations"] = observation_summary(report)
        if executions["draw"]["result"] == executions["omit"]["result"]:
            problems.append(
                "the omission control did not differ from the ordinary result")
    require_extent(problems, statistics, case)
    return outcome(problems, statistics, executions["draw"]["environment"])

def run_metal_draws(case: dict, executable: Path, workdir: Path,
                    constants: dict, prepared: dict) -> dict:
    """Execute one Metal draw workload with an independent repeat.

    The same implementation covers development execution, diagnostic comparison
    and independent qualification; only the trusted inputs differ.
    """
    workload, directory = prepared["workload"], prepared["directory"]
    output = workload_output_target(workload)
    width, height = output["width"], output["height"]
    pinned = prepared["pinned"]
    incremental = case["kind"] == "incremental-metal-draw"
    modes = (["incremental-draw", "incremental-draw", "incremental-omit"]
             if incremental else
             (["draw", "draw"] + ([] if pinned else ["omit"])))
    translation, executed, environment = execute_metal(
        case, executable, workdir, constants, directory, modes,
        canonical_input(directory, workdir, case["input_sha256"]),
        observations=(ordered_observation_schedule(workload)
                      if (pinned and not incremental) else None))
    results = [item[0] for item in executed]
    problems = []
    if results[0] != results[1]:
        problems.append("two independent executions produced different raw results")
    if pinned:
        reports = []
        for _result, _gpu, manifest, run_dir in executed:
            report, observation_problems = ordered_observation_problems(
                case, workload, manifest, run_dir, "Metal")
            problems.extend(observation_problems)
            if report is not None:
                reports.append(report)
        statistics = {
            "post_vs_reference": compare_native(
                prepared["reference"], results[0], case, width, height,
                "top_left"),
            "pixels": width * height}
        if reports:
            statistics["ordered_observations"] = [
                observation_summary(report) for report in reports]
        require_exact(problems, "the ordered Metal attachment differs from the "
                      "pinned reference", statistics["post_vs_reference"])
        require_extent(problems, statistics, case)
        return outcome(problems, statistics, environment, translation)
    reference, seed = prepared["reference"], prepared["images"][0][0]

    def compare_seed(actual):
        return compare_image(seed, actual, "top_left")

    omission = results[2]
    statistics = {
        "post_vs_reference": compare_native(reference, results[0], case, width,
                                            height, "top_left"),
        "omitted_post_vs_seed": compare_seed(omission),
        "omitted_post_vs_reference": compare_native(
            reference, omission, case, width, height, "top_left")}
    if incremental:
        restores = [read_observation(item[3], "restore.bgra") for item in executed]
        restoration_stats = [compare_seed(restore) for restore in restores]
        statistics["restorations_vs_seed"] = restoration_stats
        for idx, stat in enumerate(restoration_stats):
            require_exact(
                problems,
                f"incremental restoration {idx} did not preserve the seed image",
                stat)
        if restores[0] != restores[1]:
            problems.append("two incremental restorations differed")
    require_exact(problems, "the rendered attachment differs from the original "
                  "observation", statistics["post_vs_reference"])
    statistics["contribution"] = compare_seed(results[0])["mismatched_pixels"]
    if statistics["contribution"] != case["contribution"]:
        problems.append(f"the draw changed {statistics['contribution']} pixels, "
                        f"expected {case['contribution']}")
    require_exact(problems, "the omission control did not preserve the seed image",
                  statistics["omitted_post_vs_seed"])
    require_extent(problems, statistics, case)
    return outcome(problems, statistics, environment, translation)

def run_metal_typed(case: dict, executable: Path, workdir: Path,
                    constants: dict, prepared: dict) -> dict:
    """Execute synthetic typed-fixture Metal cases without a workload archive."""
    program = None
    translation = None
    if case.get("translated", False):
        trans_input = workdir / "translation-input"
        _engine_translation_input(trans_input)
        program, translation = translate_case(
            trans_input, workdir, constants["translator"])
    if case["kind"] == "incremental-lifecycle":
        runs = (("incremental-lifecycle", "run-0"),
                ("incremental-lifecycle", "run-1"),
                ("incremental-lifecycle-omit-update", "omit"))
    else:
        runs = (("engine-draw", "run-0"), ("engine-draw", "run-1"))

    readable = (program.parent,) if program is not None else ()
    translated = case.get("architecture") == "x86_64"
    phase_stats: dict[str, dict] = {}
    problems: list[str] = []
    environment: dict = {}
    first_by_mode: dict[str, dict[str, bytes]] = {}
    for mode, dirname in runs:
        run_dir = workdir / dirname
        run_dir.mkdir()
        command = [str(executable), "--out", str(run_dir), "--mode", mode]
        if program is not None:
            command += ["--program", str(program)]
        completed = worker.run(command, writable=run_dir, readable=readable,
                               graphics="metal", translated=translated)
        status = native_status(run_dir, completed, f"Metal {mode}", jsonl=False)
        gpu = status.get("gpu", {})
        if (gpu.get("mode") != mode or gpu.get("prepared") is not True or
                gpu.get("completed") is not True or
                gpu.get("controls_passed") is not True or
                gpu.get("submissions", 0) < 1 or
                gpu.get("encoded_draws", 0) < 1):
            raise QualificationProblem(
                "execution_error",
                f"the Metal {mode} execution failed host controls or completion")
        if not environment:
            environment = gpu
        mode_refs = [ref for ref in prepared["references"] if ref["mode"] == mode]
        mode_bytes = {}
        for ref in mode_refs:
            phase = ref["phase"]
            actual = read_observation(run_dir, phase)
            mode_bytes[phase] = actual
            stat = compare_image(prepared["images"][(mode, phase)], actual, "top_left")
            phase_stats[f"{dirname}/{phase}"] = stat
            require_exact(problems, f"{dirname}/{phase} differs from pinned reference", stat)
        if mode not in first_by_mode:
            first_by_mode[mode] = mode_bytes
        else:
            for phase, actual in mode_bytes.items():
                if actual != first_by_mode[mode][phase]:
                    problems.append(
                        f"two independent {mode} executions differed on {phase}")
    statistics = {
        "phases": phase_stats,
        "post_vs_reference": phase_stats["run-0/result.bgra"],
    }
    return outcome(problems, statistics, environment, translation)

def run_function(case: dict, executable: Path, workdir: Path, constants: dict,
                 prepared: dict | None) -> dict:
    corpus_root = root() / "workloads/constant-buffer"
    try:
        # The sanitizer runtime is the only input a row needs besides its own
        # scenario file, which lives in the row's writable directory.
        result = function_compare.run_corpus(
            executable, corpus_root / "input/scenarios.json",
            corpus_root / "reference/reference.json",
            runner=lambda command, cwd, stdin_text=None: worker.run(
                command, writable=cwd,
                readable=(Path(constants["sanitizer"]).parent,),
                stdin_text=stdin_text))
    except OSError as error:
        raise QualificationProblem(
            "missing_evidence", f"function corpus is unreadable: {error}") from error
    if result.get("executed") is False:
        raise QualificationProblem("invalid_provenance",
                                   "; ".join(result["identity_failures"]))
    # Retain every row the host did produce, including when other rows failed.
    (workdir / "rows.jsonl").write_text("".join(
        json.dumps({"id": verdict["id"], "kind": verdict["kind"],
                    "failures": verdict["failures"],
                    "observation": verdict["observation"]}, sort_keys=True) + "\n"
        for verdict in result["verdicts"]))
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
    return outcome(problems, {"cases": result["total"],
                              "passed": result["passed"],
                              "failed": result["failed"]},
                   {"architecture": "arm64"})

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

RUNNERS = {"gl-draw": run_gl_draws, "metal-draw": run_metal_draws,
           "incremental-metal-draw": run_metal_draws,
           "incremental-lifecycle": run_metal_typed,
           "engine-seam-gfx-draw": run_metal_typed,
           "ordered-gl": run_gl_draws, "ordered-metal": run_metal_draws,
           "function": run_function}
COMPILERS = {"gl-draw": compile_gl, "metal-draw": compile_metal,
             "incremental-metal-draw": compile_metal,
             "incremental-lifecycle": compile_metal,
             "engine-seam-gfx-draw": compile_metal,
             "ordered-gl": compile_gl, "ordered-metal": compile_metal,
             "function": compile_function}

def case_evidence(case: dict) -> tuple[dict | None, dict | None]:
    """Bind one case's import record and pin its inputs before compilation."""
    kind = case["kind"]
    if kind in ("incremental-lifecycle", "engine-seam-gfx-draw"):
        return None, verified_typed_fixture(case)
    if kind == "function":
        required = {case["scenarios_sha256"], case["reference_sha256"]}
        prepared = None
    elif kind in ("ordered-gl", "ordered-metal"):
        required = ordered_import_hashes(case)
        prepared = verified_ordered_inputs(case)
    else:
        required = {case["reference"]["sha256"], case["seed"]["sha256"]}
        prepared = verified_draw_inputs(case)
    return import_binding(case.get("workload", "constant-buffer"), required,
                          evidence_tier=case["evidence_tier"],
                          expected_sha256=case.get("import_sha256")), prepared

def translator_context(sources: Path) -> dict:
    """Prepare the candidate translator and its reviewed runtime closure."""
    package = prepare_translator_sources(sources)
    tools = translator_toolchain()
    runtime = checked_runtime_inputs(tools)
    return {"package": package, "toolchain": tools, "runtime_inputs": runtime,
            "report": {
                "source_sha256": sha256_file(
                    sources / "tools/shader_translate.py"),
                "toolchain": {
                    name: {"path": path, "sha256": sha256_file(Path(path))}
                    for name, path in tools.items()},
                "runtime_inputs": [str(path) for path in runtime]}}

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
                    import_record, prepared = case_evidence(case)
                    if import_record is not None:
                        entry["import_record"] = import_record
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
                    entry["architecture"] = architecture
                    entry["evidence_sha256"] = (
                        prepared["identity"] if prepared is not None
                        else case["scenarios_sha256"])
                    if prepared is not None and "digests" in prepared:
                        entry["input_digests"] = prepared["digests"]
                    if prepared is not None and "reference_sha256" in prepared:
                        entry["reference_sha256"] = prepared["reference_sha256"]
                        entry["references"] = prepared["references"]
                    else:
                        entry["reference_sha256"] = (case["reference"]["sha256"]
                                                     if "reference" in case else
                                                     case["reference_sha256"])
                    workdir.mkdir(parents=True, exist_ok=True)
                    if case.get("translated") and translator is None:
                        # The translator package and its runtime closure are
                        # run-scoped; every case still gets its own artifact
                        # directory and translation.
                        translator = translator_context(sources)
                        report["translator"] = translator.pop("report")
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
                except EvidenceError as error:
                    entry.update(status="execution_error",
                                 problems=[str(error)], statistics={})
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
