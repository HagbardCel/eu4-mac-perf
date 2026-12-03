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
from tools.compare import canonical_pixels, compare_pixels
from tools.evidence import root, sha256_bytes, sha256_file, workload_record
from tools.replay import replay


def image_rows(*rows: list[tuple[int, ...]], repeat: int = 1) -> bytes:
    """Repeat each pixel horizontally and each generated row vertically."""
    return b"".join(
        b"".join(bytes(pixel) * repeat for pixel in row) * 2 for row in rows)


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
                 "elements": 7, "buffer": "constants"}), "uniform bindings"),
            "additional named sampler": (lambda d: d["samplers"].append(
                {"name": "ExtraSampler", "unit": 0}), "sampler bindings"),
            "incorrect sampler name": (lambda d: d["samplers"][0].__setitem__(
                "name", "OtherSampler"), "not consumed"),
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
        texels = bytes([255, 0, 0, 255, 0, 255, 0, 192,
                        0, 0, 255, 128, 255, 255, 0, 64])
        directory, document, sampler = self.sampled_quad(
            "in_POSITION", {"image": texels})
        document["texture_bindings"] = [
            {"unit": 3, "texture": "image", "sampler": dict(sampler)}]
        document["samplers"] = [{"name": "MapSampler", "unit": 3}]
        self.set_resources(directory, document, {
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
        support.write_workload(directory, document)
        program = support.translate(self, directory)
        red, green, blue, yellow = (
            texels[index:index + 4] for index in range(0, len(texels), 4))
        # canonical_pixels is top-left: the top half samples the uploaded
        # second row, the bottom half the first row.
        expected = image_rows([blue, yellow], [red, green], repeat=2)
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
        document["texture_bindings"][0]["sampler"].pop("gl_sampler")
        support.write_workload(directory, document)
        support.assert_refusal(self, "metal", directory, program,
                               "unsupported", "captured gl sampler")

    def test_translated_uniform_bindings_and_shared_samplers(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = self.binding_workload()
        program = support.translate(self, directory)
        artifact = json.loads(program.read_text())
        self.assertEqual(artifact["samplers"], [
            {"name": "First", "unit": 3}, {"name": "Second", "unit": 7}])
        self.assertEqual(artifact["uniforms"], {
            "binding": 30,
            "members": [
                {"name": "Alpha", "components": 1, "stages": 2, "offset": 0},
                {"name": "Tint", "components": 3, "stages": 3, "offset": 16},
                {"name": "UVScale", "components": 2, "stages": 1, "offset": 32},
                {"name": "Weights", "components": 4, "stages": 2, "offset": 48}]})

        expected = image_rows([(0, 32, 191, 96), (64, 64, 0, 0)],
                              [(64, 96, 0, 32), (0, 127, 0, 64)], repeat=2)
        self.assert_gl_metal_pixels(directory, program, expected)

        # The same executable rejects malformed metadata and a reflective
        # interface that no longer agrees with the admitted layout.
        member = lambda index, **update: (
            lambda _, d: d["uniforms"]["members"][index].update(update))
        mutations = {
            "shifted uniform offset": (member(1, offset=20), "invalid_input",
                                       "16-byte slot"),
            "duplicate uniform member": (member(1, name="Alpha"),
                                         "invalid_input", "duplicate uniform"),
            "zero uniform stage mask": (member(1, stages=0), "invalid_input",
                                        "stage mask"),
            "inconsistent reflected stage scope": (
                member(1, stages=2), "unsupported", "stage interface"),
            "uniform buffer index": (
                lambda _, d: d["uniforms"].update(binding=29),
                "invalid_input", "invalid uniform binding"),
            "uniform member count": (
                lambda _, d: d["uniforms"]["members"].append(
                    dict(d["uniforms"]["members"][0], name="Extra", offset=64)),
                "invalid_input", "uniform bindings"),
            "sampler unit without the workload": (
                lambda _, d: d["samplers"][1].update(unit=1),
                "invalid_input", "not consumed"),
            "different explicit buffer binding": (
                self.stage_mutation("vertex", lambda b: b.replace(
                    b"[[buffer(30)]]", b"[[buffer(29)]]")),
                "unsupported", "explicit buffer argument"),
            "different reflected uniform type": (
                self.stage_mutation("vertex", lambda b: b.replace(
                    b"float3 Tint;", b"float4 Tint;")),
                "unsupported", "admitted layout"),
            "unexpected reflected padding member": (
                self.stage_mutation("vertex", lambda b: b.replace(
                    b"char _m0_pad[16];", b"char _m0_pad[8];\n    float _mExtra_pad;")),
                "unsupported", "padding representation"),
            "unconsumed reflected sampler": (
                self.stage_mutation("fragment", lambda b: b.replace(
                    b"    float4 b = Second.sample(SecondSmplr, in.v_uv);\n",
                    b"").replace(b"b.y", b"a.y").replace(b"b.w", b"a.w")),
                "unsupported", "does not consume sampler"),
            "missing required vertex uniform block": (
                self.stage_mutation("vertex", lambda b: b.replace(
                    b", constant EU4UniformBlock& _16 [[buffer(30)]]", b"")
                    .replace(b"(in.Position * _16.UVScale)",
                             b"(in.Position * float2(0.5, 0.5))")
                    .replace(b"_16.Tint.x + (2.0 * _16.Tint.z)", b"1.0")),
                "unsupported", "required vertex uniform block"),
        }
        for name, (mutation, status, reason) in mutations.items():
            with self.subTest(case=name):
                support.assert_refusal(
                    self, "metal", directory, self.mutate(program, mutation),
                    status, reason)

        # Uniform values are prepared resources, not part of the executable:
        # changing Alpha alters only the alpha channel and needs no new
        # translation.
        self.set_resources(directory, document,
                           {"uniform-alpha": struct.pack("<f", 0.25)})
        support.write_workload(directory, document)
        varying = image_rows([(0, 32, 191, 48), (64, 64, 0, 0)],
                             [(64, 96, 0, 16), (0, 127, 0, 32)], repeat=2)
        self.assert_gl_metal_pixels(directory, program, varying)

        # Distinct per-unit sampling state and a vertex-stage uniform that
        # changes the sampled coordinates exercise preparation, not the
        # executable: unit 3 clamps while unit 7 repeats.
        self.set_resources(directory, document,
                           {"uniform-alpha": struct.pack("<f", 0.5),
                            "uniform-uvscale": struct.pack("<2f", 1.0, 0.5)})
        document["texture_bindings"][1]["sampler"] = dict(
            document["texture_bindings"][0]["sampler"], wrap_s=10497)
        support.write_workload(directory, document)
        wrapped = image_rows(
            [(0, 64, 191, 0), (0, 32, 191, 96),
             (64, 64, 0, 0), (64, 32, 0, 96)],
            [(64, 127, 0, 64), (64, 96, 0, 32),
             (0, 127, 0, 64), (0, 96, 0, 32)])
        self.assert_gl_metal_pixels(directory, program, wrapped)

        # Two units may reference one canonical texture identity. The executable
        # is unchanged; only resource preparation differs.
        self.set_resources(directory, document,
                           {"uniform-uvscale": struct.pack("<2f", 0.5, 0.5)})
        document["texture_bindings"][1]["sampler"] = \
            document["texture_bindings"][0]["sampler"]
        document["texture_bindings"][1]["texture"] = "image"
        document["textures"] = [texture for texture in document["textures"]
                                if texture["id"] == "image"]
        support.write_workload(directory, document)
        shared = image_rows([(0, 0, 191, 96), (64, 127, 0, 0)],
                            [(64, 0, 0, 32), (0, 127, 0, 64)], repeat=2)
        self.assert_gl_metal_pixels(directory, program, shared)

    def test_translated_stage_unused_uniform(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document, _sampler = self.sampled_quad("in_POSITION", {})
        for identity in ("uniform-alpha", "uniform-tint"):
            document["resources"].append(
                {"id": identity, "blob": f"blobs/{identity}.bin", "bytes": 0,
                 "sha256": ""})
        document["uniforms"] = [
            {"name": "Alpha", "type": "float", "components": 1, "elements": 1,
             "buffer": "uniform-alpha"},
            {"name": "Tint", "type": "float", "components": 3, "elements": 1,
             "buffer": "uniform-tint"}]
        self.set_resources(directory, document, {
            "uniform-alpha": struct.pack("<f", 1.0),
            "uniform-tint": struct.pack("<3f", 0.5, 0.0, 0.0),
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 in_POSITION;\n"
                b"uniform vec3 Tint;\n"
                b"varying vec2 v_uv;\n"
                b"void main() { v_uv = in_POSITION * 0.5 + 0.5; "
                b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"uniform float Alpha;\n"
                b"uniform vec3 Tint;\n"
                b"varying vec2 v_uv;\n"
                b"void main() { gl_FragColor = vec4(v_uv, Tint.x, Alpha); }\n")})
        support.write_workload(directory, document)
        program = support.translate(self, directory)
        self.assertEqual(json.loads(program.read_text())["uniforms"], {
            "binding": 30,
            "members": [{"name": "Alpha", "components": 1, "stages": 2,
                         "offset": 0},
                        {"name": "Tint", "components": 3, "stages": 2,
                         "offset": 16}]})
        self.assertNotIn("EU4UniformBlock",
                         (program.parent / "vertex.glsl").read_text())
        xs = (32, 96, 159, 223)
        ys = (223, 159, 96, 32)
        expected = b"".join(bytes((x, y, 128, 255)) for y in ys for x in xs)
        self.assert_gl_metal_pixels(directory, program, expected)

    def sampled_quad(self, attribute, images):
        """The shared full-screen quad and 2 x 2 sampled-image fixture.

        `images` maps a canonical texture identity to its 16 RGBA8 bytes. The
        caller supplies shaders, bindings, sampler state and ordinary uniforms.
        """
        directory, document = support.copy("tiny-gl", support.scratch(self))
        positions = struct.pack(
            "<12f", -1.0, -1.0, 1.0, -1.0, -1.0, 1.0,
            -1.0, 1.0, 1.0, -1.0, 1.0, 1.0)
        for identity in images:
            document["resources"].append(
                {"id": identity, "blob": f"blobs/{identity}.bin", "bytes": 0,
                 "sha256": ""})
        document["attributes"] = [self.attribute(attribute, 0, "vertex-buffer", 2)]
        document["draw"]["count"] = 6
        document["textures"] = [
            {"id": identity, "target": 3553, "base_level": 0, "max_level": 1000,
             "levels": [{"level": 0, "width": 2, "height": 2,
                         "internal_format": 32856, "layout": "RGBA8",
                         "compressed": False, "row_stride": 8,
                         "data": identity}]}
            for identity in images]
        sampler = {"min_filter": 9728, "mag_filter": 9728, "wrap_s": 33071,
                   "wrap_t": 33071,
                   "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0,
                                  "max_lod": 1000.0, "lod_bias": 0.0,
                                  "compare_mode": 0, "compare_func": 515,
                                  "anisotropy": 1.0}}
        self.set_resources(directory, document,
                           {"vertex-buffer": positions, **images})
        return directory, document, sampler

    def binding_workload(self):
        """The combined ordinary-uniform and multiple-sampler fixture."""
        directory, document, sampler = self.sampled_quad(
            "Position",
            {"image": bytes([255, 0, 0, 64, 0, 254, 0, 128,
                             0, 0, 255, 192, 255, 254, 0, 0]),
             "second": bytes([0, 192, 0, 64, 0, 254, 0, 128,
                              0, 64, 0, 192, 0, 128, 0, 0])})
        uniforms = {
            "uniform-alpha": struct.pack("<f", 0.5),
            "uniform-tint": struct.pack("<3f", 0.25, 1.0, 0.375),
            "uniform-uvscale": struct.pack("<2f", 0.5, 0.5),
            "uniform-weights": struct.pack("<4f", 0.25, 0.5, 0.75, 1.0)}
        for identity in uniforms:
            document["resources"].append(
                {"id": identity, "blob": f"blobs/{identity}.bin", "bytes": 0,
                 "sha256": ""})
        document["texture_bindings"] = [
            {"unit": 3, "texture": "image", "sampler": dict(sampler)},
            {"unit": 7, "texture": "second", "sampler": dict(sampler)}]
        document["samplers"] = [{"name": "First", "unit": 3},
                                {"name": "Second", "unit": 7}]
        document["uniforms"] = [
            {"name": "Alpha", "type": "float", "components": 1, "elements": 1,
             "buffer": "uniform-alpha"},
            {"name": "Tint", "type": "float", "components": 3, "elements": 1,
             "buffer": "uniform-tint"},
            {"name": "UVScale", "type": "float", "components": 2, "elements": 1,
             "buffer": "uniform-uvscale"},
            {"name": "Weights", "type": "float", "components": 4, "elements": 1,
             "buffer": "uniform-weights"}]
        self.set_resources(directory, document, {
            **uniforms,
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 Position;\n"
                b"uniform vec2 UVScale;\n"
                b"uniform vec3 Tint;\n"
                b"varying vec2 v_uv;\n"
                b"varying float v_gain;\n"
                b"void main() { v_uv = Position * UVScale + vec2(0.5); "
                b"v_gain = Tint.x + 2.0 * Tint.z; "
                b"gl_Position = vec4(Position, 0.0, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"uniform sampler2D First;\n"
                b"uniform sampler2D Second;\n"
                b"uniform vec3 Tint;\n"
                b"uniform float Alpha;\n"
                b"uniform vec4 Weights;\n"
                b"varying vec2 v_uv;\n"
                b"varying float v_gain;\n"
                b"void main() { vec4 a = texture2D(First, v_uv); "
                b"vec4 b = texture2D(Second, v_uv); "
                b"gl_FragColor = vec4(a.r * v_gain, b.g * Tint.y, a.b, "
                b"b.a * Alpha) * Weights; }\n")})
        support.write_workload(directory, document)
        return directory, document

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
