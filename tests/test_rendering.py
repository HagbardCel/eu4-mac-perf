"""Rendering behaviour around the retained qualification reference comparisons:
fixture execution, translated programs, sampled-texture sensitivity, backend
refusals, and the exact comparison contract.
"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

from tests import support
from tests.support import (FILL_FRAGMENT, FILL_VERTEX, SAMPLE_FRAGMENT,
                           SAMPLE_VERTEX)
from tools.compare import canonical_pixels, compare_pixels
from tools.evidence import root, sha256_bytes, sha256_file, workload_record
from tools.replay import replay


class RenderingTests(unittest.TestCase):
    def test_public_fixture_rendering_contract(self):
        support.host(self, "gl")
        direct = support.direct(self)
        fixture = support.FIXTURES / "tiny-gl"
        expected = bytes([255, 255, 0, 255]) * 16
        digest = sha256_file(fixture / "blobs/vertex.bin")

        def execute(input_dir, out):
            report = replay("gl", input_dir, out)
            self.assertEqual(report["exit_code"], 0, report)
            rows = [json.loads(line) for line in report["stdout"].splitlines()
                    if line.strip()]
            post = [row for row in rows
                    if row["phase"] == "post" and row["transition"] == 0]
            self.assertEqual(len(post), 1, rows)
            self.assertEqual(post[0]["submitted"], 1)
            return post[0]

        serialized_dir = support.scratch(self)
        post = execute(fixture, serialized_dir)
        self.assertEqual((serialized_dir / "result.bgra").read_bytes(), expected)
        rendering = post["rendering"]
        attributes = rendering["attributes"]
        self.assertEqual({a["name"] for a in attributes}, {"in_POSITION", "in_TINT"})
        vertex, = {a["buffer"] for a in attributes}
        self.assertEqual(workload_record(rendering, vertex)["sha256"], digest)

        # The direct-native host must produce the same bytes.
        direct_dir = support.scratch(self)
        completed = subprocess.run(
            [str(direct), "--input", str(fixture), "--out", str(direct_dir)],
            capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual((direct_dir / "result.bgra").read_bytes(), expected)

        # An active shader input must be captured; an enabled but inactive
        # array is valid state (the changed-shader control exercises that).
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["attributes"][1]["enabled"] = False
        support.write_workload(directory, document)
        report = replay("gl", directory, support.scratch(self))
        self.assertEqual((report["execution"], report["exit_code"]),
                         ("unsupported", 3), report)
        self.assertIn("active but was not captured", report["reason"].lower())

        # Distinct declared identities stay distinct even with identical bytes.
        directory, document = support.copy("tiny-gl", support.scratch(self))
        vertex = next(item for item in document["resources"]
                      if item["id"] == "vertex-buffer")
        document["resources"].append(dict(vertex, id="vertex-buffer-copy"))
        document["attributes"][1]["buffer"] = "vertex-buffer-copy"
        support.write_workload(directory, document)
        distinct_dir = support.scratch(self)
        distinct = execute(directory, distinct_dir)
        self.assertEqual((distinct_dir / "result.bgra").read_bytes(), expected)
        identities = {record["buffer"]
                      for record in distinct["rendering"]["attributes"]}
        self.assertEqual(len(identities), 2, distinct["rendering"]["attributes"])

        # Attachment storage format and framebuffer conversion are independent.
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["target"]["srgb"] = True
        document["target"]["internal_format"] = 0x8C43
        support.write_workload(directory, document)
        srgb = execute(directory, support.scratch(self))
        self.assertEqual(srgb["continuity"]["format"], 0x8C43)
        self.assertEqual(srgb["rendering"]["state"]["gl_state"]["framebuffer_srgb"], 0)

    def test_corrupted_sampled_texture_is_detected(self):
        support.host(self, "metal")
        from validation import qualify

        if not (root() / "workloads/sprite/input").is_dir():
            self.skipTest("sprite evidence is absent")
        workload, _directory, reference, _seed, _identity = \
            qualify.verified_case_inputs(qualify.CASES["sprite"])
        width, height = workload["target"]["width"], workload["target"]["height"]
        directory, document = support.copy("sprite", support.scratch(self))
        texture = document["textures"][0]["levels"][0]
        resource = next(item for item in document["resources"]
                        if item["id"] == texture["data"])
        blob = directory / resource["blob"]
        body = bytearray(blob.read_bytes())
        for index in range(0, len(body), 4):
            body[index] ^= 0xFF
        blob.write_bytes(bytes(body))
        resource["sha256"] = sha256_file(blob)
        support.write_workload(directory, document)
        out = support.scratch(self)
        report = replay("metal", directory, out)
        self.assertTrue(report["ok"], report)
        expected = qualify.CASES["sprite"]["reference"]
        statistics = compare_pixels(
            reference, (out / "result.bgra").read_bytes(), width=width,
            height=height, reference_layout=expected["layout"],
            reference_origin=expected["origin"], actual_layout="BGRA8",
            actual_origin="top_left")
        self.assertFalse(statistics["exact"], statistics)
        self.assertGreater(statistics["mismatched_pixels"], 1000)

    def test_metal_refuses_unsupported_state(self):
        support.host(self, "metal")
        if not (root() / "workloads/sprite/input").is_dir():
            self.skipTest("sprite evidence is absent")
        cases = {
            "depth testing": (lambda d: d["state"]["depth"].__setitem__("test", True), "depth"),
            "scissor beyond the target": (lambda d: d["state"].__setitem__("scissor", {"enabled": True, "box": [0, 0, 2000, 100]}), "scissor"),
            "sRGB target": (lambda d: (d["target"].__setitem__("srgb", True),
                                       d["target"].__setitem__("internal_format", 35907)),
                            "srgb"),
            "culling without the assumption": (lambda d: d["state"]["cull"].pop("effect_unobserved"), "cull"),
            "unsupported blend factor": (
                lambda d: d["state"]["blend"].__setitem__("src_rgb", 0x8001),
                "blend state"),
            "additional uniform binding": (lambda d: d["uniforms"].append(
                {"name": "UNIFORM0[0]", "type": "float", "components": 4,
                 "elements": 7, "buffer": "constants"}), "individual uniform"),
            "additional named sampler": (lambda d: d["samplers"].append(
                {"name": "ExtraSampler", "unit": 0}), "exactly one sampler"),
            "incorrect sampler name": (lambda d: d["samplers"][0].__setitem__(
                "name", "OtherSampler"), "samples mapsampler"),
            "multisample target": (lambda d: d["target"].__setitem__(
                "samples", 4), "single-sample"),
        }
        for name, (mutate, fragment) in cases.items():
            with self.subTest(case=name):
                support.refused(self, "sprite", "metal", mutate, "unsupported",
                                fragment)

    def test_comparator_is_exact_and_preserves_alpha(self):
        rgba = bytes([10, 20, 30, 40, 50, 60, 70, 80,
                      90, 100, 110, 120, 130, 140, 150, 160])
        bgra = bytes([110, 100, 90, 120, 150, 140, 130, 160,
                      30, 20, 10, 40, 70, 60, 50, 80])

        def compare(actual: bytes) -> dict:
            return compare_pixels(
                rgba, actual, width=2, height=2, reference_layout="RGBA8",
                reference_origin="top_left", actual_layout="BGRA8",
                actual_origin="lower_left")

        self.assertTrue(compare(bgra)["exact"])
        perturbed = bytearray(bgra)
        perturbed[3] ^= 0x01
        statistics = compare(bytes(perturbed))
        self.assertFalse(statistics["exact"])
        self.assertEqual(statistics["mismatched_pixels"], 1)
        self.assertEqual(statistics["mismatched_channels"], 1)
        self.assertEqual(statistics["alpha_mismatches"], 1)
        self.assertEqual(statistics["max_channel_error"], 1)

    def test_program_identity_and_shader_semantics(self):
        support.host(self, "gl")
        support.host(self, "metal")
        baseline, _ = support.copy("tiny-gl", support.scratch(self))

        # The changed source exercises a local identifier that collides with
        # the injected output name and a block comment between tokens.
        changed, document = support.copy("tiny-gl", support.scratch(self))
        self.set_resources(changed, document, {
            "shader-pixel": (
                b"#version 120\n"
                b"float/**/eu4_fragColor = 1.0;\n"
                b"void main() { gl_FragColor = "
                b"vec4(0.0, eu4_fragColor, 0.0, 0.5); }\n")})
        support.write_workload(changed, document)
        changed_program = support.translate(self, changed)
        self.assert_gl_metal_pixels(changed, changed_program, bytes([0, 255, 0, 128]) * 16)

        # An artifact belongs to its original program; there is no fallback.
        support.assert_refusal(self, "metal", baseline, changed_program,
                               "invalid_input", "identities")
        support.assert_refusal(self, "metal", baseline, None, "unsupported",
                               "no metal program matches")

    def test_translated_geometry_and_bindings(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        positions = struct.pack("<6f", -1.0, -1.0, 1.0, -1.0, -0.25, 1.0)
        colours = struct.pack("<6f", -1.0, -1.0, 1.0, -1.0, -1.0, 1.0)
        document["resources"].append(
            {"id": "colours", "blob": "blobs/colours.bin", "bytes": 0,
             "sha256": ""})
        self.set_resources(directory, document, {
            "vertex-buffer": positions,
            "colours": colours,
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 Position;\n"
                b"attribute vec2 Colour;\n"
                b"varying vec2 v_position;\n"
                b"varying vec2 v_colour;\n"
                b"void main() { v_position = Position; v_colour = Colour; "
                b"gl_Position = vec4(Position, -0.5, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"varying vec2 v_colour;\n"
                b"varying vec2 v_position;\n"
                b"void main() { gl_FragColor = vec4(step(0.0, v_colour.x), "
                b"step(0.0, v_colour.y), step(0.0, v_position.x), 1.0); }\n")})
        document["attributes"] = [
            self.attribute("Position", 0, "vertex-buffer", 2),
            self.attribute("Colour", 3, "colours", 2)]
        document["draw"] = {"mode": 4, "first": 0, "count": 3,
                            "indexed": False, "base_vertex": 0,
                            "instance_count": 1}
        support.write_workload(directory, document)
        program = support.translate(self, directory)
        seed = bytes((0, 0, 0, 0))
        green = bytes((0, 255, 0, 255))
        black = bytes((0, 0, 0, 255))
        blue = bytes((0, 0, 255, 255))
        magenta = bytes((255, 0, 255, 255))
        expected = (seed + green + seed + seed + seed + green + seed + seed
                    + seed + black + blue + seed
                    + black + black + magenta + magenta)
        metal = self.assert_gl_metal_pixels(directory, program, expected)

        # The same executable consumes an interleaved layout of the same two
        # captured attributes; only the buffer views change.
        interleaved = b"".join(
            struct.pack("<4f", *struct.unpack_from("<2f", positions, offset * 8),
                        *struct.unpack_from("<2f", colours, offset * 8))
            for offset in range(3))
        document["resources"] = [
            record for record in document["resources"] if record["id"] != "colours"]
        for attribute in document["attributes"]:
            attribute["buffer"] = "vertex-buffer"
            attribute["stride"] = 16
            attribute["offset"] = 0 if attribute["name"] == "Position" else 8
        self.set_resources(directory, document, {"vertex-buffer": interleaved})
        support.write_workload(directory, document)
        self.assertEqual(self.execute("metal", directory, program), metal)

    def test_translated_sampled_texture(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        texels = bytes([255, 0, 0, 255, 0, 255, 0, 192,
                        0, 0, 255, 128, 255, 255, 0, 64])
        positions = struct.pack(
            "<12f", -1.0, -1.0, 1.0, -1.0, -1.0, 1.0,
            -1.0, 1.0, 1.0, -1.0, 1.0, 1.0)
        document["resources"].append(
            {"id": "sampled", "blob": "blobs/sampled.rgba", "bytes": 0,
             "sha256": ""})
        document["attributes"] = [self.attribute("in_POSITION", 0,
                                                 "vertex-buffer", 2)]
        document["draw"]["count"] = 6
        self.set_resources(directory, document, {
            "vertex-buffer": positions,
            "sampled": texels,
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 in_POSITION;\n"
                b"varying vec2 v_uv;\n"
                b"void main() { v_uv = in_POSITION * 0.5 + 0.5; "
                b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"uniform sampler2D MapSampler;\n"
                b"varying vec2 v_uv;\n"
                b"void main() { gl_FragColor = texture2D(MapSampler, v_uv); }\n")})
        document["textures"] = [{"id": "image", "target": 3553, "base_level": 0, "max_level": 1000,
            "levels": [{"level": 0, "width": 2, "height": 2,
                        "internal_format": 32856, "layout": "RGBA8",
                        "compressed": False, "row_stride": 8, "data": "sampled"}]}]
        sampler = {"min_filter": 9728, "mag_filter": 9728, "wrap_s": 33071, "wrap_t": 33071,
                   "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0, "max_lod": 1000.0,
                                  "lod_bias": 0.0, "compare_mode": 0, "compare_func": 515,
                                  "anisotropy": 1.0}}
        document["texture_bindings"] = [{"unit": 3, "texture": "image", "sampler": sampler}]
        document["samplers"] = [{"name": "MapSampler", "unit": 3}]
        support.write_workload(directory, document)
        program = support.translate(self, directory)
        red, green, blue, yellow = (
            texels[index:index + 4] for index in range(0, len(texels), 4))
        # canonical_pixels is top-left: the top half samples the uploaded
        # second row, the bottom half the first row.
        expected = blue * 2 + yellow * 2
        expected += expected
        expected += red * 2 + green * 2
        expected += red * 2 + green * 2
        self.assert_gl_metal_pixels(directory, program, expected)

        # The reflected texture interface is part of executable admission.
        unsupported_texture = (
            b"#include <metal_stdlib>\nusing namespace metal;\n"
            b"struct fin { float2 uv [[user(locn0)]]; };\n"
            b"fragment float4 fragment_main(fin in [[stage_in]],\n"
            b"    texture2d<uint> tex [[texture(3)]], sampler s [[sampler(3)]]) {\n"
            b"    return float4(tex.sample(s, in.uv).x);\n}\n")
        support.assert_refusal(
            self, "metal", directory,
            self.mutate(program, self.stage_mutation("fragment",
                                            lambda body: unsupported_texture)),
            "unsupported", "texture interface")

        # A translated sampled texture cannot use unobserved sampler state.
        sampler.pop("gl_sampler")
        support.write_workload(directory, document)
        support.assert_refusal(self, "metal", directory, program,
                               "unsupported", "captured gl sampler")

    def test_seed_layout_and_origin_conversion(self):
        support.host(self, "metal")
        width = height = 4
        canonical = bytes(
            value
            for y in range(height)
            for x in range(width)
            for value in ((x * 60 + 10) % 256, (y * 60 + 20) % 256,
                          (x * 20 + y * 30) % 256, (x * 40 + y * 15 + 7) % 256))
        expected = bytearray(canonical)
        for y in (height - 2, height - 1):
            for x in (0, 1):
                offset = (y * width + x) * 4
                expected[offset:offset + 4] = bytes([0, 255, 255, 255])

        def encode(layout: str, origin: str) -> bytes:
            body = bytearray()
            rows = range(height) if origin == "top_left" \
                else range(height - 1, -1, -1)
            for row in rows:
                body += canonical[row * width * 4:(row + 1) * width * 4]
            if layout == "BGRA8":
                for index in range(0, len(body), 4):
                    body[index], body[index + 2] = body[index + 2], body[index]
            return bytes(body)

        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["state"]["scissor"] = {"enabled": True, "box": [0, 0, 2, 2]}
        support.write_workload(directory, document)
        program = support.translate(self, directory)
        for layout in ("BGRA8", "RGBA8"):
            for origin in ("lower_left", "top_left"):
                with self.subTest(layout=layout, origin=origin):
                    document["target"]["initial_color"] = {
                        "blob": "pre-color", "layout": layout,
                        "origin": origin}
                    self.set_resources(directory, document,
                                       {"pre-color": encode(layout, origin)})
                    support.write_workload(directory, document)
                    actual = self.execute("metal", directory, program)
                    pixels = canonical_pixels(
                        actual, width=width, height=height, layout="BGRA8",
                        origin="top_left")
                    self.assertEqual(pixels.tobytes(), bytes(expected))

    def test_program_artifact_admission(self):
        support.host(self, "metal")
        directory, _ = support.copy("tiny-gl", support.scratch(self))
        program = support.translate(self, directory)

        explicit_buffer_vertex = b"""#include <metal_stdlib>
