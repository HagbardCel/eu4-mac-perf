"""Rendering behaviour around the retained qualification reference comparisons:
fixture execution, translated programs, sampled-texture sensitivity, backend
refusals, and the exact comparison contract.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import sys
import unittest
from unittest import mock
from pathlib import Path

from tests import support
from tests.support import (FILL_COLOUR_FRAGMENT, SAMPLE_FRAGMENT, SAMPLE_VERTEX)
from tools.compare import (canonical_pixels, compare_observations,
                           compare_pixels)
from tools.evidence import EvidenceError, root, sha256_bytes, sha256_file, workload_record
from tools.replay import ReplayUnavailable, replay

def image_rows(*rows: list[tuple[int, ...]], repeat: int = 1) -> bytes:
    """Repeat each pixel horizontally and each generated row vertically."""
    return b"".join(
        b"".join(bytes(pixel) * repeat for pixel in row) * 2 for row in rows)


def observed(directory: Path, manifest: dict, operation: int,
             target: int = 0) -> bytes:
    """The canonical bytes of one scheduled native observation."""
    record = next(item for item in manifest["observations"]
                  if (item["operation"], item["target"]) == (operation, target))
    return canonical_pixels(
        (directory / record["file"]).read_bytes(), width=record["width"],
        height=record["height"], layout=record["layout"],
        origin=record["origin"]).tobytes()


class RenderingTests(unittest.TestCase):
    def replace_update(self, document, replacement):
        operations = document["operations"]
        update = next(index for index, operation in enumerate(operations)
                      if operation.get("kind") == "buffer_update"
                      and operation.get("buffer") == "indices")
        write = operations[update]
        operations[update:update + 1] = replacement(write)

    def test_replay_records_candidate_source_and_executed_host(self):
        binary = support.host(self, "gl")
        directory, _document = support.copy("tiny-gl", support.scratch(self))
        out = support.scratch(self)
        report = replay("gl", directory, out)
        self.assertEqual(report["source"]["workspace"], str(support.REPO_ROOT))
        self.assertRegex(report["source"].get("head") or "", r"^[0-9a-f]{40}$")
        self.assertEqual(report["host"], {"path": str(binary.resolve()),
                                          "sha256": sha256_file(binary)})
        self.assertEqual(json.loads((out / "execution.json").read_text()), report)
        for name, script, mode, message in (
                ("silent-host", "#!/bin/sh\nexit 0\n", 0o755,
                 "produced no execution report"),
                ("empty-host", "#!/bin/sh\nprintf '{}' > \"$4/execution.json\"\n",
                 0o755, "unrecognizable"),
                ("denied-host", "#!/bin/sh\nexit 0\n", 0o644,
                 "host invocation failed")):
            host = support.scratch(self) / name
            host.write_text(script)
            host.chmod(mode)
            with self.assertRaisesRegex(ReplayUnavailable, message):
                replay("gl", directory, support.scratch(self) / "out", binary=host)

    def test_native_observation_argument_rejects_malformed(self):
        executable = support.host(self, "gl")
        fixture = support.prepared(self, support.FIXTURES / "tiny-gl")

        def run(*arguments):
            out = support.scratch(self)
            return subprocess.run(
                [str(executable), "--input", str(fixture), "--out", str(out),
                 "--mode", "draw", *arguments],
                capture_output=True, text=True), out

        for value in ("0:0junk", "-1:2", "1:", "1:4294967296",
                      "18446744073709551616:1", "+1:2"):
            with self.subTest(value=value):
                completed, out = run("--observe", value)
                self.assertEqual(completed.returncode, 2, value)
                status = json.loads((out / "execution.json").read_text())
                self.assertIn("not <operation>:<target>", status["reason"],
                              value)
        completed, _ = run("--observe")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("missing value", completed.stderr)
        completed, _ = run("--unknown", "value")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("unknown argument", completed.stderr)
        # The public CLI accepts exactly the native argument domain instead of
        # normalizing signs, whitespace, underscores or oversized values.
        for value in ("+1:2", "-1:2", "1:4294967296", "1_0:2", " 1:2"):
            with self.subTest(cli=value):
                completed = subprocess.run(
                    [sys.executable, "-m", "tools.replay", "--backend", "gl",
                     "--input", str(support.FIXTURES / "tiny-gl"),
                     "--out", str(support.scratch(self)),
                     "--observe", value],
                    cwd=support.REPO_ROOT, capture_output=True, text=True)
                self.assertEqual(completed.returncode, 2, value)

    def test_rgb8_target_rejects_srgb_declaration(self):
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["target"]["internal_format"] = 0x8051
        document["target"]["color_bits"] = [8, 8, 8, 0]
        document["target"]["srgb"] = True
        support.write_workload(directory, document)
        support.assert_refusal(self, "gl", directory, None, "invalid_input",
                               "srgb declaration")

        document["target"]["srgb"] = False
        document["target"]["color_bits"] = [8, 8, 8, 8]
        support.write_workload(directory, document)
        support.assert_refusal(self, "gl", directory, None, "invalid_input",
                               "component precision")

    def test_public_fixture_rendering_contract(self):
        support.host(self, "gl")
        direct = support.direct(self)
        fixture = support.FIXTURES / "tiny-gl"
        expected = support.TINY_GL_EXPECTED_BGRA
        digest = sha256_file(fixture / "blobs/vertex.bin")

        def execute(input_dir, out):
            report = replay("gl", input_dir, out)
            self.assertEqual(report["exit_code"], 0, report)
            rows = [json.loads(line) for line in support.replay_stdout(report).splitlines()
                    if line.strip()]
            post = [row for row in rows
                    if row["phase"] == "post" and row["transition"] == 0]
            self.assertEqual(len(post), 1, rows)
            self.assertEqual(post[0]["submitted"], 1)
            return post[0], (out / "result.bgra").read_bytes()

        post, pixels = execute(fixture, support.scratch(self))
        self.assertEqual(pixels, expected)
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
        self.assertIn("disabled without a generic value",
                      report["reason"].lower())

        # Distinct declared identities stay distinct even with identical bytes.
        directory, document = support.copy("tiny-gl", support.scratch(self))
        vertex = next(item for item in document["resources"]
                      if item["id"] == "vertex-buffer")
        document["resources"].append(dict(vertex, id="vertex-buffer-copy"))
        document["attributes"][1]["buffer"] = "vertex-buffer-copy"
        support.write_workload(directory, document)
        distinct, pixels = execute(directory, support.scratch(self))
        self.assertEqual(pixels, expected)
        identities = {record["buffer"]
                      for record in distinct["rendering"]["attributes"]}
        self.assertEqual(len(identities), 2, distinct["rendering"]["attributes"])

        # Attachment storage format and framebuffer conversion are independent.
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["target"]["srgb"] = True
        document["target"]["internal_format"] = 0x8C43
        support.write_workload(directory, document)
        srgb, _ = execute(directory, support.scratch(self))
        self.assertEqual(srgb["continuity"]["format"], 0x8C43)
        self.assertEqual(srgb["rendering"]["state"]["gl_state"]["framebuffer_srgb"], 0)

        # The qualified context does not dither its 8-bit RGBA8 target: a
        # spatially varying fill is byte-identical with the flag on and off.
        dithered = []
        for dither in (True, False):
            directory, document = support.copy("tiny-gl", support.scratch(self))
            self.set_resources(directory, document, {
                "shader-vertex": (
                    b"#version 120\nattribute vec2 in_POSITION;\n"
                    b"varying vec3 v_TINT;\n"
                    b"void main() { v_TINT = vec3(in_POSITION * 0.5 + 0.5, 0.5); "
                    b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n"),
                "shader-pixel": (
                    b"#version 120\nvarying vec3 v_TINT;\n"
                    b"void main() { gl_FragColor = vec4(v_TINT.r * 0.1, "
                    b"v_TINT.g * 0.2, 0.3, 0.4); }\n")})
            document["state"]["gl_state"]["dither"] = dither
            support.write_workload(directory, document)
            post, pixels = execute(directory, support.scratch(self))
            self.assertEqual(
                post["rendering"]["state"]["gl_state"]["dither"], dither)
            dithered.append(pixels)
        self.assertEqual(dithered[0], dithered[1])
        self.assertGreater(
            len({tuple(dithered[0][offset:offset + 4])
                 for offset in range(0, len(dithered[0]), 4)}), 1)

    def _require_sprite(self):
        try:
            with (root() / "workloads/sprite/input/workload.json").open("rb"):
                return
        except OSError:
            self.skipTest("sprite evidence is absent or unreadable")

    def test_sprite_probe_skips_when_sandbox_denies_read(self):
        with mock.patch("pathlib.Path.open", side_effect=PermissionError("seatbelt")):
            with self.assertRaises(unittest.SkipTest):
                self._require_sprite()

    def test_replay_refuses_unscheduled_bulk_gl_and_bounds_serialized_streams(self):
        fixture = support.FIXTURES / "tiny-gl"
        fake_host = support.scratch(self, prefix="fake-host-") / "eu4-gl-host"
        fake_host.write_bytes(b"host")
        bulk = support.scratch(self, prefix="bulk-gl-")
        (bulk / "workload.json").write_text(json.dumps({
            "format_version": 1, "targets": [{"id": "t0"}],
            "operations": [{"kind": "draw", "target": "t0"} for _ in range(17)],
        }))
        out_big = support.scratch(self, prefix="replay-big-")
        # JSON escaping crosses the inline limit while raw UTF-8 stays below it.
        non_ascii_stdout = json.dumps({"phase": "post", "note": "\U0001f600" * 180}, ensure_ascii=False) + "\n"
        big_stderr = "E" * 20000

        def fake_run(command, *, timeout, exit_code=0, execution="completed", reason="",
                     stdout=non_ascii_stdout, stderr=big_stderr):
            dest = Path(command[command.index("--out") + 1])
            (dest / "execution.json").write_text(json.dumps({"execution": execution, "reason": reason}))
            return subprocess.CompletedProcess(command, exit_code, stdout, stderr)

        with mock.patch("tools.replay.artifacts.source", return_value={"head": "0" * 40}):
            with mock.patch("tools.replay.process.run") as host_run:
                with self.assertRaisesRegex(EvidenceError, r"17 draws without observations.*16:0"):
                    replay("gl", bulk, support.scratch(self), binary=fake_host)
                host_run.assert_not_called()
            with mock.patch("tools.replay.process.run", return_value=subprocess.CompletedProcess(
                    [str(fake_host)], 2, "", "unknown mode\n")):
                with self.assertRaisesRegex(ReplayUnavailable, r"exit 2: unknown mode"):
                    replay("gl", fixture, support.scratch(self), binary=fake_host)
            for code, status, kw, pattern in (
                (-9, "completed", {}, r"signal 9"),
                (-9, "invalid_input", {}, r"signal 9"),
                (127, "completed", {}, r"exit code 127 disagrees"),
                (0, "unsupported", {}, r"exit code 0 disagrees"),
                (4, "failed", {"workload_admission": True}, r"failed during admission"),
                (4, "failed", {"capture_admission": True}, r"failed during admission"),
                (0, ["completed"], {}, r"unrecognizable"),
                (0, {"status": "completed"}, {}, r"unrecognizable"),
            ):
                with self.subTest(exit_code=code, execution=status, kw=kw):
                    with mock.patch("tools.replay.process.run", side_effect=lambda cmd, *, timeout,
                                    c=code, s=status: fake_run(cmd, timeout=timeout, exit_code=c,
                                                               execution=s, reason="boom", stdout="", stderr="")):
                        with self.assertRaisesRegex(ReplayUnavailable, pattern):
                            replay("gl", fixture, support.scratch(self), binary=fake_host, **kw)
            for code, status, kw in (
                (4, "failed", {}),
                (2, "invalid_input", {"workload_admission": True}),
                (3, "unsupported", {"workload_admission": True}),
            ):
                with self.subTest(ordinary=status, kw=kw):
                    with mock.patch("tools.replay.process.run", side_effect=lambda cmd, *, timeout,
                                    c=code, s=status: fake_run(cmd, timeout=timeout, exit_code=c,
                                                               execution=s, reason="domain", stdout="", stderr="")):
                        res = replay("gl", fixture, support.scratch(self), binary=fake_host, **kw)
                    self.assertEqual((res["ok"], res["execution"], res["exit_code"]), (False, status, code))
            with mock.patch("tools.replay.process.run", side_effect=fake_run):
                report = replay("gl", bulk, out_big, binary=fake_host, observations=[(16, 0)])
        self.assertTrue(report["ok"] and report["stdout_truncated"] and report["stderr_truncated"])
        self.assertEqual((report["stdout"], report["stderr"]), ("", ""))
        self.assertEqual(report["stdout_bytes"], len(non_ascii_stdout.encode("utf-8")))
        self.assertEqual(report["stderr_bytes"], len(big_stderr.encode("utf-8")))
        self.assertLess(len(json.dumps(report).encode("utf-8")), 32_768)
        self.assertEqual(support.replay_stdout(report), non_ascii_stdout)
        self.assertEqual(Path(report["stderr_file"]).read_text(encoding="utf-8"), big_stderr)

    def test_corrupted_sampled_texture_is_detected(self):
        support.host(self, "metal")
        from validation import qualify

        self._require_sprite()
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
            actual_origin="lower_left")
        self.assertFalse(statistics["exact"], statistics)
        self.assertGreater(statistics["mismatched_pixels"], 1000)

    def test_metal_refuses_unsupported_state(self):
        support.host(self, "metal")
        self._require_sprite()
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
            "unsupported sample count": (lambda d: (
                d["target"].update(samples=2, initialization="clear",
                                   clear_color=[0.0, 0.0, 0.0, 1.0]),
                d["target"].pop("initial_color", None),
                d["target"].pop("initial_layout", None),
                d["target"].pop("initial_origin", None)), "sample count"),
        }
        for name, (mutate, fragment) in cases.items():
            with self.subTest(case=name):
                support.refused(self, "sprite", "metal", mutate, "unsupported",
                                fragment)

    def test_program_identity_and_shader_semantics(self):
        support.hosts(self)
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
        self.assert_backend_exact(changed, changed_program, bytes([0, 255, 0, 128]) * 16)

        # An artifact belongs to its original program; there is no fallback.
        support.assert_refusal(self, "metal", baseline, changed_program,
                               "invalid_input", "identities")
        support.assert_refusal(self, "metal", baseline, None, "unsupported",
                               "no metal program matches")

    def test_translated_geometry_and_bindings(self):
        support.hosts(self)
        directory, document = support.copy("tiny-gl", support.scratch(self))
        positions = struct.pack("<6f", -4.0, -4.0, 4.0, -4.0, -1.0, 4.0)
        colours = struct.pack("<6f", -1.0, -1.0, 1.0, -1.0, -1.0, 1.0)
        support.add_resource(directory, document, "colours", colours)
        self.set_resources(directory, document, {
            "vertex-buffer": positions,
            "shader-vertex": (
                b"#version 120\n"
                b"attribute vec2 Position;\n"
                b"attribute vec2 Colour;\n"
                b"varying vec2 v_position;\n"
                b"varying vec2 v_colour;\n"
                b"void main() { vec2 p = Position * 0.25; v_position = p; "
                b"v_colour = Colour; gl_Position = vec4(p, -0.5, 1.0); }\n"),
            "shader-pixel": (
                b"#version 120\n"
                b"varying vec2 v_colour;\n"
                b"varying vec2 v_position;\n"
                b"void main() { gl_FragColor = vec4(step(0.0, v_colour.x), "
                b"step(0.0, v_colour.y), step(0.0, v_position.x), 1.0); }\n")})
        document["attributes"] = [
            support.attribute("Position", 0, "vertex-buffer", 2),
            support.attribute("Colour", 3, "colours", 2)]
        document["draw"] = {"mode": 4, "first": 0, "count": 3,
                            "indexed": False, "base_vertex": 0,
                            "instance_count": 1}
        program = support.translated(self, directory, document)
        green = bytes((0, 255, 0, 255))
        black = bytes((0, 0, 0, 255))
        blue = bytes((0, 0, 255, 255))
        magenta = bytes((255, 0, 255, 255))
        seed = bytes(4)
        expected = (seed + green + seed + seed + seed + green + seed + seed
                    + seed + black + blue + seed
                    + black + black + magenta + magenta)
        self.assert_backend_exact(directory, program, expected)

        # The same artifact consumes an interleaved Short4/float2 layout with a
        # nonzero offset and stride. Signed values, component truncation and
        # the ignored components reproduce the analytically known geometry.
        raw = ((-4, -4), (4, -4), (-1, 4))
        colour = ((-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0))
        interleaved = b"".join(
            struct.pack("<2f", *colour[index]) +
            struct.pack("<4h", *raw[index], 1234, -5678)
            for index in range(3))
        position = support.attribute("Position", 0, "vertex-buffer", 4,
                                     stride=16, offset=8)
        position["gl_type"] = 5122
        document["attributes"] = [
            position, support.attribute("Colour", 3, "vertex-buffer", 2,
                                        stride=16, offset=0)]
        document["resources"] = [
            record for record in document["resources"] if record["id"] != "colours"]
        self.set_resources(directory, document, {"vertex-buffer": interleaved})
        support.write_workload(directory, document)
        self.assert_backend_exact(directory, program, expected)

        # The triangle is CCW in window coordinates. Both winding conventions
        # and both cull faces must reproduce the expected image or the seed.
        for front, mode, visible in (
                (2305, 1029, True),   # CCW front, back-face culling
                (2304, 1029, False),  # CW front, back-face culling
                (2305, 1028, False),  # CCW front, front-face culling
                (2304, 1028, True)):  # CW front, front-face culling
            document["state"]["cull"] = {"enabled": True}
            document["state"]["gl_state"]["cull"] = {"front": front,
                                                     "mode": mode}
            support.write_workload(directory, document)
            self.assert_backend_exact(
                directory, program, expected if visible else bytes(16 * 4))

    def sampled_ordered_texture(self, base_level):
        """One 2x2 sampled texture at its declared base level over a quad."""
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "quad", support.quad_geometry())
        support.add_resource(directory, document, "shader-sample-vertex",
                             SAMPLE_VERTEX)
        support.add_resource(directory, document, "shader-sample-fragment",
                             SAMPLE_FRAGMENT)
        for identity, rgba in (("red", (255, 0, 0, 255)),
                               ("green", (0, 255, 0, 255))):
            support.add_resource(directory, document, identity, bytes(rgba) * 4)
        document["targets"] = [support.ordered_target("output")]
        document["programs"] = [{
            "id": "sample", "vertex": {"source": "shader-sample-vertex"},
            "fragment": {"source": "shader-sample-fragment"}}]
        document["textures"] = [{
            "id": "image", "target": 3553, "base_level": base_level,
            "max_level": base_level,
            "levels": [{"level": base_level, "width": 2, "height": 2,
                        "internal_format": 32856, "layout": "RGBA8",
                        "compressed": False, "row_stride": 8,
                        "data": "red"}]}]
        draw = support.draw_operation(
            "output", "sample", attributes=[support.attribute(buffer="quad")],
            texture_bindings=[{"unit": 0, "texture": "image",
                               "sampler": support.nearest_sampler()}],
            samplers=[{"name": "MapSampler", "unit": 0}])
        return directory, document, draw

    def test_ordered_texture_transitions(self):
        # The allocation maps a declared base level to native level zero, so an
        # update at that level must reach the sampled storage. An update is
        # visible to later draws and across a frame boundary, and
        # destroy/recreate preserves both the attachment and either submission.
        support.hosts(self)
        red = bytes([255, 0, 0, 255]) * 4
        green = bytes([0, 255, 0, 255]) * 4

        def update(level):
            return {"kind": "texture_update", "texture": "image",
                    "level": level, "data": "green"}

        def recreate(draw, boundary):
            return ([draw] + ([{"kind": "frame"}] if boundary else [])
                    + [{"kind": "texture_destroy", "texture": "image"},
                       {"kind": "texture_recreate", "texture": "image",
                        "data": "green"}, draw])

        cases = [
            ("nonzero base level update", 1,
             lambda draw, boundary: [draw, update(1), draw], None),
            ("ordered update across a frame", 0,
             lambda draw, boundary: [draw, update(0), draw,
                                     {"kind": "frame"}, draw], (0, 2, 4)),
            ("destroy and recreate", 0, recreate, "last"),
        ]
        for name, base_level, plan, schedule in cases:
            for boundary in ((True, False) if schedule == "last" else (False,)):
                with self.subTest(case=name, boundary=boundary):
                    directory, document, draw = self.sampled_ordered_texture(
                        base_level)
                    document["operations"] = operations = plan(draw, boundary)
                    document["output"] = "output"
                    support.write_workload(directory, document)
                    if schedule == "last":
                        expected = (0, len(operations) - 1)
                    elif schedule is None:
                        expected = ()
                    else:
                        expected = schedule
                    program = support.translate(self, directory)
                    for backend, origin, out, _, manifest in self.backend_runs(
                            directory, program,
                            [(operation, 0) for operation in expected]):
                        self.assertEqual(self.result_pixels(out, origin), green * 4,
                                         (name, boundary, backend))
                        for operation in expected:
                            self.assertEqual(
                                observed(out, manifest, operation),
                                red * 4 if operation == 0 else green * 4,
                                (name, boundary, backend, operation))


    def test_incremental_execution_matches_the_ordered_replay(self):
        # The direct host initialises from a seed that declares only a program
        # and target, then creates resources, executes newly supplied typed
        # operations and observes. The same sequence replayed as an immutable
        # ordered workload must agree at every observation.
        direct = support.direct(self)
        output = support.scratch(self)
        completed = subprocess.run(
            [str(direct), "--incremental", "--input",
             str(support.FIXTURES / "tiny-gl"), "--out", str(output)],
            capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0,
                         (completed.stdout, completed.stderr))
        self.assertTrue((output / "incremental.bgra").is_file(),
                        completed.stderr)
        self.assertTrue((output / "incremental-metal.bgra").is_file(),
                        completed.stderr)

    def test_buffer_recreation_changes_the_effective_extent(self):
        # A larger declared buffer recreated with a smaller payload is refused
        # for a draw whose span no longer fits; a smaller declared buffer
        # recreated larger is valid for the same draw.
        base_directory, base_document = support.copy(
            "tiny-gl", support.scratch(self))
        support.as_ordered(base_document)
        support.write_workload(base_directory, base_document)
        base_out, _, _ = support.replay_run(self, "gl", base_directory)
        reference = self.result_pixels(base_out, "lower_left")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        support.as_ordered(document)
        support.add_resource(directory, document, "tiny", b"\x00" * 8)
        document["operations"] = [
            {"kind": "buffer_destroy", "buffer": "vertex-buffer"},
            {"kind": "buffer_recreate", "buffer": "vertex-buffer",
             "data": "tiny"},
            dict(document["operations"][0])]
        support.write_workload(directory, document)
        support.assert_refusal(self, "gl", directory, None, "invalid_input",
                               "span runs past")

        directory, document = support.copy("tiny-gl", support.scratch(self))
        support.as_ordered(document)
        support.add_resource(
            directory, document, "full",
            (support.FIXTURES / "tiny-gl/blobs/vertex.bin").read_bytes())
        support.add_resource(directory, document, "tiny", b"\x00" * 8)
        tiny = next(r for r in document["resources"] if r["id"] == "tiny")
        vertex = next(r for r in document["resources"]
                      if r["id"] == "vertex-buffer")
        vertex.update(blob=tiny["blob"], bytes=tiny["bytes"],
                      sha256=tiny["sha256"])
        document["operations"] = [
            {"kind": "buffer_destroy", "buffer": "vertex-buffer"},
            {"kind": "buffer_recreate", "buffer": "vertex-buffer",
             "data": "full"},
            dict(document["operations"][0])]
        support.write_workload(directory, document)
        self.assert_backend_exact(directory, None, reference)

    def test_indexed_recreation_consumes_the_recreated_indices(self):
        # The indexed draw decodes recreated indices without an intervening
        # update; an indexed update after recreation applies to the new
        # allocation. Both produce the fixture's reference image.
        directory, document, reference = support.ordered_continuity(
            support.scratch(self))
        self.replace_update(document, lambda write: [
            {"kind": "buffer_destroy", "buffer": write["buffer"]},
            {"kind": "buffer_recreate", "buffer": write["buffer"],
             "data": write["data"]}])
        support.write_workload(directory, document)
        self.assert_backend_exact(directory, None, reference)

        directory, document, reference = support.ordered_continuity(
            support.scratch(self))
        self.replace_update(document, lambda write: [
            {"kind": "buffer_destroy", "buffer": write["buffer"]},
            {"kind": "buffer_recreate", "buffer": write["buffer"],
             "data": "indices"},
            dict(write)])
        support.write_workload(directory, document)
        self.assert_backend_exact(directory, None, reference)

        # Recreated indices that reference a vertex outside the buffer are
        # refused by the same temporal range validation.
        directory, document, _ = support.ordered_continuity(
            support.scratch(self))
        support.add_resource(directory, document, "wide-indices",
                             struct.pack("<6H", 0, 1, 2, 9, 9, 9))
        self.replace_update(document, lambda _write: [
            {"kind": "buffer_destroy", "buffer": "indices"},
            {"kind": "buffer_recreate", "buffer": "indices",
             "data": "wide-indices"}])
        support.write_workload(directory, document)
        support.assert_refusal(self, "gl", directory, None, "invalid_input",
                               "span runs past")

    def test_indexed_draws_add_the_base_vertex(self):
        # Indices shifted up by one with a base vertex of -1 draw the same
        # vertices; a backend that dropped the base vertex would run past them.
        directory, document, reference = support.ordered_continuity(
            support.scratch(self))
        support.replace_resource(directory, document, "indices-full",
                                 struct.pack("<6H", 1, 2, 3, 4, 5, 6))
        for operation in document["operations"]:
            if operation.get("draw", {}).get("indexed"):
                operation["draw"]["base_vertex"] = -1
        support.write_workload(directory, document)
        self.assert_backend_exact(directory, None, reference)

    def test_ordered_buffer_contents_transition(self):
        # An update changes contents without changing identity; destroy and
        # recreate preserves the attachment. The original geometry fills the
        # whole target red, the left-half geometry fills only the left green,
        # and the retained red right half proves the attachment survived.
        support.hosts(self)
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "vertices",
                             support.quad_geometry())
        support.add_resource(directory, document, "left-quad",
                             support.quad_geometry(-1.0, -1.0, 0.0, 1.0))
        support.fill_program(directory, document)
        support.add_resource(directory, document, "u-red",
                             struct.pack("<4f", 1.0, 0.0, 0.0, 1.0))
        support.add_resource(directory, document, "u-green",
                             struct.pack("<4f", 0.0, 1.0, 0.0, 1.0))
        document["targets"] = [support.ordered_target("output")]

        def draw(colour):
            return support.draw_operation(
                "output", "fill", attributes=[support.attribute(buffer="vertices")],
                uniforms=[support.colour_uniform("u_Color", colour)])

        red = bytes([255, 0, 0, 255])
        green = bytes([0, 255, 0, 255])
        recreated = b"".join([green * 2 + red * 2 for _ in range(4)])
        for name, transition in (
                ("update", [{"kind": "buffer_update", "buffer": "vertices",
                             "offset": 0, "data": "left-quad"}]),
                ("destroy and recreate", [
                    {"kind": "buffer_destroy", "buffer": "vertices"},
                    {"kind": "buffer_recreate", "buffer": "vertices",
                     "data": "left-quad"}])):
            with self.subTest(case=name):
                document["operations"] = [draw("u-red"), *transition,
                                          draw("u-green")]
                document["output"] = "output"
                support.write_workload(directory, document)
                last = len(document["operations"]) - 1
                program = support.translate(self, directory)
                for backend, origin, out, _, manifest in self.backend_runs(
                        directory, program, [(0, 0), (last, 0)]):
                    self.assertEqual(observed(out, manifest, 0), red * 16,
                                     (name, backend))
                    self.assertEqual(observed(out, manifest, last), recreated,
                                     (name, backend))
                    self.assertEqual(self.result_pixels(out, origin), recreated,
                                     (name, backend))

    def test_translated_sampled_texture(self):
        support.hosts(self)
        texels = bytes([255, 0, 0, 255, 0, 255, 0, 192,
                        0, 0, 255, 128, 255, 255, 0, 64])
        directory, document, identities = self.sampled_workload(
            support.nearest_sampler(), [texels])
        document["textures"] = [{"id": "image", "target": 3553,
                                 "base_level": 0, "max_level": 1000,
                                 "levels": [{"level": 0, "width": 2, "height": 2,
                                             "internal_format": 32856,
                                             "layout": "RGBA8",
                                             "compressed": False,
                                             "row_stride": 8,
                                             "data": identities[0]}]}]
        document["texture_bindings"][0]["unit"] = 3
        document["samplers"][0]["unit"] = 3
        program = support.translated(self, directory, document)
        red, green, blue, yellow = (
            texels[index:index + 4] for index in range(0, len(texels), 4))
        # canonical_pixels is top-left: the top half samples the uploaded
        # second row, the bottom half the first row.
        expected = image_rows([blue, yellow], [red, green], repeat=2)
        self.assert_backend_exact(directory, program, expected)

        # The reflected texture interface is part of executable admission.
        unsupported_texture = (
            b"#include <metal_stdlib>\nusing namespace metal;\n"
            b"struct fin { float2 uv [[user(locn0)]]; };\n"
            b"fragment float4 fragment_main(fin in [[stage_in]],\n"
            b"    texture2d<uint> tex [[texture(3)]], sampler s [[sampler(3)]]) {\n"
            b"    return float4(tex.sample(s, in.uv).x);\n}\n")
        support.assert_refusal(
            self, "metal", directory,
            self.mutate(program, entry=0, mutation=self.stage_mutation("fragment",
                                            lambda body: unsupported_texture)),
            "unsupported", "texture interface")

        # A translated sampled texture cannot use unobserved sampler state.
        document["texture_bindings"][0]["sampler"].pop("gl_sampler")
        support.write_workload(directory, document)
        support.assert_refusal(self, "metal", directory, program,
                               "unsupported", "captured gl sampler")

    def test_translated_derivative_sign(self):
        support.hosts(self)
        directory, document, _identities = self.sampled_workload(
            support.nearest_sampler())
        document["textures"] = []
        document["texture_bindings"] = []
        document["samplers"] = []
        support.replace_resource(
            directory, document, "shader-sample-vertex",
            b"#version 120\nattribute vec2 in_POSITION;\n"
            b"varying vec2 v_uv;\n"
            b"void main() { v_uv = in_POSITION * 0.5 + 0.5; "
            b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        support.replace_resource(
            directory, document, "shader-sample-fragment",
            b"#version 120\nvarying vec2 v_uv;\n"
            b"void main() { gl_FragColor = vec4(dFdx(v_uv).x, "
            b"dFdy(v_uv).y, fwidth(v_uv).x, 1.0); }\n")
        program = support.translated(self, directory, document)
        gl = self.canonical(self.execute("gl", directory), "lower_left")
        for drawable, origin in ((False, "lower_left"), (True, "top_left")):
            with self.subTest(drawable=drawable):
                document["target"]["drawable"] = drawable
                support.write_workload(directory, document)
                metal = self.execute("metal", directory, program)
                self.assertEqual(self.canonical(metal, origin), gl)

    def test_rgb8_target_alpha_semantics(self):
        support.hosts(self)
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "quad", support.quad_geometry())
        support.fill_program(directory, document, "fill")
        support.add_resource(directory, document, "shader-sample-vertex", SAMPLE_VERTEX)
        support.add_resource(directory, document, "shader-sample-fragment", SAMPLE_FRAGMENT)
        support.add_resource(directory, document, "u-green",
                             struct.pack("<4f", 0.0, 1.0, 0.0, 0.25))
        document["programs"].append(
            {"id": "sample", "vertex": {"source": "shader-sample-vertex"},
             "fragment": {"source": "shader-sample-fragment"}})
        document["targets"] = [
            {"id": "scene", "width": 4, "height": 4,
             "internal_format": 0x8051, "samples": 1, "depth_bits": 0,
             "stencil_bits": 0, "color_bits": [8, 8, 8, 0], "srgb": False,
             "initialization": "clear", "clear_color": [0.0, 0.0, 1.0, 0.5],
             "color_texture": "surface"},
            support.ordered_target("output", clear=(0, 0, 0, 1))]
        document["textures"] = [{"id": "surface", "target": 3553,
                                 "base_level": 0, "max_level": 0,
                                 "levels": []}]
        attribute = support.attribute(buffer="quad")
        document["operations"] = [
            {"kind": "clear", "target": "scene", "mask": 0x4000,
             "color": [1.0, 0.0, 0.0, 0.25], "depth": 1.0, "stencil": 0,
             "state": support.render_state(color_mask=[1, 1, 1, 0])},
            {"kind": "clear", "target": "scene", "mask": 0x4000,
             "color": [0.0, 0.0, 1.0, 0.0], "depth": 1.0, "stencil": 0,
             "state": support.render_state(color_mask=[0, 0, 0, 1])},
            support.draw_operation(
                "scene", "fill", attributes=[attribute],
                state=support.render_state(scissor=[0, 2, 4, 2]),
                uniforms=[{"name": "u_Color", "type": "float",
                           "components": 4, "elements": 1,
                           "buffer": "u-green"}]),
            support.draw_operation(
                "output", "sample", attributes=[attribute],
                texture_bindings=[{"unit": 0, "texture": "surface",
                                   "sampler": support.nearest_sampler()}],
                samplers=[{"name": "MapSampler", "unit": 0}])]
        document["output"] = "output"
        program = support.translated(self, directory, document)
        self.assert_backend_exact(
            directory, program, bytes([0, 255, 0, 255]) * 8 + bytes([255, 0, 0, 255]) * 8)

    def attribute_workload(self, vertex: bytes, fragment: bytes, attributes,
                           resources, uniforms=()):
        """One ordered fill draw over a supplied vertex-attribute layout."""
        directory, document = support.ordered_fixture(support.scratch(self))
        if "quad" not in resources:
            support.add_resource(directory, document, "quad",
                                 support.quad_geometry())
        for identity, body in resources.items():
            support.add_resource(directory, document, identity, body)
        document["programs"] = [
            {"id": "fill", "vertex": {"source": "vertex"},
             "fragment": {"source": "fragment"}}]
        document["targets"] = [support.ordered_target("t")]
        document["operations"] = [support.draw_operation(
            "t", "fill", attributes=attributes, uniforms=list(uniforms))]
        document["output"] = "t"
        support.write_workload(directory, document)
        return directory

    def test_scalar_uniform_excess_elements_are_refused(self):
        support.host(self, "gl")
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "quad",
                             support.quad_geometry())
        support.add_resource(
            directory, document, "uniform",
            struct.pack("<4f", 1.0, 0.0, 0.0, 1.0) * 2)
        support.add_resource(
            directory, document, "scalar-vertex",
            b"#version 120\nattribute vec2 in_POSITION;\n"
            b"void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        support.add_resource(
            directory, document, "scalar-fragment",
            b"#version 120\nuniform vec4 Tint;\n"
            b"void main() { gl_FragColor = Tint; }\n")
        document["programs"] = [{"id": "p", "vertex": {"source": "scalar-vertex"},
                                 "fragment": {"source": "scalar-fragment"}}]
        document["targets"] = [support.ordered_target("output")]
        document["output"] = "output"
        document["operations"] = [support.draw_operation(
            "output", "p", attributes=[support.attribute(buffer="quad")],
            uniforms=[{"name": "Tint", "type": "float", "components": 4,
                       "elements": 2, "buffer": "uniform"}])]
        support.write_workload(directory, document)
        refused = replay("gl", directory, support.scratch(self))
        self.assertEqual(refused["execution"], "unsupported", refused)
        self.assertIn("disagrees with the linked interface", refused["reason"])

    def test_translated_normalized_and_constant_attributes(self):
        vertex = (
            b"#version 120\nattribute vec2 in_POSITION;\n"
            b"attribute vec4 in_COLOR;\nvarying vec4 v_color;\n"
            b"void main() { v_color = in_COLOR; "
            b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        fragment = (
            b"#version 120\nvarying vec4 v_color;\n"
            b"void main() { gl_FragColor = v_color; }\n")
        for name, color, expected in (
                ("normalized", {"location": 1, "name": "in_COLOR",
                                "enabled": True, "normalized": True,
                                "integer": False, "components": 4,
                                "gl_type": 5121, "stride": 4, "offset": 0,
                                "divisor": 0, "buffer": "colors"},
                 bytes([0, 128, 255, 255])),
                ("constant", {"location": 1, "name": "in_COLOR",
                              "enabled": False, "components": 1,
                              "constant_value": [0.0, 1.0, 0.0, 1.0]},
                 bytes([0, 255, 0, 255]))):
            with self.subTest(name=name):
                support.host(self, "gl")
                support.host(self, "metal")
                directory = self.attribute_workload(
                    vertex, fragment,
                    [support.attribute(buffer="quad"), color],
                    {"colors": bytes([0, 128, 255, 255]) * 6,
                     "vertex": vertex, "fragment": fragment})
                self.assert_backend_exact(
                    directory, support.translate(self, directory), expected * 16)

    def test_translated_attribute_default_component(self):
        support.hosts(self)
        for supplied, declared in ((1, 2), (2, 3), (2, 4), (3, 4)):
            with self.subTest(supplied=supplied, declared=declared):
                values = b"".join(
                    struct.pack("<%df" % supplied,
                                1.0, *([0.0] * (supplied - 1)))
                    for _ in range(6))
                y = "in_VALUE.y" if declared >= 2 else "0.0"
                z = "in_VALUE.z" if declared >= 3 else "0.0"
                w = "in_VALUE.w" if declared >= 4 else "1.0"
                vertex = (f"#version 120\nattribute vec2 in_POSITION;\n"
                          f"attribute vec{declared} in_VALUE;\n"
                          f"varying vec4 v_color;\n"
                          f"void main() {{\n"
                          f"  v_color = vec4(in_VALUE.x, {y}, {z}, {w});\n"
                          f"  gl_Position = vec4(in_POSITION, 0.0, 1.0);\n"
                          f"}}\n").encode()
                fragment = (b"#version 120\nvarying vec4 v_color;\n"
                            b"void main() { gl_FragColor = v_color; }\n")
                value_attribute = dict(
                    support.attribute(name="in_VALUE", location=1,
                                      buffer="value"),
                    components=supplied, gl_type=5126, stride=supplied * 4)
                directory = self.attribute_workload(
                    vertex, fragment,
                    [support.attribute(buffer="quad"), value_attribute],
                    {"value": values, "vertex": vertex, "fragment": fragment})
                program = support.translate(self, directory)
                self.assertEqual(
                    support.artifact(program)["attributes"]["in_VALUE"]
                    ["components"], supplied)
                self.assertIn("in_VALUE_raw",
                              (program.parent / "program-0/vertex.glsl").read_text())
                self.assert_backend_exact(
                    directory, program, bytes([255, 0, 0, 255]) * 16)

    def test_translated_short_attributes(self):
        for components, shader_expression, stride in (
                (2, "in_POSITION / 32767.0", 4),
                (4, "in_POSITION.xy / 32767.0", 8)):
            with self.subTest(components=components):
                support.host(self, "gl")
                support.host(self, "metal")
                quad = struct.unpack("<12f", support.quad_geometry())
                values = b"".join(
                    struct.pack(
                        "<%dh" % components,
                        *([int(round(quad[vertex * 2] * 32767)),
                           int(round(quad[vertex * 2 + 1] * 32767))]
                          + ([0, 32767] if components == 4 else [])))
                    for vertex in range(6))
                vertex = ("#version 120\nattribute vec%d in_POSITION;\n"
                          "void main() { gl_Position = vec4(%s, 0.0, 1.0); }\n"
                          % (components, shader_expression)).encode()
                attribute = dict(support.attribute(buffer="quad"),
                                 components=components, gl_type=5122,
                                 stride=stride)
                directory = self.attribute_workload(
                    vertex, FILL_COLOUR_FRAGMENT, [attribute],
                    {"quad": values, "vertex": vertex,
                     "fragment": FILL_COLOUR_FRAGMENT,
                     "u-red": struct.pack("<4f", 1.0, 0.0, 0.0, 1.0)},
                    uniforms=[{"name": "u_Color", "type": "float",
                               "components": 4, "elements": 1,
                               "buffer": "u-red"}])
                self.assert_backend_exact(
                    directory, support.translate(self, directory),
                    bytes([255, 0, 0, 255]) * 16)

    def test_translated_cube_sampling(self):
        support.hosts(self)
        directory, document, _identities = self.sampled_workload(
            support.nearest_sampler())
        support.add_resource(directory, document, "face",
                             bytes([255, 0, 0, 255]))
        support.replace_resource(
            directory, document, "shader-sample-fragment",
            b"#version 120\nuniform samplerCube MapSampler;\n"
            b"varying vec2 v_uv;\n"
            b"void main() { gl_FragColor = textureCube(MapSampler, "
            b"vec3(1.0, 0.0, 0.0)); }\n")
        document["textures"] = [{
            "id": "cube", "target": 0x8513, "base_level": 0, "max_level": 0,
            "levels": [{"level": 0, "width": 1, "height": 1,
                        "internal_format": 32856, "layout": "RGBA8",
                        "compressed": False, "row_stride": 4,
                        "faces": [{"face": face, "data": "face"}
                                  for face in range(6)]}]}]
        document["texture_bindings"] = [{"unit": 0, "texture": "cube",
                                          "sampler": support.nearest_sampler()}]
        program = support.translated(self, directory, document)
        self.assert_backend_exact(
            directory, program, bytes([255, 0, 0, 255]) * 16)

    def test_translated_vertex_stage_sampling(self):
        support.hosts(self)
        directory, document, identities = self.sampled_workload(
            support.nearest_sampler(), [bytes([255, 0, 0, 255])])
        support.replace_resource(
            directory, document, "shader-sample-vertex",
            b"#version 120\nuniform sampler2D MapSampler;\n"
            b"attribute vec2 in_POSITION;\nvarying vec4 v_color;\n"
            b"void main() { v_color = texture2D(MapSampler, vec2(0.5)); "
            b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        support.replace_resource(
            directory, document, "shader-sample-fragment",
            b"#version 120\nvarying vec4 v_color;\n"
            b"void main() { gl_FragColor = v_color; }\n")
        document["textures"] = [{
            "id": "image", "target": 3553, "base_level": 0, "max_level": 1000,
            "levels": [{"level": 0, "width": 1, "height": 1,
                        "internal_format": 32856, "layout": "RGBA8",
                        "compressed": False, "row_stride": 4,
                        "data": identities[0]}]}]
        program = support.translated(self, directory, document)
        self.assert_backend_exact(
            directory, program, bytes([255, 0, 0, 255]) * 16)

    def test_translated_target_sampler_parameter(self):
        support.hosts(self)
        directory, document, reference = support.ordered_continuity(
            support.scratch(self))
        support.replace_resource(
            directory, document, "shader-sample-fragment",
            b"#version 120\nuniform sampler2D MapSampler;\nvarying vec2 v_uv;\n"
            b"vec4 fetch(sampler2D map, vec2 coords) { "
            b"return texture2D(map, coords); }\n"
            b"void main() { gl_FragColor = fetch(MapSampler, v_uv); }\n")
        program = support.translated(self, directory, document)
        self.assert_backend_exact(directory, program, reference)

    def test_translated_uniform_bindings_and_shared_samplers(self):
        support.hosts(self)
        directory, document = self.binding_workload()
        program = support.translate(self, directory)
        artifact = support.artifact(program)
        self.assertEqual(artifact["samplers"], [
            {"name": "First", "unit": 3, "stages": 2},
            {"name": "Second", "unit": 7, "stages": 2}])
        self.assertEqual(artifact["uniforms"], {
            "binding": 30,
            "members": [
                {"name": "Alpha", "components": 1, "stages": 2, "offset": 0,
                 "array_length": 0, "captured_elements": 1},
                {"name": "Tint", "components": 3, "stages": 3, "offset": 16,
                 "array_length": 0, "captured_elements": 1},
                {"name": "UVScale", "components": 2, "stages": 1, "offset": 32,
                 "array_length": 0, "captured_elements": 1},
                {"name": "Weights", "components": 4, "stages": 2, "offset": 48,
                 "array_length": 0, "captured_elements": 1}]})

        expected = image_rows([(0, 32, 191, 96), (64, 64, 0, 0)],
                              [(64, 96, 0, 32), (0, 127, 0, 64)], repeat=2)
        self.assert_backend_exact(directory, program, expected)

        # The same executable rejects malformed metadata and a reflective
        # interface that no longer agrees with the admitted layout.
        member = lambda index, **update: (
            lambda _, d: d["uniforms"]["members"][index].update(update))
        mutations = {
            "shifted uniform offset": (member(1, offset=20), "invalid_input",
                                       "16-byte-slot"),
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
        self.assert_mutations(directory, program, mutations)

        # Uniform values are prepared resources, not part of the executable:
        # changing Alpha alters only the alpha channel and needs no new
        # translation.
        self.set_resources(directory, document,
                           {"uniform-alpha": struct.pack("<f", 0.25)})
        support.write_workload(directory, document)
        varying = image_rows([(0, 32, 191, 48), (64, 64, 0, 0)],
                             [(64, 96, 0, 16), (0, 127, 0, 32)], repeat=2)
        self.assert_backend_exact(directory, program, varying)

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
        self.assert_backend_exact(directory, program, wrapped)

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
        self.assert_backend_exact(directory, program, shared)

    def test_translated_uniform_array_layout(self):
        support.hosts(self)
        directory, document, _identities = self.sampled_workload(
            support.nearest_sampler(), [])
        document["texture_bindings"] = []
        document["samplers"] = []
        support.add_resource(directory, document, "array-vertex", (
            b"#version 120\n"
            b"attribute vec2 in_POSITION;\n"
            b"uniform vec4 Palette[9];\n"
            b"varying vec2 v_uv;\n"
            b"void main() { v_uv = in_POSITION * 0.5 + 0.5; "
            b"gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n"))
        support.add_resource(directory, document, "array-fragment", (
            b"#version 120\n"
            b"#define float4 vec4\n"
            b"#define PALETTE_LENGTH 9\n"
            b"uniform float Alpha;\n"
            b"uniform float4 Palette[PALETTE_LENGTH];\n"
            b"uniform vec4 Tail;\n"
            b"varying vec2 v_uv;\n"
            b"void main() {\n"
            b"    int index = v_uv.x < 0.5 ? 0 : 8;\n"
            b"    gl_FragColor = Palette[index] * Tail * Alpha;\n"
            b"}\n"))
        document["program"] = {"vertex": {"source": "array-vertex"},
                               "fragment": {"source": "array-fragment"}}
        palette = [(1.0, 0.0, 0.0, 1.0)]
        palette += [(index / 32.0, 0.5, 0.25, 1.0) for index in range(1, 8)]
        palette += [(0.0, 1.0, 0.0, 1.0)]

        def palette_payload(values):
            return b"".join(struct.pack("<4f", *value) for value in values)

        values = palette_payload(palette)
        support.add_resource(directory, document, "uniform-alpha",
                             struct.pack("<f", 1.0))
        support.add_resource(directory, document, "uniform-palette", values)
        support.add_resource(directory, document, "uniform-tail",
                             struct.pack("<4f", 1.0, 1.0, 1.0, 0.5))
        document["uniforms"] = [
            {"name": "Alpha", "type": "float", "components": 1, "elements": 1,
             "buffer": "uniform-alpha"},
            {"name": "Palette", "type": "float", "components": 4,
             "elements": 9, "buffer": "uniform-palette"},
            {"name": "Tail", "type": "float", "components": 4, "elements": 1,
             "buffer": "uniform-tail"}]
        program = support.translated(self, directory, document)
        self.assertEqual(support.artifact(program)["uniforms"], {
            "binding": 30,
            "members": [
                {"name": "Alpha", "components": 1, "stages": 2, "offset": 0,
                 "array_length": 0, "captured_elements": 1},
                {"name": "Palette", "components": 4, "stages": 2, "offset": 16,
                 "array_length": 9, "captured_elements": 9},
                {"name": "Tail", "components": 4, "stages": 2, "offset": 160,
                 "array_length": 0, "captured_elements": 1}]})
        self.assertNotIn("EU4UniformBlock",
                         (program.parent / "program-0/vertex.glsl").read_text())

        def expected(left, right):
            row = bytes(left) * 2 + bytes(right) * 2
            return row * 4

        red, green = (255, 0, 0, 128), (0, 255, 0, 128)
        self.assert_backend_exact(directory, program, expected(red, green))

        # Omission prepares the real target and program, skips the draw and
        # reads the prepared attachment itself.
        omission_out = support.scratch(self)
        report = replay("metal", directory, omission_out, program=program,
                        omit=True)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["gpu"]["mode"], "omit")
        self.assertTrue(report["gpu"]["prepared"])
        self.assertFalse(report["gpu"]["completed"])
        self.assertEqual((omission_out / "result.bgra").read_bytes(),
                         bytes(16 * 4))

        # The executable is reusable: changing only the last captured element
        # changes only the half that selects it, so element stride, later
        # elements and the following member are all exercised.
        changed = list(palette)
        changed[8] = (0.0, 0.0, 1.0, 1.0)
        self.set_resources(directory, document,
                           {"uniform-palette": palette_payload(changed)})
        support.write_workload(directory, document)
        self.assert_backend_exact(directory, program,
                                    expected(red, (0, 0, 255, 128)))

        # Truncating both the captured metadata and payload keeps the workload
        # valid, so the backend refuses the disagreement with the executable.
        document["uniforms"][1]["elements"] = 8
        self.set_resources(directory, document,
                           {"uniform-palette": values[:128]})
        support.write_workload(directory, document)
        support.assert_refusal(self, "metal", directory, program,
                               "invalid_input", "requires 9")
        document["uniforms"][1]["elements"] = 9
        self.set_resources(directory, document, {"uniform-palette": values})
        support.write_workload(directory, document)

        member = lambda index, **update: (
            lambda _, d: d["uniforms"]["members"][index].update(update))
        mutations = {
            "derived array length": (
                member(1, array_length=8, captured_elements=8),
                "invalid_input", "16-byte-slot"),
            "reflected array length": (
                self.stage_mutation("fragment", lambda body: body.replace(
                    b"float4 Palette[9]", b"float4 Palette[8]")),
                "unsupported", "admitted layout"),
            "reflected element type": (
                self.stage_mutation(
                    "fragment",
                    lambda body: re.sub(
                        rb"(\w+)\.Palette\[index\]",
                        rb"float4(\1.Palette[index])",
                        body.replace(b"float4 Palette[9]",
                                     b"int4 Palette[9]"))),
                "unsupported", "admitted layout"),
        }
        self.assert_mutations(directory, program, mutations)

    def binding_workload(self):
        """The combined ordinary-uniform and multiple-sampler fixture."""
        sampler = support.nearest_sampler()
        directory, document, identities = self.sampled_workload(
            sampler,
            [bytes([255, 0, 0, 64, 0, 254, 0, 128,
                    0, 0, 255, 192, 255, 254, 0, 0]),
             bytes([0, 192, 0, 64, 0, 254, 0, 128,
                    0, 64, 0, 192, 0, 128, 0, 0])])
        support.add_resource(directory, document, "binding-vertex", (
            b"#version 120\n"
            b"attribute vec2 Position;\n"
            b"uniform vec2 UVScale;\n"
            b"uniform vec3 Tint;\n"
            b"varying vec2 v_uv;\n"
            b"varying float v_gain;\n"
            b"void main() { v_uv = Position * UVScale + vec2(0.5); "
            b"v_gain = Tint.x + 2.0 * Tint.z; "
            b"gl_Position = vec4(Position, 0.0, 1.0); }\n"))
        support.add_resource(directory, document, "binding-fragment", (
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
            b"b.a * Alpha) * Weights; }\n"))
        document["program"] = {"vertex": {"source": "binding-vertex"},
                               "fragment": {"source": "binding-fragment"}}
        document["attributes"] = [support.attribute("Position", buffer="quad")]
        document["textures"] = [
            {"id": identity, "target": 3553, "base_level": 0,
             "max_level": 1000,
             "levels": [{"level": 0, "width": 2, "height": 2,
                         "internal_format": 32856, "layout": "RGBA8",
                         "compressed": False, "row_stride": 8,
                         "data": data}]}
            for identity, data in zip(("image", "second"), identities)]
        document["texture_bindings"] = [
            {"unit": 3, "texture": "image", "sampler": dict(sampler)},
            {"unit": 7, "texture": "second", "sampler": dict(sampler)}]
        document["samplers"] = [{"name": "First", "unit": 3},
                                {"name": "Second", "unit": 7}]
        uniforms = {
            "uniform-alpha": struct.pack("<f", 0.5),
            "uniform-tint": struct.pack("<3f", 0.25, 1.0, 0.375),
            "uniform-uvscale": struct.pack("<2f", 0.5, 0.5),
            "uniform-weights": struct.pack("<4f", 0.25, 0.5, 0.75, 1.0)}
        for identity, body in uniforms.items():
            support.add_resource(directory, document, identity, body)
        document["uniforms"] = [
            {"name": "Alpha", "type": "float", "components": 1, "elements": 1,
             "buffer": "uniform-alpha"},
            {"name": "Tint", "type": "float", "components": 3, "elements": 1,
             "buffer": "uniform-tint"},
            {"name": "UVScale", "type": "float", "components": 2, "elements": 1,
             "buffer": "uniform-uvscale"},
            {"name": "Weights", "type": "float", "components": 4, "elements": 1,
             "buffer": "uniform-weights"}]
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
        program = support.translated(self, directory, document)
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
                    self.assertEqual(self.canonical(actual, "lower_left"),
                                     bytes(expected))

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
        self.assert_mutations(directory, program, cases)

        # Reconstructed-only scientific exceptions and unobserved state do not
        # extend to translated programs. A translated program applies its
        # captured cull state and refuses only the unrepresentable values; it
        # never inherits the Sprite assumption.
        def unrepresentable_cull(document):
            document["state"]["cull"] = {"enabled": True,
                                         "effect_unobserved": True}
            document["state"]["gl_state"]["cull"]["mode"] = 0x0408

        for name, mutate, reason in (
                ("unrepresentable cull face", unrepresentable_cull,
                 "cull face"),
                ("missing gl state", lambda document: document["state"].pop(
                    "gl_state"), "captured gl render state")):
            with self.subTest(case=name):
                support.refused(self, "tiny-gl", "metal", mutate, "unsupported",
                                reason, program=program)

        malformed = support.scratch(self) / "program.json"
        malformed.write_text("{")
        support.assert_refusal(self, "metal", directory, malformed,
                               "invalid_input", "json")

    def test_ordered_program_index_admission(self):
        support.host(self, "metal")
        directory, _document, _reference = support.ordered_continuity(support.scratch(self))
        program = support.translate(self, directory)

        cases = {
            "duplicate program entry": (
                lambda document: document["programs"][1].update(program=0),
                "invalid_input", "duplicated", None),
            "program index outside the table": (
                lambda document: document["programs"][1].update(program=2),
                "invalid_input", "outside", None),
            "unconfined artifact path": (
                lambda document: document["programs"][0].update(
                    artifact="../program-0/program.json"),
                "invalid_input", "unconfined", None),
            "wrong original shader identity": (
                lambda _, body: body["stages"]["vertex"].update(
                    original_sha256="0" * 64),
                "invalid_input", "identities", 0),
            "missing required program entry": (
                lambda document: document["programs"].pop(1),
                "unsupported", "no metal program matches", None),
        }
        for name, (mutation, status, reason, entry) in cases.items():
            with self.subTest(case=name):
                support.assert_refusal(
                    self, "metal", directory,
                    self.mutate(program, mutation, entry=entry),
                    status, reason)

    def test_recorded_partial_clear(self):
        support.hosts(self)
        directory, document, _reference = support.ordered_continuity(support.scratch(self))
        # One recorded clear with a restricted colour-write mask over the
        # initialized output: only red and blue may change.
        document["operations"] = [{
            "kind": "clear", "target": "output", "mask": 16384,
            "color": [1, 1, 1, 1], "depth": 1.0, "stencil": 0,
            "state": support.render_state(color_mask=[1, 0, 1, 1])}]
        document["output"] = "output"
        support.write_workload(directory, document)
        self.assert_backend_exact(directory, None, bytes([255, 0, 255, 255]) * 16)

        # A recorded clear whose scissor leaves the target is refused rather
        # than converted into an invalid unsigned native rectangle.
        support.write_workload(directory, document)
        invalid = json.loads((directory / "workload.json").read_text())
        invalid["operations"][0]["state"]["scissor"] = {
            "enabled": True, "box": [-1, 0, 2, 2]}
        support.write_workload(directory, invalid)
        program = support.translate(self, directory)
        support.assert_refusal(self, "metal", directory, program, "unsupported",
                               "scissor")

    def test_srgb_conversion_state(self):
        support.host(self, "gl")
        directory, document = support.copy("tiny-gl", support.scratch(self))
        grey = struct.pack("<4f", 0.5, 0.5, 0.5, 1.0)
        support.add_resource(directory, document, "u-grey", grey)
        support.as_ordered(document)
        support.fill_program(directory, document, "p")
        target = document["targets"][0]
        target.update(internal_format=0x8C43, srgb=True, initialization="clear",
                      clear_color=[0.5, 0.5, 0.5, 1.0], initial_color=None)
        target.pop("initial_color", None)
        attribute = support.attribute(stride=20)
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
        out, _, _ = support.replay_run(self, "gl", directory)
        raw = bytes([128, 128, 128, 255])
        encoded = bytes([188, 188, 188, 255])
        expected = (encoded * 2 + raw * 2) * 2 + encoded * 8
        self.assertEqual((out / "result.bgra").read_bytes(), expected)
        # A scalar uniform never accepts an invented terminal [0] alias.
        document["operations"][1]["uniforms"][0]["name"] = "u_Color[0]"
        support.write_workload(directory, document)
        support.assert_refusal(self, "gl", directory, None, "unsupported",
                               "is not supplied by this draw")

    def assert_backend_exact(self, directory, program, reference):
        for backend, origin, out, _, _ in self.backend_runs(directory, program):
            self.assertEqual(self.result_pixels(out, origin), reference, backend)

    def test_sequential_constant_and_default_attribute_locations(self):
        support.hosts(self)
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "quad",
                             support.quad_geometry())
        support.add_resource(
            directory, document, "tint-vertex",
            b"#version 120\nattribute vec2 in_POSITION;\n"
            b"attribute vec4 in_TINT;\nvarying vec4 v_tint;\n"
            b"void main() { v_tint = in_TINT;\n"
            b" gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        support.add_resource(
            directory, document, "tint-fragment",
            b"#version 120\nvarying vec4 v_tint;\n"
            b"void main() { gl_FragColor = v_tint; }\n")
        document["programs"] = [
            {"id": "nondefault", "vertex": {"source": "tint-vertex"},
             "fragment": {"source": "tint-fragment"}},
            {"id": "default", "vertex": {"source": "tint-vertex"},
             "fragment": {"source": "tint-fragment"}}]
        document["targets"] = [support.ordered_target("output")]
        document["output"] = "output"
        position = support.attribute(buffer="quad")

        def constant(name, value):
            return {"location": 1, "name": name, "enabled": False,
                    "components": 4, "constant_value": value}

        def draw(program, attributes, box):
            return support.draw_operation(
                "output", program, attributes=attributes,
                state=support.render_state(scissor=box))

        document["operations"] = [
            draw("nondefault", [position,
                                constant("in_TINT", [1.0, 0.0, 0.0, 1.0])],
                 [0, 0, 2, 4]),
            draw("default", [position,
                             constant("in_TINT", [0.0, 0.0, 0.0, 1.0])],
                 [2, 0, 2, 4])]
        support.write_workload(directory, document)
        program = support.translate(self, directory)
        red = bytes([255, 0, 0, 255])
        black = bytes([0, 0, 0, 255])
        expected = b"".join((red * 2 + black * 2) for _ in range(4))
        self.assert_backend_exact(directory, program, expected)

        omitted = support.scratch(self) / "omitted"
        shutil.copytree(directory, omitted)
        broken = json.loads((omitted / "workload.json").read_text())
        broken["operations"][1]["attributes"] = [position]
        support.write_workload(omitted, broken)
        refused = replay("gl", omitted, support.scratch(self))
        self.assertEqual(refused["execution"], "unsupported", refused)
        self.assertIn("active but was not captured", refused["reason"].lower())

    def test_persistent_multi_frame_execution(self):
        support.hosts(self)
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "quad", support.quad_geometry())
        support.add_resource(
            directory, document, "shader-vertex",
            b"#version 120\nattribute vec2 in_POSITION;\n"
            b"void main() { gl_Position = vec4(in_POSITION.x * 0.5 - 0.5, "
            b"in_POSITION.y, 0.0, 1.0); }\n")
        support.add_resource(directory, document, "shader-fragment",
                             FILL_COLOUR_FRAGMENT)
        support.add_resource(directory, document, "u-blue",
                             struct.pack("<4f", 0.0, 0.0, 1.0, 1.0))
        document["programs"] = [{
            "id": "fill", "vertex": {"source": "shader-vertex"},
            "fragment": {"source": "shader-fragment"}}]
        document["targets"] = [support.ordered_target("t")]
        clear = {"kind": "clear", "target": "t", "mask": 0x4000,
                 "color": [1.0, 0.0, 0.0, 1.0], "depth": 1.0, "stencil": 0,
                 "state": support.render_state()}
        draw = support.draw_operation(
            "t", "fill", attributes=[support.attribute(buffer="quad")],
            uniforms=[support.colour_uniform("u_Color", "u-blue")])
        expected = b"".join(
            bytes([0, 0, 255, 255]) * 2 + bytes([255, 0, 0, 255]) * 2
            for _ in range(4))
        for split, submissions in ((True, 2), (False, 1)):
            with self.subTest(split=split):
                document["operations"] = (
                    [clear, {"kind": "frame"}, draw] if split
                    else [clear, draw, {"kind": "frame"}])
                document["output"] = "t"
                program = support.translated(self, directory, document)
                for backend, origin, out, report, manifest in self.backend_runs(
                        directory, program, [(1 if split else 2, 0)]):
                    self.assertEqual(self.result_pixels(out, origin), expected, backend)
                    record, = manifest["observations"]
                    presented = self.canonical((out / record["file"]).read_bytes(), origin)
                    self.assertEqual(presented, bytes([255, 0, 0, 255]) * 16 if split else expected, backend)
                    if backend == "metal":
                        self.assertEqual(report["gpu"]["submissions"], submissions)

    def test_ordered_vertex_bindings_are_draw_local(self):
        support.host(self, "metal")
        directory, document = support.ordered_fixture(support.scratch(self))
        support.fill_program(directory, document)
        for identity, colour in (("u-red", (1.0, 0.0, 0.0, 1.0)),
                                 ("u-green", (0.0, 1.0, 0.0, 1.0)),
                                 ("u-blue", (0.0, 0.0, 1.0, 1.0))):
            support.add_resource(directory, document, identity,
                                 struct.pack("<4f", *colour))
        state = support.render_state()
        operations = []
        for index in range(40):
            identity = f"vertices-{index}"
            geometry = support.quad_geometry()
            if index == 38:
                geometry = support.quad_geometry(-1.0, -1.0, 0.0, 1.0)
            elif index == 39:
                geometry = support.quad_geometry(0.0, -1.0, 1.0, 1.0)
            support.add_resource(directory, document, identity, geometry)
            colour = ("u-red" if index < 38 else
                      "u-green" if index == 38 else "u-blue")
            operations.append(support.draw_operation(
                "output", "fill", attributes=[support.attribute(buffer=identity)],
                uniforms=[support.colour_uniform("u_Color", colour)],
                state=state))
        document["targets"] = [support.ordered_target("output")]
        document["operations"] = operations
        document["output"] = "output"
        program = support.translated(self, directory, document)
        metal_out, _, _ = support.replay_run(
            self, "metal", directory, program=program)
        self.assertEqual(
            self.result_pixels(metal_out, "lower_left"),
            (bytes([0, 255, 0, 255]) * 2 + bytes([0, 0, 255, 255]) * 2) * 4)

    def test_ordered_rendering_state(self):
        support.hosts(self)
        for build in (support.ordered_continuity,
                      support.depth_stencil_sequence,
                      support.blend_transition):
            with self.subTest(case=build.__name__):
                directory, _document, reference = build(support.scratch(self))
                self.assert_backend_exact(directory, None, reference)

    def test_metal_omission_domain_refusals(self):
        support.host(self, "metal")
        ordered, _document, _reference = support.ordered_continuity(
            support.scratch(self))
        clear_dir, document = support.copy("tiny-gl", support.scratch(self))
        document["target"].pop("initial_color", None)
        document["target"]["initialization"] = "clear"
        document["target"]["clear_color"] = [0, 0, 0, 1]
        support.write_workload(clear_dir, document)
        for directory in (ordered, clear_dir):
            program = support.translate(self, directory)
            out = support.scratch(self)
            report = replay("metal", directory, out, program=program,
                            omit=True)
            self.assertEqual((report.get("execution"), report["exit_code"]),
                             ("unsupported", 3), report)
            self.assertIn("omission", report["reason"])
            self.assertFalse((out / "result.bgra").exists())

    def test_single_draw_and_ordered_execution_are_equivalent(self):
        support.hosts(self)
        single_dir, single = support.copy("tiny-gl", support.scratch(self))
        ordered_dir, ordered = support.copy("tiny-gl", support.scratch(self))
        support.as_ordered(ordered)
        support.write_workload(ordered_dir, ordered)

        gl_single = self.execute("gl", single_dir)
        gl_ordered = self.execute("gl", ordered_dir)
        self.assertEqual(gl_single, gl_ordered)

        single_program = support.translate(self, single_dir)
        ordered_program = support.translate(self, ordered_dir)
        metal_single = self.execute("metal", single_dir, single_program)
        metal_ordered = self.execute("metal", ordered_dir, ordered_program)
        self.assertEqual(metal_single, metal_ordered)
        expected = bytes([0, 255, 255, 255]) * 16
        self.assertEqual(self.canonical(gl_single, "lower_left"), expected)
        self.assertEqual(self.canonical(metal_single, "lower_left"), expected)


    def test_native_ordered_observation_and_causal_control(self):
        support.hosts(self)
        directory, document, _reference = support.ordered_continuity(
            support.scratch(self))
        # Declare the not-yet-referenced output attachment to clear red. The
        program = support.translate(self, directory)
        schedule = [(2, 0), (3, 1), (10, 1)]
        operation_count = len(document["operations"])

        def compare(reference_out, reference, candidate_out, candidate):
            return compare_observations(
                reference, candidate, reference_dir=reference_out,
                candidate_dir=candidate_out, first_operation=0,
                operation_count=operation_count)

        runs = {}
        for backend, _origin, out, _, manifest in self.backend_runs(
                directory, program, schedule):
            plain_out, _, _ = support.replay_run(
                self, backend, directory,
                program=program if backend == "metal" else None)
            self.assertEqual((out / "result.bgra").read_bytes(),
                             (plain_out / "result.bgra").read_bytes())
            self.assertEqual(manifest["execution"], "completed")
            final = next(item for item in manifest["observations"]
                         if (item["operation"], item["target"]) == (10, 1))
            self.assertEqual((out / final["file"]).read_bytes(),
                             (out / "result.bgra").read_bytes())
            runs[backend] = (out, manifest)
        gl_out, gl_manifest = runs["gl"]
        metal_out, metal_manifest = runs["metal"]

        # The ordered comparator evaluates the native artifacts; the schedule
        # is sparse from the boundary, so no verified prefix is claimed.
        report = compare(gl_out, gl_manifest, metal_out, metal_manifest)
        self.assertEqual(report["status"], "exact", report)
        self.assertEqual(len(report["matched_observations"]), 3)
        self.assertIsNone(report["verified_prefix"])

        # Mutate an upstream producer and evaluate the same fixture through
        # the same comparator on both backends.
        mutated = support.scratch(self)
        shutil.copytree(directory, mutated / "input")
        mutated_input = mutated / "input"
        mutated_document = json.loads(
            (mutated_input / "workload.json").read_text())
        support.replace_resource(mutated_input, mutated_document, "u-red",
                                 struct.pack("<4f", 0.0, 0.0, 1.0, 1.0))
        (mutated_input / "workload.json").write_text(json.dumps(mutated_document))
        mutated_runs = {}
        for backend, _origin, out, _, manifest in self.backend_runs(
                mutated_input, program, schedule):
            mutated_runs[backend] = (out, manifest)
            causal = compare(gl_out, gl_manifest, out, manifest)
            self.assertEqual(causal["status"], "incomplete", causal)
            self.assertEqual(causal["correspondence"]["workload"], "mismatched")
            self.assertIn("different workloads",
                          " ".join(causal["duplicate_or_malformed"]))
            self.assertEqual(
                causal["first_observed_divergence"]["operation"], 2)
            self.assertIsNone(causal["verified_prefix"])
            comparisons = {(item["operation"], item["target"]):
                           item["statistics"] for item in causal["comparisons"]}
            for boundary in ((2, 0), (3, 1)):
                self.assertFalse(comparisons[boundary]["exact"], boundary)
        mutated_gl_out, mutated_gl_manifest = mutated_runs["gl"]
        mutated_metal_out, mutated_metal_manifest = mutated_runs["metal"]
        cross = compare(mutated_gl_out, mutated_gl_manifest,
                        mutated_metal_out, mutated_metal_manifest)
        self.assertEqual(cross["status"], "exact", cross)


        directory, document = support.copy("tiny-gl", support.scratch(self))
        support.add_resource(
            directory, document, "fill-vertex",
            b"#version 120\nattribute vec2 in_POSITION;\nvarying vec2 v_uv;\n"
            b"void main() { v_uv = in_POSITION * 0.5 + 0.5;\n"
            b" gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        support.add_resource(
            directory, document, "fill-fragment",
            b"#version 120\nvarying vec2 v_uv;\n"
            b"void main() { float top = step(0.25, v_uv.y);\n"
            b" gl_FragColor = vec4(top, 0.0, 1.0 - top, 1.0); }\n")
        document["program"] = {"vertex": {"source": "fill-vertex"},
                               "fragment": {"source": "fill-fragment"}}
        document["target"].pop("initial_color", None)
        document["target"].update(width=5, height=3, depth_bits=0,
                                  stencil_bits=0, initialization="clear",
                                  clear_color=[0, 0, 0, 1])
        document["attributes"] = [support.attribute(
            buffer="vertex-buffer", stride=20, offset=0)]
        document["uniforms"] = []
        document["samplers"] = []
        document["texture_bindings"] = []
        document["state"] = support.render_state()
        document["state"]["viewport"] = [0, 0, 5, 3]
        support.as_ordered(document, target="output", program="p")
        document["output"] = "output"
        program = support.translated(self, directory, document)
        out, _, manifest = support.replay_run(
            self, "metal", directory, program=program,
            observations=[(0, 0)])
        record, = manifest["observations"]
        self.assertEqual((record["width"], record["height"]), (5, 3))
        self.assertEqual(record["layout"], "BGRA8")
        self.assertEqual(record["origin"], "lower_left")
        observed = (out / record["file"]).read_bytes()
        self.assertEqual(len(observed), 5 * 3 * 4)
        self.assertEqual(observed, (out / "result.bgra").read_bytes())
        red = bytes([0, 0, 255, 255])
        blue = bytes([255, 0, 0, 255])
        self.assertEqual(observed, blue * 5 + (red * 5) * 2)

    def test_attachment_initialization_preserves_partial_contents(self):
        support.hosts(self)
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "vertices",
                             support.quad_geometry(-1.0, -1.0, 0.0, 0.0))
        support.add_resource(directory, document, "u-blue",
                             struct.pack("<4f", 0.0, 0.0, 1.0, 1.0))
        support.fill_program(directory, document)
        document["targets"] = [support.ordered_target("b", clear=[1, 0, 0, 1])]
        document["operations"] = [
            {"kind": "buffer_update", "buffer": "vertices", "offset": 0,
             "data": "vertices"},
            support.draw_operation(
                "b", "fill", attributes=[support.attribute(buffer="vertices")],
                uniforms=[support.colour_uniform("u_Color", "u-blue")])]
        document["output"] = "b"
        program = support.translated(self, directory, document)
        red = bytes([255, 0, 0, 255])
        blue = bytes([0, 0, 255, 255])
        initial = red * 16
        partial = red * 8 + (blue * 2 + red * 2) * 2
        runs = {}
        for backend, origin, out, _, manifest in self.backend_runs(
                directory, program, [(0, 0), (1, 0)]):
            plain_out, _, _ = support.replay_run(
                self, backend, directory,
                program=program if backend == "metal" else None)
            self.assertEqual((out / "result.bgra").read_bytes(),
                             (plain_out / "result.bgra").read_bytes())
            self.assertEqual(self.result_pixels(out, origin), partial)
            for operation, expected in ((0, initial), (1, partial)):
                self.assertEqual(observed(out, manifest, operation), expected,
                                 (backend, operation))
            runs[backend] = (out, manifest)
        gl_out, gl_manifest = runs["gl"]
        metal_out, metal_manifest = runs["metal"]
        report = compare_observations(
            gl_manifest, metal_manifest, reference_dir=gl_out,
            candidate_dir=metal_out, first_operation=0, operation_count=2)
        self.assertEqual(report["status"], "exact", report)

        # An untouched clear-declared output is read back after the adapter
        # establishes its declared initialization; no operation references it.
        document["operations"] = document["operations"][:1]
        support.write_workload(directory, document)
        for backend, origin in (("gl", "lower_left"), ("metal", "lower_left")):
            out, _, _ = support.replay_run(self, backend, directory)
            self.assertEqual(self.result_pixels(out, origin), initial)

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
        nearest = support.nearest_sampler()

        def upload_order(rgba, layout):
            body = bytearray()
            for index in range(0, len(rgba), 4):
                pixel = rgba[index:index + 4]
                body += pixel if layout == "RGBA8" else bytes(
                    [pixel[2], pixel[1], pixel[0], pixel[3]])
            return bytes(body)

        pattern = red + green + blue + yellow
        half_floats = b"".join(struct.pack("<4e", *values) for values in
                               [(1, 0, 0, 1), (0, 1, 0, 1),
                                (0, 0, 1, 1), (1, 1, 0, 1)])
        bc3_alpha = bytes.fromhex("ff00 088220088220 00f8e00700000000")
        cases = [
            ("RGBA8 rows", 0x8058, "RGBA8", 2, 2, 8, False,
             upload_order(pattern, "RGBA8"), expected_blocks),
            ("BGRA8 upload order", 0x8058, "BGRA8", 2, 2, 8, False,
             upload_order(pattern, "BGRA8"), expected_blocks),
            ("BC3 alpha indices", 0x83F3, "RGBA8", 4, 4, 16, True, bc3_alpha,
             b"".join(bytes([0, 0, 255, 255 if i % 2 == 0 else 0])
                      for i in range(16))),
            ("RGBA16F", 0x881A, "RGBA16F", 2, 2, 16, False, half_floats,
             expected_blocks),
        ]
        for name, fmt, layout, width, height, stride, compressed, payload, \
                expected in cases:
            with self.subTest(case=name):
                directory, document, identities = self.sampled_workload(
                    nearest, [payload])
                document["textures"] = [{
                    "id": "image", "target": 3553, "base_level": 0,
                    "max_level": 0,
                    "levels": [{"level": 0, "width": width, "height": height,
                                "internal_format": fmt, "layout": layout,
                                "compressed": compressed, "row_stride": stride,
                                "data": identities[0]}]}]
                support.write_workload(directory, document)
                reference = self.canonical(expected, "lower_left")
                self.assert_backend_exact(directory, None, reference)
                if name != "RGBA16F":
                    continue
                _out, posts = support.replay_posts(self, directory, 1)
                rendering = posts[0]["rendering"]
                level = rendering["textures"][0]["levels"][0]
                self.assertEqual((level["internal_format"], level["layout"],
                                  level["row_stride"]),
                                 (0x881A, "RGBA16F", 16))
                record = next(item for item in rendering["resources"]
                              if item["id"] == level["data"])
                self.assertEqual((record["bytes"], record["sha256"]),
                                 (32, sha256_bytes(half_floats)))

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
        out, posts = support.replay_posts(self, directory, 2)
        self.assertEqual((out / "result.bgra").read_bytes(),
                         (bgra(red) * 2 + bgra(green) * 2) * 4)
        program = support.translate(self, directory)
        metal = self.execute("metal", directory, program)
        canonical_expected = self.canonical(
            (bgra(red) * 2 + bgra(green) * 2) * 4, "lower_left")
        canonical_metal = self.canonical(metal, "lower_left")
        self.assertEqual(canonical_metal, canonical_expected)
        # The sampled resource is one native texture across both draws and its
        # observed levels are the absolute 2 and 3 with the supplied payloads.
        self.assertEqual(posts[0]["native"]["textures"],
                         posts[1]["native"]["textures"])
        observed = posts[0]["rendering"]["textures"][0]["levels"]
        self.assertEqual([level["level"] for level in observed], [2, 3])
        resources = {item["id"]: item
                     for item in posts[0]["rendering"]["resources"]}
        for level, expected in zip(observed, ((256, red8), (64, green4))):
            record = resources[level["data"]]
            self.assertEqual((record["bytes"], record["sha256"]),
                             (expected[0], sha256_bytes(expected[1])))

        def refused(mutate, fragment):
            case_doc = json.loads(json.dumps(document))
            mutate(case_doc)
            support.write_workload(directory, case_doc)
            support.assert_refusal(self, "gl", directory, None, "unsupported",
                                   fragment)

        refused(lambda d: d["textures"][0]["levels"].pop(0), "base level")
        refused(lambda d: d["textures"][0]["levels"].pop(), "mip level")
        refused(lambda d: d["textures"][0]["levels"][1].__setitem__(
            "internal_format", 0x8C43), "format")
        # Metal cannot interpret a later mip with a different channel layout
        # through the base level's native format.
        case_doc = json.loads(json.dumps(document))
        case_doc["textures"][0]["levels"][1]["layout"] = "BGRA8"
        support.write_workload(directory, case_doc)
        program = support.translate(self, directory)
        support.assert_refusal(self, "metal", directory, program, "unsupported",
                               "pixel representation")

    def sampled_workload(self, sampler, level_payloads=None):
        """One 4x4 target, a full-screen quad and a 2D sampled texture."""
        directory, document = support.copy("tiny-gl", support.scratch(self))
        quad = support.quad_geometry()
        support.add_resource(directory, document, "quad", quad)
        support.add_resource(directory, document, "shader-sample-vertex", SAMPLE_VERTEX)
        support.add_resource(directory, document, "shader-sample-fragment", SAMPLE_FRAGMENT)
        identifiers = []
        for index, body in enumerate(level_payloads or []):
            support.add_resource(directory, document, f"level-{index}", body)
            identifiers.append(f"level-{index}")
        attribute = support.attribute(buffer="quad")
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

    def execute(self, backend: str, directory: Path,
                program: Path | None = None) -> bytes:
        out, _, _ = support.replay_run(self, backend, directory, program=program)
        return (out / "result.bgra").read_bytes()

    def canonical(self, data: bytes, origin: str) -> bytes:
        return canonical_pixels(data, width=4, height=4, layout="BGRA8",
                                origin=origin).tobytes()

    def result_pixels(self, out: Path, origin: str) -> bytes:
        return self.canonical((out / "result.bgra").read_bytes(), origin)

    def backend_runs(self, directory: Path, program: Path | None = None,
                     observations=None):
        """Run both backends; translate once for Metal when no artifact is given."""
        for backend, origin in (("gl", "lower_left"), ("metal", "lower_left")):
            artifact = (program if program is not None
                        else support.translate(self, directory)) \
                if backend == "metal" else None
            out, report, manifest = support.replay_run(
                self, backend, directory, program=artifact,
                observations=observations)
            yield backend, origin, out, report, manifest

    def set_resources(self, directory: Path, document: dict,
                      updates: dict[str, bytes]) -> None:
        for identity, body in updates.items():
            support.replace_resource(directory, document, identity, body)

    def stage_mutation(self, stage: str, transform, refresh=True):
        """Mutate one generated stage and optionally refresh its recorded digest."""
        def mutation(directory, document):
            path = directory / document["stages"][stage]["source"]
            body = transform(path.read_bytes())
            path.write_bytes(body)
            if refresh:
                document["stages"][stage]["msl_sha256"] = sha256_bytes(body)
        return mutation

    def mutate(self, program: Path, mutation, *, entry=None) -> Path:
        """Copy an artifact and mutate one program record, or its index."""
        root = support.scratch(self) / "artifact"
        shutil.copytree(program.parent, root)
        path = root / "program.json"
        document = json.loads(path.read_text())
        if entry is not None:
            artifact = root / document["programs"][entry]["artifact"]
            record = json.loads(artifact.read_text())
            mutation(artifact.parent, record)
            artifact.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
            return path
        mutation(document)
        path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
        return path

    def assert_mutations(self, directory, program, cases, *, entry=0):
        for name, (mutation, status, reason) in cases.items():
            with self.subTest(case=name):
                support.assert_refusal(
                    self, "metal", directory,
                    self.mutate(program, mutation, entry=entry), status, reason)


class OrderedTextureAndAttributeTests(unittest.TestCase):
    """The frame-specific representation extensions: cube levels and generic
    vertex-attribute values. Both are exercised by the authentic menu frame and
    are distinct from the earlier 2D-array contract."""

    def test_cube_texture_sampling(self):
        support.host(self, "gl")
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "quad",
                             support.quad_geometry())
        support.add_resource(
            directory, document, "cube-vertex",
            b"#version 120\nattribute vec2 in_POSITION;\n"
            b"void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        support.add_resource(
            directory, document, "cube-fragment",
            b"#version 120\nuniform samplerCube CubeMap;\n"
            b"uniform vec3 u_Direction;\n"
            b"void main() { gl_FragColor = textureCube(CubeMap, "
            b"normalize(u_Direction)); }\n")
        colours = {
            0: (255, 0, 0, 255),    # +X
            1: (0, 255, 0, 255),    # -X
            2: (0, 0, 255, 255),    # +Y
            3: (255, 255, 0, 255),  # -Y
            4: (255, 0, 255, 255),  # +Z
            5: (0, 255, 255, 255),  # -Z
        }
        faces = []
        for face, colour in colours.items():
            support.add_resource(directory, document, f"cube-face-{face}",
                                 bytes(colour) * 4)
            faces.append({"face": face, "data": f"cube-face-{face}"})
        directions = [(1, 0, 0), (-1, 0, 0), (0, 1, 0),
                      (0, -1, 0), (0, 0, 1), (0, 0, -1)]
        for index, vector in enumerate(directions):
            support.add_resource(directory, document, f"direction-{index}",
                                 struct.pack("<3f", *vector))
        document["programs"] = [{"id": "p",
                                 "vertex": {"source": "cube-vertex"},
                                 "fragment": {"source": "cube-fragment"}}]
        document["targets"] = [support.ordered_target("output")]
        document["output"] = "output"
        positions = [(0, 0), (1, 0), (2, 0), (3, 0), (0, 1), (1, 1)]
        document["operations"] = [support.draw_operation(
            "output", "p", attributes=[support.attribute(buffer="quad")],
            uniforms=[{"name": "u_Direction", "type": "float",
                       "components": 3, "elements": 1,
                       "buffer": f"direction-{index}"}],
            samplers=[{"name": "CubeMap", "unit": 0}],
            texture_bindings=[{"unit": 0, "texture": "cube",
                               "sampler": support.nearest_sampler()}],
            state=support.render_state(scissor=[x, y, 1, 1]))
            for index, (x, y) in enumerate(positions)]
        document["textures"] = [{
            "id": "cube", "target": 0x8513, "base_level": 0, "max_level": 0,
            "levels": [{"level": 0, "width": 2, "height": 2,
                        "internal_format": 0x8058, "layout": "RGBA8",
                        "compressed": False, "row_stride": 8,
                        "faces": faces}]}]
        support.write_workload(directory, document)
        out, posts = support.replay_posts(self, directory, 6)
        pixels = (out / "result.bgra").read_bytes()
        black = bytes([0, 0, 0, 255])
        bgra = {face: bytes([c[2], c[1], c[0], c[3]])
                for face, c in colours.items()}
        expected = b"".join(bgra[face] for face in range(6)) + black * 10
        self.assertEqual(pixels, expected)

        # The trusted observer retains all six distinct face identities.
        cube = next(item for item in posts[0]["rendering"]["textures"]
                    if item["target"] == 0x8513)
        observed_faces = cube["levels"][0]["faces"]
        self.assertEqual([item["face"] for item in observed_faces], list(range(6)))
        resources = {item["id"]: item
                     for item in posts[0]["rendering"]["resources"]}
        for item in observed_faces:
            self.assertEqual(resources[item["data"]]["sha256"],
                             sha256_bytes(bytes(colours[item["face"]]) * 4))

        # A samplerCube supplied by a 2D texture is refused at preparation.
        mismatch = json.loads(json.dumps(document))
        support.add_resource(directory, mismatch, "flat",
                             bytes([0, 0, 0, 255]) * 4)
        mismatch["textures"] = [{
            "id": "surface", "target": 3553, "base_level": 0, "max_level": 0,
            "levels": [{"level": 0, "width": 2, "height": 2,
                        "internal_format": 0x8058, "layout": "RGBA8",
                        "compressed": False, "row_stride": 8,
                        "data": "flat"}]}]
        for operation in mismatch["operations"]:
            operation["texture_bindings"] = [{
                "unit": 0, "texture": "surface",
                "sampler": support.nearest_sampler()}]
        support.write_workload(directory, mismatch)
        support.assert_refusal(self, "gl", directory, None, "unsupported",
                               "requires native target")

        # The cube level representation rejects incomplete faces, a
        # simultaneously supplied 2D payload and a non-square face set.
        base_level = document["textures"][0]["levels"][0]
        for name, mutate, expected_reason in [
            ("incomplete", lambda level: level.update(faces=faces[:5]),
             "six cube faces"),
            ("both", lambda level: level.update(data="cube-face-0"),
             "both cube faces and a 2d payload"),
            ("square", lambda level: level.update(width=4, row_stride=16),
             "not square"),
        ]:
            with self.subTest(name=name):
                level = json.loads(json.dumps(base_level))
                mutate(level)
                refusal_document = json.loads(json.dumps(document))
                refusal_document["textures"][0]["levels"] = [level]
                support.write_workload(directory, refusal_document)
                support.assert_refusal(self, "gl", directory, None,
                                       "invalid_input", expected_reason)

    def test_native_observer_safety_controls(self):
        # The preexisting-error case establishes the observer's entry boundary
        # only. Internal descriptor-query error propagation is established by
        # source inspection of the shared eu4_gl_readback_drain calls.
        for flag, code, reason in (
                ("--observe-cube-inconsistent", 7, "cube_face_extent_mismatch"),
                ("--observe-preexisting-error", 9, "preexisting_gl_error")):
            with self.subTest(flag=flag):
                completed = subprocess.run(
                    [str(support.direct(self, "arm64")), flag,
                     "--input", str(support.FIXTURES / "tiny-gl"),
                     "--out", str(support.scratch(self))],
                    capture_output=True, text=True)
                self.assertEqual(completed.returncode, code)
                self.assertIn(reason, completed.stderr)

    def test_shared_program_attribute_value_transitions(self):
        support.host(self, "gl")
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "quad",
                             support.quad_geometry())
        support.add_resource(directory, document, "tints-red",
                             struct.pack("<4f", 1.0, 0.0, 0.0, 1.0) * 6)
        support.add_resource(directory, document, "tints-yellow",
                             struct.pack("<4f", 1.0, 1.0, 0.0, 1.0) * 6)
        support.add_resource(
            directory, document, "shader-vertex",
            b"#version 120\nattribute vec2 in_POSITION;\n"
            b"attribute vec4 in_TINT;\nvarying vec4 v_tint;\n"
            b"void main() { v_tint = in_TINT;\n"
            b" gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        support.add_resource(
            directory, document, "shader-fragment",
            b"#version 120\nvarying vec4 v_tint;\n"
            b"void main() { gl_FragColor = v_tint; }\n")
        document["programs"] = [{"id": "p", "vertex": {"source": "shader-vertex"},
                                 "fragment": {"source": "shader-fragment"}}]
        document["targets"] = [support.ordered_target("output")]
        document["output"] = "output"
        position = support.attribute(buffer="quad")

        def tint_array(buffer):
            return support.attribute(name="in_TINT", location=1, buffer=buffer,
                                     components=4, stride=16)

        def tint_constant(value):
            return {"location": 1, "name": "in_TINT", "enabled": False,
                    "components": 4, "constant_value": value}

        def draw(attributes, box):
            return support.draw_operation(
                "output", "p", attributes=attributes,
                state=support.render_state(scissor=box))

        document["operations"] = [
            draw([position, tint_array("tints-red")], [0, 0, 2, 2]),
            draw([position, tint_constant([0.0, 1.0, 0.0, 1.0])], [2, 0, 2, 2]),
            draw([position, tint_constant([0.0, 0.0, 1.0, 1.0])], [0, 2, 2, 2]),
            draw([position, tint_array("tints-yellow")], [2, 2, 2, 2])]
        support.write_workload(directory, document)
        out = support.scratch(self)
        report = replay("gl", directory, out)
        self.assertTrue(report["ok"], report)
        red = bytes([0, 0, 255, 255])
        green = bytes([0, 255, 0, 255])
        blue = bytes([255, 0, 0, 255])
        yellow = bytes([0, 255, 255, 255])
        self.assertEqual((out / "result.bgra").read_bytes(),
                         (red * 2 + green * 2) * 2
                         + (blue * 2 + yellow * 2) * 2)

        # A later draw that names the linked input without a value source is
        # refused rather than consuming the previous generic value.
        document["operations"][1] = draw(
            [position, {"location": 1, "name": "in_TINT", "enabled": False,
                        "components": 4, "normalized": False, "integer": False,
                        "gl_type": 5126, "stride": 16, "offset": 0,
                        "divisor": 0}], [2, 0, 2, 2])
        support.write_workload(directory, document)
        refused = replay("gl", directory, support.scratch(self))
        self.assertEqual((refused["execution"], refused["exit_code"]),
                         ("unsupported", 3), refused)
        self.assertIn("disabled without a generic value", refused["reason"].lower())

    def test_gfx_draw_and_incremental_replay_controls(self):
        completed = subprocess.run(
            [str(support.direct(self, "arm64")), "--engine-draw-unit",
             "--out", str(support.scratch(self))],
            capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_depth_stencil_msaa_transfers_and_omission_controls(self):
        support.hosts(self)
        red = bytes([0, 0, 255, 255])
        green = bytes([0, 255, 0, 255])
        blue = bytes([255, 0, 0, 255])
        black = bytes([0, 0, 0, 255])

        def clear_op(target, mask, color=(0.0, 0.0, 0.0, 1.0), depth=1.0, stencil=0):
            return {"kind": "clear", "target": target, "mask": mask,
                    "color": list(color), "depth": depth, "stencil": stencil,
                    "state": support.render_state(depth_write=True)}

        def undef_target(name, **overrides):
            t = support.ordered_target(name, initialization="undefined", **overrides)
            t.pop("clear_color", None)
            return t

        def make_z_fixture(depth_bits=32, stencil_bits=0, samples=1):
            directory, doc = support.ordered_fixture(support.scratch(self))
            support.add_resource(
                directory, doc, "vs-z",
                b"#version 120\nattribute vec3 in_POSITION;\n"
                b"void main() { gl_Position = vec4(in_POSITION, 1.0); }\n")
            support.add_resource(directory, doc, "fs-z", support.FILL_FRAGMENT)
            support.add_resource(directory, doc, "vs-sample", support.SAMPLE_VERTEX)
            support.add_resource(directory, doc, "fs-sample", support.SAMPLE_FRAGMENT)
            doc["programs"] = [
                {"id": "fill", "vertex": {"source": "vs-z"}, "fragment": {"source": "fs-z"}},
                {"id": "sample", "vertex": {"source": "vs-sample"}, "fragment": {"source": "fs-sample"}},
            ]
            for name, vals in (("u-red", (1, 0, 0, 1)), ("u-green", (0, 1, 0, 1)), ("u-blue", (0, 0, 1, 1))):
                support.add_resource(directory, doc, name, struct.pack("<4f", *vals))
            def quad_z(x0, y0, x1, y1, z):
                return struct.pack("<18f", x0, y0, z, x1, y0, z, x0, y1, z,
                                   x0, y1, z, x1, y0, z, x1, y1, z)
            support.add_resource(directory, doc, "q-far", quad_z(-1, -1, 1, 1, 0.6))
            support.add_resource(directory, doc, "q-near", quad_z(-1, -1, 1, 1, -0.5))
            support.add_resource(directory, doc, "q-behind", quad_z(-1, -1, 1, 1, 0.8))
            support.add_resource(directory, doc, "q-left", quad_z(-1, -1, 0, 1, 0.0))
            support.add_resource(directory, doc, "q-diag",
                                 struct.pack("<9f", -1, -1, 0, 1, -1, 0, -1, 1, 0))
            support.add_resource(directory, doc, "q-2d", support.quad_geometry())
            doc["targets"] = [undef_target("out", depth_bits=depth_bits,
                                           stencil_bits=stencil_bits, samples=samples)]
            doc["output"] = "out"
            return directory, doc

        def z_draw(target, buf, uniform, state, count=6):
            return support.draw_operation(
                target, "fill", state=state,
                draw={"mode": 4, "first": 0, "count": count, "indexed": False,
                      "base_vertex": 0, "instance_count": 1},
                attributes=[support.attribute(buffer=buf, components=3, stride=12)],
                uniforms=[{"name": "u_Color", "type": "float", "components": 4,
                           "elements": 1, "buffer": uniform}])

        # Controls 1 & 3: combined COLOR|DEPTH clear + depth-dependent rendering (+ omission control).
        directory, doc = make_z_fixture(depth_bits=32)
        dstate = support.render_state(depth_test=True, depth_func=513, depth_write=True)
        doc["operations"] = [
            clear_op("out", 0x4100),
            z_draw("out", "q-far", "u-red", dstate),
            z_draw("out", "q-near", "u-green", dstate),
            z_draw("out", "q-behind", "u-blue", dstate),
        ]
        support.write_workload(directory, doc)
        out, _, _ = support.replay_run(self, "gl", directory)
        self.assertEqual((out / "result.bgra").read_bytes(), green * 16)
        doc["operations"].pop(2)  # omit near green draw -> far red must show
        support.write_workload(directory, doc)
        out_omit, _, _ = support.replay_run(self, "gl", directory)
        self.assertEqual((out_omit / "result.bgra").read_bytes(), red * 16)

        # Control 4: stencil-dependent rendering (left half writes stencil=1, green passes GL_EQUAL).
        directory, doc = make_z_fixture(depth_bits=24, stencil_bits=8)
        s_write = support.render_state(
            color_mask=[0, 0, 0, 0], stencil_test=True, stencil_func=519,
            stencil_ref=1, stencil_zpass=7681)
        s_test = support.render_state(
            stencil_test=True, stencil_func=514, stencil_ref=1, stencil_write_mask=0)
        doc["operations"] = [
            clear_op("out", 0x4500),
            z_draw("out", "q-left", "u-red", s_write),
            z_draw("out", "q-near", "u-green", s_test),
        ]
        support.write_workload(directory, doc)
        out, _, _ = support.replay_run(self, "gl", directory)
        self.assertEqual((out / "result.bgra").read_bytes(), (green * 2 + black * 2) * 4)

        # Control 5: 4x MSAA diagonal triangle produces anti-aliased edge distinct from 1x.
        msaa_bytes = {}
        for samples in (1, 4):
            directory, doc = make_z_fixture(depth_bits=32, stencil_bits=8, samples=samples)
            doc["operations"] = [
                clear_op("out", 0x4500),
                z_draw("out", "q-diag", "u-green", support.render_state(), count=3),
            ]
            support.write_workload(directory, doc)
            out, _, _ = support.replay_run(self, "gl", directory)
            msaa_bytes[samples] = (out / "result.bgra").read_bytes()
        self.assertNotEqual(msaa_bytes[4], msaa_bytes[1])
        self.assertTrue(any(0 < msaa_bytes[4][i + 1] < 255 for i in range(0, 64, 4)))

        # Controls 6, 7, 8: 4x MSAA draw -> partial transfer [0,0,2,2] into blue texture
        # preserving unaffected 12 pixels -> downstream texture sampling (+ producer & transfer omission).
        directory, doc = make_z_fixture(depth_bits=32, stencil_bits=8, samples=4)
        doc["targets"][0]["id"] = "msaa"
        doc["targets"].append(undef_target("out"))
        support.add_resource(directory, doc, "blue-tex", bytes([0, 0, 255, 255]) * 16)
        doc["textures"] = [{
            "id": "resolved", "target": 3553, "base_level": 0, "max_level": 0,
            "levels": [{"level": 0, "width": 4, "height": 4, "internal_format": 32856,
                        "layout": "RGBA8", "compressed": False, "row_stride": 16,
                        "data": "blue-tex"}]}]
        sample_draw = support.draw_operation(
            "out", "sample", attributes=[support.attribute(buffer="q-2d")],
            samplers=[{"name": "MapSampler", "unit": 0}],
            texture_bindings=[{"unit": 0, "texture": "resolved",
                               "sampler": support.nearest_sampler()}])
        transfer = {
            "kind": "transfer", "source_target": "msaa",
            "destination_texture": "resolved", "destination_level": 0,
            "src_rect": [0, 0, 2, 2], "dst_rect": [0, 0, 2, 2],
            "mask": 16384, "filter": 9728, "framebuffer_srgb": False,
            "scissor": {"enabled": False, "box": [0, 0, 0, 0]}}
        doc["operations"] = [
            clear_op("msaa", 0x4500, color=(0.0, 0.0, 0.0, 1.0)),
            z_draw("msaa", "q-near", "u-red", support.render_state()),
            transfer,
            clear_op("out", 0x4000),
            sample_draw,
        ]
        support.write_workload(directory, doc)
        expected_quad = (red * 2 + blue * 2) * 2 + blue * 8
        out, _, _ = support.replay_run(self, "gl", directory)
        self.assertEqual((out / "result.bgra").read_bytes(), expected_quad)
        # Gate F: Metal loads/validates shared workload and refuses unimplemented shaders cleanly.
        support.assert_refusal(self, "metal", directory, None, "unsupported", "no metal program matches")
        # Control 8a: omitting producing draw changes resolved downstream pixels.
        omit_draw_doc = json.loads(json.dumps(doc))
        omit_draw_doc["operations"].pop(1)
        omit_draw_dir = support.scratch(self)
        shutil.copytree(directory, omit_draw_dir / "in")
        support.write_workload(omit_draw_dir / "in", omit_draw_doc)
        out_nd, _, _ = support.replay_run(self, "gl", omit_draw_dir / "in")
        self.assertEqual((out_nd / "result.bgra").read_bytes(), (black * 2 + blue * 2) * 2 + blue * 8)
        # Control 8b: omitting transfer leaves untouched blue texture downstream.
        omit_tr_doc = json.loads(json.dumps(doc))
        omit_tr_doc["operations"].pop(2)
        omit_tr_dir = support.scratch(self)
        shutil.copytree(directory, omit_tr_dir / "in")
        support.write_workload(omit_tr_dir / "in", omit_tr_doc)
        out_nt, _, _ = support.replay_run(self, "gl", omit_tr_dir / "in")
        self.assertEqual((out_nt / "result.bgra").read_bytes(), blue * 16)

        # Control 6 (target->target partial blit on BOTH GL and Metal):
        # 1x red source blitted into [0,0,2,2] of 1x blue destination preserves 12 blue pixels.
        directory, doc = support.ordered_fixture(support.scratch(self))
        doc["programs"] = []
        doc["targets"] = [support.ordered_target("src", clear=[1.0, 0.0, 0.0, 1.0]),
                          support.ordered_target("dst", clear=[0.0, 0.0, 1.0, 1.0])]
        doc["output"] = "dst"
        doc["operations"] = [{
            "kind": "transfer", "source_target": "src", "destination_target": "dst",
            "src_rect": [0, 0, 2, 2], "dst_rect": [0, 0, 2, 2],
            "mask": 16384, "filter": 9728, "framebuffer_srgb": False,
            "scissor": {"enabled": False, "box": [0, 0, 0, 0]}}]
        support.write_workload(directory, doc)
        gl_out, _, _ = support.replay_run(self, "gl", directory)
        metal_out, _, _ = support.replay_run(self, "metal", directory)
        self.assertEqual((gl_out / "result.bgra").read_bytes(), expected_quad)
        self.assertEqual((metal_out / "result.bgra").read_bytes(), expected_quad)
        # Gate F: Metal resolves a multisample transfer source before blitting.
        for samples in (4, 8):
            with self.subTest(samples=samples):
                doc["targets"][0]["samples"] = samples
                support.write_workload(directory, doc)
                gl_msaa, _, _ = support.replay_run(self, "gl", directory)
                metal_msaa, _, _ = support.replay_run(self, "metal", directory)
                self.assertEqual((gl_msaa / "result.bgra").read_bytes(), expected_quad)
                self.assertEqual((metal_msaa / "result.bgra").read_bytes(), expected_quad)

    def test_r3_full_transfer_init_ordering_and_r4_observation_admission(self):
        support.hosts(self)
        red = bytes([255, 0, 0, 255])
        green = bytes([0, 255, 0, 255])
        blue = bytes([0, 0, 255, 255])
        yellow = bytes([255, 255, 0, 255])

        # R3 shared GL/Metal fixture: red source, blue clear-initialized destination with depth=0.5,
        # full color transfer, intermediate observation, then far occluded green draw and near yellow draw.
        directory, doc = support.ordered_fixture(support.scratch(self))
        for res, data in (
                ("vs-d", support.DEPTH_VERTEX), ("fs-d", support.FILL_COLOUR_FRAGMENT),
                ("q-full", support.quad_geometry()), ("q-left", support.quad_geometry(-1.0, -1.0, 0.0, 1.0)),
                ("off-0", struct.pack("<2f", 0.0, 0.0)), ("z-far", struct.pack("<f", 0.5)),
                ("z-near", struct.pack("<f", -0.5)), ("u-green", struct.pack("<4f", 0, 1, 0, 1)),
                ("u-yellow", struct.pack("<4f", 1, 1, 0, 1))):
            support.add_resource(directory, doc, res, data)
        doc["programs"] = [{"id": "depth", "vertex": {"source": "vs-d"}, "fragment": {"source": "fs-d"}}]
        doc["targets"] = [
            support.ordered_target("src", clear=[1.0, 0.0, 0.0, 1.0]),
            support.ordered_target("dst", clear=[0.0, 0.0, 1.0, 1.0], depth_bits=32, initial_depth=0.5),
        ]
        dstate = support.render_state(depth_test=True, depth_func=513, depth_write=True)
        def ddraw(buf, col, z):
            return support.draw_operation(
                "dst", "depth", state=dstate, attributes=[support.attribute(buffer=buf)],
                uniforms=[support.colour_uniform("u_Color", col),
                          {"name": "u_Offset", "type": "float", "components": 2, "elements": 1, "buffer": "off-0"},
                          {"name": "u_Z", "type": "float", "components": 1, "elements": 1, "buffer": z}])
        doc["operations"] = [
            {"kind": "transfer", "source_target": "src", "destination_target": "dst",
             "src_rect": [0, 0, 4, 4], "dst_rect": [0, 0, 4, 4],
             "mask": 0x4000, "filter": 9728, "framebuffer_srgb": False,
             "scissor": {"enabled": False, "box": [0, 0, 0, 0]}},
            ddraw("q-full", "u-green", "z-far"),
            ddraw("q-left", "u-yellow", "z-near"),
        ]
        doc["output"] = "dst"
        program = support.translated(self, directory, doc)
        expected_final = (yellow * 2 + red * 2) * 4
        runs = {}
        for backend in ("gl", "metal"):
            out, _, manifest = support.replay_run(
                self, backend, directory, program=program if backend == "metal" else None,
                observations=[(0, 1), (1, 1), (2, 1)])
            self.assertEqual(observed(out, manifest, 0, target=1), red * 16, backend)
            self.assertEqual(observed(out, manifest, 1, target=1), red * 16, backend)
            self.assertEqual(observed(out, manifest, 2, target=1), expected_final, backend)
            runs[backend] = (out, manifest)
        cmp = compare_observations(runs["gl"][1], runs["metal"][1],
                                   reference_dir=runs["gl"][0], candidate_dir=runs["metal"][0],
                                   first_operation=0, operation_count=3)
        self.assertEqual(cmp["status"], "exact", cmp)

        # R4 shared observation admission: before init, after init, and across a frame boundary.
        obs_dir, obs_doc = support.ordered_fixture(support.scratch(self))
        def undef(name, **extra):
            t = support.ordered_target(name, initialization="undefined", **extra)
            t.pop("clear_color", None)
            return t
        def clr(target, rgba):
            return {"kind": "clear", "target": target, "mask": 0x4000,
                    "color": list(rgba), "depth": 1.0, "stencil": 0, "state": support.render_state()}
        obs_doc["programs"] = []
        obs_doc["targets"] = [undef("draw", drawable=True), undef("off")]
        obs_doc["operations"] = [
            clr("draw", (1, 0, 0, 1)), clr("off", (0, 1, 0, 1)), {"kind": "frame"},
            clr("off", (0, 0, 1, 1)), clr("draw", (1, 1, 0, 1)), {"kind": "frame"},
        ]
        obs_doc["output"] = "draw"
        support.write_workload(obs_dir, obs_doc)
        obs_runs = {}
        for backend in ("gl", "metal"):
            for bad_sched in ([(0, 1)], [(0, 0), (3, 0)]):
                refused = replay(backend, obs_dir, support.scratch(self), observations=bad_sched)
                self.assertEqual((refused.get("execution"), refused["exit_code"]), ("invalid_input", 2),
                                 (backend, bad_sched, refused))
                self.assertIn("undefined colour contents", refused["reason"])
            out, _, manifest = support.replay_run(self, backend, obs_dir,
                                                  observations=[(0, 0), (1, 1), (2, 0), (3, 1), (4, 0), (5, 0)])
            for op_idx, tgt_idx, expect in ((0, 0, red), (1, 1, green), (2, 0, red),
                                            (3, 1, blue), (4, 0, yellow), (5, 0, yellow)):
                self.assertEqual(observed(out, manifest, op_idx, target=tgt_idx), expect * 16, (backend, op_idx))
            obs_runs[backend] = (out, manifest)
        cmp_obs = compare_observations(obs_runs["gl"][1], obs_runs["metal"][1],
                                       reference_dir=obs_runs["gl"][0], candidate_dir=obs_runs["metal"][0],
                                       first_operation=0, operation_count=6)
        self.assertEqual(cmp_obs["status"], "exact", cmp_obs)

    def _multisample_clear_and_copy(self, samples):
        # C1: a multisampled scissored partial clear must match GL (clear pipeline sample count),
        # and so must the rounding of a resolve (half covered pixels average 100 and 255)
        # and a slanted edge, whose covered samples depend on the row order.
        d1, doc1 = support.ordered_fixture(support.scratch(self))
        support.fill_program(d1, doc1)
        support.add_resource(d1, doc1, "q-half", support.quad_geometry(x1=0.25))
        support.add_resource(d1, doc1, "u-blue", struct.pack("<4f", 0, 0, 100 / 255, 1))
        support.add_resource(d1, doc1, "q-slant", struct.pack("<6f", -0.93, -0.87, 0.91, -0.31, -0.23, 0.89))
        support.add_resource(d1, doc1, "u-white", struct.pack("<4f", 1, 1, 1, 1))
        doc1["targets"] = [support.ordered_target("ms", clear=[0.0, 0.0, 1.0, 1.0], samples=samples)]
        doc1["output"] = "ms"
        doc1["operations"] = [{
            "kind": "clear", "target": "ms", "mask": 0x4000,
            "color": [1.0, 0.0, 0.0, 1.0], "depth": 1.0, "stencil": 0,
            "state": support.render_state(scissor=[0, 0, 2, 2]),
        }, support.draw_operation("ms", "fill", attributes=[support.attribute(buffer="q-half")],
                                  uniforms=[support.colour_uniform("u_Color", "u-blue")]),
            support.draw_operation("ms", "fill", attributes=[support.attribute(buffer="q-slant")],
                                   uniforms=[support.colour_uniform("u_Color", "u-white")],
                                   draw={"mode": 4, "first": 0, "count": 3, "indexed": False,
                                         "base_vertex": 0, "instance_count": 1})]
        p1 = support.translated(self, d1, doc1)
        schedule = [(0, 0), (1, 0), (2, 0)]
        g1, _, mg1 = support.replay_run(self, "gl", d1, observations=schedule)
        m1, _, mm1 = support.replay_run(self, "metal", d1, p1, observations=schedule)
        compared = compare_observations(mg1, mm1, reference_dir=g1, candidate_dir=m1,
                                        first_operation=0, operation_count=3)
        self.assertEqual(compared["status"], "exact", compared)

        # C3: a multisampled target -> standalone 2D texture transfer preserves vertical orientation
        # vs GL when sampled by a downstream draw; standalone R32F transfer refuses cleanly.
        d2, doc2 = support.ordered_fixture(support.scratch(self))
        for res, data in (
                ("vs-s", support.SAMPLE_VERTEX), ("fs-s", support.SAMPLE_FRAGMENT),
                ("q-full", support.quad_geometry()), ("tex-zero", bytes(4 * 4 * 4))):
            support.add_resource(d2, doc2, res, data)
        doc2["programs"] = [{"id": "sample", "vertex": {"source": "vs-s"}, "fragment": {"source": "fs-s"}}]
        doc2["targets"] = [
            support.ordered_target("ms", clear=[0.0, 0.0, 1.0, 1.0], samples=samples),
            support.ordered_target("out", clear=[0.0, 0.0, 0.0, 1.0]),
        ]
        doc2["textures"] = [{
            "id": "copy-dst", "target": 0x0DE1, "base_level": 0, "max_level": 0,
            "levels": [{"level": 0, "width": 4, "height": 4, "internal_format": 0x8058,
                        "compressed": False, "layout": "RGBA8", "row_stride": 16, "data": "tex-zero"}],
        }]
        doc2["operations"] = [
            {"kind": "clear", "target": "ms", "mask": 0x4000,
             "color": [1.0, 0.0, 0.0, 1.0], "depth": 1.0, "stencil": 0,
             "state": support.render_state(scissor=[0, 0, 4, 2])},
            {"kind": "transfer", "source_target": "ms", "destination_texture": "copy-dst",
             "destination_level": 0, "src_rect": [0, 0, 4, 4], "dst_rect": [0, 0, 4, 4],
             "mask": 0x4000, "filter": 9728, "framebuffer_srgb": False,
             "scissor": {"enabled": False, "box": [0, 0, 0, 0]}},
            support.draw_operation(
                "out", "sample", attributes=[support.attribute(buffer="q-full")],
                samplers=[{"name": "MapSampler", "unit": 0}],
                texture_bindings=[{"unit": 0, "texture": "copy-dst", "sampler": support.nearest_sampler()}]),
        ]
        doc2["output"] = "out"
        doc2["targets"][1]["initialization"] = "undefined"
        doc2["targets"][1].pop("clear_color")
        doc2["operations"].insert(2, {
            "kind": "clear", "target": "out", "mask": 0x4000,
            "color": [0.0, 0.0, 0.0, 1.0], "depth": 1.0, "stencil": 0,
            "state": support.render_state(),
        })
        mutation = bytes((0, 255, 0, 255)) * 16
        support.add_resource(d2, doc2, "tex-green", mutation)
        mip = bytes((34, 34, 34, 255)) * 4
        support.add_resource(d2, doc2, "tex-mip", mip)
        doc2["textures"][0]["max_level"] = 1
        doc2["textures"][0]["levels"].append(
            {"level": 1, "width": 2, "height": 2, "internal_format": 0x8058,
             "compressed": False, "layout": "RGBA8", "row_stride": 8, "data": "tex-mip"})
        doc2["operations"].append(
            {"kind": "texture_update", "texture": "copy-dst", "level": 0, "data": "tex-green"})
        p2 = support.translated(self, d2, doc2)
        runs, prefixes = {}, {}
        for backend in ("gl", "metal"):
            with self.subTest(backend=backend):
                program = p2 if backend == "metal" else None
                schedule = [(1, "destination"), (3, 1), (4, "texture", 0, 0), (4, "texture", 0, 1)]
                out, _, manifest = support.replay_run(
                    self, backend, d2, program, observations=schedule)
                runs[backend] = (out, manifest)
                rows = manifest["observations"]
                self.assertEqual([(r["operation"], r.get("texture"), r.get("level")) for r in rows],
                                 [(1, 0, 0), (3, None, None), (4, 0, 0), (4, 0, 1)])
                copied = (out / rows[0]["file"]).read_bytes()
                self.assertEqual(len(copied), 64)
                self.assertNotEqual(copied, mutation)
                self.assertEqual((out / rows[2]["file"]).read_bytes(), mutation)
                self.assertEqual((out / rows[3]["file"]).read_bytes(), mip)
                prefix, _, partial = support.replay_run(
                    self, backend, d2, program, observations=schedule[:1], stop_after=1)
                prefixes[backend] = (prefix, partial)
                self.assertEqual(partial["stop_after"], 1)
                self.assertFalse((prefix / "result.bgra").exists())
                self.assertEqual((prefix / partial["observations"][0]["file"]).read_bytes(), copied)
                refusal = replay(backend, d2, support.scratch(self), program=program,
                                 observations=[(3, "texture", 0, 0), (3, "texture", 0, 1)], stop_after=1)
                self.assertEqual(refusal["execution"], "invalid_input")
        for results, count in ((runs, 5), (prefixes, 2)):
            gl_out, gl_manifest = results["gl"]
            metal_out, metal_manifest = results["metal"]
            result = compare_observations(gl_manifest, metal_manifest,
                                          reference_dir=gl_out, candidate_dir=metal_out,
                                          first_operation=0, operation_count=count)
            self.assertEqual(result["status"], "exact", result)

    def test_w10_msaa_partial_clear_standalone_copy_and_l8_rgb8_uploads(self):
        support.hosts(self)
        for samples in (4, 8):
            with self.subTest(samples=samples):
                self._multisample_clear_and_copy(samples)

        # C3 negative: partial standalone texture transfer refuses cleanly with EU4_UNSUPPORTED.
        d3, doc3 = support.ordered_fixture(support.scratch(self))
        support.add_resource(d3, doc3, "tex-zero", bytes(4 * 4 * 4))
        doc3["programs"] = []
        doc3["targets"] = [support.ordered_target("ms", clear=[1.0, 0.0, 0.0, 1.0], samples=4)]
        doc3["textures"] = [{
            "id": "copy-dst", "target": 0x0DE1, "base_level": 0, "max_level": 0,
            "levels": [{"level": 0, "width": 4, "height": 4, "internal_format": 0x8058,
                        "compressed": False, "layout": "RGBA8", "row_stride": 16, "data": "tex-zero"}],
        }]
        doc3["operations"] = [{
            "kind": "transfer", "source_target": "ms", "destination_texture": "copy-dst",
            "destination_level": 0, "src_rect": [0, 0, 2, 2], "dst_rect": [0, 0, 2, 2],
            "mask": 0x4000, "filter": 9728, "framebuffer_srgb": False,
            "scissor": {"enabled": False, "box": [0, 0, 0, 0]},
        }]
        doc3["output"] = "ms"
        support.write_workload(d3, doc3)
        support.assert_refusal(self, "metal", d3, None, "unsupported", "full source and destination extents")

        # C2: GL_LUMINANCE8 initial + texture_update expansion and GL_RGB8 opaque alpha vs GL.
        d4, doc4 = support.ordered_fixture(support.scratch(self))
        l8_init = bytes([64] * 16)
        l8_upd = bytes([200] * 16)
        rgb8_raw = bytes([10, 20, 30, 0] * 16)  # byte 3 = 0 must sample as alpha=255
        for res, data in (
                ("vs-s", support.SAMPLE_VERTEX), ("fs-s", support.SAMPLE_FRAGMENT),
                ("q-full", support.quad_geometry()), ("l8-0", l8_init),
                ("l8-1", l8_upd), ("rgb8-0", rgb8_raw)):
            support.add_resource(d4, doc4, res, data)
        doc4["programs"] = [{"id": "sample", "vertex": {"source": "vs-s"}, "fragment": {"source": "fs-s"}}]
        doc4["targets"] = [support.ordered_target("out", clear=[0.0, 0.0, 0.0, 0.0])]
        doc4["textures"] = [
            {"id": "l8", "target": 0x0DE1, "base_level": 0, "max_level": 0,
             "levels": [{"level": 0, "width": 4, "height": 4, "internal_format": 0x8040,
                         "compressed": False, "layout": "L8", "row_stride": 4, "data": "l8-0"}]},
            {"id": "rgb8", "target": 0x0DE1, "base_level": 0, "max_level": 0,
             "levels": [{"level": 0, "width": 4, "height": 4, "internal_format": 0x8051,
                         "compressed": False, "layout": "RGBA8", "row_stride": 16, "data": "rgb8-0"}]},
        ]
        doc4["operations"] = [
            support.draw_operation(
                "out", "sample", attributes=[support.attribute(buffer="q-full")],
                samplers=[{"name": "MapSampler", "unit": 0}],
                texture_bindings=[{"unit": 0, "texture": "l8", "sampler": support.nearest_sampler()}]),
            {"kind": "texture_update", "texture": "l8", "level": 0, "data": "l8-1"},
            support.draw_operation(
                "out", "sample", attributes=[support.attribute(buffer="q-full")],
                samplers=[{"name": "MapSampler", "unit": 0}],
                texture_bindings=[{"unit": 0, "texture": "l8", "sampler": support.nearest_sampler()}]),
            support.draw_operation(
                "out", "sample", attributes=[support.attribute(buffer="q-full")],
                samplers=[{"name": "MapSampler", "unit": 0}],
                texture_bindings=[{"unit": 0, "texture": "rgb8", "sampler": support.nearest_sampler()}]),
        ]
        doc4["output"] = "out"
        p4 = support.translated(self, d4, doc4)
        g4, _, mg4 = support.replay_run(self, "gl", d4, observations=[(0, 0), (2, 0), (3, 0)])
        m4, _, mm4 = support.replay_run(self, "metal", d4, program=p4, observations=[(0, 0), (2, 0), (3, 0)])
        self.assertEqual(
            compare_observations(mg4, mm4, reference_dir=g4, candidate_dir=m4,
                                 first_operation=0, operation_count=4)["status"],
            "exact")
        self.assertEqual(observed(m4, mm4, 0, target=0), bytes([64, 64, 64, 255]) * 16)
        self.assertEqual(observed(m4, mm4, 2, target=0), bytes([200, 200, 200, 255]) * 16)
        self.assertEqual(observed(m4, mm4, 3, target=0), bytes([10, 20, 30, 255]) * 16)

    def test_target_backed_mixed_minification_mag_filter(self):
        support.hosts(self)
        d, doc = support.ordered_fixture(support.scratch(self))
        vs = (b"#version 120\nattribute vec2 in_POSITION;\n"
              b"attribute vec2 in_TEXCOORD0;\nvarying vec2 v_uv;\n"
              b"void main() { v_uv = in_TEXCOORD0;\n"
              b" gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        fs = (b"#version 120\nuniform sampler2D MapSampler;\nvarying vec2 v_uv;\n"
              b"void main() { gl_FragColor = texture2D(MapSampler, v_uv); }\n")
        verts = struct.pack(
            "<24f", -1.0, -1.0, 0.0, 0.0, 1.0, -1.0, 1.0, 0.0, 1.0, 1.0, 1.0, 1.0,
            -1.0, -1.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, -1.0, 1.0, 0.0, 1.0)
        pixels = bytes((10, 20, 30, 255)) * 8
        for res, body in (("vs", vs), ("fs", fs), ("verts", verts), ("img", pixels)):
            support.add_resource(d, doc, res, body)
        doc["programs"] = [{"id": "p", "vertex": {"source": "vs"},
                            "fragment": {"source": "fs"}}]
        src_t = support.ordered_target(
            "src", width=4, height=2, initialization="seed",
            initial_color={"blob": "img", "layout": "RGBA8", "origin": "lower_left"},
            color_texture="src-tex")
        src_t.pop("clear_color", None)
        doc["targets"] = [src_t, support.ordered_target("out", width=4, height=2)]
        doc["textures"] = [{"id": "src-tex", "target": 0x0DE1, "base_level": 0,
                            "max_level": 0, "levels": []}]
        sampler = dict(support.nearest_sampler(), min_filter=9729, mag_filter=9728,
                       wrap_s=33071, wrap_t=33071)
        attrs = [
            support.attribute("in_POSITION", location=0, buffer="verts",
                              components=2, stride=16, offset=0),
            support.attribute("in_TEXCOORD0", location=1, buffer="verts",
                              components=2, stride=16, offset=8),
        ]
        op = support.draw_operation(
            "out", "p", attributes=attrs, state=support.render_state(),
            samplers=[{"name": "MapSampler", "unit": 0}],
            texture_bindings=[{"unit": 0, "texture": "src-tex", "sampler": sampler}])
        op["state"]["viewport"] = [0, 0, 4, 2]
        doc["operations"] = [op]
        doc["output"] = "out"
        support.write_workload(d, doc)
        program = support.translate(self, d)
        gl, _, _ = support.replay_run(self, "gl", d)
        metal, _, _ = support.replay_run(self, "metal", d, program=program)
        self.assertEqual((metal / "result.bgra").read_bytes(),
                         (gl / "result.bgra").read_bytes())

    def test_target_orientation_and_standalone_nearest_boundaries(self):
        support.hosts(self)

        def f32(val: float) -> float:
            return struct.unpack("<f", struct.pack("<f", val))[0]

        def step_f32(val: float, steps: int) -> float:
            v = f32(val)
            bits = struct.unpack("<I", struct.pack("<f", v))[0]
            if v == 0.0:
                bits = steps if steps > 0 else (0x80000000 | (-steps))
            elif (bits & 0x80000000) == 0:
                bits = (bits + steps) & 0xFFFFFFFF
            else:
                bits = 0x80000000 | (((bits & 0x7FFFFFFF) - steps) & 0x7FFFFFFF)
            return struct.unpack("<f", struct.pack("<I", bits))[0]

        vs = (b"#version 120\nattribute vec2 in_POSITION;\nattribute vec2 in_TEXCOORD0;\n"
              b"varying vec2 v_uv;\nvoid main() { v_uv = in_TEXCOORD0;\n"
              b" gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        fs = (b"#version 120\nuniform sampler2D MapSampler;\nvarying vec2 v_uv;\n"
              b"void main() { gl_FragColor = texture2D(MapSampler, v_uv); }\n")
        programs: dict[bool, Path] = {}

        def run_uv(width: int, height: int, pixels: bytes, filt: int, wrap: int,
                   uvs: list[tuple[float, float]], target_backed: bool, label: str):
            d, doc = support.ordered_fixture(support.scratch(self))
            bl, br, tr, tl = uvs
            verts = struct.pack(
                "<24f",
                -1.0, -1.0, bl[0], bl[1],  1.0, -1.0, br[0], br[1],  1.0,  1.0, tr[0], tr[1],
                -1.0, -1.0, bl[0], bl[1],  1.0,  1.0, tr[0], tr[1], -1.0,  1.0, tl[0], tl[1],
            )
            for res, body in (("vs", vs), ("fs", fs), ("verts", verts), ("img", pixels)):
                support.add_resource(d, doc, res, body)
            doc["programs"] = [{"id": "p", "vertex": {"source": "vs"}, "fragment": {"source": "fs"}}]
            sampler = dict(support.nearest_sampler(), min_filter=filt, mag_filter=filt,
                           wrap_s=wrap, wrap_t=wrap)
            attrs = [
                support.attribute("in_POSITION", location=0, buffer="verts", components=2, stride=16, offset=0),
                support.attribute("in_TEXCOORD0", location=1, buffer="verts", components=2, stride=16, offset=8),
            ]
            out_t = support.ordered_target("out", width=width, height=height, clear=[0, 0, 0, 1])
            if target_backed:
                src_t = support.ordered_target(
                    "src", width=width, height=height, initialization="seed",
                    initial_color={"blob": "img", "layout": "RGBA8", "origin": "lower_left"},
                    color_texture="src-tex")
                src_t.pop("clear_color", None)
                doc["targets"] = [src_t, out_t]
                doc["textures"] = [{"id": "src-tex", "target": 0x0DE1, "base_level": 0,
                                    "max_level": 0, "levels": []}]
                tex_id = "src-tex"
            else:
                doc["targets"] = [out_t]
                doc["textures"] = [{
                    "id": "tex0", "target": 0x0DE1, "base_level": 0, "max_level": 0,
                    "levels": [{"level": 0, "width": width, "height": height,
                                "internal_format": 0x8058, "compressed": False,
                                "layout": "RGBA8", "row_stride": width * 4, "data": "img"}],
                }]
                tex_id = "tex0"
            op = support.draw_operation(
                "out", "p", attributes=attrs, state=support.render_state(),
                samplers=[{"name": "MapSampler", "unit": 0}],
                texture_bindings=[{"unit": 0, "texture": tex_id, "sampler": sampler}])
            op["state"]["viewport"] = [0, 0, width, height]
            doc["operations"] = [op]
            doc["output"] = "out"
            support.write_workload(d, doc)
            if target_backed not in programs:
                programs[target_backed] = support.translate(self, d)
            gl_out, _, _ = support.replay_run(self, "gl", d)
            metal_out, _, _ = support.replay_run(self, "metal", d, program=programs[target_backed])
            st = compare_pixels(
                (gl_out / "result.bgra").read_bytes(),
                (metal_out / "result.bgra").read_bytes(),
                width=width, height=height,
                reference_layout="BGRA8", reference_origin="lower_left",
                actual_layout="BGRA8", actual_origin="lower_left")
            self.assertTrue(st["exact"], (label, st))

        def stripes(w: int, h: int) -> bytes:
            return b"".join((bytes((255, 0, 255, 255)) if y % 2 else bytes((0, 255, 0, 255))) * w
                            for y in range(h))

        def distinct_rows(w: int, h: int) -> bytes:
            return b"".join(bytes(((y * 3 + 11) % 256, (y * 13 + 37) % 256, (y * 41 + 73) % 256, 255)) * w
                            for y in range(h))

        def distinct_cols(w: int, h: int) -> bytes:
            row = b"".join(bytes(((x * 5 + 17) % 256, (x * 19 + 41) % 256, (x * 53 + 7) % 256, 255))
                           for x in range(w))
            return row * h

        r63 = distinct_rows(4, 63)
        r64 = distinct_rows(4, 64)
        r1024 = distinct_rows(4, 1024)
        s2048 = stripes(4, 2048)
        s4096 = stripes(4, 4096)

        # R01/R04: Target-backed GL_REPEAT at integer boundaries -2..3 (+/-1 ULP)
        # under GL_NEAREST and GL_LINEAR (H=63).
        for n in (-2, -1, 0, 1, 2, 3):
            for tag, v in (("exact", float(n)), ("m1ulp", step_f32(float(n), -1)),
                           ("p1ulp", step_f32(float(n), 1))):
                with self.subTest(case=f"target_rep_nr_{n}_{tag}"):
                    run_uv(4, 63, r63, 9728, 10497, [(0.5, v)] * 4, True, f"rep_nr_{n}_{tag}")
            with self.subTest(case=f"target_rep_ln_{n}"):
                run_uv(4, 63, r63, 9729, 10497, [(0.5, float(n))] * 4, True, f"rep_ln_{n}")

        # R01/R04: Target-backed GL_MIRRORED_REPEAT (0x8370, H=64) across integer,
        # half-tile, texel-boundary and +/-1 ULP coordinates under NEAREST & LINEAR.
        for label, v in (
                ("m2", -2.0), ("m1", -1.0), ("0", 0.0), ("1", 1.0), ("2", 2.0), ("3", 3.0),
                ("0.25", 0.25), ("0.5", 0.5), ("1.25", 1.25), ("1.5", 1.5), ("m0.5", -0.5),
                ("1_64", f32(1.0 / 64)), ("1p1_64", f32(1.0 + 1.0 / 64)), ("m1_64", f32(-1.0 / 64)),
                ("0.5_m1ulp", step_f32(0.5, -1)), ("0.5_p1ulp", step_f32(0.5, 1)),
                ("1.5_m1ulp", step_f32(1.5, -1)), ("1.5_p1ulp", step_f32(1.5, 1))):
            with self.subTest(case=f"target_mir_nr_{label}"):
                run_uv(4, 64, r64, 9728, 0x8370, [(0.5, v)] * 4, True, f"mir_nr_{label}")
        for label, v in (("m1", -1.0), ("0", 0.0), ("0.5", 0.5), ("1", 1.0), ("1.5", 1.5), ("2", 2.0)):
            with self.subTest(case=f"target_mir_ln_{label}"):
                run_uv(4, 64, r64, 9729, 0x8370, [(0.5, v)] * 4, True, f"mir_ln_{label}")

        # R01/R04: Target-backed CLAMP_TO_EDGE nearest boundaries/neighbors and
        # high-contrast GL_LINEAR at H=2048 and H=4096 (1:1 clamp/repeat and -2..3).
        for label, w, h, img, filt, wrap, uvs in (
                ("clamp_nr_63_k1", 4, 63, r63, 9728, 33071, [(0.5, f32(1.0 / 63))] * 4),
                ("clamp_nr_64_k1", 4, 64, r64, 9728, 33071, [(0.5, f32(1.0 / 64))] * 4),
                ("clamp_nr_64_k1_m2ulp", 4, 64, r64, 9728, 33071, [(0.5, step_f32(1.0 / 64, -2))] * 4),
                ("clamp_nr_1024_k1023", 4, 1024, r1024, 9728, 33071, [(0.5, f32(1023.0 / 1024))] * 4),
                ("clamp_nr_1024_k1023_m1ulp", 4, 1024, r1024, 9728, 33071, [(0.5, step_f32(1023.0 / 1024, -1))] * 4),
                ("clamp_nr_1024_mid_m1ulp", 4, 1024, r1024, 9728, 33071, [(0.5, step_f32(0.5, -1))] * 4),
                ("clamp_nr_1024_mid_p1ulp", 4, 1024, r1024, 9728, 33071, [(0.5, step_f32(0.5, 1))] * 4),
                ("lin_2048_1to1_clamp", 4, 2048, s2048, 9729, 33071, [(0, 0), (1, 0), (1, 1), (0, 1)]),
                ("lin_2048_1to1_repeat", 4, 2048, s2048, 9729, 10497, [(0, 0), (1, 0), (1, 1), (0, 1)]),
                ("lin_2048_v0_repeat", 4, 2048, s2048, 9729, 10497, [(0.5, 0.0)] * 4),
                ("lin_2048_v1_repeat", 4, 2048, s2048, 9729, 10497, [(0.5, 1.0)] * 4),
                ("lin_4096_1to1_clamp", 4, 4096, s4096, 9729, 33071, [(0, 0), (1, 0), (1, 1), (0, 1)]),
                ("lin_4096_1to1_repeat", 4, 4096, s4096, 9729, 10497, [(0, 0), (1, 0), (1, 1), (0, 1)]),
                ("lin_4096_vm2_repeat", 4, 4096, s4096, 9729, 10497, [(0.5, -2.0)] * 4),
                ("lin_4096_vm1_repeat", 4, 4096, s4096, 9729, 10497, [(0.5, -1.0)] * 4),
                ("lin_4096_v0_repeat", 4, 4096, s4096, 9729, 10497, [(0.5, 0.0)] * 4),
                ("lin_4096_v1_repeat", 4, 4096, s4096, 9729, 10497, [(0.5, 1.0)] * 4),
                ("lin_4096_v2_repeat", 4, 4096, s4096, 9729, 10497, [(0.5, 2.0)] * 4),
                ("lin_4096_v3_repeat", 4, 4096, s4096, 9729, 10497, [(0.5, 3.0)] * 4),
                ("lin_4096_v65_repeat", 4, 4096, s4096, 9729, 10497, [(0.5, 65.0)] * 4),
                ("lin_4096_v1025_repeat", 4, 4096, s4096, 9729, 10497, [(0.5, 1025.0)] * 4),
                ("lin_4096_repeat_across_v1025", 4, 4096, s4096, 9729, 10497,
                 [(0, 1024), (1, 1024), (1, 1026), (0, 1026)]),
                ("nr_4096_v4097_repeat", 4, 4096, s4096, 9728, 10497, [(0.5, 4097.0)] * 4),
        ):
            with self.subTest(case=label):
                run_uv(w, h, img, filt, wrap, uvs, True, label)

        # R04/Section 5: all 27 standalone non-flipped nearest tie-breaking cases
        # at exact texel boundaries k/dim and +/-1 ULP (not texel centers).
        c2816 = distinct_cols(2816, 4)
        for k in (1, 16, 32, 512, 1023):
            v = f32(k / 1024.0)
            for tag, coord in (("exact", v), ("m1ulp", step_f32(v, -1)), ("p1ulp", step_f32(v, 1))):
                with self.subTest(case=f"standalone_v_{k}_{tag}"):
                    run_uv(4, 1024, r1024, 9728, 33071, [(0.5, coord)] * 4, False, f"v_{k}_{tag}")
        for k in (1, 17, 1408, 2815):
            u = f32(k / 2816.0)
            for tag, coord in (("exact", u), ("m1ulp", step_f32(u, -1)), ("p1ulp", step_f32(u, 1))):
                with self.subTest(case=f"standalone_u_{k}_{tag}"):
                    run_uv(2816, 4, c2816, 9728, 33071, [(coord, 0.5)] * 4, False, f"u_{k}_{tag}")
