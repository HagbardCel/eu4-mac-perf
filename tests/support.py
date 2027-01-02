"""Shared helpers for the maintained behavioural tests.

Scratch directories are owned by the test, evidence is never written to, and
native hosts are resolved through the canonical replay implementation so
EU4_GL_HOST / EU4_METAL_HOST are respected.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from tools.evidence import root, sha256_bytes, sha256_file
from tools.replay import executable, replay  # executable re-exported for tests

REPO_ROOT = Path(__file__).resolve().parent.parent
DEPTH_DESCRIPTOR_ADDRESS = 0x7FFFE0001200
OBJECT_ADDRESS = 0x7F0000001000
DEPTH_DESCRIPTOR = bytes.fromhex("01000000" "01000000" "03000000" "01000000" "ff000000"
                                "0f000000" "01000000" "07000000" "03000000" "05000000")


def depth_effect(descriptor: bytes) -> bytes:
    """The verified original effect for one descriptor, as the CPU contract."""
    effect, table = bytearray(0x4C), (0, 1, 0x8507, 0x8508, 0x150A, 0x1E02, 0x1E03)
    effect[0x24:0x4C] = descriptor
    effect[0x00], effect[0x08] = descriptor[0x00], descriptor[0x0C]
    effect[0x01] = int.from_bytes(descriptor[0x04:0x08], "little") == 1
    for target, value in ((0x04, int.from_bytes(descriptor[0x08:0x0C], "little")),
                          (0x14, int.from_bytes(descriptor[0x24:0x28], "little"))):
        effect[target:target + 4] = (0x200 + value).to_bytes(4, "little")
    effect[0x0C:0x10], effect[0x10:0x14] = descriptor[0x10:0x14], descriptor[0x14:0x18]
    for offset in (0x18, 0x1C, 0x20):
        op = int.from_bytes(descriptor[offset:offset + 4], "little")
        effect[offset:offset + 4] = (table[op - 1] if 1 <= op <= 7 else 0x1E00).to_bytes(4, "little")
    return bytes(effect)
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SETTINGS_ORIGINAL = (b"graphics={\n    fullScreen=yes\n    borderless=no\n"
                     b"    size={\n        x=0\n        y=0\n    }\n}\n"
                     b"language=english\nautosave=\"YEARLY\"\n")
TINY_GL_EXPECTED_BGRA = bytes([255, 255, 0, 255]) * 16

SAMPLE_VERTEX = (b"#version 120\nattribute vec2 in_POSITION;\n"
                 b"varying vec2 v_uv;\nvoid main() { v_uv = in_POSITION * 0.5 + 0.5;\n"
                 b" gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
SAMPLE_FRAGMENT = (b"#version 120\nuniform sampler2D MapSampler;\n"
                   b"varying vec2 v_uv;\n"
                   b"void main() { gl_FragColor = texture2D(MapSampler, v_uv); }\n")
FILL_VERTEX = (b"#version 120\nattribute vec2 in_POSITION;\n"
               b"void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
FILL_FRAGMENT = (b"#version 120\nuniform vec4 u_Color;\n"
                 b"void main() { gl_FragColor = u_Color; }\n")

def build(architecture: str = "arm64") -> Path:
    return REPO_ROOT / f".build/{architecture}"

def repository(root: Path) -> None:
    """Commit everything in `root` as the first revision of a scratch repository."""
    for command in (["init", "-q"], ["add", "-A"],
                    ["-c", "user.name=test", "-c", "user.email=test@localhost",
                     "commit", "-q", "-m", "base"]):
        subprocess.run(["git", "-C", str(root), *command], check=True, timeout=30)


def scratch(test, prefix: str = "eu4-test-", *, base: Path | None = None) -> Path:
    if base is not None:
        base.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix=prefix, dir=base))
    test.addCleanup(shutil.rmtree, directory, ignore_errors=True)
    return directory

def hosts(test):
    host(test, "gl")
    host(test, "metal")


def host(test, backend: str) -> Path:
    path = executable(backend)
    if not path.is_file():
        test.skipTest(f"{backend} host is not built: {path}")
    return path

def direct(test, architecture: str = "arm64") -> Path:
    path = build(architecture) / "eu4-direct-workload"
    if not path.is_file():
        test.skipTest(f"direct-workload control is not built: {path}")
    return path

def prepared(test, directory: Path) -> Path:
    """The canonical serialized workload the native loader admits."""
    from tools.workload_view import prepare

    destination = scratch(test, prefix="eu4-prepared-")
    return prepare(directory, destination / "input").path

def capture_library(test, architecture: str = "x86_64") -> Path:
    path = build(architecture) / "libeu4-gl-capture.dylib"
    if not path.is_file():
        test.skipTest(f"capture library is not built: {path}")
    return path

def copy(name: str, destination: Path) -> tuple[Path, dict]:
    """Copy a fixture or evidence workload into a fresh owned directory."""

    source = (FIXTURES / "tiny-gl" if name == "tiny-gl"
              else root() / "workloads" / name / "input")
    target = destination / "input"
    shutil.copytree(source, target)
    return target, json.loads((target / "workload.json").read_text())

def add_resource(directory: Path, document: dict, identity: str,
                 body: bytes) -> str:
    """Declare and write one fixture blob, returning its relative path."""

    blob = f"blobs/{identity}.bin"
    (directory / blob).write_bytes(body)
    document["resources"].append({"id": identity, "blob": blob,
                                  "bytes": len(body),
                                  "sha256": sha256_bytes(body)})
    return blob

def replace_resource(directory: Path, document: dict, identity: str,
                     body: bytes) -> None:
    record = next(r for r in document["resources"] if r["id"] == identity)
    (directory / record["blob"]).write_bytes(body)
    record["bytes"] = len(body)
    record["sha256"] = sha256_bytes(body)


def replay_run(test, backend: str, directory: Path, program: Path | None = None,
               observations=None, *, stop_after=None):
    out = scratch(test)
    report = replay(backend, directory, out, program=program,
                 observations=observations, stop_after=stop_after)
    test.assertTrue(report["ok"], (backend, report))
    manifest = (json.loads((out / "observations.json").read_text())
                if observations else None)
    return out, report, manifest


def replay_stdout(report: dict) -> str:
    return (Path(report["stdout_file"]).read_text(encoding="utf-8")
            if report.get("stdout_truncated") else report["stdout"])


def replay_posts(test, directory: Path, draw_count: int):
    out, report, _ = replay_run(test, "gl", directory)
    rows = (json.loads(line) for line in replay_stdout(report).splitlines()
            if line.strip())
    posts = [row for row in rows if row["phase"] == "post"]
    test.assertEqual([row["transition"] for row in posts],
                     list(range(draw_count)))
    return out, {row["transition"]: row for row in posts}


def attribute(name: str = "in_POSITION", location: int = 0,
              buffer: str = "vertex-buffer", components: int = 2,
              stride: int = 8, offset: int = 0) -> dict:
    return {"location": location, "name": name, "enabled": True,
            "components": components, "gl_type": 5126, "normalized": False,
            "integer": False, "stride": stride, "offset": offset, "divisor": 0,
            "buffer": buffer}

def quad_geometry(x0: float = -1.0, y0: float = -1.0,
                  x1: float = 1.0, y1: float = 1.0) -> bytes:

    return struct.pack("<12f", x0, y0, x1, y0, x0, y1,
                       x0, y1, x1, y0, x1, y1)

def nearest_sampler() -> dict:
    return {"min_filter": 9728, "mag_filter": 9728,
            "wrap_s": 33071, "wrap_t": 33071,
            "gl_sampler": {"wrap_r": 33071, "min_lod": -1000.0,
                           "max_lod": 1000.0, "lod_bias": 0.0,
                           "compare_mode": 0, "compare_func": 515,
                           "anisotropy": 1.0}}

def render_state(*, blend: bool = False, src_rgb: int = 1, dst_rgb: int = 0,
                 src_alpha: int = 1, dst_alpha: int = 0, eq_rgb: int = 32774,
                 eq_alpha: int = 32774, color_mask: list[int] | None = None,
                 cull: bool = False, cull_mode: int = 1029, front: int = 2305,
                 depth_test: bool = False, depth_func: int = 515,
                 depth_write: bool = False, stencil_test: bool = False,
                 stencil_func: int = 519, stencil_ref: int = 0,
                 stencil_value_mask: int = 0xFFFFFFFF,
                 stencil_write_mask: int = 0xFFFFFFFF, stencil_fail: int = 7680,
                 stencil_zfail: int = 7680, stencil_zpass: int = 7680,
                 scissor: list[int] | None = None) -> dict:
    """The one render-state fixture shape shared by the behavioural controls."""
    return {
        "blend": {"enabled": blend, "src_rgb": src_rgb, "dst_rgb": dst_rgb,
                  "src_alpha": src_alpha, "dst_alpha": dst_alpha,
                  "eq_rgb": eq_rgb, "eq_alpha": eq_alpha},
        "color_mask": color_mask or [1, 1, 1, 1],
        "cull": {"enabled": cull},
        "depth": {"test": depth_test, "func": depth_func, "write": depth_write},
        "gl_state": {
            "alpha_test": {"enabled": False, "func": 518, "ref": 1.0},
            "cull": {"front": front, "mode": cull_mode},
            "depth": {"near": 0.0, "far": 1.0}, "dither": False,
            "multisample": True, "framebuffer_srgb": False,
            "logic_op": {"enabled": False, "mode": 0},
            "polygon": {"mode": [6914, 6914], "offset_factor": 0.0,
                        "offset_fill": False, "offset_units": 0.0},
            "stencil": {"fail": stencil_fail, "func": stencil_func,
                        "ref": stencil_ref, "value_mask": stencil_value_mask,
                        "write_mask": stencil_write_mask, "zfail": stencil_zfail,
                        "zpass": stencil_zpass}},
        "scissor": {"enabled": scissor is not None,
                    "box": scissor or [0, 0, 4, 4]},
        "stencil": {"test": stencil_test}, "viewport": [0, 0, 4, 4]}

def as_ordered(document: dict, target: str = "t", program: str = "p") -> dict:
    """Convert one single-draw document into the one-operation ordered form."""
    document["programs"] = [dict(document.pop("program"), id=program)]
    document["targets"] = [dict(document.pop("target"), id=target)]
    document["operations"] = [{
        "kind": "draw", "target": target, "program": program,
        "state": document.pop("state"), "draw": document.pop("draw"),
        "attributes": document.pop("attributes"),
        "uniforms": document.pop("uniforms", []),
        "samplers": document.pop("samplers", []),
        "texture_bindings": document.pop("texture_bindings", [])}]
    document["output"] = target
    return document

def write_workload(directory: Path, document: dict) -> None:
    (directory / "workload.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n")

def assert_refusal(test, backend: str, directory: Path, program, status: str,
                   reason: str) -> dict:
    """Require a discriminating refusal and no rendered result."""

    out = scratch(test)
    report = replay(backend, directory, out, program=program)
    detail = report.get("reason", "").lower()
    test.assertEqual((report.get("execution"), report["exit_code"]),
                     (status, {"invalid_input": 2, "unsupported": 3}[status]),
                     detail)
    test.assertIn(reason, detail)
    test.assertFalse((out / "result.bgra").exists(), report)
    return report

def refused(test, fixture: str, backend: str, mutate, status: str, reason: str,
            prepare=None, *, program=None) -> dict:
    """Mutate one fixture copy, then require the canonical refusal."""
    directory, document = copy(fixture, scratch(test))
    if prepare is not None:
        prepare(directory)
    mutate(document)
    write_workload(directory, document)
    return assert_refusal(test, backend, directory, program, status, reason)

def artifact(program: Path) -> dict:
    """One translated program artifact named by the index."""
    index = json.loads(program.read_text())
    return json.loads((program.parent / index["programs"][0]["artifact"]).read_text())


def translated(test, directory: Path, document: dict):
    write_workload(directory, document)
    return translate(test, directory)


def translate(test, directory: Path) -> Path:
    """Translate one workload and return its derived program artifact."""
    if not all(shutil.which(tool) for tool in ("glslangValidator", "spirv-cross")):
        test.skipTest("glslangValidator and spirv-cross are not installed")
    destination = scratch(test, prefix="eu4-translation-")
    completed = subprocess.run(
        [sys.executable, "-m", "tools.shader_translate", "--input",
         str(directory), "--out", str(destination)],
        cwd=REPO_ROOT, capture_output=True, text=True)
    test.assertEqual(completed.returncode, 0,
                     completed.stdout + completed.stderr)
    return destination / "program.json"

FILL_OFFSET_VERTEX = (
    b"#version 120\n"
    b"attribute vec2 in_POSITION;\n"
    b"uniform vec2 u_Offset;\n"
    b"void main() { gl_Position = vec4(in_POSITION + u_Offset, 0.0, 1.0); }\n")
FILL_COLOUR_FRAGMENT = (
    b"#version 120\n"
    b"uniform vec4 u_Color;\n"
    b"void main() { gl_FragColor = u_Color; }\n")

def ordered_fixture(destination: Path) -> tuple[Path, dict]:
    """A fresh ordered document over the canonical tiny-gl defaults."""
    directory, document = copy("tiny-gl", destination)
    for key in ("target", "program", "draw", "attributes", "uniforms",
                "samplers", "texture_bindings", "state"):
        document.pop(key, None)
    document["resources"] = []
    document["textures"] = []
    return directory, document

def ordered_target(identity: str, *, clear=(0, 0, 0, 1), **overrides) -> dict:
    target = {"id": identity, "width": 4, "height": 4,
              "internal_format": 32856, "samples": 1, "depth_bits": 0,
              "stencil_bits": 0, "color_bits": [8, 8, 8, 8], "srgb": False,
              "initialization": "clear", "clear_color": list(clear)}
    target.update(overrides)
    return target


def fill_program(directory: Path, document: dict, identity: str = "fill") -> None:
    add_resource(directory, document, "shader-fill-vertex", FILL_VERTEX)
    add_resource(directory, document, "shader-fill-fragment",
                 FILL_COLOUR_FRAGMENT)
    document["programs"] = [{
        "id": identity, "vertex": {"source": "shader-fill-vertex"},
        "fragment": {"source": "shader-fill-fragment"}}]


def colour_uniform(name: str, identity: str) -> dict:
    return {"name": name, "type": "float", "components": 4, "elements": 1,
            "buffer": identity}


def draw_operation(target: str, program: str, *, attributes=None, uniforms=(),
                   samplers=(), texture_bindings=(), state=None,
                   draw=None) -> dict:
    return {
        "kind": "draw", "target": target, "program": program,
        "state": state if state is not None else render_state(),
        "draw": draw if draw is not None else {
            "mode": 4, "first": 0, "count": 6, "indexed": False,
            "base_vertex": 0, "instance_count": 1},
        "attributes": attributes if attributes is not None else [attribute()],
        "uniforms": list(uniforms), "samplers": list(samplers),
        "texture_bindings": list(texture_bindings)}


def offset_resources(directory: Path, document: dict) -> None:
    for identity, x, y in (("offset-zero", 0.0, 0.0),
                           ("offset-right", 1.0, 0.0),
                           ("offset-top", 0.0, 1.0),
                           ("offset-corner", 1.0, 1.0)):
        add_resource(directory, document, identity, struct.pack("<2f", x, y))


def ordered_continuity(destination: Path) -> tuple[Path, dict, bytes]:
    """One analytically specified ordered continuity workload.

    Four quadrant draws leave four distinct colours in the final output:
    bottom-left red (non-indexed), top-right green (indexed after an index-buffer
    update), bottom-right magenta (a restricted colour-write mask), and top-left
    blue (a scissored recorded clear). Each producing scene state is sampled
    through the render-target texture before a later operation can overwrite it.

    Returns the input directory, its document and the canonical top-left RGBA
    reference image.
    """

    directory, document = ordered_fixture(destination)
    quad = quad_geometry()
    fill_quad = quad_geometry(-1.0, -1.0, 0.0, 0.0)
    add_resource(directory, document, "fill-vertices", fill_quad)
    add_resource(directory, document, "quad", quad)
    add_resource(directory, document, "indices",
                 struct.pack("<6H", 0, 1, 2, 0, 1, 2))
    add_resource(directory, document, "indices-full",
                 struct.pack("<6H", 0, 1, 2, 3, 4, 5))
    add_resource(directory, document, "shader-fill-vertex", FILL_OFFSET_VERTEX)
    add_resource(directory, document, "shader-fill-fragment",
                 FILL_COLOUR_FRAGMENT)
    add_resource(directory, document, "shader-sample-vertex", SAMPLE_VERTEX)
    add_resource(directory, document, "shader-sample-fragment", SAMPLE_FRAGMENT)

    def colour(identity: str, red: float, green: float, blue: float) -> str:
        add_resource(directory, document, identity,
                     struct.pack("<4f", red, green, blue, 1.0))
        return identity

    red = colour("u-red", 1.0, 0.0, 0.0)
    green = colour("u-green", 0.0, 1.0, 0.0)
    white = colour("u-white", 1.0, 1.0, 1.0)
    offset_resources(directory, document)

    def state(scissor=None, color_mask=None):
        return render_state(scissor=scissor, color_mask=color_mask)

    fill_attribute = attribute(buffer="fill-vertices")
    sample_attribute = attribute(buffer="quad")
    sampler = nearest_sampler()

    def fill(colour_id: str, offset_id: str, *, indexed: bool = False,
             color_mask=None) -> dict:
        draw = {"mode": 4, "first": 0, "count": 6, "indexed": indexed,
                "base_vertex": 0, "instance_count": 1}
        if indexed:
            draw.update(index_type=5123, index_buffer="indices",
                        index_offset=0)
        return draw_operation(
            "scene", "fill", attributes=[fill_attribute],
            state=state(color_mask=color_mask), draw=draw,
            uniforms=[
                {"name": "u_Offset", "type": "float", "components": 2,
                 "elements": 1, "buffer": offset_id},
                colour_uniform("u_Color", colour_id)])

    def sample(box) -> dict:
        return draw_operation(
            "output", "sample", attributes=[sample_attribute],
            state=state(scissor=box),
            texture_bindings=[{"unit": 0, "texture": "surface",
                               "sampler": sampler}],
            samplers=[{"name": "MapSampler", "unit": 0}])

    def clear(target, color, box=None) -> dict:
        return {"kind": "clear", "target": target, "mask": 0x4000,
                "color": list(color), "depth": 1.0, "stencil": 0,
                "state": state(scissor=box)}

    document["programs"] = [
        {"id": "fill", "vertex": {"source": "shader-fill-vertex"},
         "fragment": {"source": "shader-fill-fragment"}},
        {"id": "sample", "vertex": {"source": "shader-sample-vertex"},
         "fragment": {"source": "shader-sample-fragment"}}]
    scene = ordered_target("scene", color_texture="surface")
    output = ordered_target("output")
    document["targets"] = [scene, output]
    document["textures"] = [{"id": "surface", "target": 3553,
                             "base_level": 0, "max_level": 0, "levels": []}]
    document["operations"] = [
        clear("scene", [0, 0, 0, 1]),
        # A recorded clear on the output proves that recorded clears and buffer
        # updates still execute when the omission control suppresses every draw.
        clear("output", [1, 1, 0, 1]),
        fill(red, "offset-zero"),
        sample([0, 0, 2, 2]),
        {"kind": "buffer_update", "buffer": "indices", "offset": 0,
         "data": "indices-full"},
        fill(green, "offset-corner", indexed=True),
        sample([2, 2, 2, 2]),
        fill(white, "offset-right", indexed=True, color_mask=[1, 0, 1, 1]),
        sample([2, 0, 2, 2]),
        clear("scene", [0, 0, 1, 1], box=[0, 2, 2, 2]),
        sample([0, 2, 2, 2])]
    document["output"] = "output"
    write_workload(directory, document)
    # The canonical top-left image: TL blue, TR green, BL red, BR magenta.
    reference = b"".join([
        bytes([0, 0, 255, 255]) * 2 + bytes([0, 255, 0, 255]) * 2,
        bytes([0, 0, 255, 255]) * 2 + bytes([0, 255, 0, 255]) * 2,
        bytes([255, 0, 0, 255]) * 2 + bytes([255, 0, 255, 255]) * 2,
        bytes([255, 0, 0, 255]) * 2 + bytes([255, 0, 255, 255]) * 2])
    return directory, document, reference

DEPTH_VERTEX = (
    b"#version 120\n"
    b"attribute vec2 in_POSITION;\n"
    b"uniform vec2 u_Offset;\n"
    b"uniform float u_Z;\n"
    b"void main() { gl_Position = vec4(in_POSITION + u_Offset, u_Z, 1.0); }\n")

def depth_stencil_sequence(destination: Path) -> tuple[Path, dict, bytes]:
    """Depth/stencil continuity with independent visible controls.

    Top-left: stencil equality uses comparison mask 0x0F. Top-right: a write
    mask replaces the low nibble before a full comparison. Bottom-left: a
    depth-only clear must preserve stencil 1. Bottom-right: a stencil-only clear
    must preserve near depth, so a farther draw fails. A switch to a second
    target and back occurs after the state is established. Clip-space z values
    -0.5/0/0.5 map to window depth 0.25/0.5/0.75; equivalence is established at
    separated values, not bit-identically between fixed-point and float depth.
    """

    directory, document = ordered_fixture(destination)
    add_resource(directory, document, "fill-vertices",
                 quad_geometry(-1.0, -1.0, 0.0, 0.0))
    add_resource(directory, document, "quad", quad_geometry())
    add_resource(directory, document, "shader-depth-vertex", DEPTH_VERTEX)
    add_resource(directory, document, "shader-fill-fragment",
                 FILL_COLOUR_FRAGMENT)
    for identity, body in (("u-red", (1.0, 0.0, 0.0, 1.0)),
                           ("u-green", (0.0, 1.0, 0.0, 1.0)),
                           ("u-blue", (0.0, 0.0, 1.0, 1.0)),
                           ("u-yellow", (1.0, 1.0, 0.0, 1.0)),
                           ("u-magenta", (1.0, 0.0, 1.0, 1.0))):
        add_resource(directory, document, identity, struct.pack("<4f", *body))
    offset_resources(directory, document)
    for identity, value in (("z-quarter", -0.5), ("z-half", 0.0),
                            ("z-three-quarter", 0.5)):
        add_resource(directory, document, identity, struct.pack("<f", value))

    def state(**options):
        options.setdefault("depth_test", True)
        options.setdefault("depth_func", 513)
        options.setdefault("stencil_value_mask", 255)
        options.setdefault("stencil_write_mask", 255)
        return render_state(**options)

    fill_attribute = attribute(buffer="fill-vertices")
    full_attribute = attribute(buffer="quad")
    program = {"id": "depth", "vertex": {"source": "shader-depth-vertex"},
               "fragment": {"source": "shader-fill-fragment"}}

    def draw(colour, offset, z, *, target="target", attribute=fill_attribute,
             **state_options):
        return {"kind": "draw", "target": target, "program": "depth",
                "state": state(**state_options),
                "draw": {"mode": 4, "first": 0, "count": 6, "indexed": False,
                         "base_vertex": 0, "instance_count": 1},
                "attributes": [attribute],
                "uniforms": [
                    {"name": "u_Color", "type": "float", "components": 4,
                     "elements": 1, "buffer": colour},
                    {"name": "u_Offset", "type": "float", "components": 2,
                     "elements": 1, "buffer": offset},
                    {"name": "u_Z", "type": "float", "components": 1,
                     "elements": 1, "buffer": z}]}

    target = {"id": "target", "width": 4, "height": 4, "internal_format": 32856,
              "samples": 1, "depth_bits": 32, "stencil_bits": 8,
              "color_bits": [8, 8, 8, 8], "srgb": False,
              "initialization": "clear", "clear_color": [0, 0, 0, 1],
              "initial_depth": 1.0, "initial_stencil": 0}
    other = {"id": "other", "width": 4, "height": 4, "internal_format": 32856,
             "samples": 1, "depth_bits": 0, "stencil_bits": 0,
             "color_bits": [8, 8, 8, 8], "srgb": False,
             "initialization": "clear", "clear_color": [0, 0, 0, 1]}
    document["programs"] = [program]
    document["targets"] = [target, other]
    document["output"] = "target"
    document["operations"] = [
        {"kind": "clear", "target": "target", "mask": 16384 | 256 | 1024,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
         "state": state(depth_write=True)},
        {"kind": "clear", "target": "other", "mask": 16384,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0, "state": state()},
        draw("u-red", "offset-top", "z-half", color_mask=[0, 0, 0, 0],
             stencil_test=True, stencil_func=519, stencil_zpass=7681,
             stencil_ref=1),
        draw("u-red", "offset-corner", "z-half", color_mask=[0, 0, 0, 0],
             stencil_test=True, stencil_func=519, stencil_zpass=7681,
             stencil_ref=0xA0),
        draw("u-red", "offset-zero", "z-quarter", color_mask=[0, 0, 0, 0],
             depth_write=True, stencil_test=True, stencil_func=519,
             stencil_zpass=7681, stencil_ref=1),
        draw("u-blue", "offset-top", "z-half", stencil_test=True,
             stencil_func=514, stencil_ref=0x11, stencil_value_mask=0x0F),
        draw("u-red", "offset-corner", "z-half", color_mask=[0, 0, 0, 0],
             stencil_test=True, stencil_func=519, stencil_zpass=7681,
             stencil_ref=5, stencil_write_mask=0x0F),
        draw("u-yellow", "offset-corner", "z-half", stencil_test=True,
             stencil_func=514, stencil_ref=0xA5),
        {"kind": "clear", "target": "target", "mask": 256,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
         "state": state(depth_write=True)},
        draw("u-magenta", "offset-zero", "z-half", stencil_test=True,
             stencil_func=514, stencil_ref=1),
        draw("u-red", "offset-right", "z-quarter", depth_write=True,
             stencil_test=True, stencil_func=519, stencil_zpass=7681,
             stencil_ref=1),
        draw("u-green", "offset-zero", "z-half", target="other",
             attribute=full_attribute, depth_test=False, stencil_test=False),
        draw("u-green", "offset-right", "z-half", depth_test=False,
             stencil_test=True, stencil_func=514, stencil_ref=1),
        {"kind": "clear", "target": "target", "mask": 1024,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0, "state": state()},
        draw("u-red", "offset-right", "z-half", stencil_test=False),
        draw("u-blue", "offset-right", "z-half", color_mask=[0, 0, 1, 0],
             depth_test=False, stencil_test=True, stencil_func=514,
             stencil_ref=0)]
    write_workload(directory, document)
    reference = b"".join([
        bytes([0, 0, 255, 255]) * 2 + bytes([255, 255, 0, 255]) * 2,
        bytes([0, 0, 255, 255]) * 2 + bytes([255, 255, 0, 255]) * 2,
        bytes([255, 0, 255, 255]) * 2 + bytes([0, 255, 255, 255]) * 2,
        bytes([255, 0, 255, 255]) * 2 + bytes([0, 255, 255, 255]) * 2])
    return directory, document, reference


def blend_transition(destination: Path) -> tuple[Path, dict, bytes]:
    """A blend-enabled draw that must not leak its configuration to the next.

    The middle full-screen draw uses source alpha zero, so with blending enabled
    it leaves the red attachment untouched. The next draw is blend-disabled and
    writes alpha zero over the right half: if the previous pipeline's blending
    leaked, the right half would keep the red destination instead.
    """
    directory, document = ordered_fixture(destination)
    add_resource(directory, document, "quad", quad_geometry())
    add_resource(directory, document, "shader-fill-vertex", FILL_VERTEX)
    add_resource(directory, document, "shader-fill-fragment",
                 FILL_COLOUR_FRAGMENT)
    for identity, body in (("u-red", (1.0, 0.0, 0.0, 1.0)),
                           ("u-green", (0.0, 1.0, 0.0, 0.0)),
                           ("u-blue", (0.0, 0.0, 1.0, 0.0))):
        add_resource(directory, document, identity, struct.pack("<4f", *body))

    def state(*, blend, scissor=None):
        return render_state(blend=blend, src_rgb=770, dst_rgb=771,
                            src_alpha=770, dst_alpha=771, scissor=scissor)

    fill_attribute = attribute(buffer="quad")

    def fill(colour, *, blend, scissor=None):
        return {"kind": "draw", "target": "t", "program": "fill",
                "state": state(blend=blend, scissor=scissor),
                "draw": {"mode": 4, "first": 0, "count": 6, "indexed": False,
                         "base_vertex": 0, "instance_count": 1},
                "attributes": [fill_attribute],
                "uniforms": [{"name": "u_Color", "type": "float",
                              "components": 4, "elements": 1,
                              "buffer": colour}]}

    document["programs"] = [{"id": "fill",
                             "vertex": {"source": "shader-fill-vertex"},
                             "fragment": {"source": "shader-fill-fragment"}}]
    target = {"id": "t", "width": 4, "height": 4, "internal_format": 32856,
              "samples": 1, "depth_bits": 0, "stencil_bits": 0,
              "color_bits": [8, 8, 8, 8], "srgb": False,
              "initialization": "clear", "clear_color": [0, 0, 0, 1]}
    document["targets"] = [target]
    document["operations"] = [
        {"kind": "clear", "target": "t", "mask": 16384,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
         "state": state(blend=False)},
        fill("u-red", blend=False),
        fill("u-green", blend=True),
        fill("u-blue", blend=False, scissor=[2, 0, 2, 4])]
    document["output"] = "t"
    reference = b"".join([
        bytes([255, 0, 0, 255]) * 2 + bytes([0, 0, 255, 0]) * 2
        for _ in range(4)])
    write_workload(directory, document)
    return directory, document, reference

def set_constant_request() -> dict:
    """The shared `_GfxSetConstantBuffer` scenario for emulation and differentials."""
    handle, context, buffer = 0x101DE4000, 0x101DE4100, 0x101DE4300
    return {
        "entry_rva": "0x15ec36a", "end_rva": "0x15ec3b5",
        "max_steps": 64,
        "regions": [
            {"address": hex(handle), "bytes": context.to_bytes(8, "little").hex(),
             "access": "read"},
            {"address": hex(context), "size": 0x200, "fill": 0,
             "access": "read_write"},
            {"address": hex(buffer),
             "bytes": (0x10).to_bytes(4, "little").hex() + "00" * 12,
             "access": "read"}],
        "registers": {"RDI": hex(handle), "RSI": hex(buffer),
                      "RCX": "0x0", "R9": "0xffffffff", "RDX": "0x2",
                      "RAX": "0x6000007c7140", "RBP": "0x306fe0180"}}

def set_constant_experiment() -> dict:
    """The same scenario as a whole-function differential declaration."""
    request = set_constant_request()
    return {
        "function": "gfx_set_constant_buffer",
        "entry_rva": request["entry_rva"],
        "end_rva": request["end_rva"],
        "max_steps": request["max_steps"],
        "scope": "function_invocation",
        "return_rva": request["end_rva"],
        "original": {"name": "_GfxSetConstantBuffer", "scope": "function"},
        "regions": request["regions"],
        "registers": request["registers"]}


def clean_metal_report(**overrides) -> dict:
    """One identity-bindable native Metal report fixture shared by live and trace tests."""
    status = overrides.get("status", "stopped")
    boundary = overrides.get("boundary", "_GfxBuildAndAddVertexShader")
    boundary_rva = overrides.get("boundary_rva", "0x15eb352")
    events = [{"kind": kind, "symbol": symbol, "rva": rva} for kind, symbol, rva in (
        ("shim_installed", "eu4_metal_live", 0), ("window_created", "_SDL_CreateWindow", 0x12cadf0),
        ("handoff_ok", "_GfxInit", 0x15e8ea0), ("init_success", "_GfxInit", 0x15e8ea0))]
    if status == "stopped":
        events.append({"kind": "expected_unsupported_engine_boundary", "symbol": boundary,
            "rva": int(boundary_rva, 16) if isinstance(boundary_rva, str) else 0})
    elif status == "shutdown":
        events.extend([{"kind": kind, "symbol": "_GfxShutdown", "rva": 0x15ea42c}
                       for kind in ("shutdown_entered", "shutdown_completed")])
    document = {
        "schema": "eu4-metal-live-report/v1", "pid": 51515, "status": status,
        "executable_identity_verified": True, "init_attempted": True, "init_succeeded": True,
        "handoff_verified": True, "context_active": True, "shutdown_entered": False,
        "shutdown_completed": False, "phase": "after_init", "boundary": boundary,
        "boundary_rva": boundary_rva, "gl_trap_count": 0, "prohibited_gl_count": 0,
        "invariant_failure_count": 0, "premature_stop_count": 0, "terminal_failure": False,
        "boundary_kind": "expected_unsupported_engine_boundary",
        "boundary_disposition": "expected_unsupported_engine_boundary", "events": events}
    document.update(overrides)
    return document


def cancel_on_return(function):
    """Return a callback that signal-cancels the process after completing."""
    def cancel(*args, **kwargs):
        result = function(*args, **kwargs)
        os.kill(os.getpid(), signal.SIGTERM)
        return result
    return cancel


def restoration_document(ok: bool = True, *, primary: bool = True) -> str:
    return json.dumps({"restored": ok, "primary": {"restored": primary}})


def operator_fixture(scratch_dir: Path, exe_record: dict, lib_record: dict, *,
                     mode: str | None = None):
    """Build mocked display/lease/operator fixtures shared across capture/live tests."""
    import time
    from unittest import mock

    exe = [exe_record["path"], exe_record["sha256"]]
    lib = [lib_record["path"], lib_record["sha256"]]
    target = scratch_dir / "target"
    gog = scratch_dir / "Europa Universalis IV GOG"
    gog.mkdir(parents=True, exist_ok=True)
    primary = gog / "settings.txt"
    target.write_text(json.dumps({**exe_record, "text_rva": {
        "start": "0x0", "end": "0x100000000"}}))
    primary.write_bytes(SETTINGS_ORIGINAL)
    (gog / "gfx/flags").mkdir(parents=True, exist_ok=True)
    (gog / "gfx/flags/flagfiles.txt").write_text("flags")
    content = gog / "mod/interface"
    content.mkdir(parents=True, exist_ok=True)
    (gog / "mod/interface.mod").write_text(
        f'name="Proper 2K UI Enhanced"\npath="{content}"\n')
    display = mock.Mock()
    display.find_display.return_value = {
        "display_id": 8, "main": False, "hidpi": False, "valid": True,
        "main_display_id": 1, "mode_width": 1920, "mode_height": 1200,
        "origin_x": 1728, "origin_y": 0, "width": 1920, "height": 1200,
        "pixel_width": 1920, "pixel_height": 1200}
    lease = mock.MagicMock()
    lease.__enter__.return_value = (11, 12)
    mocks = SimpleNamespace(display=display,
                            lease=SimpleNamespace(acquire=mock.Mock(return_value=lease)),
                            check_manual_game=mock.Mock(),
                            primary=primary)
    workspace = Path(scratch_dir) / "candidate"
    workspace.mkdir(parents=True, exist_ok=True)
    operator = dict(
        deadline=time.time() + 100, limit=30, workspace=str(workspace),
        files=dict(exe=exe, library=lib, placement=lib, isolate=lib, window_probe=lib))
    if mode is not None:
        operator["mode"] = mode
    return operator, target, primary, display, lease, mocks


@contextmanager
def patch_live(mocks):
    """Patch the maintained launch envelope with the shared display and lease fixture."""
    from unittest import mock
    from tools import live_session
    display, lease = mocks.display, mocks.lease
    with mock.patch.multiple(live_session,
            find_display=display.find_display,
            acquire=lease.acquire,
            check_manual_game=mocks.check_manual_game,
            USER_DATA=mocks.primary.parent):
        yield


def mock_process_fixture(scratch_dir: Path, *, library_name: str = "lib.dylib",
                         blobs: bool = False):
    """Build synthetic target binaries, display config, and launch request for owner tests."""

    exe, lib, place, iso, probe = (
        scratch_dir / n for n in ("eu4", library_name, "place.dylib", "iso.dylib", "probe"))
    for item in (exe, lib, place, iso, probe):
        item.write_bytes(item.name.encode())
    target = scratch_dir / "target.json"
    exe_sha, lib_sha = sha256_file(exe), sha256_file(lib)
    target.write_text(json.dumps({"sha256": exe_sha,
        "text_rva": {"start": "0x0", "end": "0x100000000"}}))
    out = scratch_dir / "out"
    out.mkdir()
    settings = scratch_dir / "settings.txt"
    settings.write_bytes(b"orig")
    prepared = {"executable": {"path": str(exe), "sha256": exe_sha},
                "library": {"path": str(lib), "sha256": lib_sha}}
    if blobs:
        (out / "blobs").mkdir()
        (out / "request.json").write_text(json.dumps(prepared))
    display = {
        "window_probe": str(probe), "window_probe_sha256": sha256_file(probe),
        "placement_library": str(place), "placement_library_sha256": sha256_file(place),
        "isolation_library": str(iso), "isolation_library_sha256": sha256_file(iso),
        "window_pos": "0,0", "window_size": "800x600",
        "id": 1, "origin": "0,0", "size": "1920x1200",
        "main_display_id": "2", "pixel_width": 1920, "pixel_height": 1200,
    }
    request = {"executable_sha256": exe_sha, "display": display,
               "user_directory": str(scratch_dir / "user"),
               "environment": {"DYLD_INSERT_LIBRARIES": str(place),
                               "EU4_DISPLAY_MODE": "background"}}
    (scratch_dir / "user/logs").mkdir(parents=True)
    return exe, lib, place, iso, target, out, settings, prepared, request


def display_observation(display: dict) -> dict:
    """Build the native probe display observation matching one request display."""
    origin = tuple(float(part) for part in str(display.get("origin", "0,0")).split(","))
    size = tuple(float(part) for part in str(display.get("size", "1920x1200")).lower().split("x"))
    return {"display_id": int(display.get("id", 1)),
            "main_display_id": int(display.get("main_display_id", 2)),
            "main": False, "hidpi": False, "valid": True,
            "origin_x": origin[0], "origin_y": origin[1],
            "width": size[0], "height": size[1],
            "mode_width": size[0], "mode_height": size[1],
            "pixel_width": int(display.get("pixel_width", size[0])),
            "pixel_height": int(display.get("pixel_height", size[1]))}


def fake_process_run(lib: Path, place: Path, iso: Path, *,
                     placed: bool = True, loaded: bool = True):
    """Build a process.run side_effect for mocked lsof and window_probe checks."""

    def fake_run(cmd, **_kwargs):
        if cmd[0] == "/usr/sbin/lsof":
            paths = (lib, place, iso) if loaded else (lib, place)
            return SimpleNamespace(stdout="".join(f"n{p}\n" for p in paths))
        pid = int(cmd[cmd.index("--pid") + 1]) if "--pid" in cmd else None
        value = lambda flag, default: (cmd[cmd.index(flag) + 1]
                                       if flag in cmd else default)
        display = {"id": value("--display-id", "1"),
                   "origin": value("--display-origin", "0,0"),
                   "size": value("--display-size", "1920x1200"),
                   "main_display_id": value("--main-display-id", "2")}
        for key, flag in (("pixel_width", "--display-pixel-width"), ("pixel_height", "--display-pixel-height")):
            if flag in cmd:
                display[key] = int(value(flag, "1"))
        sample = {"pid": pid, "display": display_observation(display)}
        if placed:
            sample.update(ok=True, window_count=1, checks={
                "foreground": True, "display": True, "containment": True,
                "one_window": True})
        else:
            sample.update(ok=False, window_count=0,
                          checks={"foreground": True, "display": True})
        return SimpleNamespace(stdout=json.dumps(sample))

    return fake_run


_FAKE_GAMES = {}
def fake_signal(pid, sig):
    game = _FAKE_GAMES[pid]
    if game.code is not None: raise ProcessLookupError(pid)
    game.code = -int(sig)


class FakeGame:
    """Configurable subprocess.Popen stub shared by GL and Metal owner tests."""
    def __init__(self, pid: int, *, on_poll=None, on_init=None):
        self.pid, self.polls, self.code, self._on_poll = pid, 0, None, on_poll
        _FAKE_GAMES[pid] = self
        if on_init is not None:
            on_init()

    def poll(self):
        self.polls += 1
        return self._on_poll(self) if self._on_poll is not None else self.code

    def terminate(self):
        self.code = -signal.SIGTERM

    def wait(self, timeout=None):
        code = self.poll()
        if code is None:
            raise subprocess.TimeoutExpired("fake game", timeout)
        return code


def prepared_association(root: Path, observation: Path, *, shared: bool = False) -> Path:
    observation.mkdir(parents=True, exist_ok=True)
    report = observation / "milestone-report.json"
    report.write_text("{}")
    program = root / "program-0"
    program.mkdir(parents=True)
    msl = b"// msl\n"
    vertex = "shared.metal" if shared else "vertex.metal"
    fragment = "shared.metal" if shared else "fragment.metal"
    for name in {vertex, fragment}:
        (program / name).write_bytes(msl)
    document = {
        "format_version": 2,
        "stages": {
            "vertex": {"source": vertex, "entry_point": "vertex_main",
                       "original_sha256": sha256_bytes(b"vertex-source"),
                       "msl_sha256": sha256_bytes(msl)},
            "fragment": {"source": fragment, "entry_point": "fragment_main",
                         "original_sha256": sha256_bytes(b"fragment-source"),
                         "msl_sha256": sha256_bytes(msl)},
        },
        "attributes": {"in_POSITION": {"location": 0, "components": 3}},
        "samplers": [],
    }
    (program / "program.json").write_text(json.dumps(document))
    association = {
        "format_version": 1, "synthetic": False,
        "observation": {"directory": str(observation),
                        "report_sha256": sha256_file(report)},
        "programs": [{
            "program": 0, "artifact": "program-0/program.json",
            "document_sha256": sha256_file(program / "program.json"),
            "vertex_sha256": sha256_bytes(b"vertex-source"),
            "fragment_sha256": sha256_bytes(b"fragment-source"),
            "engine_attributes_sha256": sha256_bytes(b"interface"),
            "storage_uniform_bound": 0,
        }],
    }
    (root / "association.json").write_text(json.dumps(association))
    return root
