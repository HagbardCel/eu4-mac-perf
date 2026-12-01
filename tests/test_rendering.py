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

    def test_program_identity_and_shader_semantics(self):
        support.host(self, "gl")
        support.host(self, "metal")
        baseline, baseline_document = support.copy(
            "tiny-gl", support.scratch(self))
        baseline_program = support.translate(self, baseline)
        gl_baseline = self.execute("gl", baseline)
        metal_baseline = self.execute("metal", baseline, baseline_program)
        self.assertTrue(self.compare(gl_baseline, metal_baseline)["exact"])

        changed, changed_document = support.copy(
            "tiny-gl", support.scratch(self))
        self.set_resources(changed, changed_document, {
            "shader-pixel": (
                b"#version 120\n"
                b"void main() { gl_FragColor = vec4(0.0, 1.0, 0.0, 0.5); }\n")})
        changed_program = support.translate(self, changed)
        gl_changed = self.execute("gl", changed)
        metal_changed = self.execute("metal", changed, changed_program)
        self.assertTrue(self.compare(gl_changed, metal_changed)["exact"])
        self.assertNotEqual(gl_changed, gl_baseline)
        self.assertEqual(
            {tuple(pixel) for pixel in canonical_pixels(
                gl_changed, width=4, height=4, layout="BGRA8",
                origin="lower_left").reshape(-1, 4).tolist()},
            {(0, 255, 0, 128)})

        # Each artifact belongs to its own original program. Cross-supplying
        # them is refused rather than rendered.
        for directory, program in ((baseline, changed_program),
                                   (changed, baseline_program)):
            outcome = replay("metal", directory, support.scratch(self),
                             program=program)
            self.assertEqual(outcome["exit_code"], 2, outcome)
            self.assertIn("identities", outcome["reason"].lower())

    def test_translated_geometry_and_bindings(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        positions = struct.pack("<6f", -1.0, -1.0, 1.0, -1.0, -0.25, 1.0)
        colours = struct.pack("<6f", 1.0, 0.0, 0.0, 1.0, 1.0, 1.0)
        document["resources"].append(
            {"id": "colours", "blob": "blobs/colours.bin", "bytes": 0,
             "sha256": ""})
        self.set_resources(directory, document, {
            "vertex-buffer": positions,
            "colours": colours,
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 Anchor;\n"
                b"attribute vec2 Colour;\n"
                b"attribute vec2 Position;\n"
                b"varying vec2 v_colour;\n"
                b"varying vec2 v_position;\n"
                b"void main() { v_colour = Colour; v_position = Position; "
                b"gl_Position = vec4(Position + Anchor * 0.0, -0.5, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"varying vec2 v_position;\n"
                b"varying vec2 v_colour;\n"
                b"void main() { gl_FragColor = vec4(step(0.0, v_colour.x), "
                b"step(0.0, v_colour.y), step(0.0, v_position.x), 1.0); }\n")})
        # Legacy GL aliases attribute array 0 with gl_Vertex, so a draw with no
        # enabled array 0 produces nothing. Keep one real captured attribute at
        # location 0 and the tested sparse linkage at 3 and 1.
        document["attributes"] = [
            self.attribute("Anchor", 0, "colours", 2),
            self.attribute("Position", 3, "vertex-buffer", 2),
            self.attribute("Colour", 1, "colours", 2)]
        document["draw"] = {"mode": 4, "first": 0, "count": 3,
                            "indexed": False, "base_vertex": 0,
                            "instance_count": 1}
        support.write_workload(directory, document)
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        self.assertTrue(self.compare(gl, metal)["exact"])
        colours_seen = {
            tuple(pixel) for pixel in canonical_pixels(
                gl, width=4, height=4, layout="BGRA8",
                origin="lower_left").reshape(-1, 4).tolist()}
        self.assertGreaterEqual(len(colours_seen), 3)
        self.assertNotEqual(gl, self.seed_bytes())

        # The same executable must consume an interleaved layout of the same
        # captured attributes. Only the buffer views change; the program does
        # not.
        interleaved = bytearray()
        for vertex in range(3):
            interleaved += struct.pack(
                "<6f", 0.0, 0.0,
                struct.unpack_from("<2f", positions, vertex * 8)[0],
                struct.unpack_from("<2f", positions, vertex * 8)[1],
                struct.unpack_from("<2f", colours, vertex * 8)[0],
                struct.unpack_from("<2f", colours, vertex * 8)[1])
        document["resources"] = [
            record for record in document["resources"]
            if record["id"] != "colours"]
        for attribute in document["attributes"]:
            attribute["buffer"] = "vertex-buffer"
            attribute["stride"] = 24
            attribute["offset"] = {"Anchor": 0, "Position": 8,
                                   "Colour": 16}[attribute["name"]]
        self.set_resources(directory, document,
                           {"vertex-buffer": bytes(interleaved)})
        gl_interleaved = self.execute("gl", directory)
        metal_interleaved = self.execute("metal", directory, program)
        self.assertTrue(self.compare(gl_interleaved, metal_interleaved)["exact"])
        self.assertEqual(metal_interleaved, metal)

        # A deterministic semantic mutation that still compiles: swap the two
        # same-type fragment varying inputs and refresh the recorded digest. The
        # differential must observe the wrong stage linkage.
        swapped = self.rewrite_msl(program, "fragment", self.swap_varyings)
        wrong = self.execute("metal", directory, swapped)
        self.assertFalse(self.compare(gl, wrong)["exact"])

    def test_translated_sampled_texture(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        texels = bytes([255, 0, 0, 255,
                        0, 255, 0, 192,
                        0, 0, 255, 128,
                        255, 255, 0, 64])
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
        program = support.translate(self, directory)
        gl = self.execute("gl", directory)
        metal = self.execute("metal", directory, program)
        self.assertTrue(self.compare(gl, metal)["exact"])
        pixels = canonical_pixels(gl, width=4, height=4, layout="BGRA8",
                                  origin="lower_left").reshape(-1, 4).tolist()
        counts = {}
        for pixel in pixels:
            counts[tuple(pixel)] = counts.get(tuple(pixel), 0) + 1
        # A 2 x 2 texture on a nearest-sampled full-target quad gives one
        # uniform 2 x 2 block per texel: consumption, spatial mapping and
        # channel order, not merely "a texture was bound".
        for texel in (texels[index:index + 4]
                      for index in range(0, len(texels), 4)):
            self.assertEqual(counts.get(tuple(texel)), 4, counts)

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
        # The fixture's small scissored draw paints cyan in the bottom-left
        # 2 x 2 region; everything else is the seed.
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
                    actual = self.execute("metal", workload(layout, origin),
                                          program)
                    pixels = canonical_pixels(
                        actual, width=width, height=height, layout="BGRA8",
                        origin="top_left")
                    self.assertEqual(pixels.tobytes(), bytes(expected))

    def test_program_artifact_admission(self):
        support.host(self, "metal")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        program = support.translate(self, directory)

        # A stale artifact from another shader implementation is refused.
        stale, stale_document = support.copy("tiny-gl", support.scratch(self))
        self.set_resources(stale, stale_document, {
            "shader-pixel": b"#version 120\n"
                            b"void main() { gl_FragColor = vec4(0,1,0,1); }\n"})
        outcome = replay("metal", stale, support.scratch(self), program=program)
        self.assertEqual(outcome["exit_code"], 2, outcome)
        self.assertIn("identities", outcome["reason"].lower())

        # Modified MSL without a refreshed digest is refused.
        altered = self.rewrite_msl(
            program, "fragment", lambda body: body + b"\n// altered\n",
            refresh=False)
        outcome = replay("metal", directory, support.scratch(self),
                         program=altered)
        self.assertEqual(outcome["exit_code"], 2, outcome)
        self.assertIn("digest", outcome["reason"].lower())

        # A different attribute linkage is refused even with matching sources.
        wrong_linkage = self.artifact_with(
            program, attributes={"in_POSITION": 1, "in_TINT": 0})
        outcome = replay("metal", directory, support.scratch(self),
                         program=wrong_linkage)
        self.assertEqual(outcome["exit_code"], 2, outcome)
        self.assertIn("linkage", outcome["reason"].lower())

        # The compiled executable interface is checked, not trusted: a vertex
        # function that reads an unprepared buffer binding is refused.
        def declare_extra_buffer(body: bytes) -> bytes:
            body = body.replace(
                b"vertex_main_in in [[stage_in]])",
                b"vertex_main_in in [[stage_in]], "
                b"constant float4 &extra [[buffer(5)]])")
            return body.replace(
                b"out.gl_Position = float4(in.in_POSITION, 0.0, 1.0);",
                b"out.gl_Position = float4(in.in_POSITION + extra.xy * 1e-30, "
                b"0.0, 1.0);")

        extra_buffer = self.rewrite_msl(program, "vertex", declare_extra_buffer)
        outcome = replay("metal", directory, support.scratch(self),
                         program=extra_buffer)
        self.assertEqual(outcome["exit_code"], 3, outcome)
        self.assertIn("unprepared buffer binding", outcome["reason"].lower())

        # The recorded Sprite culling assumption does not extend to translated
        # programs, even when the workload carries it.
        culled, culled_document = support.copy("tiny-gl", support.scratch(self))
        culled_document["state"]["cull"] = {
            "enabled": True, "effect_unobserved": True}
        support.write_workload(culled, culled_document)
        outcome = replay("metal", culled, support.scratch(self), program=program)
        self.assertEqual(outcome["exit_code"], 3, outcome)
        self.assertIn("culling", outcome["reason"].lower())

        # A translated constant block is outside the serialized subset.
        constants = self.artifact_with(
            program, constants={"binding": 1, "consumed_bytes": 4})
        outcome = replay("metal", directory, support.scratch(self),
                         program=constants)
        self.assertEqual(outcome["exit_code"], 2, outcome)
        self.assertIn("constant block", outcome["reason"].lower())

        # Malformed JSON and wrong field types are invalid input, not crashes.
        for body in (b"{", json.dumps({
                "format_version": 1,
                "stages": {"vertex": {"entry_point": 3},
                           "fragment": {"entry_point": "f"}},
                "attributes": {}, "samplers": []}).encode()):
            with self.subTest(body=body[:20]):
                outcome = replay("metal", directory, support.scratch(self),
                                 program=self.artifact(body))
                self.assertEqual(outcome["exit_code"], 2, outcome)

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
        """Copy a translated artifact with executable fields replaced."""
        directory = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, directory)
        document = json.loads((directory / "program.json").read_text())
        document.update(changes)
        (directory / "program.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n")
        return directory / "program.json"

    def rewrite_msl(self, program: Path, stage: str, transform,
                    *, refresh: bool = True) -> Path:
        """Copy an artifact, transform one stage, optionally refresh its digest."""
        directory = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, directory)
        document = json.loads((directory / "program.json").read_text())
        relative = document["stages"][stage]["source"]
        path = directory / relative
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
        """Swap two same-type user-varying names, preserving their locations."""
        lines = []
        for line in body.splitlines(keepends=True):
            if b"[[user(locn0)]]" in line or b"[[user(locn1)]]" in line:
                line = (line.replace(b"v_position", b"__swap__")
                            .replace(b"v_colour", b"v_position")
                            .replace(b"__swap__", b"v_colour"))
            lines.append(line)
        return b"".join(lines)
