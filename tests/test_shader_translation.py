"""Bounded GLSL-to-MSL translation: identity retention, linkage and refusal.

These are translator-specific contracts that the end-to-end rendering tests
cannot observe, such as the effective compiler input, the joint varying
assignment and sparse captured sampler units. Semantic equivalence of the
translated executable is established by the rendering differential controls.
"""

from __future__ import annotations

import shutil
import unittest
from unittest import mock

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


@unittest.skipUnless(HAVE_COMPILERS,
                     "glslangValidator and spirv-cross are not installed")
class ShaderTranslationTests(unittest.TestCase):
    def translate(self, vertex: bytes = VERTEX, fragment: bytes = FRAGMENT,
                  locations: dict[str, int] | None = None,
                  samplers: dict[str, int] | None = None) -> tuple:
        output = support.scratch(self) / "translation"
        report = shader_translate.translate_program(
            vertex, fragment,
            {"Position": 3, "TexCoord": 1} if locations is None else locations,
            samplers, output)
        return report, output

    def test_retains_identities_locations_and_linkage(self):
        report, output = self.translate()
        self.assertEqual(report["attributes"], {"Position": 3, "TexCoord": 1})
        self.assertEqual(report["attribute_locations"], [1, 3])
        self.assertEqual(report["varyings"], {"v_coord": 0})
        for stage, source in (("vertex", VERTEX), ("fragment", FRAGMENT)):
            identities = report["stages"][stage]
            self.assertEqual(identities["original_sha256"],
                             sha256_bytes(source))
            self.assertEqual(identities["effective_sha256"],
                             sha256_file(output / f"{stage}.glsl"))
            self.assertNotEqual(identities["original_sha256"],
                                identities["effective_sha256"])
            self.assertEqual(identities["glsl_sha256"],
                             identities["effective_sha256"])
            self.assertEqual(identities["msl_sha256"],
                             sha256_file(output / f"{stage}.metal"))
            self.assertTrue(report["tools"]["glslangValidator"]["version"])
        effective = (output / "vertex.glsl").read_text()
        self.assertIn("layout(location = 3) in vec2 Position;", effective)
        self.assertIn("layout(location = 1) in vec2 TexCoord;", effective)
        # One program-wide varying assignment, applied to both stages.
        self.assertIn("layout(location = 0) out vec2 v_coord;", effective)
        self.assertIn("layout(location = 0) in vec2 v_coord;",
                      (output / "fragment.glsl").read_text())
        self.assertIn('entry_point": "vertex_main"',
                      (output / "program.json").read_text())

    def test_preserves_sparse_captured_sampler_units(self):
        report, output = self.translate(
            SAMPLING_VERTEX, SAMPLING_FRAGMENT,
            {"Position": 0}, {"MapSampler": 3})
        self.assertEqual(report["samplers"],
                         [{"name": "MapSampler", "unit": 3, "index": 3}])
        self.assertIn("layout(binding = 3) uniform sampler2D MapSampler;",
                      (output / "fragment.glsl").read_text())
        metal = (output / "fragment.metal").read_text()
        self.assertIn("texture(3)", metal)
        self.assertIn("sampler(3)", metal)

    def test_refuses_unsupported_programs(self):
        cases = {
            "preprocessor directive": (
                VERTEX.replace(b"#version 120\n",
                               b"#version 120\n#extension "
                               b"GL_ARB_shader_texture_lod : enable\n"),
                FRAGMENT, None, "preprocessor directive"),
            "uniform declaration": (
                VERTEX, FRAGMENT.replace(b"void main",
                                         b"uniform vec4 COLOR;\nvoid main"),
                None, "uniform"),
            "mismatched varying type": (
                VERTEX,
                b"#version 120\nvarying vec3 v_coord;\n"
                b"void main() { gl_FragColor = vec4(v_coord, 1.0); }\n",
                None, "varying v_coord"),
            "missing attribute mapping": (VERTEX, FRAGMENT, {}, "attribute locations"),
            "duplicate attribute location": (
                b"#version 120\nattribute vec2 A;\nattribute vec2 B;\n"
                b"void main() { gl_Position = vec4(A + B, 0.0, 1.0); }\n",
                b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
                {"A": 0, "B": 0}, "one location"),
            "fragment output array": (
                VERTEX, FRAGMENT.replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragData[0] = vec4(1.0);"),
                None, "gl_FragData"),
            "unsupported attribute type": (
                b"#version 120\nattribute mat4 Transform;\n"
                b"void main() { gl_Position = Transform * vec4(0.0); }\n",
                b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
                {"Transform": 0}, "unsupported vertex declaration"),
            "texture lookup with an unsupported builtin": (
                VERTEX, FRAGMENT.replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragColor = texture2DLod(MapSampler, v_coord, 0.0);"),
                None, "sampling operation"),
            "unknown version": (
                VERTEX.replace(b"#version 120", b"#version 130"), FRAGMENT,
                None, "version 120"),
            "invalid shader source": (
                b"#version 120\nattribute vec2 in_POSITION;\n"
                b"void main() { gl_Position = ; }\n",
                b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
                {"in_POSITION": 0}, "glslangvalidator"),
            "invalid UTF-8": (b"\xff\xfe", FRAGMENT, None, "UTF-8"),
        }
        for name, (vertex, fragment, locations, message) in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(shader_translate.TranslationError) as refused:
                    shader_translate.translate_program(
                        vertex, fragment,
                        {"Position": 3, "TexCoord": 1} if locations is None
                        else locations, {},
                        support.scratch(self) / "translation")
                self.assertIn(message.lower(), str(refused.exception).lower())

    def test_refuses_sampler_linkage_mismatches(self):
        cases = {
            "declared but not captured": ({}, "sampler bindings"),
            "captured but not declared": (None, "sampler bindings"),
            "two sampled textures": (None, "more than 1"),
        }
        for name, (units, message) in cases.items():
            with self.subTest(case=name):
                vertex, fragment = SAMPLING_VERTEX, SAMPLING_FRAGMENT
                locations = {"Position": 0}
                if name == "captured but not declared":
                    vertex, fragment, units = VERTEX, FRAGMENT, {"MapSampler": 0}
                    locations = {"Position": 3, "TexCoord": 1}
                elif name == "two sampled textures":
                    fragment = SAMPLING_FRAGMENT.replace(
                        b"void main", b"uniform sampler2D Other;\nvoid main"
                    ).replace(b"texture2D(MapSampler, v_coord)",
                              b"texture2D(MapSampler, v_coord) + "
                              b"texture2D(Other, v_coord)")
                    units = {"MapSampler": 0, "Other": 1}
                with self.assertRaises(shader_translate.TranslationError) as refused:
                    shader_translate.translate_program(
                        vertex, fragment, locations, units,
                        support.scratch(self) / "translation")
                self.assertIn(message, str(refused.exception).lower())

    def test_translation_requires_its_compilers(self):
        with mock.patch.object(shader_translate.shutil, "which",
                              return_value=None):
            with self.assertRaises(shader_translate.TranslationError) as refused:
                shader_translate.translate_program(
                    b"#version 120\nvoid main() { gl_Position = vec4(0.0); }\n",
                    b"#version 120\nvoid main() { gl_FragColor = vec4(1.0); }\n",
                    {}, {}, support.scratch(self) / "translation")
        self.assertIn("glslangValidator", str(refused.exception))
