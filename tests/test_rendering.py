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

    def test_translated_geometry_and_bindings(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory = self.geometry_workload(interleaved=False)
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        self.assertTrue(self.compare(gl, metal)["exact"])
        colours = {
            tuple(pixel) for pixel in canonical_pixels(
                gl, width=4, height=4, layout="BGRA8",
                origin="lower_left").reshape(-1, 4).tolist()}
        self.assertGreaterEqual(len(colours), 3)
        self.assertNotEqual(gl, self.seed_bytes())

        # The same executable must consume an interleaved representation of the
        # identical attribute values; only the buffer views change.
        interleaved = self.geometry_workload(interleaved=True)
        self.assertTrue(self.compare(
            self.execute("gl", interleaved),
            self.execute("metal", interleaved, program))["exact"])
        self.assertEqual(self.execute("metal", interleaved, program), metal)

        # Deterministic semantic mutation: swap two same-type fragment varying
        # inputs, refresh the digest, require successful but wrong execution.
        swapped = self.rewrite_msl(program, "fragment", self.swap_varyings)
        self.assertFalse(self.compare(
            gl, self.execute("metal", directory, swapped))["exact"])

    def test_translated_sampled_texture(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        texels = bytes([255, 0, 0, 255,
                        0, 255, 0, 192,
                        0, 0, 255, 128,
                        255, 255, 0, 64])
        corners = [(-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0), (1.0, 1.0)]
        positions = struct.pack("<8f", *(value for corner in corners
                                         for value in corner))
        document["resources"].append(
            {"id": "sampled", "blob": "blobs/sampled.rgba", "bytes": 0,
             "sha256": ""})
        document["attributes"] = [self.attribute("in_POSITION", 0,
                                                 "vertex-buffer", 2)]
        document["draw"] = {"mode": 5, "first": 0, "count": 4,
                            "indexed": False, "base_vertex": 0,
                            "instance_count": 1}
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
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        self.assertTrue(self.compare(
            gl, self.execute("metal", directory, program))["exact"])
        # Nearest sampling of a 2 x 2 texture over the full target: each texel
        # occupies one 2 x 2 quadrant. Construct the expected image, including
        # the pipeline's bottom-left-to-top-left row convention.
        red, green, blue, yellow = (
            texels[index:index + 4] for index in range(0, 16, 4))
        rows = [[blue, yellow], [blue, yellow], [red, green], [red, green]]
        expected = bytes(value for row in rows for texel in row
                         for _ in range(2) for value in texel)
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

        def workload(layout: str, origin: str) -> Path:
            directory, document = support.copy("tiny-gl", support.scratch(self))
            self.set_resources(directory, document,
                               {"pre-color": encode(layout, origin)})
            document["target"]["initial_color"] = {
                "blob": "pre-color", "layout": layout, "origin": origin}
            document["state"]["scissor"] = {"enabled": True,
                                            "box": [0, 0, 2, 2]}
            support.write_workload(directory, document)
            return directory

        program = support.translate(self, workload("BGRA8", "lower_left"))
        for layout in ("BGRA8", "RGBA8"):
            for origin in ("lower_left", "top_left"):
                with self.subTest(layout=layout, origin=origin):
                    pixels = canonical_pixels(
                        self.execute("metal", workload(layout, origin),
                                     program),
                        width=width, height=height, layout="BGRA8",
                        origin="top_left")
                    self.assertEqual(pixels.tobytes(), bytes(expected))

    def test_program_artifact_admission(self):
        support.host(self, "metal")
        directory, _document = support.copy("tiny-gl", support.scratch(self))
        program = support.translate(self, directory)

        stale, stale_document = support.copy("tiny-gl", support.scratch(self))
        self.set_resources(stale, stale_document, {
            "shader-pixel": b"#version 120\n"
                            b"void main() { gl_FragColor = vec4(0,1,0,1); }\n"})
        altered = self.rewrite_msl(
            program, "fragment", lambda body: body + b"\n// altered\n",
            refresh=False)
        wrong_linkage = self.artifact_mutate(program, lambda document: document[
            "attributes"][0].__setitem__("location", 9))
        wrong_type = self.artifact_mutate(program, lambda document: document[
            "attributes"][0].__setitem__("location", "zero"))
        constants = self.artifact_with(
            program, constants={"binding": 1, "consumed_bytes": 4})

        def declare_fragment_buffer(body: bytes) -> bytes:
            body = body.replace(
                b"[[stage_in]])",
                b"[[stage_in]], constant float4 &extra [[buffer(0)]])", 1)
            return body.replace(
                b"return out;",
                b"out.eu4_fragColor += extra * 1e-30; return out;", 1)

        extra_buffer = self.rewrite_msl(program, "fragment",
                                        declare_fragment_buffer)
        culled, culled_document = support.copy("tiny-gl", support.scratch(self))
        culled_document["state"]["cull"] = {"enabled": True,
                                            "effect_unobserved": True}
        support.write_workload(culled, culled_document)
        cases = (
            ("stale original identities", stale, program, "invalid_input",
             "identities"),
            ("modified MSL without refreshed digest", directory, altered,
             "invalid_input", "digest"),
            ("different attribute linkage", directory, wrong_linkage,
             "invalid_input", "linkage"),
            ("wrong typed attribute field", directory, wrong_type,
             "invalid_input", "attribute"),
            ("translated constant block", directory, constants,
             "invalid_input", "constant block"),
            ("incompatible compiled buffer at an occupied index", directory,
             extra_buffer, "unsupported", "unprepared buffer binding"),
            ("translated program cannot inherit the culling assumption",
             culled, program, "unsupported", "culling"),
            ("malformed artifact", directory, self.artifact(b"{"),
             "invalid_input", "json"),
        )
        for name, input_dir, artifact, status, reason in cases:
            with self.subTest(case=name):
                support.refused(self, "tiny-gl", "metal", None, status, reason,
                                directory=input_dir, program=artifact)

    def geometry_workload(self, *, interleaved: bool) -> Path:
        """One asymmetric triangle: sparse locations, two varyings, depth -0.5,
        an anchor that changes the output, and a comment-separated expression."""
        directory, document = support.copy("tiny-gl", support.scratch(self))
        positions = [(-1.0, -1.0), (1.0, -1.0), (-0.25, 1.0)]
        colours = [(0.1, 0.0), (0.1, 0.5), (0.1, 0.5)]
        anchors = [(0.2, 0.2)] * 3
        shader_vertex = (
            b"#version 120\n"
            b"attribute vec2 Anchor;\n"
            b"attribute vec2 Colour;\n"
            b"attribute vec2 Position;\n"
            b"varying vec2 v_colour;\n"
            b"varying vec2 v_position;\n"
            b"void main() {\n"
            b"    float x = 0.0;\n"
            b"    float y = x +/**/+ +1.0;\n"
            b"    v_colour = Colour + Anchor + vec2(x, y);\n"
            b"    v_position = Position;\n"
            b"    gl_Position = vec4(Position, -0.5, 1.0);\n"
            b"}\n")
        shader_pixel = (
            b"#version 120\n"
            b"varying vec2 v_position;\n"
            b"varying vec2 v_colour;\n"
            b"void main() { gl_FragColor = vec4(step(0.25, v_colour.x), "
            b"step(1.5, v_colour.y), step(0.0, v_position.x), 1.0); }\n")
        document["draw"] = {"mode": 4, "first": 0, "count": 3,
                            "indexed": False, "base_vertex": 0,
                            "instance_count": 1}
        if interleaved:
            points = [(anchor, position, colour)
                      for anchor, position, colour
                      in zip(anchors, positions, colours)]
            body = struct.pack("<18f", *(value for point in points
                                         for item in point for value in item))
            document["resources"] = [
                record for record in document["resources"]
                if record["id"] not in ("colours", "anchors")]
            document["attributes"] = [
                self.attribute("Anchor", 0, "vertex-buffer", 2, stride=24),
                self.attribute("Position", 3, "vertex-buffer", 2, stride=24,
                               offset=8),
                self.attribute("Colour", 1, "vertex-buffer", 2, stride=24,
                               offset=16)]
            updates = {"vertex-buffer": body}
        else:
            for identity in ("colours", "anchors"):
                document["resources"].append(
                    {"id": identity, "blob": f"blobs/{identity}.bin",
                     "bytes": 0, "sha256": ""})
            document["attributes"] = [
                self.attribute("Anchor", 0, "anchors", 2),
                self.attribute("Position", 3, "vertex-buffer", 2),
                self.attribute("Colour", 1, "colours", 2)]
            updates = {
                "vertex-buffer": struct.pack(
                    "<6f", *(value for point in positions for value in point)),
                "colours": struct.pack(
                    "<6f", *(value for point in colours for value in point)),
                "anchors": struct.pack(
                    "<6f", *(value for point in anchors for value in point))}
        updates["shader-vertex"] = shader_vertex
        updates["shader-pixel"] = shader_pixel
        self.set_resources(directory, document, updates)
        return directory

    def attribute(self, name: str, location: int, buffer: str,
                  components: int, *, stride: int = 8,
                  offset: int = 0) -> dict:
        return {"location": location, "name": name, "enabled": True,
                "components": components, "gl_type": 5126,
                "normalized": False, "integer": False,
                "stride": stride, "offset": offset, "divisor": 0,
                "buffer": buffer}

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

    def seed_bytes(self) -> bytes:
        return (support.REPO_ROOT /
                "tests/fixtures/tiny-gl/blobs/seed.bgra").read_bytes()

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

    def artifact(self, body: bytes) -> Path:
        path = support.scratch(self) / "program.json"
        path.write_bytes(body)
        return path

    def artifact_with(self, program: Path, **changes) -> Path:
        return self.artifact_mutate(
            program, lambda document: document.update(changes))

    def artifact_mutate(self, program: Path, mutate) -> Path:
        """Copy an artifact and mutate exactly one executable field."""
        directory = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, directory)
        document = json.loads((directory / "program.json").read_text())
        mutate(document)
        (directory / "program.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n")
        return directory / "program.json"

    def rewrite_msl(self, program: Path, stage: str, transform,
                    *, refresh: bool = True) -> Path:
        directory = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, directory)
        document = json.loads((directory / "program.json").read_text())
        path = directory / document["stages"][stage]["source"]
        original = path.read_bytes()
        body = transform(original)
        self.assertNotEqual(body, original)
        path.write_bytes(body)
        if refresh:
            document["stages"][stage]["msl_sha256"] = sha256_bytes(body)
        (directory / "program.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n")
        return directory / "program.json"

    def swap_varyings(self, body: bytes) -> bytes:
        lines = []
        for line in body.splitlines(keepends=True):
            if b"[[user(locn0)]]" in line or b"[[user(locn1)]]" in line:
                line = (line.replace(b"v_position", b"__swap__")
                            .replace(b"v_colour", b"v_position")
                            .replace(b"__swap__", b"v_colour"))
            lines.append(line)
        return b"".join(lines)
