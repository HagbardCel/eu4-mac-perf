"""Bounded GLSL-to-MSL translation: provenance, preprocessing, linkage and
refusal.

These contracts are not observable through rendered pixels: the original,
preprocessed and effective compiler-input identities, the program-wide varying
assignment, and which constructs are refused before translation. Semantic
equivalence is established by the rendering differential controls.
"""

from __future__ import annotations

import json
import shutil
import unittest
from unittest import mock
from pathlib import Path

from tests import support
from tools import shader_translate
from tools.evidence import root, sha256_bytes, sha256_file, workload_resource
from tools.workload_view import view

Uniform = shader_translate.Uniform
TranslationError = shader_translate.TranslationError
HAVE_COMPILERS = all(
    shutil.which(name) for name in ("glslangValidator", "spirv-cross"))
requires_compilers = unittest.skipUnless(
    HAVE_COMPILERS, "glslangValidator and spirv-cross are not installed")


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
                  uniforms: dict[str, Uniform] | None = None,
                  flipped: set[str] | None = None) -> tuple:
        output = support.scratch(self) / "translation"
        report = shader_translate.translate_program(
            vertex, fragment,
            {"Position": 3, "TexCoord": 1} if locations is None else locations,
            samplers, output, uniforms=uniforms,
            flipped_samplers=flipped)
        return report, output

    def translate_sampling(self, fragment: bytes, **options) -> tuple:
        return self.translate(SAMPLING_VERTEX, fragment,
                              locations={"Position": 0}, **options)

    @requires_compilers
    def test_retains_identities_and_linkage(self):
        fragment = (
            b"#version 120\n"
            b"#if 0\n#define ACTIVE_CHANNEL 0.0\n#else\n"
            b"#define ACTIVE_CHANNEL 1.0\n#endif\n"
            b"uniform vec4 Color;\n"
            b"uniform vec4 Unused;\n"
            b"varying vec2 v_coord;\n"
            b"vec4 helper() { return Unused; }\n"
            b"void main() { gl_FragColor = Color * "
            b"vec4(v_coord, ACTIVE_CHANNEL, 1.0); }\n")
        report, output = self.translate(
            VERTEX, fragment, uniforms={"Color": Uniform(4, 1, False)})
        self.assertEqual(report["source"]["workspace"], str(support.REPO_ROOT))
        self.assertRegex(report["source"].get("head") or "", r"^[0-9a-f]{40}$")
        self.assertEqual(report["format_version"], 2)
        self.assertEqual(report["attributes"], {
            "Position": {"location": 3, "components": 2},
            "TexCoord": {"location": 1, "components": 2}})
        for stage, suffix, source in (("vertex", "vert", VERTEX),
                                      ("fragment", "frag", fragment)):
            identity = report["stages"][stage]
            self.assertEqual((output / f"original.{suffix}").read_bytes(), source)
            self.assertEqual(identity["original_sha256"], sha256_bytes(source))
            self.assertEqual(identity["preprocessed_sha256"],
                             sha256_file(
                                 output / f"{stage}.preprocessed.glsl"))
            self.assertEqual(identity["effective_sha256"],
                             sha256_file(output / f"{stage}.glsl"))
            self.assertEqual(identity["spirv_sha256"],
                             sha256_file(output / f"{stage}.spv"))
            self.assertEqual(identity["msl_sha256"],
                             sha256_file(output / f"{stage}.metal"))
        for name in ("glslangValidator", "spirv-cross"):
            tool = report["tools"][name]
            self.assertEqual(tool["sha256"], sha256_file(Path(tool["path"])))
        commands = report["commands"]
        self.assertEqual(len(commands), 8)
        for offset, stage in enumerate(("vertex", "fragment")):
            validate, preprocess, glslang, cross = \
                commands[offset * 4:offset * 4 + 4]
            self.assertEqual(
                [(command["stage"], command["tool"]) for command in
                 (validate, preprocess, glslang, cross)],
                [(stage, "glslangValidator")] * 3 + [(stage, "spirv-cross")])
            self.assertIn("-E", preprocess["arguments"])
            self.assertIn("-V", glslang["arguments"])
            self.assertIn("--msl", cross["arguments"])

        # The captured uniform is a fragment member; the vertex stage acquires
        # no block. The uncaptured declaration stays external and unbound, and
        # the conditional macro is expanded by the compiler.
        self.assertEqual(report["uniforms"], {
            "binding": 30,
            "members": [{"name": "Color", "components": 4, "stages": 2,
                         "offset": 0, "array_length": 0,
                         "captured_elements": 1}]})
        self.assertNotIn("EU4UniformBlock",
                         (output / "vertex.glsl").read_text())
        self.assertIn("layout(offset = 0) vec4 Color;",
                      (output / "fragment.glsl").read_text())
        self.assertIn("[[buffer(30)]]", (output / "fragment.metal").read_text())
        self.assertNotIn("[[buffer(29)]]",
                         (output / "fragment.metal").read_text())
        preprocessed = (output / "fragment.preprocessed.glsl").read_text()
        self.assertNotIn("ACTIVE_CHANNEL", preprocessed)

    @requires_compilers
    def test_sampler_parameters_receive_provenance(self):
        fragment = (
            b"#version 120\n"
            b"uniform sampler2D MapSampler;\n"
            b"varying vec2 v_coord;\n"
            b"vec4 fetch(sampler2D map, vec2 uv) { return texture2D(map, uv); }\n"
            b"void main() { gl_FragColor = fetch(MapSampler, v_coord); }\n")
        report, output = self.translate_sampling(
            fragment, samplers={"MapSampler": 0}, flipped={"MapSampler"})
        self.assertEqual(report["samplers"], [
            {"name": "MapSampler", "unit": 0, "stages": 2, "flip_v": True}])
        effective = (output / "fragment.glsl").read_text()
        self.assertIn("vec4 fetch(sampler2D map, vec3 map_sampling, vec2 uv)",
                      effective)
        self.assertIn("fetch(MapSampler, eu4_target_sampling[0].xyz, v_coord)", effective)
        self.assertIn("texture(map, eu4_target_uv(uv, map_sampling))", effective)
        self.assertTrue((output / "fragment.metal").read_text())

    def test_sampler_parameter_overload_positions(self):
        fragment = (
            b"#version 120\n"
            b"uniform sampler2D MapSampler;\n"
            b"varying vec2 v_coord;\n"
            b"vec4 fetch(float scale, sampler2D map) { "
            b"return texture2D(map, vec2(scale)); }\n"
            b"vec4 fetch(sampler2D map, vec2 uv) { "
            b"return texture2D(map, uv); }\n"
            b"void main() { gl_FragColor = fetch(MapSampler, v_coord); }\n")
        _report, output = self.translate_sampling(
            fragment, samplers={"MapSampler": 0}, flipped={"MapSampler"})
        effective = (output / "fragment.glsl").read_text()
        self.assertIn("vec4 fetch(float scale, sampler2D map, vec3 map_sampling)",
                      effective)
        self.assertIn("vec4 fetch(sampler2D map, vec3 map_sampling, vec2 uv)",
                      effective)
        self.assertIn("fetch(MapSampler, eu4_target_sampling[0].xyz, v_coord)", effective)

    @requires_compilers
    def test_derivative_orientation_rewrite(self):
        fragment = (
            b"#version 120\nvarying vec2 v_coord;\n"
            b"void main() { gl_FragColor = vec4(dFdx(v_coord).x, "
            b"dFdy(v_coord).y, fwidth(v_coord).x, 1.0); }\n")
        _report, output = self.translate_sampling(fragment)
        effective = (output / "fragment.glsl").read_text()
        self.assertIn("eu4_dFdy(", effective)
        self.assertIn("return -dFdy(x);", effective)
        self.assertNotIn("eu4_dFdx", effective)

    @requires_compilers
    def test_authentic_menu_frame_translation_inventory(self):
        base = root() / "research/g2/menu-frame/input"
        if not (base / "workload.json").is_file():
            self.skipTest("the retained menu-frame workload is absent")
        document = view(json.loads((base / "workload.json").read_text()))
        grouped: dict[str, list[dict]] = {}
        for operation in document["operations"]:
            grouped.setdefault(operation.get("program"), []).append(operation)
        accepted = refused = 0
        refused_programs = set()
        for index, program in enumerate(document["programs"]):
            interface = shader_translate._program_interface(
                document, grouped.get(program["id"], []))
            attributes, samplers, uniforms, flipped = interface
            try:
                shader_translate.translate_program(
                    workload_resource(document, base,
                                      program["vertex"]["source"]),
                    workload_resource(document, base,
                                      program["fragment"]["source"]),
                    {name: location
                     for name, (location, _width) in attributes.items()},
                    samplers, support.scratch(self) / f"program-{index}",
                    uniforms=uniforms, flipped_samplers=flipped,
                    attribute_components={name: width
                                         for name, (_location, width)
                                         in attributes.items()})
            except TranslationError:
                refused_programs.add(program["id"])
                refused += len(grouped.get(program["id"], []))
            else:
                accepted += len(grouped.get(program["id"], []))
        self.assertEqual((accepted, refused), (317, 0))
        self.assertEqual(refused_programs, set())

    @requires_compilers
    def test_inactive_sampler_declaration_is_not_admitted(self):
        fragment = (
            b"#version 120\n"
            b"uniform sampler2D Used;\n"
            b"uniform sampler2D Unused;\n"
            b"varying vec2 v_coord;\n"
            b"void main() { gl_FragColor = texture2D(Used, v_coord); }\n")
        report, output = self.translate_sampling(fragment, samplers={"Used": 0})
        self.assertEqual(report["inactive_samplers"], ["Unused"])
        self.assertNotIn("[[texture(28)]]",
                         (output / "fragment.metal").read_text())

    @requires_compilers
    def test_explicit_lod_sampling_is_admitted(self):
        fragment = (
            b"#version 120\n"
            b"#extension GL_ARB_shader_texture_lod : enable\n"
            b"uniform sampler2D MapSampler;\n"
            b"varying vec2 v_coord;\n"
            b"void main() { gl_FragColor = "
            b"texture2DLod(MapSampler, v_coord, 0.0); }\n")
        report, output = self.translate_sampling(fragment, samplers={"MapSampler": 0})
        self.assertIn("textureLod",
                      (output / "fragment.glsl").read_text())
        self.assertTrue((output / "fragment.metal").read_text())

    @requires_compilers
    def test_uniform_array_extent_reconciliation(self):
        fragment = (
            b"#version 120\nuniform vec4 Values[9];\nvarying vec2 v_coord;\n"
            b"void main() { gl_FragColor = Values[0] * "
            b"vec4(v_coord, 0.0, 1.0); }\n")
        report, output = self.translate_sampling(
            fragment, uniforms={"Values": Uniform(4, 4, True)})
        member, = report["uniforms"]["members"]
        self.assertEqual((member["name"], member["array_length"],
                          member["captured_elements"]),
                         ("Values", 9, 4))
        self.assertIn("vec4 Values[9];", (output / "fragment.glsl").read_text())

        dead = (
            b"#version 120\nuniform vec4 Values[9];\nvarying vec2 v_coord;\n"
            b"vec4 unused_helper() { return Values[8]; }\n"
            b"void main() { gl_FragColor = Values[0] * "
            b"vec4(v_coord, 0.0, 1.0); }\n")
        report, output = self.translate_sampling(
            dead, uniforms={"Values": Uniform(4, 4, True)})
        self.assertEqual(report["dead_functions"]["fragment"], ["unused_helper"])
        self.assertEqual(report["uniforms"]["members"][0]["captured_elements"], 4)
        self.assertIn("vec4 Values[9];", (output / "fragment.glsl").read_text())

        overload = (
            b"#version 120\nuniform vec4 Values[9];\nvarying vec2 v_coord;\n"
            b"vec4 helper(vec4 data) { return Values[0] + data; }\n"
            b"vec4 helper(vec4 data, vec4 extra) { "
            b"return Values[8] + data + extra; }\n"
            b"void main() { gl_FragColor = helper(vec4(v_coord, 0.0, 1.0)) "
            b"* Values[0]; }\n")
        report, output = self.translate_sampling(
            overload, uniforms={"Values": Uniform(4, 4, True)})
        self.assertEqual(report["dead_functions"]["fragment"], ["helper"])
        self.assertEqual(report["uniforms"]["members"][0]["captured_elements"], 4)
        self.assertIn("vec4 Values[9];", (output / "fragment.glsl").read_text())

        same_arity = (
            b"#version 120\nuniform vec4 Values[9];\nvarying vec2 v_coord;\n"
            b"vec4 helper(vec4 data) { return Values[0] + data; }\n"
            b"vec4 helper(vec3 data) { return Values[8] + vec4(data, 1.0); }\n"
            b"void main() { gl_FragColor = helper(vec4(v_coord, 0.0, 1.0)) "
            b"* Values[0]; }\n")
        with self.assertRaisesRegex(
                TranslationError, "(?i)not proven within that prefix"):
            self.translate_sampling(
                same_arity, uniforms={"Values": Uniform(4, 4, True)})

        for body in (b"int Index = 0; gl_FragColor = Values[Index]",
                     b"gl_FragColor = Values[8]"):
            with self.subTest(body=body):
                fragment = (
                    b"#version 120\nuniform vec4 Values[9];\n"
                    b"varying vec2 v_coord;\n"
                    b"void main() { " + body +
                    b" * vec4(v_coord, 0.0, 1.0); }\n")
                with self.assertRaisesRegex(
                        TranslationError, "(?i)not proven within that prefix"):
                    self.translate_sampling(
                        fragment, uniforms={"Values": Uniform(4, 4, True)})

        escaped = (
            b"#version 120\nuniform vec4 Values[9];\nvarying vec2 v_coord;\n"
            b"vec4 helper(vec4 data[9]) { return data[8]; }\n"
            b"void main() { gl_FragColor = helper(Values) + Values[0] * "
            b"vec4(v_coord, 0.0, 1.0); }\n")
        with self.assertRaisesRegex(
                TranslationError, "(?i)not proven within that prefix"):
            self.translate_sampling(escaped, uniforms={"Values": Uniform(4, 4, True)})

        small = (
            b"#version 120\nuniform vec4 Values[4];\nvarying vec2 v_coord;\n"
            b"void main() { gl_FragColor = Values[0] * "
            b"vec4(v_coord, 0.0, 1.0); }\n")
        report, _ = self.translate_sampling(
            small, uniforms={"Values": Uniform(4, 6, True)})
        member = next(item for item in report["uniforms"]["members"]
                      if item["name"] == "Values")
        self.assertEqual((member["array_length"], member["captured_elements"]),
                         (4, 4))

    @requires_compilers
    def test_unused_declared_attribute_is_removed(self):
        vertex = (
            b"#version 120\n"
            b"attribute vec2 in_POSITION;\n"
            b"attribute vec2 in_UNUSED;\n"
            b"varying vec2 v_uv;\n"
            b"void main() { v_uv = in_POSITION;\n"
            b" gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
        fragment = (
            b"#version 120\nvarying vec2 v_uv;\n"
            b"void main() { gl_FragColor = vec4(v_uv, 0.0, 1.0); }\n")
        report, output = self.translate(
            vertex, fragment, locations={"in_POSITION": 0})
        self.assertEqual(report["attributes"],
                         {"in_POSITION": {"location": 0, "components": 2}})
        self.assertNotIn("in_UNUSED", (output / "vertex.glsl").read_text())

    @requires_compilers
    def test_uniform_extent_contract_scopes_array_padding(self):
        declared = (
            b"#version 120\nuniform vec4 Values[6];\nvarying vec2 v_coord;\n"
            b"void main() { gl_FragColor = Values[0] + Values[5] * "
            b"vec4(v_coord, 0.0, 1.0); }\n")
        report, _ = self.translate_sampling(
            declared, uniforms={"Values": Uniform(4, 7, True)})
        member, = report["uniforms"]["members"]
        self.assertEqual((member["array_length"], member["captured_elements"]),
                         (6, 6))

        scalar = (
            b"#version 120\nuniform vec4 Tint;\nvarying vec2 v_coord;\n"
            b"void main() { gl_FragColor = Tint * vec4(v_coord, 0.0, 1.0); }\n")
        with self.assertRaisesRegex(TranslationError, "not an array"):
            self.translate_sampling(
                scalar, uniforms={"Tint": Uniform(4, 2, False)})

        accessed = (
            b"#version 120\nuniform vec4 Values[6];\nvarying vec2 v_coord;\n"
            b"void main() { gl_FragColor = Values[5] * "
            b"vec4(v_coord, 0.0, 1.0); }\n")
        with self.assertRaisesRegex(TranslationError, "not proven within that prefix"):
            self.translate_sampling(
                accessed, uniforms={"Values": Uniform(4, 5, True)})

    @requires_compilers
    def test_refuses_unsupported_programs(self):
        sampling = {"Position": 0}
        sampler = {"MapSampler": 0}
        cases = {
            "compiler-renamed uncaptured uniform": (
                VERTEX, FRAGMENT.replace(
                    b"void main", b"uniform vec4 device;\nvoid main").replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragColor = device * vec4(v_coord, 0.0, 1.0);"),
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
            "unsupported integer array": (
                VERTEX.replace(b"void main", b"uniform ivec4 Values[4];\nvoid main"),
                FRAGMENT, None, None, None, "uniform"),
            "captured alias names a scalar": (
                VERTEX,
                b"#version 120\nuniform vec4 Tint;\nvarying vec2 v_coord;\n"
                b"void main() { gl_FragColor = Tint * vec4(v_coord, 0.0, 1.0); }\n",
                None, None, {"Tint": Uniform(4, 1, True)}, "declares a scalar"),
            "conflicting array declaration": (
                VERTEX.replace(b"void main", b"uniform vec4 Values[2];\nvoid main"),
                FRAGMENT.replace(b"void main", b"uniform vec4 Values[3];\nvoid main"),
                None, None, None, "inconsistently"),
            "mismatched varying type": (
                VERTEX,
                b"#version 120\nvarying vec3 v_coord;\n"
                b"void main() { gl_FragColor = vec4(v_coord, 1.0); }\n",
                None, None, None, "varying v_coord"),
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
            "biased sampling": (
                SAMPLING_VERTEX, SAMPLING_FRAGMENT.replace(
                    b"texture2D(MapSampler, v_coord)",
                    b"texture2D(MapSampler, v_coord, 0.5)"),
                sampling, sampler, None, "image operands"),
            "external include": (
                VERTEX.replace(b"void main", b'#include "helper.vert"\nvoid main'),
                FRAGMENT, None, None, None, "external shader file"),
            "CRLF line-continuation include": (
                VERTEX.replace(b"void main",
                               b'#inc\\\r\nlude "helper.vert"\nvoid main'),
                FRAGMENT, None, None, None, "external shader file"),
            "unsupported extension": (
                VERTEX.replace(b"void main",
                               b"#extension GL_GOOGLE_include_directive : enable\n"
                               b"void main"),
                FRAGMENT, None, None, None, "extension"),
            "missing sampler binding": (
                SAMPLING_VERTEX, SAMPLING_FRAGMENT, sampling, {}, None,
                "samples a declared sampler"),
            "two sampler names on one unit": (
                SAMPLING_VERTEX, SAMPLING_FRAGMENT.replace(
                    b"void main", b"uniform sampler2D Other;\nvoid main"
                ).replace(b"texture2D(MapSampler, v_coord)",
                          b"texture2D(MapSampler, v_coord) + "
                          b"texture2D(Other, v_coord)"),
                sampling, {"MapSampler": 0, "Other": 0}, None, "share one unit"),
            "unestablished coordinate builtin": (
                VERTEX, FRAGMENT.replace(
                    b"gl_FragColor = vec4(v_coord, 0.0, 1.0);",
                    b"gl_FragColor = gl_FragCoord;"),
                None, None, None, "gl_FragCoord"),
            "sampler unit outside the Metal domain": (
                SAMPLING_VERTEX, SAMPLING_FRAGMENT, sampling,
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
            with self.subTest(case=name), self.assertRaises(TranslationError) as refused:
                self.translate(vertex, fragment, locations, samplers, uniforms)
            self.assertIn(message.lower(), str(refused.exception).lower())

        # Intentionally unbound attributes must be represented in the
        # canonical constant-attribute descriptors; omitting an active input
        # is refused instead of assuming inherited GL generic state.
        with self.assertRaisesRegex(TranslationError, "active shader input"):
            self.translate(VERTEX, FRAGMENT, {})

        # Captured metadata is read without defaults; incomplete, contradictory
        # or ambiguous descriptions are deliberate refusals. A bare array name
        # and its terminal [0] alias are one binding.
        base = {"name": "Color", "type": "float", "components": 4, "elements": 1}
        observed = shader_translate._observed_uniforms
        for record, expected in (
                (base, {"Color": Uniform(4, 1, False)}),
                ({"name": "Values", "type": "float", "rows": 3, "columns": 1,
                  "elements": 4}, {"Values": Uniform(3, 4, False)}),
                ({"name": "Values[0]", "type": "float", "rows": 3, "columns": 1,
                  "elements": 4}, {"Values": Uniform(3, 4, True)})):
            with self.subTest(record=record):
                self.assertEqual(observed([record]), expected)
        for name, removed, changes in (
                ("missing name", "name", None),
                ("missing elements", "elements", None),
                ("boolean elements", None, {"elements": True}),
                ("fractional width", None, {"components": 1.5}),
                ("integer type", None, {"type": "int"}),
                ("mixed dimensions", None, {"rows": 4}),
                ("boolean width", None, {"components": True}),
                ("zero elements", None, {"elements": 0}),
                ("excessive elements", None, {"elements": 513}),
                ("nonzero alias", None, {"name": "Color[1]"}),
                ("nested member", None, {"name": "Color[0].x"}),
                ("plain brackets", None, {"name": "Color[]"})):
            record = dict(base)
            if removed is not None:
                record.pop(removed)
            if changes is not None:
                record.update(changes)
            with self.subTest(case=name), self.assertRaises(TranslationError):
                observed([record])
        with self.assertRaisesRegex(TranslationError, "more than one captured binding"):
            observed([dict(base, name="Color"),
                      dict(base, name="Color[0]")])

    @requires_compilers
    def test_ordered_multi_program_preparation(self):
        directory, document, _reference = support.ordered_continuity(support.scratch(self))
        first = support.scratch(self) / "first"
        calls = []
        original = shader_translate.translate_program

        def counting(*arguments, **keywords):
            calls.append(arguments[0])
            return original(*arguments, **keywords)

        with mock.patch.object(shader_translate, "translate_program",
                               side_effect=counting):
            self.assertEqual(shader_translate.main(
                ["--input", str(directory), "--out", str(first)]), 0)
        self.assertEqual(len(calls), 2)
        index = json.loads((first / "program.json").read_text())
        self.assertEqual([entry["program"] for entry in index["programs"]],
                         [0, 1])
        artifacts = {entry["program"]: json.loads(
            (first / entry["artifact"]).read_text())
            for entry in index["programs"]}
        # Target-backed sampling is represented per sampler in the derived
        # artifact, and the ordinary-uniform interface is shared.
        self.assertEqual(artifacts[1]["samplers"], [
            {"name": "MapSampler", "unit": 0, "stages": 2, "flip_v": True}])
        self.assertEqual(artifacts[0]["samplers"], [])
        self.assertEqual([member["name"] for member in
                          artifacts[0]["uniforms"]["members"]],
                         ["u_Color", "u_Offset"])
        # The target-backed sampler is transformed through one generated
        # helper, so the coordinate expression is evaluated exactly once.
        effective = (first / "program-1/fragment.glsl").read_text()
        self.assertIn("vec2 eu4_target_uv(vec2 uv, vec3 state)", effective)
        self.assertIn("texture(MapSampler, eu4_target_uv(v_uv, eu4_target_sampling[0].xyz))",
                      effective)
        def rewrite(source, declared, present=None):
            units = {name: 0 for name in declared}
            return shader_translate._rewrite_sampling(
                source, declared, declared if present is None else present,
                "eu4_target_uv", "eu4_target_sampling", units)

        with self.assertRaises(TranslationError):
            rewrite("void main() { gl_FragColor = texture2D(indirect, uv); }",
                    {"MapSampler"})
        self.assertEqual(
            rewrite("void main() { gl_FragColor = texture2D(MapSampler, uv, 1.0); }",
                    {"MapSampler"}),
            "void main() { gl_FragColor = "
            "texture2D(MapSampler, eu4_target_uv(uv, eu4_target_sampling[0].xyz), 1.0); }")
        self.assertEqual(
            rewrite("void main() { gl_FragColor = "
                    "texture2D(Uploaded, texture2D(Surface, uv).rg); }",
                    {"Surface"}, {"Uploaded", "Surface"}),
            "void main() { gl_FragColor = "
            "texture2D(Uploaded, texture2D(Surface, "
            "eu4_target_uv(uv, eu4_target_sampling[0].xyz)).rg); }")
        self.assertEqual(
            rewrite("vec4 f(sampler2D Surface) { return texture2D(MapSampler, uv); }",
                    {"Surface"}, {"MapSampler"}),
            "vec4 f(sampler2D Surface, vec3 Surface_sampling) { "
            "return texture2D(MapSampler, uv); }")
        nested = rewrite(
            "vec4 inner(sampler2D s, vec2 uv) { return texture2D(s, uv); }\n"
            "vec4 outer(sampler2D s, vec2 uv) { return inner(s, uv); }\n"
            "void main() { gl_FragColor = outer(MapSampler, v_uv); }",
            {"MapSampler"})
        self.assertIn("vec4 inner(sampler2D s, vec3 s_sampling, vec2 uv)", nested)
        self.assertIn("vec4 outer(sampler2D s, vec3 s_sampling, vec2 uv)", nested)
        self.assertIn("return inner(s, s_sampling, uv)", nested)
        self.assertIn("outer(MapSampler, eu4_target_sampling[0].xyz, v_uv)", nested)
        self.assertIn("texture2D(s, eu4_target_uv(uv, s_sampling))", nested)
        with self.assertRaises(TranslationError):
            rewrite(
                "vec4 f(sampler2D s) { return texture2D(s, uv); }\n"
                "void main() { gl_FragColor = f(g()); }",
                {"MapSampler"})

        # Ordinary uniform values and buffer contents are not part of the
        # executable; changing them must not change the derived program.
        for record in document["resources"]:
            if record["id"].startswith("u-"):
                path = directory / record["blob"]
                body = bytearray(path.read_bytes())
                body[0] ^= 0x01
                path.write_bytes(bytes(body))
                record["bytes"] = len(body)
                record["sha256"] = sha256_bytes(bytes(body))
        support.write_workload(directory, document)
        third = support.scratch(self) / "third"
        self.assertEqual(shader_translate.main(
            ["--input", str(directory), "--out", str(third)]), 0)
        index = json.loads((third / "program.json").read_text())
        for entry in index["programs"]:
            changed = json.loads((third / entry["artifact"]).read_text())
            for key in ("attributes", "samplers", "uniforms"):
                self.assertEqual(changed[key], artifacts[entry["program"]][key])
            for stage in ("vertex", "fragment"):
                self.assertEqual(changed["stages"][stage]["msl_sha256"],
                                 artifacts[entry["program"]]["stages"][stage]
                                 ["msl_sha256"])

        # A draw that changes the captured linkage that one program's derived
        # ABI cannot express is refused rather than silently using the first
        # draw's binding.
        draw = next(operation for operation in document["operations"]
                    if operation.get("kind") == "draw"
                    and operation.get("program") == "fill")
        draw["attributes"] = [dict(draw["attributes"][0], location=2)]
        support.write_workload(directory, document)
        refused = support.scratch(self) / "refused"
        self.assertEqual(shader_translate.main(
            ["--input", str(directory), "--out", str(refused)]), 2)
        self.assertFalse((refused / "program.json").exists())
        for returncode, error in ((-9, shader_translate.TranslatorUnavailable),
                                  (1, TranslationError)):
            with mock.patch.object(shader_translate.subprocess, "run", return_value=mock.Mock(
                    returncode=returncode, stdout="", stderr="bad shader")), \
                    self.assertRaises(error):
                shader_translate._run(["glslangValidator"], "glslangValidator")

    def test_original_glsl_validity_is_established(self):
        # `uint` is valid GLSL 4.50 but not GLSL 1.20. Normalization alone would
        # make this program compile, so original-source validation must refuse
        # it first.
        with self.assertRaisesRegex(TranslationError, "(?i)original vertex"):
            shader_translate.translate_program(
                VERTEX.replace(b"void main", b"uint modern = 1u;\nvoid main"),
                FRAGMENT, {"Position": 3, "TexCoord": 1}, None,
                support.scratch(self) / "translation")
