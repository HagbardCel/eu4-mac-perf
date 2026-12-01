"""Rendering behaviour around the retained qualification reference comparisons:
fixture execution, translated programs, sampled-texture sensitivity, backend
refusals, and the exact comparison contract.
"""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import unittest
from pathlib import Path

from tests import support
from tools.compare import canonical_pixels, compare_pixels
from tools.evidence import root, sha256_bytes, sha256_file
from tools.replay import replay


class RenderingTests(unittest.TestCase):
    def test_public_fixture_rendering_contract(self):
        support.host(self, "gl")
        direct = support.direct(self)
        fixture = support.REPO_ROOT / "tests/fixtures/tiny-gl"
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
            return post[0]

        serialized_dir = support.scratch(self)
        post = execute(fixture, serialized_dir)
        self.assertEqual((serialized_dir / "result.bgra").read_bytes(), expected)
        self.assertEqual(post["submitted"], 1)
        attributes = post["attributes"]
        self.assertEqual(set(attributes), {"in_POSITION", "in_TINT"})
        for record in attributes.values():
            self.assertEqual(record["sha256"], digest)
        # Interleaved attributes over one declared resource share one GL buffer.
        shared = {record["buffer"] for record in attributes.values()}
        self.assertEqual(len(shared), 1, attributes)
        self.assertNotEqual(shared.pop(), 0)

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
                      for record in distinct["attributes"].values()}
        self.assertEqual(len(identities), 2, distinct["attributes"])
        self.assertNotIn(0, identities)

        # Attachment storage format and framebuffer conversion are independent.
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["target"]["srgb"] = True
        document["target"]["internal_format"] = 0x8C43
        support.write_workload(directory, document)
        srgb = execute(directory, support.scratch(self))
        self.assertEqual(srgb["attachments"]["format"], 0x8C43)
        self.assertEqual(srgb["framebuffer_srgb"], 0)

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
        baseline_program = support.translate(self, baseline)
        gl_baseline = self.execute("gl", baseline)
        metal_baseline = self.execute("metal", baseline, baseline_program)
        expected_baseline = canonical_pixels(
            bytes([255, 255, 0, 255]) * 16, width=4, height=4,
            layout="BGRA8", origin="lower_left").tobytes()
        self.assertEqual(canonical_pixels(
            gl_baseline, width=4, height=4, layout="BGRA8",
            origin="lower_left").tobytes(), expected_baseline)
        self.assertEqual(canonical_pixels(
            metal_baseline, width=4, height=4, layout="BGRA8",
            origin="top_left").tobytes(), expected_baseline)

        # The changed source exercises a local identifier that collides with
        # the injected output name and a block comment between tokens.
        changed, document = support.copy("tiny-gl", support.scratch(self))
        self.set_resources(changed, document, {
            "shader-pixel": (
                b"#version 120\n"
                b"float/**/eu4_fragColor = 1.0;\n"
                b"void main() { gl_FragColor = "
                b"vec4(0.0, eu4_fragColor, 0.0, 0.5); }\n")})
        changed_program = support.translate(self, changed)
        gl_changed = self.execute("gl", changed)
        metal_changed = self.execute("metal", changed, changed_program)
        expected_changed = bytes([0, 255, 0, 128]) * 16
        self.assertEqual(canonical_pixels(
            gl_changed, width=4, height=4, layout="BGRA8",
            origin="lower_left").tobytes(), expected_changed)
        self.assertEqual(canonical_pixels(
            metal_changed, width=4, height=4, layout="BGRA8",
            origin="top_left").tobytes(), expected_changed)

        # An artifact belongs to its original program; there is no fallback.
        outcome = replay("metal", baseline, support.scratch(self),
                         program=changed_program)
        self.assertEqual(outcome["exit_code"], 2, outcome)
        self.assertIn("identities", outcome["reason"].lower())
        outcome = replay("metal", baseline, support.scratch(self))
        self.assertEqual(outcome["exit_code"], 3, outcome)
        self.assertIn("no metal program matches", outcome["reason"].lower())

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
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        seed = bytes((0, 0, 0, 0))
        green = bytes((0, 255, 0, 255))
        black = bytes((0, 0, 0, 255))
        blue = bytes((0, 0, 255, 255))
        magenta = bytes((255, 0, 255, 255))
        expected = (seed + green + seed + seed + seed + green + seed + seed
                    + seed + black + blue + seed
                    + black + black + magenta + magenta)
        self.assertEqual(canonical_pixels(
            gl, width=4, height=4, layout="BGRA8",
            origin="lower_left").tobytes(), expected)
        self.assertEqual(canonical_pixels(
            metal, width=4, height=4, layout="BGRA8",
            origin="top_left").tobytes(), expected)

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
        gl_interleaved = self.execute("gl", directory)
        metal_interleaved = self.execute("metal", directory, program)
        self.assertEqual(canonical_pixels(
            gl_interleaved, width=4, height=4, layout="BGRA8",
            origin="lower_left").tobytes(), expected)
        self.assertEqual(metal_interleaved, metal)

    def test_translated_sampled_texture(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, texels = self.sampled_workload()
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        self.assertTrue(self.compare(gl, metal)["exact"])
        red, green, blue, yellow = (
            texels[index:index + 4] for index in range(0, len(texels), 4))
        # canonical_pixels is top-left: the top half samples the uploaded
        # second row, the bottom half the first row.
        expected = blue * 2 + yellow * 2
        expected += expected
        expected += red * 2 + green * 2
        expected += red * 2 + green * 2
        pixels = canonical_pixels(gl, width=4, height=4, layout="BGRA8",
                                  origin="lower_left")
        self.assertEqual(pixels.tobytes(), expected)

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
                    self.set_resources(directory, document,
                                       {"pre-color": encode(layout, origin)})
                    document["target"]["initial_color"] = {
                        "blob": "pre-color", "layout": layout,
                        "origin": origin}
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

        def edit(stage, transform, refresh=True):
            def mutation(directory, document):
                path = directory / document["stages"][stage]["source"]
                body = transform(path.read_bytes())
                path.write_bytes(body)
                if refresh:
                    document["stages"][stage]["msl_sha256"] = sha256_bytes(body)
            return mutation

        def set_constants(directory, document):
            document["constants"] = {"binding": 1, "consumed_bytes": 4}

        def bad_entry(directory, document):
            document["stages"]["vertex"]["entry_point"] = 3

        def bad_linkage(directory, document):
            document["attributes"] = {
                "in_POSITION": {"location": 1, "components": 2},
                "in_TINT": {"location": 0, "components": 3}}

        def fractional_location(directory, document):
            document["attributes"]["in_POSITION"]["location"] = 0.5

        cases = {
            "tampered generated source": (
                edit("fragment", lambda body: body + b"\n// altered\n",
                     refresh=False), 2, "digest"),
            "different named linkage": (bad_linkage, 2, "linkage"),
            "fractional attribute location": (fractional_location, 2, "linkage"),
            "translated constant block": (set_constants, 2, "constant block"),
            "invalid entry-point type": (bad_entry, 2, "entry point"),
            "explicit buffer at prepared vertex index": (
                edit("vertex", lambda body: self.explicit_buffer_vertex(0)),
                3, "explicit buffer argument"),
        }
        for name, (mutation, status, reason) in cases.items():
            with self.subTest(case=name):
                artifact = self.mutate(program, mutation)
                outcome = replay("metal", directory, support.scratch(self),
                                 program=artifact)
                self.assertEqual(outcome["exit_code"], status, outcome)
                self.assertIn(reason, outcome["reason"].lower(), outcome)

        # The texture type is part of executable admission.
        sampled, _texels = self.sampled_workload()
        sampled_program = support.translate(self, sampled)
        unsupported_texture = (
            b"#include <metal_stdlib>\nusing namespace metal;\n"
            b"struct fin { float2 uv [[user(locn0)]]; };\n"
            b"fragment float4 fragment_main(fin in [[stage_in]],\n"
            b"    texture2d<uint> tex [[texture(3)]], sampler s [[sampler(3)]]) {\n"
            b"    return float4(tex.sample(s, in.uv).x);\n}\n")
        artifact = self.mutate(
            sampled_program, edit("fragment", lambda body: unsupported_texture))
        outcome = replay("metal", sampled, support.scratch(self),
                         program=artifact)
        self.assertEqual(outcome["exit_code"], 3, outcome)
        self.assertIn("texture interface", outcome["reason"].lower())

        # The Sprite culling assumption does not extend to translated programs.
        culled, culled_document = support.copy("tiny-gl", support.scratch(self))
        culled_document["state"]["cull"] = {
            "enabled": True, "effect_unobserved": True}
        support.write_workload(culled, culled_document)
        outcome = replay("metal", culled, support.scratch(self), program=program)
        self.assertEqual(outcome["exit_code"], 3, outcome)
        self.assertIn("culling", outcome["reason"].lower())

        # A source reached through a symlink is not admitted.
        escaped = self.mutate(program, lambda directory, document: None)
        target = support.scratch(self) / "outside.metal"
        target.write_bytes((escaped.parent / "vertex.metal").read_bytes())
        (escaped.parent / "vertex.metal").unlink()
        os.symlink(target, escaped.parent / "vertex.metal")
        outcome = replay("metal", directory, support.scratch(self),
                         program=escaped)
        self.assertEqual(outcome["exit_code"], 2, outcome)
        self.assertIn("unconfined", outcome["reason"].lower())

        malformed = support.scratch(self) / "program.json"
        malformed.write_text("{")
        outcome = replay("metal", directory, support.scratch(self),
                         program=malformed)
        self.assertEqual(outcome["exit_code"], 2, outcome)

    def sampled_workload(self) -> tuple[Path, bytes]:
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
        document["textures"] = [self.texture("sampled", 3, 2, 2)]
        document["samplers"] = [{"name": "MapSampler", "unit": 3}]
        support.write_workload(directory, document)
        return directory, texels

    def explicit_buffer_vertex(self, binding: int) -> bytes:
        return (f"""#include <metal_stdlib>
using namespace metal;
struct vin {{ float2 position [[attribute(0)]]; float3 tint [[attribute(1)]]; }};
struct vout {{ float3 tint [[user(locn0)]]; float4 position [[position]]; }};
vertex vout vertex_main(vin in [[stage_in]],
                        constant float4 &extra [[buffer({binding})]]) {{
    vout out;
    out.tint = in.tint;
    out.position = float4(in.position, 0.0, 1.0) + extra * 1e-30;
    out.position.z = (out.position.z + out.position.w) * 0.5;
    return out;
}}
""").encode()

    def attribute(self, name: str, location: int, buffer: str,
                  components: int) -> dict:
        return {"location": location, "name": name, "enabled": True,
                "components": components, "gl_type": 5126,
                "normalized": False, "integer": False,
                "stride": 8, "offset": 0, "divisor": 0, "buffer": buffer}

    def texture(self, resource: str, unit: int, width: int,
                height: int) -> dict:
        return {"unit": unit, "target": 3553, "target_name": "2D",
                "min_filter": 9728, "mag_filter": 9728,
                "wrap_s": 33071, "wrap_t": 33071,
                "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0,
                               "max_lod": 1000.0, "lod_bias": 0.0,
                               "base_level": 0, "max_level": 1000,
                               "compare_mode": 0, "compare_func": 515,
                               "anisotropy": 1.0},
                "levels": [{"level": 0, "width": width, "height": height,
                            "internal_format": 32856, "layout": "RGBA8",
                            "compressed": False, "row_stride": width * 4,
                            "data": resource}]}

    def execute(self, backend: str, directory: Path,
                program: Path | None = None) -> bytes:
        out = support.scratch(self)
        report = replay(backend, directory, out, program=program)
        self.assertTrue(report["ok"], report)
        return (out / "result.bgra").read_bytes()

    def compare(self, reference: bytes, actual: bytes) -> dict:
        return compare_pixels(
            reference, actual, width=4, height=4,
            reference_layout="BGRA8", reference_origin="lower_left",
            actual_layout="BGRA8", actual_origin="top_left")

    def set_resources(self, directory: Path, document: dict,
                      updates: dict[str, bytes]) -> None:
        for identity, body in updates.items():
            record = next(record for record in document["resources"]
                          if record["id"] == identity)
            (directory / record["blob"]).write_bytes(body)
            record["bytes"] = len(body)
            record["sha256"] = sha256_bytes(body)
        support.write_workload(directory, document)

    def mutate(self, program: Path, mutation) -> Path:
        """Copy an artifact and apply one manifest/source mutation."""
        directory = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, directory)
        document = json.loads((directory / "program.json").read_text())
        mutation(directory, document)
        (directory / "program.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n")
        return directory / "program.json"
