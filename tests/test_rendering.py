"""Rendering behaviour around the retained qualification reference comparisons:
fixture execution, sampled-texture sensitivity, backend refusals, and the exact
comparison contract.
"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import unittest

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
            "texcoord interface mismatch": (lambda d: d["attributes"][1].__setitem__(
                "offset", 8), "sprite shader"),
            "position stride mismatch": (lambda d: d["attributes"][0].__setitem__(
                "stride", 16), "stride-20"),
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

    def test_translated_program_renders_exactly_like_opengl(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory = self.fixture()
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        self.assertTrue(self.compare(gl, metal)["exact"])

        # The original fixture has no reconstructed program, so the Metal
        # execution above can only have run the translated implementation. The
        # same workload without an artifact is refused.
        refused = replay("metal", directory, support.scratch(self))
        self.assertEqual((refused["execution"], refused["exit_code"]),
                         ("unsupported", 3), refused)

        # Captured resources the translated program does not consume are
        # refused rather than silently ignored.
        captured, document = support.copy("tiny-gl", support.scratch(self))
        document["program"]["constants"] = {
            "blob": "vertex-buffer", "binding": 1, "consumed_bytes": 4}
        support.write_workload(captured, document)
        report = replay("metal", captured, support.scratch(self), program=program)
        self.assertEqual((report["execution"], report["exit_code"]),
                         ("unsupported", 3), report)
        self.assertIn("consumes no constant block", report["reason"].lower())

    def test_changed_fragment_source_is_observed(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        self.set_resources(directory, document, {
            "shader-pixel": (
                b"#version 120\n"
                b"void main() { gl_FragColor = vec4(0.0, 1.0, 0.0, 0.5); }\n")})
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        self.assertTrue(self.compare(gl, metal)["exact"])
        for pixels, origin in ((gl, "lower_left"), (metal, "top_left")):
            self.assertEqual(
                {tuple(pixel) for pixel in canonical_pixels(
                    pixels, width=4, height=4, layout="BGRA8", origin=origin)
                 .reshape(-1, 4).tolist()}, {(0, 255, 0, 128)})

    def test_asymmetric_geometry_and_varying_linkage(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        positions = struct.pack("<6f", -1.0, -1.0, 1.0, -1.0, -0.25, 1.0)
        document["attributes"] = [{
            "location": 0, "name": "in_POSITION", "enabled": True,
            "components": 2, "gl_type": 5126, "normalized": False,
            "integer": False, "stride": 8, "offset": 0, "divisor": 0,
            "buffer": "vertex-buffer"}]
        document["draw"]["count"] = 3
        self.set_resources(directory, document, {
            "vertex-buffer": positions,
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 in_POSITION;\n"
                b"varying vec2 v_position;\n"
                b"void main() { v_position = in_POSITION; "
                b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"varying vec2 v_position;\n"
                b"void main() { gl_FragColor = vec4(step(0.0, v_position.x), "
                b"step(0.0, v_position.y), 0.0, 1.0); }\n")})
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        statistics = self.compare(gl, metal)
        self.assertTrue(statistics["exact"], statistics)
        colours = {
            tuple(pixel) for pixel in canonical_pixels(
                gl, width=4, height=4, layout="BGRA8",
                origin="lower_left").reshape(-1, 4).tolist()}
        self.assertGreaterEqual(len(colours), 3)

        # Break the fragment's user-varying location. The observable must
        # change or execution must fail.
        broken_program = self.corrupt("fragment.metal", b"[[user(locn0)]]",
                                      b"[[user(locn1)]]", program=program)
        out = support.scratch(self)
        report = replay("metal", directory, out, program=broken_program)
        if report["ok"]:
            self.assertFalse(
                self.compare(gl, (out / "result.bgra").read_bytes())["exact"])
        else:
            self.assertNotEqual(report["exit_code"], 0)

    def test_clip_space_depth_conversion(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["attributes"] = [{
            "location": 0, "name": "in_POSITION", "enabled": True,
            "components": 2, "gl_type": 5126, "normalized": False,
            "integer": False, "stride": 8, "offset": 0, "divisor": 0,
            "buffer": "vertex-buffer"}]
        positions = struct.pack(
            "<12f", -1.0, -1.0, 1.0, -1.0, -1.0, 1.0,
            -1.0, 1.0, 1.0, -1.0, 1.0, 1.0)
        self.set_resources(directory, document, {
            "vertex-buffer": positions,
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 in_POSITION;\n"
                b"void main() { gl_Position = vec4(in_POSITION, -0.5, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"void main() { gl_FragColor = vec4(1.0, 0.0, 0.0, 1.0); }\n")})
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        # OpenGL admits z = -0.5; Metal's clip volume does not. Exact equality
        # is only possible when the translation moved the clip range once.
        self.assertEqual(gl, bytes([0, 0, 255, 255]) * 16)
        self.assertTrue(self.compare(gl, metal)["exact"])

    def test_multiple_vertex_buffer_views(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        positions = struct.pack("<6f", -1.0, -1.0, 1.0, -1.0, -0.25, 1.0)
        colours = struct.pack("<6f", 1.0, 0.0, 0.0, 1.0, 0.5, 0.5)
        document["resources"].append(
            {"id": "colours", "blob": "blobs/colours.bin", "bytes": 0,
             "sha256": ""})
        document["attributes"] = [
            {"location": 0, "name": "in_POSITION", "enabled": True,
             "components": 2, "gl_type": 5126, "normalized": False,
             "integer": False, "stride": 8, "offset": 0, "divisor": 0,
             "buffer": "vertex-buffer"},
            {"location": 1, "name": "in_COLOR", "enabled": True,
             "components": 2, "gl_type": 5126, "normalized": False,
             "integer": False, "stride": 8, "offset": 0, "divisor": 0,
             "buffer": "colours"}]
        document["draw"]["count"] = 3
        self.set_resources(directory, document, {
            "vertex-buffer": positions,
            "colours": colours,
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 in_POSITION;\n"
                b"attribute vec2 in_COLOR;\n"
                b"varying vec2 v_color;\n"
                b"void main() { v_color = in_COLOR; "
                b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"varying vec2 v_color;\n"
                b"void main() { gl_FragColor = vec4(v_color, 0.0, 1.0); }\n")})
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        self.assertTrue(self.compare(gl, metal)["exact"])

    def test_seed_layout_and_origin_conversion(self):
        support.host(self, "gl")
        support.host(self, "metal")
        width = height = 4
        canonical = bytes(
            value
            for y in range(height)
            for x in range(width)
            for value in ((x * 60 + 10) % 256, (y * 60 + 20) % 256,
                          (x * 20 + y * 30) % 256, (x * 40 + y * 15 + 7) % 256))

        def encode(layout: str, origin: str) -> bytes:
            body = bytearray()
            rows = range(height) if origin == "top_left" \
                else range(height - 1, -1, -1)
            for row in rows:
                body += canonical[row * width * 4:(row + 1) * width * 4]
            if layout == "RGBA8":
                for index in range(0, len(body), 4):
                    body[index], body[index + 2] = body[index + 2], body[index]
            return bytes(body)

        def workload(layout: str, origin: str) -> Path:
            directory, document = support.copy("tiny-gl", support.scratch(self))
            seed = encode(layout, origin)
            self.set_resources(directory, document, {"pre-color": seed})
            document["target"]["initial_color"] = {
                "blob": "pre-color", "layout": layout, "origin": origin}
            document["state"]["scissor"] = {"enabled": True,
                                            "box": [0, 0, 2, 2]}
            support.write_workload(directory, document)
            return directory

        reference = workload("BGRA8", "lower_left")
        program = support.translate(self, reference)
        gl = self.execute("gl", reference)
        encoded = {
            (layout, origin): self.execute("metal", workload(layout, origin),
                                           program)
            for layout in ("BGRA8", "RGBA8")
            for origin in ("lower_left", "top_left")}
        self.assertEqual(set(encoded.values()), {encoded[("BGRA8", "lower_left")]})
        for layout in ("BGRA8", "RGBA8"):
            self.assertTrue(self.compare(gl, encoded[(layout, "lower_left")])["exact"])

    def test_translated_sampled_texture(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        texture = bytes([10, 20, 30, 255]) * 4
        document["resources"].append(
            {"id": "sampled", "blob": "blobs/sampled.rgba", "bytes": 0,
             "sha256": ""})
        document["attributes"] = [{
            "location": 0, "name": "in_POSITION", "enabled": True,
            "components": 2, "gl_type": 5126, "normalized": False,
            "integer": False, "stride": 8, "offset": 0, "divisor": 0,
            "buffer": "vertex-buffer"}]
        positions = struct.pack(
            "<12f", -1.0, -1.0, 1.0, -1.0, -1.0, 1.0,
            -1.0, 1.0, 1.0, -1.0, 1.0, 1.0)
        self.set_resources(directory, document, {
            "vertex-buffer": positions,
            "sampled": texture,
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
        document["textures"] = [{
            "unit": 0, "target": 3553, "target_name": "2D",
            "min_filter": 9728, "mag_filter": 9728, "wrap_s": 33071,
            "wrap_t": 33071,
            "levels": [{"level": 0, "width": 2, "height": 2,
                        "internal_format": 32856, "layout": "RGBA8",
                        "compressed": False, "row_stride": 8,
                        "data": "sampled"}],
            "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0,
                           "max_lod": 1000.0, "lod_bias": 0.0,
                           "base_level": 0, "max_level": 1000,
                           "compare_mode": 0, "compare_func": 515,
                           "anisotropy": 1.0}}]
        document["samplers"] = [{"name": "MapSampler", "unit": 0}]
        support.write_workload(directory, document)
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        self.assertEqual(gl, bytes([30, 20, 10, 255]) * 16)
        self.assertTrue(self.compare(gl, metal)["exact"])

    def test_incompatible_program_bindings_are_refused(self):
        support.host(self, "metal")
        directory = self.fixture()
        program = support.translate(self, directory)
        cases = {
            "sampler without captured state": (
                self.artifact_with(program, samplers=[
                    {"name": "MapSampler", "unit": 0, "index": 0}]),
                "sampler bindings"),
            "constant block without captured state": (
                self.artifact_with(program, constants={
                    "binding": 1, "consumed_bytes": 4}),
                "constant block"),
            "missing required attribute": (
                self.artifact_with(program, attribute_locations=[0, 2]),
                "attribute location 2"),
        }
        for name, (artifact, reason) in cases.items():
            with self.subTest(case=name):
                outcome = replay("metal", directory, support.scratch(self),
                                 program=artifact)
                self.assertEqual(outcome["exit_code"], 3, outcome)
                self.assertIn(reason, outcome["reason"].lower())
        malformed = self.artifact(b"{")
        outcome = replay("metal", directory, support.scratch(self),
                         program=malformed)
        self.assertEqual(outcome["exit_code"], 2, outcome)

    def fixture(self) -> Path:
        directory, _document = support.copy("tiny-gl", support.scratch(self))
        return directory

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
        """Copy a translated artifact with one executable field replaced."""
        directory = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, directory)
        document = json.loads((directory / "program.json").read_text())
        document.update(changes)
        (directory / "program.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n")
        return directory / "program.json"

    def corrupt(self, relative: str, old: bytes, new: bytes,
                *, program: Path) -> Path:
        directory = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, directory)
        path = directory / relative
        body = path.read_bytes()
        self.assertIn(old, body)
        path.write_bytes(body.replace(old, new))
        return directory / "program.json"
