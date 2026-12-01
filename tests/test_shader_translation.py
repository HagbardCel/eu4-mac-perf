"""Bounded GLSL-to-MSL translation: provenance, linkage and refusal.

Rendered pixels cannot establish which original program an artifact belongs to
or which compiler input produced it. These controls cover those identities and
the admission boundary; semantic equivalence is covered by the rendering
differentials.
"""

from __future__ import annotations

import shutil
import unittest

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
    b"void main() { vec4 eu4_fragColor = vec4(v_coord, 0.0, 1.0); "
    b"gl_FragColor = eu4_fragColor; }\n")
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
    def translate(self, vertex=VERTEX, fragment=FRAGMENT,
                  locations=None, samplers=None):
        output = support.scratch(self) / "translation"
        report = shader_translate.translate_program(
            vertex, fragment,
            {"Position": 3, "TexCoord": 1} if locations is None else locations,
            samplers, output)
        return report, output

    @unittest.skipUnless(HAVE_COMPILERS,
                         "glslangValidator and spirv-cross are not installed")
    def test_retains_provenance_and_linkage(self):
        report, output = self.translate()
        self.assertEqual(report["format_version"], 1)
        self.assertEqual(report["attributes"], [
            {"name": "Position", "location": 3, "components": 2},
            {"name": "TexCoord", "location": 1, "components": 2}])
        self.assertEqual(report["varyings"], {"v_coord": 0})
        # The injected output name avoids the identifier already in the source.
        self.assertNotEqual(report["fragment_output"]["name"], "eu4_fragColor")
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
        kinds = {(command["stage"], command["kind"])
                 for command in report["commands"]}
        self.assertEqual(kinds, {
            ("vertex", "original"), ("vertex", "spirv"), ("vertex", "msl"),
            ("fragment", "original"), ("fragment", "spirv"),
            ("fragment", "msl")})
        self.assertTrue(report["tools"]["glslangValidator"]["sha256"])

        # Different captured linkage is a different effective program even
        # though the original source is byte-identical.
        other, _ = self.translate(locations={"Position": 0, "TexCoord": 1})
        self.assertEqual(other["stages"]["vertex"]["original_sha256"],
                         report["stages"]["vertex"]["original_sha256"])
        self.assertNotEqual(other["stages"]["vertex"]["effective_sha256"],
                            report["stages"]["vertex"]["effective_sha256"])

    def test_refuses_unsupported_programs(self):
        cases = (
            ("preprocessor directive", VERTEX.replace(
                b"#version 120\n", b"#version 120\n#extension "
                b"GL_ARB_shader_texture_lod : enable\n"), FRAGMENT, None, None,
             "preprocessor directive"),
            ("uniform declaration", VERTEX, FRAGMENT.replace(
                b"void main", b"uniform vec4 COLOR;\nvoid main"), None, None,
             "uniform"),
            ("mismatched varying type", VERTEX, b"#version 120\n"
             b"varying vec3 v_coord;\n"
             b"void main() { gl_FragColor = vec4(v_coord, 1.0); }\n",
             None, None, "varying v_coord"),
            ("missing attribute mapping", VERTEX, FRAGMENT, {}, None,
             "attribute locations"),
            ("duplicate attribute location", b"#version 120\n"
             b"attribute vec2 A;\nattribute vec2 B;\n"
             b"void main() { gl_Position = vec4(A + B, 0.0, 1.0); }\n",
             b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
             {"A": 0, "B": 0}, None, "one index"),
            ("fragment output array", VERTEX, FRAGMENT.replace(
                b"gl_FragColor = eu4_fragColor;",
                b"gl_FragData[0] = eu4_fragColor;"), None, None,
             "gl_FragData"),
            ("explicit texture lookup", SAMPLING_VERTEX, SAMPLING_FRAGMENT
             .replace(b"texture2D(MapSampler, v_coord)",
                      b"texture2DLod(MapSampler, v_coord, 0.0)"),
             {"Position": 0}, {"MapSampler": 0}, "sampling operation"),
            ("derivative builtin", VERTEX, SAMPLING_FRAGMENT.replace(
                b"gl_FragColor = texture2D(MapSampler, v_coord);",
                b"gl_FragColor = vec4(dFdy(v_coord.y), 0.0, 0.0, 1.0);"),
             {"Position": 0}, {"MapSampler": 0}, "derivative"),
            ("missing sampler binding", SAMPLING_VERTEX, SAMPLING_FRAGMENT,
             {"Position": 0}, {}, "sampler bindings"),
            ("captured but undeclared sampler", VERTEX, FRAGMENT, None,
             {"MapSampler": 0}, "sampler bindings"),
            ("more than one sampled texture", SAMPLING_VERTEX,
             SAMPLING_FRAGMENT.replace(
                 b"void main", b"uniform sampler2D Other;\nvoid main")
             .replace(b"texture2D(MapSampler, v_coord)",
                      b"texture2D(MapSampler, v_coord) + "
                      b"texture2D(Other, v_coord)"),
             {"Position": 0}, {"MapSampler": 0, "Other": 1}, "more than one"),
            ("unsupported coordinate builtin", VERTEX, FRAGMENT.replace(
                b"gl_FragColor = eu4_fragColor;",
                b"gl_FragColor = gl_FragCoord;"), None, None, "gl_FragCoord"),
            ("unsupported declaration form", b"#version 120\n"
             b"attribute mat4 Transform;\n"
             b"void main() { gl_Position = Transform * vec4(0.0); }\n",
             b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
             {"Transform": 0}, None, "attribute"),
            ("unknown version", VERTEX.replace(b"#version 120",
                                               b"#version 130"),
             FRAGMENT, None, None, "version 120"),
            ("invalid UTF-8", b"\xff\xfe", FRAGMENT, None, None, "UTF-8"),
        )
        for name, vertex, fragment, locations, samplers, message in cases:
            with self.subTest(case=name):
                with self.assertRaises(shader_translate.TranslationError) as refused:
                    shader_translate.translate_program(
                        vertex, fragment,
                        {"Position": 3, "TexCoord": 1} if locations is None
                        else locations, samplers,
                        support.scratch(self) / "translation")
                self.assertIn(message.lower(), str(refused.exception).lower())

    @unittest.skipUnless(HAVE_COMPILERS,
                         "glslangValidator and spirv-cross are not installed")
    def test_rejects_a_source_only_valid_after_version_upgrade(self):
        # `uint` is valid in the modern compiler input but not in GLSL 1.20.
        # Only original-language validation discriminates this case.
        with self.assertRaises(shader_translate.TranslationError) as refused:
            self.translate(
                b"#version 120\nattribute vec2 Position;\n"
                b"void main() { uint n = 1u; "
                b"gl_Position = vec4(Position, float(n), 1.0); }\n",
                b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
                {"Position": 0})
        self.assertIn("original", str(refused.exception).lower())
