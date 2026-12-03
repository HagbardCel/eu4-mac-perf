"""Bounded GLSL-to-MSL translation: provenance, linkage and refusal.

These contracts are not observable through rendered pixels: the exact original
and effective compiler-input identities, the program-wide varying assignment,
and which constructs are refused before translation. Semantic equivalence is
established by the rendering differential controls.
"""

from __future__ import annotations

import shutil
import unittest
from pathlib import Path

from tests import support
from tools import shader_translate
from tools.evidence import sha256_bytes, sha256_file


HAVE_COMPILERS = all(
    shutil.which(name) for name in ("glslangValidator", "spirv-cross"))


VERTEX = (
    b"#version 120\n"
    b"attribute vec2 Position;\n"
    b"attribute vec2 TexCoord;\n"
    b"varying vec2 v_coord;\n"
    b"void main() { v_coord = TexCoord; "
    b"gl_Position = vec4(Position, 0.0, 1.0); }\n")
FRAGMENT = (
    b"#version 120\n"
    b"varying vec2 v_coord;\n"
    b"void main() { gl_FragColor = vec4(v_coord, 0.0, 1.0); }\n")
SAMPLING_VERTEX = (
    b"#version 120\n"
    b"attribute vec2 Position;\n"
    b"varying vec2 v_coord;\n"
    b"void main() { v_coord = Position * 0.5 + 0.5; "
    b"gl_Position = vec4(Position, 0.0, 1.0); }\n")
SAMPLING_FRAGMENT = (
    b"#version 120\n"
    b"uniform sampler2D MapSampler;\n"
    b"varying vec2 v_coord;\n"
    b"void main() { gl_FragColor = texture2D(MapSampler, v_coord); }\n")


