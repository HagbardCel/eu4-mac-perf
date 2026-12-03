"""Shared helpers for the maintained behavioural tests.

Scratch directories are owned by the test, evidence is never written to, and
native hosts are resolved through the canonical replay implementation so
EU4_GL_HOST / EU4_METAL_HOST are respected.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from tools.replay import executable  # re-exported for tests

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"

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


def scratch(test, prefix: str = "eu4-test-") -> Path:
    directory = Path(tempfile.mkdtemp(prefix=prefix))
    test.addCleanup(shutil.rmtree, directory, ignore_errors=True)
    return directory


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


def capture_library(test, architecture: str = "x86_64") -> Path:
    path = build(architecture) / "libeu4-gl-capture.dylib"
    if not path.is_file():
        test.skipTest(f"capture library is not built: {path}")
    return path


def copy(name: str, destination: Path) -> tuple[Path, dict]:
    """Copy a fixture or evidence workload into a fresh owned directory."""
    from tools.evidence import root

    source = (FIXTURES / "tiny-gl" if name == "tiny-gl"
              else root() / "workloads" / name / "input")
    target = destination / "input"
    shutil.copytree(source, target)
    return target, json.loads((target / "workload.json").read_text())


def add_resource(directory: Path, document: dict, identity: str,
                 body: bytes) -> str:
    """Declare and write one fixture blob, returning its relative path."""
    from tools.evidence import sha256_bytes

    blob = f"blobs/{identity}.bin"
    (directory / blob).write_bytes(body)
    document["resources"].append({"id": identity, "blob": blob,
                                  "bytes": len(body),
                                  "sha256": sha256_bytes(body)})
    return blob


def replay_observed(test, directory, draw_count):
    """Replay and return the output plus post observations by transition."""
    import json

    from tools.replay import replay

    out = scratch(test)
    report = replay("gl", directory, out)
    test.assertTrue(report["ok"], report)
    posts = [row for row in
             (json.loads(line) for line in report["stdout"].splitlines()
              if line.strip()) if row["phase"] == "post"]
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
    import struct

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
    from tools.replay import replay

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


def ordered_continuity(destination: Path | None = None) -> tuple[Path, dict, bytes]:
    """One analytically specified ordered continuity workload.

    Four quadrant draws leave four distinct colours in the final output:
    bottom-left red (non-indexed), top-right green (indexed after an index-buffer
    update), bottom-right magenta (a restricted colour-write mask), and top-left
    blue (a scissored recorded clear). Each producing scene state is sampled
    through the render-target texture before a later operation can overwrite it.

    Returns the input directory, its document and the canonical top-left RGBA
    reference image.
    """
    import struct

    root = destination or Path(tempfile.mkdtemp(prefix="eu4-ordered-"))
    directory, document = copy("tiny-gl", root)
    # Start from a clean single-draw document and rebuild the ordered form.
    for key in ("target", "program", "draw", "attributes", "uniforms",
                "samplers", "texture_bindings", "state"):
        document.pop(key, None)
    document["resources"] = []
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
    for identity, x, y in (("offset-zero", 0.0, 0.0),
                           ("offset-right", 1.0, 0.0),
                           ("offset-top", 0.0, 1.0),
                           ("offset-corner", 1.0, 1.0)):
        add_resource(directory, document, identity, struct.pack("<2f", x, y))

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
        return {
            "kind": "draw", "target": "scene", "program": "fill",
            "state": state(color_mask=color_mask),
            "draw": draw,
            "attributes": [fill_attribute],
            "uniforms": [
                {"name": "u_Offset", "type": "float", "components": 2,
                 "elements": 1, "buffer": offset_id},
                {"name": "u_Color", "type": "float", "components": 4,
                 "elements": 1, "buffer": colour_id}],
        }

    def sample(box) -> dict:
        return {
            "kind": "draw", "target": "output", "program": "sample",
            "state": state(scissor=box),
            "draw": {"mode": 4, "first": 0, "count": 6, "indexed": False,
                     "base_vertex": 0, "instance_count": 1},
            "attributes": [sample_attribute],
            "texture_bindings": [{"unit": 0, "texture": "surface",
                                  "sampler": sampler}],
            "samplers": [{"name": "MapSampler", "unit": 0}],
        }

    def clear(target, color, box=None) -> dict:
        return {"kind": "clear", "target": target, "mask": 16384,
                "color": color, "depth": 1.0, "stencil": 0,
                "state": state(scissor=box)}

    document["programs"] = [
        {"id": "fill", "vertex": {"source": "shader-fill-vertex"},
         "fragment": {"source": "shader-fill-fragment"}},
        {"id": "sample", "vertex": {"source": "shader-sample-vertex"},
         "fragment": {"source": "shader-sample-fragment"}}]
    base_target = {"width": 4, "height": 4, "internal_format": 32856,
                   "samples": 1, "depth_bits": 0, "stencil_bits": 0,
                   "color_bits": [8, 8, 8, 8], "srgb": False,
                   "initialization": "clear", "clear_color": [0, 0, 0, 1]}
    scene = dict(base_target, id="scene", color_texture="surface")
    output = dict(base_target, id="output")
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


def depth_stencil_sequence(destination: Path | None = None) -> tuple[Path, dict, bytes]:
    """One bounded depth/stencil continuity sequence.

    The final colour depends on four independently observable outcomes: a depth
    write, a depth failure, a stencil equality failure and a stencil pass. The
    depth values 0.25/0.5/0.75 are exactly representable in both the GL
    fixed-point attachment and Metal's 32-bit float attachment, so the test
    establishes ordering continuity at separated values, not general bit-exact
    depth equivalence.
    """
    import struct

    root = destination or Path(tempfile.mkdtemp(prefix="eu4-depth-"))
    directory, document = copy("tiny-gl", root)
    for key in ("target", "program", "draw", "attributes", "uniforms",
                "samplers", "texture_bindings", "state"):
        document.pop(key, None)
    document["resources"] = []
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
                           ("u-magenta", (1.0, 0.0, 1.0, 1.0)),
                           ("u-cyan", (0.0, 1.0, 1.0, 1.0))):
        add_resource(directory, document, identity, struct.pack("<4f", *body))
    for identity, x, y in (("offset-zero", 0.0, 0.0),
                           ("offset-right", 1.0, 0.0),
                           ("offset-top", 0.0, 1.0),
                           ("offset-corner", 1.0, 1.0)):
        add_resource(directory, document, identity, struct.pack("<2f", x, y))
    for identity, value in (("z-quarter", 0.25), ("z-half", 0.5),
                            ("z-three-quarter", 0.75)):
        add_resource(directory, document, identity, struct.pack("<f", value))

    def state(**options):
        options.setdefault("depth_test", True)
        options.setdefault("depth_func", 513)
        options.setdefault("stencil_value_mask", 255)
        options.setdefault("stencil_write_mask", 255)
        return render_state(**options)

    fill_attribute = attribute(buffer="fill-vertices")
    program = {"id": "depth", "vertex": {"source": "shader-depth-vertex"},
               "fragment": {"source": "shader-fill-fragment"}}

    def draw(colour, offset, z, **state_options):
        return {"kind": "draw", "target": "target", "program": "depth",
                "state": state(**state_options),
                "draw": {"mode": 4, "first": 0, "count": 6, "indexed": False,
                         "base_vertex": 0, "instance_count": 1},
                "attributes": [fill_attribute],
                "uniforms": [
                    {"name": "u_Color", "type": "float", "components": 4,
                     "elements": 1, "buffer": colour},
                    {"name": "u_Offset", "type": "float", "components": 2,
                     "elements": 1, "buffer": offset},
                    {"name": "u_Z", "type": "float", "components": 1,
                     "elements": 1, "buffer": z}]}

    document["programs"] = [program]
    document["targets"] = [{
        "id": "target", "width": 4, "height": 4, "internal_format": 32856,
        "samples": 1, "depth_bits": 32, "stencil_bits": 8,
        "color_bits": [8, 8, 8, 8], "srgb": False,
        "initialization": "clear", "clear_color": [0, 0, 0, 1],
        "initial_depth": 1.0, "initial_stencil": 0}]
    document["output"] = "target"
    document["operations"] = [
        {"kind": "clear", "target": "target", "mask": 16384 | 256 | 1024,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
         "state": state()},
        # Write depth 0.25 and stencil 1 in the bottom-left quadrant.
        draw("u-red", "offset-zero", "z-quarter", depth_write=True,
             stencil_test=True, stencil_func=519, stencil_zpass=7681),
        # Depth 0.75 fails against the persisted 0.25; nothing changes.
        draw("u-green", "offset-zero", "z-three-quarter", depth_write=True,
             stencil_test=True, stencil_func=519, stencil_zpass=7681),
        # Zero stencil equals the reference; depth 0.5 passes.
        draw("u-blue", "offset-right", "z-half", stencil_test=True,
             stencil_func=514, stencil_ref=0),
        # The same reference fails against the bottom-left stencil value.
        draw("u-green", "offset-corner", "z-half", stencil_test=True,
             stencil_func=514, stencil_ref=1),
        # Reference zero passes; the top-right quadrant becomes yellow.
        draw("u-yellow", "offset-corner", "z-half", stencil_test=True,
             stencil_func=514, stencil_ref=0),
        # The top-left quadrant gains a known depth and stencil value.
        draw("u-red", "offset-top", "z-quarter", depth_write=True,
             stencil_test=True, stencil_func=519, stencil_zpass=7681,
             stencil_ref=1),
        # A recorded full depth/stencil clear resets both attachments.
        {"kind": "clear", "target": "target", "mask": 256 | 1024,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
         "state": state(depth_write=True)},
        # This draw passes only if the clear reset depth to 1.0 and stencil to 0.
        draw("u-green", "offset-top", "z-three-quarter", stencil_test=True,
             stencil_func=514, stencil_ref=0),
        # Store stencil 1 in the top-left without changing its colour.
        draw("u-red", "offset-top", "z-half", color_mask=[0, 0, 0, 0],
             stencil_test=True, stencil_func=519, stencil_zpass=7681,
             stencil_ref=1),
        # The comparison mask makes ref 0x11 match stored 1 (& 0x0F).
        draw("u-blue", "offset-top", "z-half", stencil_test=True,
             stencil_func=514, stencil_ref=0x11, stencil_value_mask=0x0F),
        # A depth-only clear must not disturb the stencil value 1 in the
        # top-left quadrant.
        {"kind": "clear", "target": "target", "mask": 256,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
         "state": state(depth_write=True)},
        draw("u-magenta", "offset-top", "z-half", stencil_test=True,
             stencil_func=514, stencil_ref=1),
        # A stencil-only clear must not disturb the depth value in the
        # top-right quadrant.
        {"kind": "clear", "target": "target", "mask": 1024,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
         "state": state()},
        draw("u-cyan", "offset-corner", "z-three-quarter", stencil_test=True,
             stencil_func=514, stencil_ref=0)]
    write_workload(directory, document)
    reference = b"".join([
        bytes([255, 0, 255, 255]) * 2 + bytes([0, 255, 255, 255]) * 2,
        bytes([255, 0, 255, 255]) * 2 + bytes([0, 255, 255, 255]) * 2,
        bytes([255, 0, 0, 255]) * 2 + bytes([0, 0, 255, 255]) * 2,
        bytes([255, 0, 0, 255]) * 2 + bytes([0, 0, 255, 255]) * 2])
    return directory, document, reference


def blend_transition(destination: Path | None = None) -> tuple[Path, dict, bytes]:
    """A blend-enabled draw that must not leak its configuration to the next.

    The middle full-screen draw uses source alpha zero, so with blending enabled
    it leaves the red attachment untouched. The next draw is blend-disabled and
    writes alpha zero over the right half: if the previous pipeline's blending
    leaked, the right half would keep the red destination instead.
    """
    import struct
    root = destination or Path(tempfile.mkdtemp(prefix="eu4-blend-"))
    directory, document = copy("tiny-gl", root)
    for key in ("target", "program", "draw", "attributes", "uniforms",
                "samplers", "texture_bindings", "state"):
        document.pop(key, None)
    document["resources"] = []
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


def cull_sequence(destination: Path | None = None) -> tuple[Path, dict, bytes]:
    """One asymmetric winding test with both front- and back-face culling.

    The bottom-left triangle is counter-clockwise and covers its quadrant; the
    top-right triangle is clockwise and covers its quadrant. The first draw
    keeps the front face; the second keeps the back face. The expected surviving
    primitive is specified independently of either backend.
    """
    import struct
    root = destination or Path(tempfile.mkdtemp(prefix="eu4-cull-"))
    directory, document = copy("tiny-gl", root)
    for key in ("target", "program", "draw", "attributes", "uniforms",
                "samplers", "texture_bindings", "state"):
        document.pop(key, None)
    document["resources"] = []
    vertices = struct.pack(
        "<24f",
        # Bottom-left quadrant: two counter-clockwise triangles.
        -1.0, -1.0, 0.0, -1.0, 0.0, 0.0,
        -1.0, -1.0, 0.0, 0.0, -1.0, 0.0,
        # Top-right quadrant: two clockwise triangles.
        0.0, 0.0, 1.0, 1.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
    add_resource(directory, document, "vertices", vertices)
    add_resource(directory, document, "shader-fill-vertex", FILL_VERTEX)
    add_resource(directory, document, "shader-fill-fragment",
                 FILL_COLOUR_FRAGMENT)
    add_resource(directory, document, "u-red", struct.pack("<4f", 1, 0, 0, 1))
    add_resource(directory, document, "u-green", struct.pack("<4f", 0, 1, 0, 1))

    def state(cull_mode):
        return render_state(cull=True, cull_mode=cull_mode)

    fill_attribute = attribute(buffer="vertices")

    def draw(colour, cull_mode):
        return {"kind": "draw", "target": "t", "program": "fill",
                "state": state(cull_mode),
                "draw": {"mode": 4, "first": 0, "count": 12, "indexed": False,
                         "base_vertex": 0, "instance_count": 1},
                "attributes": [fill_attribute],
                "uniforms": [{"name": "u_Color", "type": "float",
                              "components": 4, "elements": 1,
                              "buffer": colour}]}

    document["programs"] = [{"id": "fill",
                             "vertex": {"source": "shader-fill-vertex"},
                             "fragment": {"source": "shader-fill-fragment"}}]
    document["targets"] = [{
        "id": "t", "width": 4, "height": 4, "internal_format": 32856,
        "samples": 1, "depth_bits": 0, "stencil_bits": 0,
        "color_bits": [8, 8, 8, 8], "srgb": False,
        "initialization": "clear", "clear_color": [0, 0, 0, 1]}]
    document["operations"] = [
        {"kind": "clear", "target": "t", "mask": 16384,
         "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
         "state": state(1029)},
        draw("u-red", 1029),   # GL_BACK: the CCW bottom-left triangle survives.
        draw("u-green", 1028)]  # GL_FRONT: the CW top-right triangle survives.
    document["output"] = "t"
    black = bytes([0, 0, 0, 255])
    red = bytes([255, 0, 0, 255])
    green = bytes([0, 255, 0, 255])
    reference = b"".join([
        black * 2 + green * 2, black * 2 + green * 2,
        red * 2 + black * 2, red * 2 + black * 2])
    write_workload(directory, document)
    return directory, document, reference