using namespace metal;
struct vin { float2 position [[attribute(0)]]; float3 tint [[attribute(1)]]; };
struct vout { float3 tint [[user(locn0)]]; float4 position [[position]]; };
vertex vout vertex_main(vin in [[stage_in]],
                        constant float4 &extra [[buffer(0)]]) {
    vout out;
    out.tint = in.tint;
    out.position = float4(in.position, 0.0, 1.0) + extra * 1e-30;
    out.position.z = (out.position.z + out.position.w) * 0.5;
    return out;
}
"""
        def symlink_stage(directory, document):
            source = directory / document["stages"]["vertex"]["source"]
            target = source.with_suffix(".original")
            source.rename(target)
            source.symlink_to(target.name)

        cases = {
            "symlinked generated source": (symlink_stage, "invalid_input", "regular non-symlink"),
            "tampered generated source": (
                self.stage_mutation("fragment",
                                    lambda body: body + b"\n// altered\n",
                                    refresh=False), "invalid_input", "digest"),
            "different named linkage": (
                lambda _, document: document.update(attributes={
                    "in_POSITION": {"location": 1, "components": 2},
                    "in_TINT": {"location": 0, "components": 3}}),
                "invalid_input", "linkage"),
            "fractional attribute location": (
                lambda _, document: document["attributes"][
                    "in_POSITION"].update(location=0.5),
                "invalid_input", "linkage"),
            "translated constant block": (
                lambda _, document: document.update(
                    constants={"binding": 1, "consumed_bytes": 4}),
                "invalid_input", "constant block"),
            "invalid entry-point type": (
                lambda _, document: document["stages"]["vertex"].update(
                    entry_point=3),
                "invalid_input", "entry point"),
            "explicit buffer at prepared vertex index": (
                self.stage_mutation("vertex", lambda _: explicit_buffer_vertex),
                "unsupported", "explicit buffer argument"),
        }
        for name, (mutation, status, reason) in cases.items():
            with self.subTest(case=name):
                support.assert_refusal(
                    self, "metal", directory,
                    self.mutate(program, mutation), status, reason)

        # Reconstructed-only scientific exceptions and unobserved state do not
        # extend to translated programs.
        for name, mutate, reason in (
                ("culling", lambda document: document["state"].__setitem__(
                    "cull", {"enabled": True, "effect_unobserved": True}),
                 "culling"),
                ("missing gl state", lambda document: document["state"].pop(
                    "gl_state"), "captured gl render state")):
            with self.subTest(case=name):
                support.refused(self, "tiny-gl", "metal", mutate, "unsupported",
                                reason, program=program)

        malformed = support.scratch(self) / "program.json"
        malformed.write_text("{")
        support.assert_refusal(self, "metal", directory, malformed,
                               "invalid_input", "json")

    def test_srgb_conversion_state(self):
        support.host(self, "gl")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        grey = struct.pack("<4f", 0.5, 0.5, 0.5, 1.0)
        support.add_resource(directory, document, "u-grey", grey)
        support.as_ordered(document)
        document["programs"][0].update(vertex={"source": "shader-fill-vertex"},
                                       fragment={"source": "shader-fill-fragment"})
        support.add_resource(directory, document, "shader-fill-vertex", FILL_VERTEX)
        support.add_resource(directory, document, "shader-fill-fragment",
                             FILL_FRAGMENT)
        target = document["targets"][0]
        target.update(internal_format=0x8C43, srgb=True, initialization="clear",
                      clear_color=[0.5, 0.5, 0.5, 1.0], initial_color=None)
        target.pop("initial_color", None)
        attribute = {"location": 0, "name": "in_POSITION", "enabled": True,
                     "components": 2, "gl_type": 5126, "normalized": False,
                     "integer": False, "stride": 20, "offset": 0, "divisor": 0,
                     "buffer": "vertex-buffer"}
        base = document["operations"][0]
        base.update(attributes=[attribute], uniforms=[
            {"name": "u_Color", "type": "float", "components": 4,
             "elements": 1, "buffer": "u-grey"}])
        def state_with(srgb, box):
            value = json.loads(json.dumps(base["state"]))
            value["gl_state"]["framebuffer_srgb"] = srgb
            value["scissor"] = {"enabled": True, "box": box}
            return value

        clear_state = state_with(True, [0, 0, 2, 4])
        draw_plain = state_with(False, [2, 0, 2, 2])
        draw_linear = state_with(True, [2, 2, 2, 2])
        draw = {"mode": 4, "first": 0, "count": 6, "indexed": False,
                "base_vertex": 0, "instance_count": 1}
        document["operations"] = [
            {"kind": "clear", "target": "t", "mask": 16384,
             "color": [0.5, 0.5, 0.5, 1.0], "depth": 1.0, "stencil": 0,
             "state": clear_state},
            dict(base, state=draw_plain, draw=dict(draw)),
            dict(base, state=draw_linear, draw=dict(draw))]
        support.write_workload(directory, document)
        out = support.scratch(self)
        report = replay("gl", directory, out)
        self.assertTrue(report["ok"], report)
        raw = bytes([128, 128, 128, 255])
        encoded = bytes([188, 188, 188, 255])
        expected = (encoded * 2 + raw * 2) * 2 + encoded * 8
        self.assertEqual((out / "result.bgra").read_bytes(), expected)

    def test_indexed_geometry_executes_and_is_observed(self):
        support.host(self, "gl")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        seed = bytes([0, 0, 0, 255]) * 16
        # One pixel-aligned quad over pixel (0,0); its own triangles are
        # (0,1,2) and (1,3,2). The prefix index names vertex 3, so an
        # implementation that ignores the byte offset draws a different shape.
        vertices = b"".join(struct.pack("<5f", *vertex) for vertex in [
            (-1.0, -1.0, 0.0, 1.0, 0.0),
            (-0.5, -1.0, 0.0, 1.0, 0.0),
            (-1.0, -0.5, 0.0, 1.0, 0.0),
            (-0.5, -0.5, 0.0, 1.0, 0.0),
        ])
        indices = struct.pack("<8H", 3, 0, 0, 1, 2, 1, 3, 2)
        self.set_resources(directory, document,
                           {"pre-color": seed, "vertex-buffer": vertices})
        support.add_resource(directory, document, "indices", indices)
        document["draw"] = {"mode": 4, "first": 0, "count": 6, "indexed": True,
                            "index_type": 5123, "index_buffer": "indices",
                            "index_offset": 4, "base_vertex": 0,
                            "instance_count": 1}
        support.write_workload(directory, document)

        tinted = bytes([255, 255, 0, 255])
        black = bytes([0, 0, 0, 255])
        expected = tinted + black * 3 + black * 12
        out = support.scratch(self)
        report = replay("gl", directory, out)
        self.assertTrue(report["ok"], report)
        self.assertEqual((out / "result.bgra").read_bytes(), expected)
        rows = [json.loads(line) for line in report["stdout"].splitlines()
                if line.strip()]
        post = [row for row in rows if row["phase"] == "post"]
        self.assertEqual(len(post), 1, rows)
        draw = post[0]["rendering"]["draw"]
        self.assertEqual(
            {key: draw[key] for key in ("indexed", "index_type", "index_offset",
                                        "base_vertex", "count")},
            {"indexed": True, "index_type": 5123, "index_offset": 4,
             "base_vertex": 0, "count": 6})
        buffers = {record["id"]: record
                   for record in post[0]["rendering"]["resources"]}
        self.assertIn("buffer-1", buffers)
        self.assertEqual(buffers["buffer-1"]["sha256"], sha256_bytes(indices))


    def test_ordered_rendering_preserves_resources_and_ordering(self):
        support.host(self, "gl")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        state = document["state"]

        def draw_state(scissor=None):
            value = json.loads(json.dumps(state))
            if scissor is not None:
                value["scissor"] = {"enabled": True, "box": scissor}
            return value

        fill_vertex, fill_fragment = FILL_VERTEX, FILL_FRAGMENT
        sample_vertex, sample_fragment = SAMPLE_VERTEX, SAMPLE_FRAGMENT

        seed = bytes([32, 32, 32, 255]) * 16

        def quad_at(origin):
            x = origin
            corners = [(x, -1.0), (x + 0.5, -1.0), (x, -0.5), (x + 0.5, -0.5)]
            ordered = [corners[index] for index in (0, 1, 2, 1, 3, 2)]
            return b"".join(struct.pack("<5f", px, py, 0.0, 1.0, 0.0)
                            for px, py in ordered)

        triangle = quad_at(-1.0)
        shifted = quad_at(-0.5)
        shifted_again = quad_at(0.0)
        quad = b"".join(struct.pack("<2f", *vertex) for vertex in [
            (-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0),
            (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0)])
        colours = {
            "u-red": struct.pack("<4f", 1.0, 0.0, 0.0, 1.0),
            "u-green": struct.pack("<4f", 0.0, 1.0, 0.0, 1.0),
            "u-blue": struct.pack("<4f", 0.0, 0.0, 1.0, 1.0),
        }
        self.set_resources(directory, document, {"pre-color": seed})
        support.add_resource(directory, document, "vertices", triangle)
        support.add_resource(directory, document, "quad", quad)
        support.add_resource(directory, document, "shader-fill-vertex", fill_vertex)
        support.add_resource(directory, document, "shader-fill-fragment", fill_fragment)
        support.add_resource(directory, document, "shader-sample-vertex", sample_vertex)
        support.add_resource(directory, document, "shader-sample-fragment", sample_fragment)
        for identity, body in colours.items():
            support.add_resource(directory, document, identity, body)

        attribute = {"location": 0, "name": "in_POSITION", "enabled": True,
                     "components": 2, "gl_type": 5126, "normalized": False,
                     "integer": False, "stride": 20, "offset": 0, "divisor": 0,
                     "buffer": "vertices"}
        quad_attribute = dict(attribute, stride=8, buffer="quad")
        sampler = {"min_filter": 9728, "mag_filter": 9728,
                   "wrap_s": 33071, "wrap_t": 33071,
                   "gl_sampler": {"wrap_r": 33071, "min_lod": -1000.0,
                                  "max_lod": 1000.0, "lod_bias": 0.0,
                                  "compare_mode": 0, "compare_func": 515,
                                  "anisotropy": 1.0}}

        def fill(colour, color_mask=None):
            state = draw_state()
            if color_mask is not None:
                state["color_mask"] = color_mask
            return {"kind": "draw", "target": "scene", "program": "fill",
                    "state": state,
                    "draw": {"mode": 4, "first": 0, "count": 6, "indexed": False,
                             "base_vertex": 0, "instance_count": 1},
                    "attributes": [attribute],
                    "uniforms": [{"name": "u_Color", "type": "float",
                                  "components": 4, "elements": 1,
                                  "buffer": colour}]}

        def sample():
            return {"kind": "draw", "target": "output", "program": "sample",
                    "state": draw_state(),
                    "draw": {"mode": 4, "first": 0, "count": 6, "indexed": False,
                             "base_vertex": 0, "instance_count": 1},
                    "attributes": [quad_attribute],
                    "texture_bindings": [{"unit": 0, "texture": "surface",
                                          "sampler": sampler}],
                    "samplers": [{"name": "MapSampler", "unit": 0}]}

        document["programs"] = [
            {"id": "fill", "vertex": {"source": "shader-fill-vertex"},
             "fragment": {"source": "shader-fill-fragment"}},
            {"id": "sample", "vertex": {"source": "shader-sample-vertex"},
             "fragment": {"source": "shader-sample-fragment"}}]
        document["targets"] = [
            {"id": "scene", "width": 4, "height": 4, "internal_format": 32856,
             "samples": 1, "srgb": False, "depth_bits": 0, "stencil_bits": 0,
             "color_bits": [8, 8, 8, 8], "initialization": "seed",
             "initial_color": {"blob": "pre-color", "layout": "BGRA8",
                               "origin": "lower_left"},
             "color_texture": "surface"},
            {"id": "output", "width": 4, "height": 4, "internal_format": 32856,
             "samples": 1, "srgb": False, "depth_bits": 0, "stencil_bits": 0,
             "color_bits": [8, 8, 8, 8], "initialization": "clear",
             "clear_color": [0, 0, 0, 1]}]
        document["textures"] = [{"id": "surface", "target": 3553,
                                 "base_level": 0, "max_level": 0, "levels": []}]
        document["operations"] = [
            {"kind": "clear", "target": "scene", "mask": 16384,
             "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
             "state": draw_state()},
            # Restrictive write masks must not leak into the later clear.
            fill("u-red", color_mask=[0, 0, 0, 0]),
            {"kind": "clear", "target": "scene", "mask": 16384,
             "color": [0, 0, 1, 1], "depth": 1.0, "stencil": 0,
             "state": draw_state(scissor=[0, 0, 1, 2])},
            fill("u-red"),
            {"kind": "buffer_update", "buffer": "vertices", "offset": 0,
             "data": "shifted"},
            fill("u-green"),
            sample(),
            {"kind": "buffer_update", "buffer": "vertices", "offset": 0,
             "data": "shifted-again"},
            fill("u-blue"),
            sample()]
        document["output"] = "output"
        for key in ("target", "program", "draw", "attributes", "uniforms",
                    "samplers", "texture_bindings", "state"):
            document.pop(key, None)
        support.add_resource(directory, document, "shifted", shifted)
        support.add_resource(directory, document, "shifted-again", shifted_again)
        support.write_workload(directory, document)

        black = bytes([0, 0, 0, 255])
        red = bytes([0, 0, 255, 255])
        green = bytes([0, 255, 0, 255])
        blue = bytes([255, 0, 0, 255])
        final = (red + green + blue + black
                 + blue + black + black + black
                 + black * 8)
        intermediate = (red + green + black + black
                        + blue + black + black + black
                        + black * 8)
        out = support.scratch(self)
        report = replay("gl", directory, out)
        self.assertTrue(report["ok"], report)
        self.assertEqual((out / "result.bgra").read_bytes(), final)
        rows = [json.loads(line) for line in report["stdout"].splitlines()
                if line.strip()]
        self.assertEqual(sorted({row["transition"] for row in rows}),
                         [0, 1, 2, 3, 4, 5])
        self.assertEqual((out / "observed-3-post.bgra").read_bytes(), intermediate)
        self.assertEqual((out / "observed-5-post.bgra").read_bytes(), final)
        # Process-local resource identity is continuous across the same target's
        # draw boundaries and distinct from the other target's.
        names = {row["transition"]: row["continuity"]["attachment_name"]
                 for row in rows if row["phase"] == "post"}
        self.assertEqual(len({names[t] for t in (0, 1, 2, 4)}), 1)
        self.assertEqual(len({names[t] for t in (3, 5)}), 1)
        self.assertNotEqual(names[0], names[3])
        native = {row["transition"]: row["native"] for row in rows
                  if row["phase"] == "post"}
        # The vertex buffer is one native object across every scene draw and
        # the buffer update; the sampled texture is the scene attachment.
        self.assertEqual(len({native[t]["buffers"][0] for t in (0, 1, 2, 4)}), 1)
        scene_attachment = names[0]
        self.assertIn(scene_attachment, native[3]["textures"])
        self.assertIn(scene_attachment, native[5]["textures"])
        # Repeated execution of the same admitted input is identical.
        repeated = support.scratch(self)
        self.assertTrue(replay("gl", directory, repeated)["ok"])
        self.assertEqual((repeated / "result.bgra").read_bytes(), final)

    def test_texture_formats_levels_and_sampler_state(self):
        support.host(self, "gl")
        def bgra(rgba):
            return bytes([rgba[2], rgba[1], rgba[0], rgba[3]])

        red = bytes([255, 0, 0, 255])
        green = bytes([0, 255, 0, 255])
        blue = bytes([0, 0, 255, 255])
        yellow = bytes([255, 255, 0, 255])
        expected_blocks = (bgra(red) * 2 + bgra(green) * 2) * 2 \
            + (bgra(blue) * 2 + bgra(yellow) * 2) * 2
        nearest = {"min_filter": 9728, "mag_filter": 9728,
                   "wrap_s": 33071, "wrap_t": 33071,
                   "gl_sampler": {"wrap_r": 33071, "min_lod": -1000.0,
                                  "max_lod": 1000.0, "lod_bias": 0.0,
                                  "compare_mode": 0, "compare_func": 515,
                                  "anisotropy": 1.0}}

        def upload_order(rgba, layout):
            body = bytearray()
            for index in range(0, len(rgba), 4):
                pixel = rgba[index:index + 4]
                body += pixel if layout == "RGBA8" else bytes(
                    [pixel[2], pixel[1], pixel[0], pixel[3]])
            return bytes(body)

        pattern = red + green + blue + yellow
        blocks = (red * 2 + green * 2) * 2 + (blue * 2 + yellow * 2) * 2
        half_floats = b"".join(struct.pack("<4e", *values) for values in
                               [(1, 0, 0, 1), (0, 1, 0, 1),
                                (0, 0, 1, 1), (1, 1, 0, 1)])
        # BC3/DXT5 block: alpha half first, then the colour half. Opaque red.
        bc3 = bytes.fromhex("ff00000000000000 00f8e00700000000")
        # Alpha indices alternate between the two endpoints (255, 0, 255, ...).
        bc3_alpha = bytes.fromhex("ff00 088220088220 00f8e00700000000")
        cases = {
            "RGBA8 rows": ([{"level": 0, "width": 2, "height": 2,
                             "internal_format": 0x8058, "layout": "RGBA8",
                             "compressed": False, "row_stride": 8,
                             "data": upload_order(pattern, "RGBA8")}],
                           expected_blocks),
            "BGRA8 upload order": ([{"level": 0, "width": 2, "height": 2,
                                     "internal_format": 0x8058,
                                     "layout": "BGRA8", "compressed": False,
                                     "row_stride": 8,
                                     "data": upload_order(pattern, "BGRA8")}],
                                   expected_blocks),
            "BC3 alpha indices": ([{"level": 0, "width": 4, "height": 4,
                                    "internal_format": 0x83F3,
                                    "layout": "RGBA8", "compressed": True,
                                    "row_stride": 16, "data": bc3_alpha}],
                                  b"".join(bytes([0, 0, 255, 255 if i % 2 == 0 else 0])
                                           for i in range(16))),
            "RGBA16F": ([{"level": 0, "width": 2, "height": 2,
                          "internal_format": 0x881A, "layout": "RGBA16F",
                          "compressed": False, "row_stride": 16,
                          "data": half_floats}], expected_blocks),
        }
        for name, (levels, expected) in cases.items():
            with self.subTest(case=name):
                directory, document, identities = self.sampled_workload(
                    nearest, [level["data"] for level in levels])
                for level, identity in zip(levels, identities):
                    level["data"] = identity
                document["textures"] = [{"id": "image", "target": 3553,
                                         "base_level": 0,
                                         "max_level": levels[-1]["level"],
                                         "levels": levels}]
                support.write_workload(directory, document)
                out = support.scratch(self)
                report = replay("gl", directory, out)
                self.assertTrue(report["ok"], report)
                self.assertEqual((out / "result.bgra").read_bytes(), expected, name)
                if name == "RGBA16F":
                    rows = [json.loads(line) for line in report["stdout"].splitlines()
                            if line.strip()]
                    post = [row for row in rows if row["phase"] == "post"][0]
                    rendering = post["rendering"]
                    level = rendering["textures"][0]["levels"][0]
                    self.assertEqual(level["internal_format"], 0x881A)
                    self.assertEqual(level["layout"], "RGBA16F")
                    self.assertEqual(level["row_stride"], 16)
                    record = next(item for item in rendering["resources"]
                                  if item["id"] == level["data"])
                    self.assertEqual(record["bytes"], 32)
                    self.assertEqual(record["sha256"], sha256_bytes(half_floats))

        # One ordered fixture: base level 2, maximum 3, two draws with
        # different sampling state. The first samples the red 8x8 base image
        # without mipmapping; the second samples the green 4x4 mip image.
        red8 = red * 64
        green4 = green * 16
        mipmapped = dict(nearest, min_filter=0x2700)
        directory, document, identities = self.sampled_workload(
            nearest, [red8, green4])
        levels = [
            {"level": 2, "width": 8, "height": 8, "internal_format": 0x8058,
             "layout": "RGBA8", "compressed": False, "row_stride": 32,
             "data": identities[0]},
            {"level": 3, "width": 4, "height": 4, "internal_format": 0x8058,
             "layout": "RGBA8", "compressed": False, "row_stride": 16,
             "data": identities[1]}]
        support.as_ordered(document, target="output", program="sample")
        document["targets"][0].update(width=4, height=4, depth_bits=0,
                                      stencil_bits=0, initialization="clear",
                                      clear_color=[0, 0, 0, 1])
        document["targets"][0].pop("initial_color", None)
        document["textures"] = [{"id": "image", "target": 3553,
                                 "base_level": 2, "max_level": 3,
                                 "levels": levels}]

        def sample_draw(sampler, box):
            state = json.loads(json.dumps(document["operations"][0]["state"]))
            state["scissor"] = {"enabled": True, "box": box}
            return dict(document["operations"][0], state=state,
                        texture_bindings=[{"unit": 0, "texture": "image",
                                           "sampler": sampler}],
                        samplers=[{"name": "MapSampler", "unit": 0}])

        document["operations"] = [
            sample_draw(nearest, [0, 0, 2, 4]),
            sample_draw(mipmapped, [2, 0, 2, 4])]
        support.write_workload(directory, document)
        out = support.scratch(self)
        report = replay("gl", directory, out)
        self.assertTrue(report["ok"], report)
        self.assertEqual((out / "result.bgra").read_bytes(),
                         (bgra(red) * 2 + bgra(green) * 2) * 4)
        rows = {row["transition"]: row for row in
                (json.loads(line) for line in report["stdout"].splitlines()
                 if line.strip()) if row["phase"] == "post"}
        # The sampled resource is one native texture across both draws and its
        # observed levels are the absolute 2 and 3 with the supplied payloads.
        self.assertEqual(rows[0]["native"]["textures"],
                         rows[1]["native"]["textures"])
        observed = rows[0]["rendering"]["textures"][0]["levels"]
        self.assertEqual([level["level"] for level in observed], [2, 3])
        resources = {item["id"]: item
                     for item in rows[0]["rendering"]["resources"]}
        self.assertEqual(resources[observed[0]["data"]]["bytes"], 256)
        self.assertEqual(resources[observed[0]["data"]]["sha256"],
                         sha256_bytes(red8))
        self.assertEqual(resources[observed[1]["data"]]["bytes"], 64)
        self.assertEqual(resources[observed[1]["data"]]["sha256"],
                         sha256_bytes(green4))

        def refused(mutate, fragment):
            case_dir, case_doc, case_ids = self.sampled_workload(
                mipmapped, [red8, green4])
            support.as_ordered(case_doc, target="output", program="sample")
            case_doc["targets"][0].update(width=4, height=4, depth_bits=0,
                                          stencil_bits=0,
                                          initialization="clear",
                                          clear_color=[0, 0, 0, 1])
            case_doc["targets"][0].pop("initial_color", None)
            records = json.loads(json.dumps(levels))
            records[0]["data"] = case_ids[0]
            records[1]["data"] = case_ids[1]
            case_doc["textures"] = [{"id": "image", "target": 3553,
                                     "base_level": 2, "max_level": 3,
                                     "levels": records}]
            case_doc["operations"] = [
                dict(case_doc["operations"][0],
                     texture_bindings=[{"unit": 0, "texture": "image",
                                        "sampler": mipmapped}],
                     samplers=[{"name": "MapSampler", "unit": 0}])]
            mutate(case_doc)
            support.write_workload(case_dir, case_doc)
            support.assert_refusal(self, "gl", case_dir, None, "unsupported",
                                   fragment)

        refused(lambda d: d["textures"][0]["levels"].pop(0), "base level")
        refused(lambda d: d["textures"][0]["levels"].pop(), "mip level")
        refused(lambda d: d["textures"][0]["levels"][1].__setitem__(
            "internal_format", 0x8C43), "format")

    def sampled_workload(self, sampler, level_payloads=None):
        """One 4x4 target, a full-screen quad and a 2D sampled texture."""
        directory, document = support.copy("tiny-gl", support.scratch(self))
        quad = b"".join(struct.pack("<2f", *vertex) for vertex in [
            (-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0),
            (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0)])
        vertex, fragment = SAMPLE_VERTEX, SAMPLE_FRAGMENT
        support.add_resource(directory, document, "quad", quad)
        support.add_resource(directory, document, "shader-sample-vertex", vertex)
        support.add_resource(directory, document, "shader-sample-fragment", fragment)
        identifiers = []
        for index, body in enumerate(level_payloads or []):
            support.add_resource(directory, document, f"level-{index}", body)
            identifiers.append(f"level-{index}")
        attribute = {"location": 0, "name": "in_POSITION", "enabled": True,
                     "components": 2, "gl_type": 5126, "normalized": False,
                     "integer": False, "stride": 8, "offset": 0, "divisor": 0,
                     "buffer": "quad"}
        document["attributes"] = [attribute]
        document["program"] = {"vertex": {"source": "shader-sample-vertex"},
                               "fragment": {"source": "shader-sample-fragment"}}
        document["draw"] = {"mode": 4, "first": 0, "count": 6, "indexed": False,
                            "base_vertex": 0, "instance_count": 1}
        document["textures"] = []
        document["texture_bindings"] = [{"unit": 0, "texture": "image",
                                          "sampler": sampler}]
        document["samplers"] = [{"name": "MapSampler", "unit": 0}]
        return directory, document, identifiers

    def assert_gl_metal_pixels(self, directory, program, expected):
        for backend, origin in [("gl", "lower_left"), ("metal", "top_left")]:
            result = self.execute(backend, directory, program if backend == "metal" else None)
            pixels = canonical_pixels(result, width=4, height=4, layout="BGRA8", origin=origin)
            self.assertEqual(pixels.tobytes(), expected, backend)
        return result

    def attribute(self, name: str, location: int, buffer: str,
                  components: int) -> dict:
        return {"location": location, "name": name, "enabled": True,
                "components": components, "gl_type": 5126,
                "normalized": False, "integer": False,
                "stride": 8, "offset": 0, "divisor": 0, "buffer": buffer}

    def execute(self, backend: str, directory: Path,
                program: Path | None = None) -> bytes:
        out = support.scratch(self)
        report = replay(backend, directory, out, program=program)
        self.assertTrue(report["ok"], report)
        return (out / "result.bgra").read_bytes()

    def set_resources(self, directory: Path, document: dict,
                      updates: dict[str, bytes]) -> None:
        for identity, body in updates.items():
            record = next(record for record in document["resources"]
                          if record["id"] == identity)
            (directory / record["blob"]).write_bytes(body)
            record["bytes"] = len(body)
            record["sha256"] = sha256_bytes(body)

    def stage_mutation(self, stage: str, transform, refresh=True):
        """Mutate one generated stage and optionally refresh its recorded digest."""
        def mutation(directory, document):
            path = directory / document["stages"][stage]["source"]
            body = transform(path.read_bytes())
            path.write_bytes(body)
            if refresh:
                document["stages"][stage]["msl_sha256"] = sha256_bytes(body)
        return mutation

    def mutate(self, program: Path, mutation) -> Path:
        """Copy an artifact and apply one manifest/source mutation."""
        directory = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, directory)
        document = json.loads((directory / "program.json").read_text())
        mutation(directory, document)
        (directory / "program.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n")
        return directory / "program.json"