class ShaderTranslationTests(unittest.TestCase):
    def translate(self, vertex: bytes = VERTEX, fragment: bytes = FRAGMENT,
                  locations: dict[str, int] | None = None,
                  samplers: dict[str, int] | None = None,
                  uniforms: dict[str, int] | None = None) -> tuple:
        output = support.scratch(self) / "translation"
        report = shader_translate.translate_program(
            vertex, fragment,
            {"Position": 3, "TexCoord": 1} if locations is None else locations,
            samplers, output, uniforms=uniforms)
        return report, output

    @unittest.skipUnless(HAVE_COMPILERS,
                         "glslangValidator and spirv-cross are not installed")
    def test_retains_identities_and_linkage(self):
        report, output = self.translate()
        self.assertEqual(report["format_version"], 1)
        self.assertEqual(report["attributes"], {
            "Position": {"location": 3, "components": 2},
            "TexCoord": {"location": 1, "components": 2}})
        for stage, source in (("vertex", VERTEX), ("fragment", FRAGMENT)):
            identity = report["stages"][stage]
            self.assertEqual(identity["original_sha256"], sha256_bytes(source))
            self.assertEqual(identity["effective_sha256"],
                             sha256_file(output / f"{stage}.glsl"))
            self.assertNotEqual(identity["original_sha256"],
                                identity["effective_sha256"])
            self.assertEqual(identity["spirv_sha256"],
                             sha256_file(output / f"{stage}.spv"))
            self.assertEqual(identity["msl_sha256"],
                             sha256_file(output / f"{stage}.metal"))
        for name in ("glslangValidator", "spirv-cross"):
            tool = report["tools"][name]
            self.assertEqual(tool["sha256"], sha256_file(Path(tool["path"])))
        commands = report["commands"]
        self.assertEqual(len(commands), 6)
        for offset, (stage, suffix) in enumerate((
                ("vertex", "vert"), ("fragment", "frag"))):
            original, compile_spv, cross = commands[offset * 3:offset * 3 + 3]
            self.assertEqual(
                [(command["stage"], command["tool"])
                 for command in (original, compile_spv, cross)],
                [(stage, "glslangValidator"), (stage, "glslangValidator"),
                 (stage, "spirv-cross")])
            self.assertEqual(
                original["arguments"][1:],
                ["-S", suffix,
                 str(output.resolve() / f"original.{suffix}")])
            self.assertIn("-V", compile_spv["arguments"])
            self.assertIn(str(output.resolve() / f"{stage}.glsl"),
                          compile_spv["arguments"])
            self.assertIn("--msl", cross["arguments"])
            self.assertIn(str(output.resolve() / f"{stage}.spv"),
                          cross["arguments"])

        # Multiple sampled units and ordinary float uniforms become derived
        # interface metadata. One program-wide block carries the same offsets
        # in both stages; a stage declares only what its source declared.
        uniform_vertex = (
            b"#version 120\n"
            b"attribute vec2 Position;\n"
            b"uniform vec2 UVScale;\n"
            b"uniform vec3 Tint;\n"
            b"varying vec2 v_uv;\n"
            b"varying float v_gain;\n"
            b"void main() { v_uv = Position * UVScale + vec2(0.5); "
            b"v_gain = Tint.x + 2.0 * Tint.z; "
            b"gl_Position = vec4(Position, 0.0, 1.0); }\n")
        uniform_fragment = (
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
            b"b.a * Alpha) * Weights; }\n")
        report, output = self.translate(
            uniform_vertex, uniform_fragment, {"Position": 0},
            {"First": 3, "Second": 7},
            {"Alpha": 1, "Tint": 3, "UVScale": 2, "Weights": 4})
        self.assertEqual(report["samplers"], [
            {"name": "First", "unit": 3}, {"name": "Second", "unit": 7}])
        self.assertEqual(report["uniforms"], {
            "binding": 30,
            "members": [
                {"name": "Alpha", "components": 1, "stages": 2, "offset": 0},
                {"name": "Tint", "components": 3, "stages": 3, "offset": 16},
                {"name": "UVScale", "components": 2, "stages": 1, "offset": 32},
                {"name": "Weights", "components": 4, "stages": 2, "offset": 48}]})
        vertex_glsl = (output / "vertex.glsl").read_text()
        fragment_glsl = (output / "fragment.glsl").read_text()
        for stage_glsl, present, absent in (
                (vertex_glsl, ("offset = 16) vec3 Tint", "offset = 32) vec2 UVScale"),
                 ("Alpha", "Weights")),
                (fragment_glsl, ("offset = 0) float Alpha", "offset = 16) vec3 Tint",
                 "offset = 48) vec4 Weights"), ("UVScale",))):
            self.assertIn(
                "layout(std140, binding = 30) uniform EU4UniformBlock", stage_glsl)
            for member in present:
                self.assertIn(member, stage_glsl)
            for member in absent:
                self.assertNotIn(member, stage_glsl)
        self.assertIn("[[buffer(30)]]", (output / "vertex.metal").read_text())
        self.assertIn("[[texture(7)]]", (output / "fragment.metal").read_text())
        self.assertIn("--msl-decoration-binding",
                      report["commands"][-1]["arguments"])

    def test_refuses_unsupported_programs(self):
        cases = {
            "preprocessor directive": (
                VERTEX.replace(b"#version 120\n",
                               b"#version 120\n#extension "
                               b"GL_ARB_shader_texture_lod : enable\n"),
                FRAGMENT, None, None, None, "preprocessor directive"),
            "missing captured uniform": (
                VERTEX, FRAGMENT.replace(b"void main",
                                         b"uniform vec4 COLOR;\nvoid main"),
                None, None, None, "captured uniforms"),
            "unexpected captured uniform": (
                VERTEX, FRAGMENT, None, None, {"COLOR": 4}, "captured uniforms"),
            "conflicting uniform type": (
                VERTEX.replace(b"void main", b"uniform vec2 Tint;\nvoid main"),
                FRAGMENT.replace(b"void main", b"uniform vec3 Tint;\nvoid main"),
                None, None, {"Tint": 3}, "uniform Tint is vec2"),
            "captured uniform width": (
                VERTEX.replace(b"void main", b"uniform vec3 Tint;\nvoid main"),
                FRAGMENT, None, None, {"Tint": 4}, "4 components"),
            "unsupported matrix uniform": (
                VERTEX.replace(b"void main", b"uniform mat4 Transform;\nvoid main"),
                FRAGMENT, None, None, None, "uniform"),
            "unsupported uniform array": (
                VERTEX.replace(b"void main", b"uniform vec4 Colors[4];\nvoid main"),
                FRAGMENT, None, None, None, "uniform"),
            "mismatched varying type": (
                VERTEX,
                b"#version 120\nvarying vec3 v_coord;\n"
                b"void main() { gl_FragColor = vec4(v_coord, 1.0); }\n",
                None, None, None, "varying v_coord"),
            "missing attribute mapping": (VERTEX, FRAGMENT, {}, None, None,
                                          "attribute locations"),
            "duplicate attribute location": (
                b"#version 120\nattribute vec2 A;\nattribute vec2 B;\n"
                b"void main() { gl_Position = vec4(A + B, 0.0, 1.0); }\n",
                b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
                {"A": 0, "B": 0}, None, None, "one index"),
            "fragment output array": (
                VERTEX, FRAGMENT.replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragData[0] = vec4(1.0);"),
                None, None, None, "gl_FragData"),
            "explicit texture lookup": (
                SAMPLING_VERTEX, SAMPLING_FRAGMENT.replace(
                    b"texture2D(MapSampler, v_coord)",
                    b"texture2DLod(MapSampler, v_coord, 0.0)"),
                {"Position": 0}, {"MapSampler": 0}, None, "sampling operation"),
            "missing sampler binding": (
                SAMPLING_VERTEX, SAMPLING_FRAGMENT, {"Position": 0}, {}, None,
                "sampler bindings"),
            "two sampler names on one unit": (
                SAMPLING_VERTEX, SAMPLING_FRAGMENT.replace(
                    b"void main", b"uniform sampler2D Other;\nvoid main"
                ).replace(b"texture2D(MapSampler, v_coord)",
                          b"texture2D(MapSampler, v_coord) + "
                          b"texture2D(Other, v_coord)"),
                {"Position": 0}, {"MapSampler": 0, "Other": 0}, None,
                "share one index"),
            "unestablished coordinate builtin": (
                VERTEX, FRAGMENT.replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragColor = gl_FragCoord;"),
                None, None, None, "gl_FragCoord"),
            "derivative operation": (
                VERTEX, FRAGMENT.replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragColor = vec4(dFdy(v_coord), 0.0, 1.0);"),
                None, None, None, "dFdy"),
            "sampler unit outside the Metal domain": (
                SAMPLING_VERTEX, SAMPLING_FRAGMENT, {"Position": 0},
                {"MapSampler": 16}, None, "0..15"),
            "unsupported declaration form": (
                b"#version 120\nattribute mat4 Transform;\n"
                b"void main() { gl_Position = Transform * vec4(0.0); }\n",
                b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
                {"Transform": 0}, None, None, "attribute"),
            "unknown version": (
                VERTEX.replace(b"#version 120", b"#version 130"), FRAGMENT,
                None, None, None, "version 120"),
            "invalid UTF-8": (b"\xff\xfe", FRAGMENT, None, None, None, "UTF-8"),
        }
        for name, (vertex, fragment, locations, samplers, uniforms,
                   message) in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(shader_translate.TranslationError) as refused:
                    shader_translate.translate_program(
                        vertex, fragment,
                        {"Position": 3, "TexCoord": 1} if locations is None
                        else locations, samplers,
                        support.scratch(self) / "translation", uniforms=uniforms)
                self.assertIn(message.lower(), str(refused.exception).lower())

    @unittest.skipUnless(HAVE_COMPILERS,
                         "glslangValidator and spirv-cross are not installed")
    def test_original_glsl_validity_is_established(self):
        # `uint` is valid GLSL 4.50 but not GLSL 1.20. Normalization alone would
        # make this program compile, so original-source validation must refuse
        # it first.
        with self.assertRaises(shader_translate.TranslationError) as refused:
            shader_translate.translate_program(
                VERTEX.replace(b"void main", b"uint modern = 1u;\nvoid main"),
                FRAGMENT, {"Position": 3, "TexCoord": 1}, None,
                support.scratch(self) / "translation")
        self.assertIn("original vertex", str(refused.exception).lower())
