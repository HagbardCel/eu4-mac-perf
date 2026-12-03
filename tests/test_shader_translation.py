"""Bounded GLSL-to-MSL translation: provenance, preprocessing, linkage and
refusal.

These contracts are not observable through rendered pixels: the exact original,
preprocessed and effective compiler-input identities, the program-wide varying
assignment, and which constructs are refused. Semantic equivalence is
established by the rendering differential controls.
"""

from __future__ import annotations

import shutil
import unittest
from pathlib import Path

from tests import support
from tools import shader_translate
from tools.evidence import sha256_bytes, sha256_file

Uniform = shader_translate.Uniform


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
                  uniforms: dict[str, Uniform] | None = None) -> tuple:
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
        self.assertEqual(report["format_version"], 2)
        self.assertEqual(report["attributes"], {
            "Position": {"location": 3, "components": 2},
            "TexCoord": {"location": 1, "components": 2}})
        for stage, source in (("vertex", VERTEX), ("fragment", FRAGMENT)):
            identity = report["stages"][stage]
            self.assertEqual(identity["original_sha256"], sha256_bytes(source))
            self.assertEqual(identity["preprocessed_sha256"],
                             sha256_file(
                                 output / f"{stage}.preprocessed.glsl"))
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
        self.assertEqual(len(commands), 8)
        for offset, (stage, suffix) in enumerate((
                ("vertex", "vert"), ("fragment", "frag"))):
            validate, preprocess, compile_spv, cross = \
                commands[offset * 4:offset * 4 + 4]
            self.assertEqual(
                [(command["stage"], command["tool"])
                 for command in (validate, preprocess, compile_spv, cross)],
                [(stage, "glslangValidator"), (stage, "glslangValidator"),
                 (stage, "glslangValidator"), (stage, "spirv-cross")])
            original = str(output.resolve() / f"original.{suffix}")
            self.assertEqual(validate["arguments"][1:],
                             ["-S", suffix, original])
            self.assertEqual(preprocess["arguments"][1:],
                             ["-E", "-S", suffix, original])
            self.assertIn("-V", compile_spv["arguments"])
            self.assertIn(str(output.resolve() / f"{stage}.glsl"),
                          compile_spv["arguments"])
            self.assertIn("--msl", cross["arguments"])
            self.assertIn(str(output.resolve() / f"{stage}.spv"),
                          cross["arguments"])

        # A uniform-only program records one derived fragment member at the
        # fixed binding. The vertex stage acquires no member its source did not
        # declare, and decoration bindings are still requested.
        uniform_fragment = (
            b"#version 120\n"
            b"uniform vec4 Color;\n"
            b"varying vec2 v_coord;\n"
            b"void main() { gl_FragColor = Color * vec4(v_coord, 0.0, 1.0); }\n")
        report, output = self.translate(
            VERTEX, uniform_fragment,
            uniforms={"Color": Uniform(4, 1, False)})
        self.assertEqual(report["samplers"], [])
        self.assertEqual(report["uniforms"], {
            "binding": 30,
            "members": [{"name": "Color", "components": 4, "stages": 2,
                         "offset": 0, "array_length": 0}]})
        self.assertNotIn("EU4UniformBlock", (output / "vertex.glsl").read_text())
        fragment_glsl = (output / "fragment.glsl").read_text()
        self.assertIn("layout(std140, binding = 30) uniform EU4UniformBlock",
                      fragment_glsl)
        self.assertIn("layout(offset = 0) vec4 Color;", fragment_glsl)
        self.assertIn("[[buffer(30)]]", (output / "fragment.metal").read_text())
        self.assertIn("--msl-decoration-binding",
                      report["commands"][-1]["arguments"])

        # A captured array keeps its declared literal extent and indexing. The
        # layout is cumulative: one 16-byte slot per element.
        array_fragment = (
            b"#version 120\n"
            b"uniform vec4 Colors[3];\n"
            b"varying vec2 v_coord;\n"
            b"void main() { gl_FragColor = Colors[1] * vec4(v_coord, 0.0, 1.0); }\n")
        report, output = self.translate(
            VERTEX, array_fragment,
            uniforms={"Colors": Uniform(4, 3, True)})
        self.assertEqual(report["uniforms"], {
            "binding": 30,
            "members": [{"name": "Colors", "components": 4, "stages": 2,
                         "offset": 0, "array_length": 3}]})
        self.assertIn("layout(offset = 0) vec4 Colors[3];",
                      (output / "fragment.glsl").read_text())

        # The compiler establishes conditional expansion. The effective source
        # contains neither the directive nor the inactive macro name.
        conditional = (
            b"#version 120\n"
            b"#if 0\n#define CHANNEL 0.0\n#else\n#define CHANNEL 1.0\n#endif\n"
            b"varying vec2 v_coord;\n"
            b"void main() { gl_FragColor = vec4(v_coord, CHANNEL, 1.0); }\n")
        report, output = self.translate(VERTEX, conditional)
        preprocessed = (output / "fragment.preprocessed.glsl").read_text()
        self.assertNotIn("CHANNEL", preprocessed)
        self.assertNotIn("#if", preprocessed)
        self.assertEqual(report["stages"]["fragment"]["preprocessed_sha256"],
                         sha256_file(output / "fragment.preprocessed.glsl"))

    @unittest.skipUnless(HAVE_COMPILERS,
                         "glslangValidator and spirv-cross are not installed")
    def test_refuses_unsupported_programs(self):
        cases = {
            "uncaptured referenced uniform": (
                VERTEX, FRAGMENT.replace(
                    b"void main", b"uniform vec4 COLOR;\nvoid main").replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragColor = COLOR * vec4(v_coord, 0.0, 1.0);"),
                None, None, None, "not captured"),
            "unexpected captured uniform": (
                VERTEX, FRAGMENT, None, None,
                {"COLOR": Uniform(4, 1, False)}, "captured uniforms"),
            "conflicting uniform type": (
                VERTEX.replace(b"void main", b"uniform vec2 Tint;\nvoid main"),
                FRAGMENT.replace(b"void main", b"uniform vec3 Tint;\nvoid main"),
                None, None, {"Tint": Uniform(3, 1, False)}, "Tint"),
            "captured uniform width": (
                VERTEX,
                b"#version 120\nuniform vec3 Tint;\nvarying vec2 v_coord;\n"
                b"void main() { gl_FragColor = vec4(v_coord, Tint.x, 1.0); }\n",
                None, None, {"Tint": Uniform(4, 1, False)}, "4 components"),
            "boolean captured width": (
                VERTEX, FRAGMENT.replace(
                    b"void main", b"uniform float Color;\nvoid main").replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragColor = vec4(v_coord, 0.0, Color);"),
                None, None, {"Color": Uniform(True, 1, False)},
                "component width"),
            "unsupported matrix uniform": (
                VERTEX.replace(b"void main", b"uniform mat4 Transform;\nvoid main"),
                FRAGMENT, None, None, None, "uniform"),
            "unsupported integer array": (
                VERTEX.replace(b"void main", b"uniform ivec4 Values[4];\nvoid main"),
                FRAGMENT, None, None, None, "uniform"),
            "array length differs from capture": (
                VERTEX,
                b"#version 120\nuniform vec4 Values[9];\nvarying vec2 v_coord;\n"
                b"void main() { gl_FragColor = Values[0] * vec4(v_coord, 0.0, 1.0); }\n",
                None, None, {"Values": Uniform(4, 4, True)}, "9 elements"),
            "array width differs from capture": (
                VERTEX,
                b"#version 120\nuniform vec3 Values[4];\nvarying vec2 v_coord;\n"
                b"void main() { gl_FragColor = vec4(Values[0], 1.0); }\n",
                None, None, {"Values": Uniform(4, 4, True)}, "3 in the shader"),
            "captured array aliases a scalar": (
                VERTEX,
                b"#version 120\nuniform vec4 Tint;\nvarying vec2 v_coord;\n"
                b"void main() { gl_FragColor = Tint * vec4(v_coord, 0.0, 1.0); }\n",
                None, None, {"Tint": Uniform(4, 1, True)}, "scalar in the shader"),
            "scalar declaration with captured alias": (
                VERTEX,
                b"#version 120\nuniform vec4 Values[1];\nvarying vec2 v_coord;\n"
                b"void main() { gl_FragColor = Values[0] * vec4(v_coord, 0.0, 1.0); }\n",
                None, None, {"Values": Uniform(4, 1, False)},
                "scalar in the captured interface"),
            # A zero extent is invalid original GLSL, so the original
            # compiler establishes the refusal before any rewrite.
            "zero array length": (
                VERTEX.replace(b"void main", b"uniform vec4 Values[0];\nvoid main"),
                FRAGMENT, None, None, None, "positive integer"),
            "excessive array length": (
                VERTEX.replace(b"void main", b"uniform vec4 Values[513];\nvoid main"),
                FRAGMENT, None, None, None, "512"),
            "conflicting array declaration": (
                VERTEX.replace(b"void main", b"uniform vec4 Values[2];\nvoid main"),
                FRAGMENT.replace(b"void main", b"uniform vec4 Values[3];\nvoid main"),
                None, None, None, "inconsistently"),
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
                    b"#version 120\n",
                    b"#version 120\n#extension GL_ARB_shader_texture_lod : "
                    b"enable\n").replace(
                    b"texture2D(MapSampler, v_coord)",
                    b"texture2DLod(MapSampler, v_coord, 0.0)"),
                {"Position": 0}, {"MapSampler": 0}, None, "sampling operation"),
            "macro-expanded explicit texture lookup": (
                SAMPLING_VERTEX,
                b"#version 120\n#extension GL_ARB_shader_texture_lod : enable\n"
                b"#define SAMPLE(t, uv) texture2DLod(t, uv, 0.0)\n"
                b"uniform sampler2D MapSampler;\nvarying vec2 v_coord;\n"
                b"void main() { gl_FragColor = SAMPLE(MapSampler, v_coord); }\n",
                {"Position": 0}, {"MapSampler": 0}, None, "sampling operation"),
            "external include": (
                VERTEX.replace(b"void main", b'#include "helper.vert"\nvoid main'),
                FRAGMENT, None, None, None, "external shader file"),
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

        # Canonical captured metadata is read without defaults; incomplete,
        # contradictory or ambiguous descriptions are deliberate refusals.
        observed = shader_translate._observed_uniforms
        self.assertEqual(observed([{"name": "Color", "type": "float",
                                    "components": 4, "elements": 1}]),
                         {"Color": Uniform(4, 1, False)})
        self.assertEqual(observed([{"name": "Scale", "type": "float",
                                    "rows": 2, "columns": 1,
                                    "elements": 1}]),
                         {"Scale": Uniform(2, 1, False)})
        self.assertEqual(observed([{"name": "Values[0]", "type": "float",
                                    "rows": 3, "columns": 1,
                                    "elements": 4}]),
                         {"Values": Uniform(3, 4, True)})
        base = {"name": "Color", "type": "float", "components": 4,
                "elements": 1}
        for name, removed, changes in (
                ("missing name", "name", None),
                ("missing elements", "elements", None),
                ("boolean elements", None, {"elements": True}),
                ("fractional width", None, {"components": 1.5}),
                ("rows without columns", "components", {"rows": 2}),
                ("columns without rows", "components", {"columns": 1}),
                ("integer type", None, {"type": "int"}),
                ("mixed dimensions", None, {"rows": 4}),
                ("matrix", "components", {"rows": 2, "columns": 2}),
                ("boolean width", None, {"components": True}),
                ("zero elements", None, {"elements": 0}),
                ("excessive elements", None, {"elements": 513}),
                ("nonzero alias", None, {"name": "Color[1]"}),
                ("nested member", None, {"name": "Color[0].x"}),
                ("extent without alias", None, {"elements": 4}),
                ("plain array name", None, {"name": "Color[]"})):
            record = dict(base)
            if removed is not None:
                record.pop(removed)
            if changes is not None:
                record.update(changes)
            with self.subTest(case=name), \
                    self.assertRaises(shader_translate.TranslationError):
                observed([record])
        with self.assertRaisesRegex(shader_translate.TranslationError,
                                    "more than one captured binding"):
            observed([dict(base, name="Color"),
                      dict(base, name="Color[0]")])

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
