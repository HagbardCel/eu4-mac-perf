"""The serialized workload contract rejects malformed and unsupported input.

Each case mutates a copy of the public fixture and asks the loader. The table
distinguishes a malformed representation (invalid input) from a valid operation
the current backend cannot execute (unsupported).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
import struct

from tests import support
from tests.support import FILL_FRAGMENT, FILL_VERTEX
from tools.evidence import EvidenceError, sha256_bytes, sha256_file, workload_resource
from tools.workload_view import _relations, inspect, prepare, view

INVALID = "invalid_input"
UNSUPPORTED = "unsupported"


def texture_entry(*, min_filter=9729, mag_filter=9729, sampler=None, level=0,
                  width=2, height=2, internal_format=0x8058, layout="RGBA8",
                  compressed=False, row_stride=16):
    sampler = {"wrap_r": 10497, "min_lod": -1000.0, "max_lod": 1000.0, "lod_bias": 0.0,
               "base_level": 0, "max_level": 1000, "compare_mode": 0,
               "compare_func": 515, "anisotropy": 1.0, **(sampler or {})}
    return {"unit": 0, "target": 0x0DE1, "target_name": "2D", "min_filter": min_filter,
            "mag_filter": mag_filter, "wrap_s": 33071, "wrap_t": 33071, "gl_sampler": sampler,
            "levels": [{"level": level, "width": width, "height": height,
                        "internal_format": internal_format, "layout": layout,
                        "compressed": compressed, "row_stride": row_stride,
                        "data": "pre-color"}]}


def existing_attachment(target, **fields):
    target.update(initialization="existing", **fields)
    target.pop("initial_color")


class WorkloadContractTests(unittest.TestCase):
    def setUp(self):
        support.host(self, "gl")

    def test_invalid_and_unsupported_input_is_refused(self):
        external = support.scratch(self, prefix="outside-") / "seed-copy.bgra"
        external.write_bytes((support.FIXTURES / "tiny-gl/blobs/seed.bgra").read_bytes())

        def symlinked_directory(directory):
            (directory / "linkdir").symlink_to(external.parent)

        def texture(document, internal_format, compressed, width=2, height=2,
                    row_stride=16, layout="RGBA8"):
            document["textures"] = [texture_entry(
                internal_format=internal_format, compressed=compressed,
                width=width, height=height, row_stride=row_stride, layout=layout)]

        def explicit_texture(document, *, duplicate=False, missing=False):
            texture(document, 0x8058, False, row_stride=8)
            item = document["textures"][0]
            sampler = {key: item.pop(key) for key in ("min_filter", "mag_filter", "wrap_s", "wrap_t")}
            sampler["gl_sampler"] = gl = item.pop("gl_sampler")
            item.update(id="surface", base_level=gl.pop("base_level"), max_level=gl.pop("max_level"))
            document["texture_bindings"] = [{"unit": item.pop("unit"), "sampler": sampler,
                                             "texture": "missing" if missing else item["id"]}]
            if duplicate:
                document["textures"].append(dict(item))

        truncated_vertex = b"\0" * 20

        def truncated_record(document):
            record = next(r for r in document["resources"] if r["id"] == "vertex-buffer")
            record.update(bytes=len(truncated_vertex), sha256=sha256_bytes(truncated_vertex))

        def indexed(document, base_vertex=0):
            seed = next(item for item in document["resources"]
                        if item["id"] == "pre-color")
            document["resources"].append(dict(seed, id="index-buffer"))
            document["draw"].update(
                indexed=True, index_type=5123, index_buffer="index-buffer",
                index_offset=0, base_vertex=base_vertex)

        def sampler_texture(document, level=0, **fields):
            texture(document, 0x8058, False, row_stride=8)
            document["textures"][0]["gl_sampler"].update(fields)
            document["textures"][0]["levels"][0].update(level=level)

        def uniform(**fields):
            return lambda document: document["uniforms"].append(dict(
                {"name": "COLOR", "type": "float", "components": 4,
                 "elements": 1, "buffer": "vertex-buffer"}, **fields))

        def existing_target(document, **fields):
            existing_attachment(document["target"], **fields)

        cases = {
            "mistyped uniforms collection": (lambda d: d.update(uniforms={}), INVALID, "array"),
            "missing attributes collection": (lambda d: d.pop("attributes"), INVALID, "attribute must be an array"),
            "missing uniforms collection": (lambda d: d.pop("uniforms"), INVALID, "uniform must be an array"),
            "missing samplers collection": (lambda d: d.pop("samplers"), INVALID, "sampler must be an array"),
            "negative mip level": (lambda d: sampler_texture(d, level=-1), INVALID, "negative mip level"),
            "missing base mip limit": (
                lambda d: (sampler_texture(d), d["textures"][0]["gl_sampler"].pop("base_level")),
                INVALID, "incomplete mip level limits"),
            "fractional base mip limit": (
                lambda d: sampler_texture(d, base_level=1.5), INVALID, "incomplete resource descriptor"),
            "maximum below base mip limit": (
                lambda d: sampler_texture(d, base_level=2, max_level=1), UNSUPPORTED, "invalid level range"),
            "missing textures collection": (lambda d: d.pop("textures"), INVALID, "textures must be an array"),
            "missing format version": (lambda d: d.pop("format_version"), INVALID, "format version"),
            "unsupported format version": (lambda d: d.update(format_version=2), INVALID, "format version"),
            "single-draw target ownership field": (
                lambda d: d["target"].update(color_texture=None), INVALID, "alias a texture resource"),
            "contradictory srgb declaration": (lambda d: d["target"].update(srgb=True), INVALID, "srgb declaration"),
            "boolean supplied as a float": (
                lambda d: d["state"]["gl_state"]["alpha_test"].update(ref=True),
                INVALID, "alpha test state is incomplete"),
            "missing viewport": (lambda d: d["state"].pop("viewport"), INVALID, "viewport"),
            "incorrect resource digest": (lambda d: d["resources"][0].update(sha256="0" * 64), INVALID, "sha256"),
            "incorrect resource byte count": (
                lambda d: d["resources"][0].update(bytes=d["resources"][0]["bytes"] + 4), INVALID, "bytes"),
            "duplicate resource identity": (
                lambda d: d["resources"].append(dict(d["resources"][0])), INVALID, "duplicate"),
            "duplicate attribute location": (
                lambda d: d["attributes"].append(dict(d["attributes"][0])), INVALID, "duplicate attribute"),
            "invalid image layout": (lambda d: d["target"]["initial_color"].update(layout="RGB565"), INVALID, "layout"),
            "inconsistent uniform payload size": (uniform(elements=2), INVALID, "payload size"),
            "unknown uniform type": (uniform(type="vec4"), INVALID, "unknown type"),
            "depth attachment without a captured seed": (
                lambda d: d["target"].update(depth_bits=32), INVALID, "depth seed"),
            "missing seed in seed mode": (lambda d: d["target"].pop("initial_color"), INVALID, "initial colour"),
            "resource path outside the input": (
                lambda d: d["resources"][0].update(blob=str(external)), INVALID, "unconfined"),
            "resource reached through a symlinked directory": (
                lambda d: d["resources"][0].update(blob=f"linkdir/{external.name}"),
                INVALID, "resolves outside", symlinked_directory),
            "boolean supplied as an integer field": (
                lambda d: d["target"].update(width=True), INVALID, "required field"),
            "truncated vertex payload with consistent identity": (
                truncated_record,
                INVALID, "runs past", lambda directory: (directory / "blobs/vertex.bin").write_bytes(truncated_vertex)),
            "non-indexed draw with index buffer": (
                lambda d: d["draw"].update(index_buffer="vertex-buffer"), INVALID, "index binding"),
            "non-indexed draw with index offset": (
                lambda d: d["draw"].update(index_offset=0), INVALID, "index binding"),
            "unknown texture identity": (lambda d: explicit_texture(d, missing=True), INVALID, "undeclared texture"),
            "duplicate texture identity": (
                lambda d: explicit_texture(d, duplicate=True), INVALID, "duplicate texture identity"),
            "duplicate binding unit": (
                lambda d: (explicit_texture(d), d["texture_bindings"].extend(d["texture_bindings"][:1])),
                INVALID, "duplicate texture unit"),
            "contradictory texture layout": (
                lambda d: texture(d, 0x8058, False, layout="RGBA16F"), INVALID, "layout disagrees"),
            "indexed draw without index data": (lambda d: d["draw"].update(indexed=True), INVALID, "index"),
            "missing captured gl state": (
                lambda d: d["state"].pop("gl_state"), UNSUPPORTED, "captured gl render state"),
            "explicitly empty optional attribute name": (
                lambda d: d["attributes"][1].update(name=""), UNSUPPORTED, "glsl name"),
            "omitted optional attribute name": (
                lambda d: d["attributes"][1].pop("name", None), UNSUPPORTED, "glsl name"),
            "valid integer attribute": (
                lambda d: d["attributes"][0].update(integer=True, gl_type=5124), UNSUPPORTED, "integer"),
            "integer attribute with a float type": (
                lambda d: d["attributes"][0].update(integer=True), INVALID, "non-integer type"),
            "indexed draw with negative effective vertices": (
                lambda d: indexed(d, base_vertex=-65536), INVALID, "out-of-domain"),
            "instanced draw": (lambda d: d["draw"].update(instance_count=2), UNSUPPORTED, "instanced"),
            "unrepresented texture format": (
                lambda d: texture(d, 0x8229, False, 2, 2, 8), UNSUPPORTED, "not represented"),
            "known but unimplemented uniform type": (
                uniform(type="int", elements=4, buffer="pre-color"), UNSUPPORTED, "uniform"),
            "existing attachment without a CPU seed": (existing_target, UNSUPPORTED, "not reconstructed"),
            "single-draw serialized texture alias": (
                lambda d: d["target"].update(color_texture="pre-color"), INVALID, "alias a texture"),
            "existing attachment with clear values": (
                lambda d: existing_target(d, clear_color=[0, 0, 0, 1]), INVALID, "cannot carry cpu initialization"),
            "legacy constant object reaches the backend refusal": (
                lambda d: d["program"].update(constants={"blob": "shader-vertex", "binding": 1, "consumed_bytes": 1}),
                UNSUPPORTED, "constant block"),
            "constant binding array reaches the backend refusal": (
                lambda d: d["program"].update(constants=[
                    {"blob": "shader-vertex", "binding": 1, "consumed_bytes": 1, "stages": 1},
                    {"blob": "shader-pixel", "binding": 1, "consumed_bytes": 1, "stages": 2}]),
                UNSUPPORTED, "constant block"),
        }
        for name, entry in cases.items():
            with self.subTest(case=name):
                support.refused(self, "tiny-gl", "gl", *entry)


class ResourceResolutionTests(unittest.TestCase):
    def test_python_resource_resolution_rejects_duplicate_identity(self):
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["resources"].append(dict(document["resources"][0]))
        identity = document["resources"][0]["id"]
        with self.assertRaises(EvidenceError) as refused:
            workload_resource(document, directory, identity)
        self.assertIn("exactly one", str(refused.exception))


    def test_canonical_view_reports_output_and_resources(self):
        document = json.loads((support.FIXTURES / "tiny-gl/workload.json").read_text())
        document["textures"] = [texture_entry(
            min_filter=9728, mag_filter=9728, level=2, layout="BGRA8",
            row_stride=8, sampler={"base_level": 2, "max_level": 5})]
        canonical = view(document)
        self.assertEqual(canonical["output"], "target-0")
        self.assertEqual(canonical["resources"], document["resources"])
        self.assertEqual(canonical["targets"][0]["id"], "target-0")
        self.assertEqual(canonical["programs"][0]["id"], "program-0")
        texture = canonical["textures"][0]
        self.assertEqual((texture["base_level"], texture["max_level"]), (2, 5))
        sampler = canonical["operations"][0]["texture_bindings"][0]["sampler"]
        self.assertEqual(sampler["min_filter"], 9728)
        self.assertEqual(sampler["gl_sampler"]["wrap_r"], 10497)
        document["textures"][0]["gl_sampler"] = None
        with self.assertRaisesRegex(ValueError, "incomplete mip level limits"):
            view(document)


class OrderedWorkloadContractTests(unittest.TestCase):
    """Temporal and resource references in the ordered form are validated."""

    def setUp(self):
        support.host(self, "gl")

    def ordered(self):
        directory, document = support.copy("tiny-gl", support.scratch(self))
        support.as_ordered(document)
        return directory, document

    def test_ordered_references_are_validated(self):
        sampler = support.nearest_sampler()
        binding = [{"unit": 0, "texture": "surface", "sampler": sampler}]

        def feedback_alias(document):
            document["textures"].append({"id": "surface", "target": 3553,
                "base_level": 0, "max_level": 0, "levels": []})
            document["targets"][0]["color_texture"] = "surface"
            document["operations"][0].update(
                texture_bindings=binding, samplers=[{"name": "MapSampler", "unit": 0}])

        def indexed(document):
            document["resources"].append(dict(document["resources"][0], id="indices"))
            document["operations"][0]["draw"].update(
                indexed=True, index_type=5123, index_buffer="indices", index_offset=0)

        array_shader = (b"#version 120\nuniform vec4 u_Colors[2];\n"
                        b"void main() { gl_FragColor = u_Colors[0] + u_Colors[1]; }\n")
        full = struct.pack("<8f", 1, 0, 0, 1, 0, 1, 0, 1)

        def reflected_array(directory, document, rows=4, elements=2,
                            payload=full, name="u_Colors", omit=False):
            for identity, body in (("array-shader", array_shader), ("array-values", payload), ("full-array", full)):
                support.add_resource(directory, document, identity, body)
            document["programs"][0]["fragment"] = {"source": "array-shader"}
            document["operations"][0]["uniforms"] = [
                {"name": "u_Colors", "type": "float", "components": 4, "elements": 2, "buffer": "full-array"}]
            supplied = [] if omit else [
                {"name": name, "type": "float", "components": rows, "elements": elements, "buffer": "array-values"}]
            document["operations"].append(dict(document["operations"][0], uniforms=supplied))

        def reflect(**fields):
            return lambda directory, document: reflected_array(
                directory, document, **fields)

        cases = {
            "unknown draw target": (
                lambda directory, d: d["operations"][0].update(target="missing"), INVALID, "undeclared target"),
            "update beyond the allocation": (
                lambda _, d: d["operations"].append({
                    "kind": "buffer_update", "buffer": "vertex-buffer",
                    "offset": 100, "data": "pre-color"}), INVALID, "beyond its buffer extent"),
            "index update invalidates the draw": (
                lambda directory, d: (support.add_resource(directory, d, "wide", b"\xe8\x03"),
                    indexed(d), d["operations"].insert(0, {
                        "kind": "buffer_update", "buffer": "indices",
                        "offset": 0, "data": "wide"})), INVALID, "span runs past"),
            "existing attachment execution": (
                lambda _, d: existing_attachment(d["targets"][0]), UNSUPPORTED, "not reconstructed"),
            "feedback alias": (lambda _, d: feedback_alias(d), INVALID, "samples the attachment it writes"),
            "buffer used after destruction": (
                lambda _, d: d["operations"].extend([{"kind": "buffer_destroy", "buffer": "vertex-buffer"},
                    dict(d["operations"][0])]), INVALID, "destroyed"),
            "target-backed texture destruction": (
                lambda _, d: (d["textures"].append({"id": "surface", "target": 3553,
                    "base_level": 0, "max_level": 0, "levels": []}),
                    d["targets"][0].__setitem__("color_texture", "surface"),
                    d["operations"].append({"kind": "texture_destroy", "texture": "surface"})),
                UNSUPPORTED, "target-backed storage"),
            "texture update without identity": (
                lambda _, d: d["operations"].append({"kind": "texture_update", "level": 0}),
                INVALID, "missing its identity"),
            "missing active uniform": (reflect(omit=True), UNSUPPORTED, "complete active uniform set"),
            "partial uniform array": (
                reflect(elements=1, payload=struct.pack("<4f", 1, 0, 0, 1)),
                UNSUPPORTED, "disagrees with the linked interface"),
            "incompatible uniform width": (
                reflect(rows=3, payload=struct.pack("<6f", 1, 0, 0, 1, 0, 1)),
                UNSUPPORTED, "disagrees with the linked interface"),
            "nonzero array index": (reflect(name="u_Colors[1]"), UNSUPPORTED, "is not supplied by this draw"),
            "malformed array name": (reflect(name="u_Colors[0][0]"), UNSUPPORTED, "is not supplied by this draw"),
            "contradictory mixed forms": (lambda _, d: d.update(draw={}), INVALID, "cannot also carry"),
            "malformed present collection": (
                lambda _, d: d["operations"][0].update(uniforms="invalid"), INVALID, "malformed collection"),
            "unknown operation kind": (
                lambda _, d: d["operations"].append({"kind": "copy"}), INVALID,
                "unknown kind"),
            "multisample seed target": (
                lambda _, d: d["targets"][0].__setitem__("samples", 4), INVALID,
                "single-sample seed image"),
            "depth-only clear leaves colour undefined": (
                lambda _, d: (
                    d["targets"][0].update(initialization="undefined", depth_bits=32),
                    d["targets"][0].pop("initial_color", None),
                    d["targets"][0].pop("initial_layout", None),
                    d["targets"][0].pop("initial_origin", None),
                    d["operations"].__setitem__(0, {
                        "kind": "clear", "target": "t", "mask": 256,
                        "color": [0.0, 0.0, 0.0, 1.0], "depth": 1.0, "stencil": 0,
                        "state": support.render_state(depth_write=True)})),
                INVALID, "undefined colour contents"),
            "unknown initialization blended draw": (
                lambda _, d: (
                    d["targets"][0].update(initialization="undefined"),
                    d["targets"][0].pop("initial_color", None),
                    d["targets"][0].pop("initial_layout", None),
                    d["targets"][0].pop("initial_origin", None),
                    d["operations"][0]["state"]["blend"].update(enabled=True, src_rgb=770, dst_rgb=771)),
                INVALID, "undefined colour attachment"),
            "multiple drawable targets": (
                lambda _, d: (
                    d["targets"][0].update(drawable=True),
                    d["targets"].append(dict(d["targets"][0], id="t2"))),
                INVALID, "at most one drawable target"),
            "transfer from undefined target": (
                lambda _, d: (
                    d["targets"].append(dict(d["targets"][0], id="src", initialization="undefined")),
                    d["targets"][1].pop("initial_color", None),
                    d["targets"][1].pop("initial_layout", None),
                    d["targets"][1].pop("initial_origin", None),
                    d["operations"].insert(0, {
                        "kind": "transfer", "source_target": "src", "destination_target": "t",
                        "src_rect": [0, 0, 4, 4], "dst_rect": [0, 0, 4, 4],
                        "mask": 16384, "filter": 9728, "framebuffer_srgb": False,
                        "scissor": {"enabled": False, "box": [0, 0, 0, 0]}})),
                INVALID, "undefined attachment aspect"),
            "partial transfer into undefined target": (
                lambda _, d: (
                    d["targets"].append(dict(d["targets"][0], id="dst", initialization="undefined")),
                    d["targets"][1].pop("initial_color", None),
                    d["targets"][1].pop("initial_layout", None),
                    d["targets"][1].pop("initial_origin", None),
                    d["operations"].append({
                        "kind": "transfer", "source_target": "t", "destination_target": "dst",
                        "src_rect": [0, 0, 2, 2], "dst_rect": [0, 0, 2, 2],
                        "mask": 16384, "filter": 9728, "framebuffer_srgb": False,
                        "scissor": {"enabled": False, "box": [0, 0, 0, 0]}})),
                INVALID, "partial transfer requires defined"),
        }
        for name, (mutate, status, fragment) in cases.items():
            with self.subTest(case=name):
                directory, document = self.ordered()
                mutate(directory, document)
                support.write_workload(directory, document)
                support.assert_refusal(self, "gl", directory, None, status, fragment)


    def test_effective_index_bytes_follow_operation_order(self):
        """An invalid initial index buffer is corrected before consumption.

        One execution, three discriminating draws: indexed buffer A (corrected
        by an earlier update), a non-indexed draw over the same geometry, and an
        indexed draw with distinct buffer B. A backend that validated against
        the initial bytes, reused A, or inherited the element binding produces a
        different image and different observed index resources.
        """
        directory, document = self.ordered()
        vertices = (support.quad_geometry(-1.0, -1.0, -0.5, -0.5)
                    + support.quad_geometry(-0.5, -1.0, 0.0, -0.5))
        prefix = struct.pack("<2H", 6, 9)      # valid indices for the other quad

        bad = prefix + struct.pack("<6H", 1000, 1000, 1000, 1000, 1000, 1000)
        corrected = struct.pack("<6H", 0, 1, 2, 3, 4, 5)
        good_a = prefix + corrected
        indices_b = struct.pack("<2H", 0, 3) + struct.pack("<6H", 6, 7, 8, 9, 10, 11)
        colours = {"red": struct.pack("<4f", 1, 0, 0, 1),
                   "green": struct.pack("<4f", 0, 1, 0, 1),
                   "blue": struct.pack("<4f", 0, 0, 1, 1)}
        support.add_resource(directory, document, "vertices", vertices)
        for identity, body in (("bad-indices", bad), ("good-indices", corrected),
                               ("indices-b", indices_b)):
            support.add_resource(directory, document, identity, body)
        support.add_resource(directory, document, "shader-fill-vertex", FILL_VERTEX)
        support.add_resource(directory, document, "shader-fill-fragment", FILL_FRAGMENT)
        for identity, body in colours.items():
            support.add_resource(directory, document, f"u-{identity}", body)
        attribute = support.attribute(buffer="vertices")

        def draw(index_buffer, colour, count=6, first=0):
            geometry = {"mode": 4, "first": first, "count": count, "indexed": index_buffer is not None,
                        "base_vertex": 0, "instance_count": 1}
            if index_buffer is not None:
                geometry.update(index_type=5123, index_buffer=index_buffer,
                                index_offset=4)
            return {"kind": "draw", "target": "t", "program": "fill",
                    "state": document["operations"][0]["state"], "draw": geometry,
                    "attributes": [attribute],
                    "uniforms": [{"name": "u_Color", "type": "float", "components": 4,
                                  "elements": 1, "buffer": f"u-{colour}"}],
                    "samplers": [], "texture_bindings": []}

        document["programs"] = [{"id": "fill", "vertex": {"source": "shader-fill-vertex"},
                                 "fragment": {"source": "shader-fill-fragment"}}]
        document["operations"] = [
            {"kind": "buffer_update", "buffer": "bad-indices", "offset": 4, "data": "good-indices"},
            draw("bad-indices", "red"),
            draw(None, "green"),
            draw("indices-b", "blue")]
        support.write_workload(directory, document)
        out, posts = support.replay_posts(self, directory, 3)
        black = bytes([0, 0, 0, 0])
        green = bytes([0, 255, 0, 255])
        blue = bytes([255, 0, 0, 255])
        expected = (green + blue + black + black) + black * 12
        self.assertEqual((out / "result.bgra").read_bytes(), expected)
        first_image = (out / "observed-0-post.bgra").read_bytes()
        self.assertEqual(first_image, bytes([0, 0, 255, 255]) + black + black * 14)
        first, middle, last = posts[0], posts[1], posts[2]
        self.assertFalse(middle["rendering"]["draw"]["indexed"])
        expected_draw = {"indexed": True, "index_offset": 4, "index_type": 5123,
                         "base_vertex": 0, "count": 6}
        for row in (first, last):
            actual = row["rendering"]["draw"]
            self.assertEqual({key: actual[key] for key in expected_draw}, expected_draw)
        self.assertNotEqual(first["native"]["buffers"][1], last["native"]["buffers"][1])

        def observed_index_digest(row):
            return next(item["sha256"] for item in row["rendering"]["resources"]
                        if item["id"] == "buffer-1")

        self.assertEqual(observed_index_digest(first), sha256_bytes(good_a))
        self.assertEqual(observed_index_digest(last), sha256_bytes(indices_b))


class InspectionTests(unittest.TestCase):
    """Bounded inspection reads declared metadata and never a payload."""

    def test_historical_workload_is_summarized_and_selectable(self):
        directory, document = support.copy("tiny-gl", support.scratch(self))
        summary = inspect(directory)
        self.assertEqual(summary["format"], "historical-single-draw")
        self.assertEqual(summary["counts"]["operations"], 1)
        self.assertEqual(summary["counts"]["programs"], 1)
        self.assertEqual(summary["output"], "target-0")
        self.assertIsNone(summary["selected"])
        self.assertEqual(len(summary["sha256"]), 64)

        operation = inspect(directory, operation=0)["selected"]
        self.assertEqual(operation["selection"], "operation")
        self.assertEqual(operation["operation"]["kind"], "draw")
        self.assertEqual(operation["program"]["id"], "program-0")
        self.assertEqual(operation["target"]["id"], "target-0")
        self.assertEqual(operation["target"]["width"], 4)
        self.assertEqual(operation["operation"]["state"], document["state"])

        program = inspect(directory, program="program-0")["selected"]
        self.assertEqual(program["program"]["id"], "program-0")
        self.assertEqual(program["operations"]["count"], 1)

        identity = document["attributes"][0]["buffer"]
        resource = inspect(directory, resource=identity)["selected"]
        self.assertEqual(resource["resource"]["id"], identity)
        self.assertGreaterEqual(resource["references"]["count"], 1)

    def test_ordered_workload_reports_relations(self):
        directory, document, _ = support.ordered_continuity(support.scratch(self))
        indexed = inspect(directory, operation=5)["selected"]
        self.assertTrue(indexed["operation"]["draw"]["indexed"])
        updates = [entry for entry in indexed["preceding_resource_writes"]["entries"]
                   if entry["kind"] == "buffer_update"]
        self.assertEqual([entry["operation"] for entry in updates], [4])
        self.assertFalse(updates[0]["replaces"])
        partial = next(entry for entry in indexed["effective_resource_inputs"]["entries"]
                       if (entry["latest_mutation"] or {}).get("operation") == 4)
        self.assertEqual(partial["allocation"]["source"], "declaration")
        self.assertEqual(partial["latest_mutation"]["kind"], "buffer_update")
        self.assertEqual(partial["mutation_count"], 1)
        self.assertTrue(partial["declared_contents_apply"])
        self.assertNotIn("mutations", partial)
        sampled = inspect(directory, operation=3)["selected"]["sampled_textures"]["entries"]
        surface = next(entry for entry in sampled if entry["texture"]["id"] == "surface")
        self.assertEqual(surface["target"], "scene")
        self.assertEqual(surface["producer"]["operation"], 2)
        self.assertTrue(surface["producer"]["inferred"])
        self.assertEqual(surface["texture"]["levels"], [])

        targets = {record["id"]: record for record in document["targets"]}
        for index, operation in enumerate(document["operations"]):
            if operation.get("kind") != "draw":
                continue
            target = targets.get(operation.get("target"))
            color = target.get("color_texture") if target else None
            if not isinstance(color, str):
                continue
            later = [other for other in range(index + 1, len(document["operations"]))
                     if any(binding.get("texture") == color for binding in
                            document["operations"][other].get("texture_bindings", []))]
            if later:
                selected = inspect(directory, operation=index)["selected"]
                self.assertEqual(selected["later_consumers_of_output"]["entries"], later)
                return
        self.fail("the ordered fixture has no target output with a later consumer")

    def test_inspection_validates_requests(self):
        directory, _, _ = support.ordered_continuity(support.scratch(self))
        first = inspect(directory, limit=1, offset=0)["programs"]
        second = inspect(directory, limit=1, offset=1)["programs"]
        self.assertEqual((first["count"], len(first["entries"]), first["next"]),
                         (2, 1, 1))
        self.assertEqual(len(second["entries"]), 1)
        self.assertIsNone(second["next"])
        self.assertNotEqual(first["entries"], second["entries"])
        for call in (lambda: inspect(directory, limit=0),
                     lambda: inspect(directory, limit=65),
                     lambda: inspect(directory, offset=-1)):
            with self.subTest(call=call), self.assertRaises(ValueError):
                call()

        document = json.loads((directory / "workload.json").read_text())
        document["operations"].append("junk")
        (directory / "workload.json").write_text(json.dumps(document))
        with self.assertRaises(ValueError):
            inspect(directory)

        single, _ = support.copy("tiny-gl", support.scratch(self))
        for call in (
                lambda: inspect(single, operation=1),
                lambda: inspect(single, operation=-1),
                lambda: inspect(single, operation=0, program="program-0")):
            with self.subTest(call=call), self.assertRaises(ValueError):
                call()
        with self.assertRaises(EvidenceError):
            inspect(single, resource="absent")
        with self.assertRaises(EvidenceError):
            inspect(support.scratch(self))

    def test_evidence_cli_subprocess_handles_non_workload_and_native_trace(self):
        run_cli = lambda *argv: subprocess.run(
            [sys.executable, "-E", "-s", "-B", "-m", "tools.evidence", *argv],
            cwd=support.REPO_ROOT, capture_output=True, text=True, timeout=30)
        bad = run_cli("--input", str(support.scratch(self)))
        self.assertEqual((bad.returncode, bad.stdout), (2, ""), bad.stderr)
        self.assertIn("evidence:", bad.stderr)
        self.assertNotIn("Traceback", bad.stderr)

        trace = support.scratch(self)
        native = trace / "native"
        native.mkdir()
        acq_bytes = json.dumps({"format": 1, "kind": "native-trace", "mode": "metal-live"}).encode()
        (trace / "acquisition.json").write_bytes(acq_bytes)
        (native / "request.json").write_text(json.dumps({
            "function": "_GfxSetTextures", "rva": "0x15ecbf2", "mode": "metal-live",
            "replacement": {"symbol": "eu4_metal_live_set_textures"}, "invocation": 1, "count": 2,
            "registers": ["rdi", "rsi"], "prepared_programs": {"association_sha256": "a" * 64},
            "memory": [
                {"name": "handle", "source": "rdi", "offset": 0, "size": 8, "phase": "both", "indirection": False},
                {"name": "master", "source": "rdi", "offset": 152, "size": 240, "phase": "exit", "indirection": True}],
        }))
        (native / "lifecycle.json").write_text(json.dumps({"observation_status": "captured", "lldb_return_code": 0}))
        (trace / "artifact-admission.json").write_text(json.dumps({"mode": "metal-live", "source": {"head": "d" * 40, "worktree_dirty": False}, "library": {"sha256": "e" * 64}}))
        (trace / "metal-report.json").write_text(json.dumps({
            "status": "boundary", "boundary": "_GfxResolve", "ops_executed": 2,
            "present_count": 1, "presented_frames": [{"index": 1, "file": "checkpoint-present.bgra"}],
            "destination": {"width": 4, "height": 2, "file": "destination-post.bgra"},
            "workload_sha256": "a" * 64, "workload_operations": 3,
            "deadline_exceeded": False,
            "events": [{"kind": "shader_linked", "symbol": "_GfxLinkShader"}]}))
        (native / "observation.json").write_text(json.dumps({
            "status": "captured", "image_base": 4294967296, "invocations": [
                {"invocation": 1, "status": "captured", "registers": {"entry": {"rdi": 1}}, "memory": {},
                 "loaded_libraries": ["noise.dylib"], "dispatch": {"matched": True, "target": 123, "extra": "ignored"}},
                {"invocation": 2, "status": "captured", "registers": {"entry": {"rdi": 2}}, "memory": {}}],
        }))
        ok = run_cli("--input", str(trace), "--limit", "1", "--offset", "1")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        doc = json.loads(ok.stdout)
        self.assertEqual((doc["diagnostic"], doc["sha256"], doc["kind"]), (True, sha256_bytes(acq_bytes), "native-trace"))
        self.assertEqual(doc["request"]["memory"], ["handle=rdi:0:8", "master@exit=rdi:152:240:indirect"])
        self.assertEqual((doc["request"]["prepared_association_sha256"], doc["metal_report"]["boundary"]), ("a" * 64, "_GfxResolve"))
        self.assertEqual((doc["admission"]["library"]["sha256"], doc["metal_report"]["present_count"],
                          len(doc["metal_report"]["tail_events"])), ("e" * 64, 1, 1))
        self.assertEqual(doc["metal_report"]["presented_frames"][0]["file"],
                         "checkpoint-present.bgra")
        self.assertEqual(doc["metal_report"]["destination"]["width"], 4)
        self.assertEqual((doc["metal_report"]["workload_sha256"],
                          doc["metal_report"]["workload_operations"]), ("a" * 64, 3))
        self.assertEqual((doc["observation"]["invocations"]["count"], [e["invocation"] for e in doc["observation"]["invocations"]["entries"]]), (2, [2]))
        inv0 = json.loads(run_cli("--input", str(trace), "--limit", "1", "--offset", "0").stdout)["observation"]["invocations"]["entries"][0]
        self.assertNotIn("loaded_libraries", inv0)
        self.assertEqual(inv0["dispatch"], {"matched": True, "target": 123})
        self.assertEqual(run_cli("--input", str(trace), "--operation", "0").returncode, 2)
        (native / "observation.json").write_text("x" * (256 * 1024 + 10))
        self.assertIn("omitted", json.loads(run_cli("--input", str(trace)).stdout)["observation"])
        outside = support.scratch(self) / "secret.json"
        outside.write_text("{}")
        (native / "observation.json").unlink()
        (native / "observation.json").symlink_to(outside)
        self.assertEqual(run_cli("--input", str(trace)).returncode, 2)
        (trace / "acquisition.json").write_text(json.dumps({"format": 1, "kind": "capture", "mode": "gl"}))
        self.assertEqual(run_cli("--input", str(trace)).returncode, 2)

        metal = support.scratch(self)
        raw = metal / "metal-live"
        raw.mkdir()
        (raw / "request.json").write_text(json.dumps({
            "format": 1, "mode": "metal-live", "library": {"sha256": "b" * 64},
            "selection": {"function": "_GfxResolve", "caller_rva": 0x149db0e,
                          "occurrence": 1, "resource": "destination", "phase": "after"}}))
        (metal / "artifact-admission.json").write_text(json.dumps({"mode": "metal-live", "source": {"head": "c" * 40}}))
        (raw / "launch-receipt.json").write_text(json.dumps({"ok": True, "pid": 42, "stopping_reason": "complete"}))
        report_bytes = json.dumps({
            "status": "stopped", "phase": "after_init", "boundary": "_GfxPresent",
            "boundary_kind": "expected_unsupported_engine_boundary", "caller_rva": "0x149db0e",
            "ops_executed": 2, "gl_trap_count": 0,
            "presented_frames": [{"index": 1, "file": "checkpoint-present.bgra"}],
            "destination": {"width": 4, "height": 2, "file": "destination-post.bgra"},
            "workload_sha256": "a" * 64, "workload_operations": 3,
            "events": [
                {"kind": "init_success", "symbol": "_GfxInit"},
                {"kind": "expected_unsupported_engine_boundary", "symbol": "_GfxPresent", "reason": "guard"}],
        }).encode()
        (raw / "milestone-report.json").write_bytes(report_bytes)
        for target_dir, has_adm in ((metal, True), (raw, False)):
            res = run_cli("--input", str(target_dir), "--limit", "1", "--offset", "1")
            self.assertEqual(res.returncode, 0, res.stderr)
            doc = json.loads(res.stdout)
            self.assertEqual((doc["kind"], doc["sha256"], doc["report"]["ops_executed"], doc["report"]["caller_rva"]),
                             ("metal-capture", sha256_bytes(report_bytes), 2, "0x149db0e"))
            self.assertEqual((doc["events"]["count"], [e["symbol"] for e in doc["events"]["entries"]]), (2, ["_GfxPresent"]))
            self.assertEqual(len(doc["report"]["tail_events"]), 2)
            self.assertEqual(doc["admission"] is not None, has_adm)
            self.assertEqual(doc["request"]["selection"]["function"], "_GfxResolve")
            self.assertEqual(doc["report"]["presented_frames"][0]["index"], 1)
            self.assertEqual((doc["report"]["destination"]["width"],
                              doc["report"]["workload_operations"]), (4, 3))
        tail_doc = json.loads(run_cli("--input", str(metal), "--limit", "1", "--offset", "-1").stdout)
        self.assertEqual([e["symbol"] for e in tail_doc["events"]["entries"]], ["_GfxPresent"])
        missing_ev = run_cli("--input", "dsh-trace-missing")
        self.assertEqual(missing_ev.returncode, 2)
        self.assertIn("prefix with evidence:", missing_ev.stderr)
        self.assertEqual(run_cli("--input", str(metal), "--operation", "0").returncode, 2)
        (raw / "launch-receipt.json").write_text(json.dumps({
            "ok": True, "pid": 42, "stopping_reason": "complete",
            "window_probes": ["p" * 4096] * 100}))
        big_ok = run_cli("--input", str(metal), "--limit", "1", "--offset", "0")
        self.assertEqual(big_ok.returncode, 0, big_ok.stderr)
        self.assertEqual(json.loads(big_ok.stdout)["receipt"]["ok"], True)
        (raw / "launch-receipt.json").write_text("x" * (4 * 1024 * 1024 + 10))
        omitted_ok = run_cli("--input", str(metal), "--limit", "1", "--offset", "0")
        self.assertEqual(omitted_ok.returncode, 0, omitted_ok.stderr)
        omitted_doc = json.loads(omitted_ok.stdout)
        self.assertIn("omitted", omitted_doc["receipt"])
        self.assertEqual(omitted_doc["report"]["ops_executed"], 2)
        (raw / "launch-receipt.json").unlink()
        (raw / "launch-receipt.json").symlink_to(outside)
        self.assertEqual(run_cli("--input", str(metal)).returncode, 2)
        (raw / "launch-receipt.json").unlink()
        (raw / "milestone-report.json").unlink()
        (raw / "milestone-report.json").symlink_to(outside)
        self.assertEqual(run_cli("--input", str(metal)).returncode, 2)

        assoc_root = support.scratch(self)
        assoc = support.prepared_association(assoc_root / "e3b", assoc_root / "obs")
        ok_assoc = run_cli("--input", str(assoc), "--limit", "5", "--offset", "0")
        self.assertEqual(ok_assoc.returncode, 0, ok_assoc.stderr)
        adoc = json.loads(ok_assoc.stdout)
        self.assertEqual((adoc["kind"], adoc["programs"]["count"]), ("prepared-association", 1))
        self.assertIn("in_POSITION", adoc["programs"]["entries"][0]["attributes"])
        self.assertEqual(run_cli("--input", str(assoc), "--program", "0").returncode, 2)
        bad_assoc = json.loads((assoc / "association.json").read_text())
        bad_assoc["programs"][0]["artifact"] = "../escape/program.json"
        (assoc / "association.json").write_text(json.dumps(bad_assoc))
        self.assertEqual(run_cli("--input", str(assoc)).returncode, 2)

        ev = support.scratch(self)
        shutil.copytree(metal, ev / "research/dsh-metal-sample")
        (ev / "research/dsh-metal-sample/metal-live/milestone-report.json").unlink()
        (ev / "research/dsh-metal-sample/metal-live/milestone-report.json").write_bytes(report_bytes)
        gl_cap = ev / "research/dsh-capture-sample"
        (gl_cap / "acquisition").mkdir(parents=True)
        (gl_cap / "acquisition/request.json").write_text(json.dumps({"mode": "gl"}))
        (gl_cap / "acquisition/launch-receipt.json").write_text(json.dumps({"ok": True, "pid": 7, "audio_driver": "dummy"}))
        (gl_cap / "acquisition/observation.json").write_text(json.dumps({
            "status": "complete", "submission_count": 1, "frame_count": 1,
            "submissions": [{"index": 0, "kind": "draw", "caller_rva": "0x1"}]}))
        gl_doc = json.loads(run_cli("--input", str(gl_cap), "--limit", "5").stdout)
        self.assertEqual((gl_doc["kind"], gl_doc["receipt"]["audio_driver"], gl_doc["submissions"]["count"]),
                         ("gl-capture", "dummy", 1))
        inv = subprocess.run(
            [sys.executable, "-E", "-s", "-B", "-m", "tools.evidence", "--limit", "5"],
            cwd=support.REPO_ROOT, capture_output=True, text=True, timeout=30,
            env={**subprocess.os.environ, "EU4_EVIDENCE_ROOT": str(ev)})
        self.assertEqual(inv.returncode, 0, inv.stderr)
        entries = json.loads(inv.stdout)["research"]["entries"]
        by_path = {e["path"]: e for e in entries}
        self.assertEqual(by_path["research/dsh-metal-sample"]["metal_capture"]["observed"]["boundary"], "_GfxPresent")
        self.assertEqual(by_path["research/dsh-metal-sample"]["metal_capture"]["observed"]["ops_executed"], 2)
        self.assertEqual(by_path["research/dsh-capture-sample"]["gl_capture"]["observed"]["status"], "complete")

    def test_historical_preparation_preserves_source_and_receipt(self):
        source, document = support.copy("tiny-gl", support.scratch(self))
        (source / "unrelated.txt").write_text("not a declared resource")
        resource = next(record for record in document["resources"]
                        if record["id"] == "vertex-buffer")
        blob = resource["blob"]
        source_digest = sha256_file(source / blob)
        prepared = prepare(source, support.scratch(self) / "input")
        destination = prepared.path
        self.assertTrue(prepared.converted)
        self.assertEqual(len(prepared.source_sha256), 64)
        self.assertEqual(len(prepared.effective_sha256), 64)
        self.assertFalse((destination / "unrelated.txt").exists())
        (destination / blob).write_bytes(b"mutated derived payload")
        self.assertEqual(sha256_file(source / blob), source_digest)
        receipt = json.loads((destination / "preparation.json").read_text())
        self.assertEqual(receipt["converter"], "tools.workload_view.view:1")
        self.assertEqual(len(receipt["source_workload_sha256"]), 64)
        self.assertEqual(len(receipt["canonical_workload_sha256"]), 64)

        nonempty = support.scratch(self) / "input"
        nonempty.mkdir()
        (nonempty / "existing").write_text("x")
        with self.assertRaises(EvidenceError):
            prepare(source, nonempty)
        with self.assertRaises(EvidenceError):
            prepare(source, source / "nested")

        resource["blob"] = "./preparation.json"
        shutil.copyfile(source / blob, source / "preparation.json")
        support.write_workload(source, document)
        with self.assertRaisesRegex(EvidenceError, "generated workload metadata"):
            prepare(source, support.scratch(self) / "collision")

    def test_inspection_stores_direct_relationships_only(self):
        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "quad", support.quad_geometry())
        support.fill_program(directory, document)
        document["targets"] = [support.ordered_target("output")]
        draw = support.draw_operation(
            "output", "fill", attributes=[support.attribute(buffer="quad")])
        count = 200
        document["operations"] = [dict(draw) for _ in range(count)]
        document["output"] = "output"
        support.write_workload(directory, document)
        relations = _relations(view(document))
        self.assertEqual(sum(len(entries) for entries in relations["by_target"].values()), count)
        self.assertNotIn("producers", relations)
        self.assertNotIn("following", relations)
        selected = inspect(directory, operation=100)["selected"]
        self.assertEqual(selected["preceding_operations_on_target"]["count"], 100)
        self.assertEqual(selected["following_operations_on_target"]["count"], 99)
        self.assertLessEqual(len(selected["preceding_operations_on_target"]["entries"]), 64)

    def test_inspection_reports_resource_generations(self):
        directory, document = support.ordered_fixture(support.scratch(self))
        for identity, body in (("vertices", support.quad_geometry()),
                               ("left-quad", support.quad_geometry(-1.0, -1.0, 0.0, 1.0))):
            support.add_resource(directory, document, identity, body)
        support.fill_program(directory, document)
        document["targets"] = [support.ordered_target("output")]
        draw = support.draw_operation(
            "output", "fill", attributes=[support.attribute(buffer="vertices")])
        support.add_resource(directory, document, "patch", support.quad_geometry())
        support.add_resource(directory, document, "tints", support.quad_geometry())
        draw["attributes"].append(support.attribute("in_TINT", 1, buffer="tints"))
        document["operations"] = [
            draw,
            {"kind": "buffer_destroy", "buffer": "vertices"},
            {"kind": "buffer_recreate", "buffer": "vertices", "data": "left-quad"},
            {"kind": "buffer_update", "buffer": "vertices", "offset": 0, "data": "patch"},
            {"kind": "buffer_update", "buffer": "tints", "offset": 0, "data": "patch"},
            draw]
        document["output"] = "output"
        support.write_workload(directory, document)
        selected = inspect(directory, operation=5)["selected"]
        writes = selected["preceding_resource_writes"]["entries"]
        self.assertEqual([(write["operation"], write["resource"]) for write in writes],
                         [(1, "vertices"), (2, "vertices"),
                          (3, "vertices"), (4, "tints")])
        vertex = next(entry for entry in selected["effective_resource_inputs"]["entries"]
                      if entry["resource"] == "vertices")
        self.assertEqual(vertex["allocation"]["source"], "recreation")
        self.assertEqual(vertex["allocation"]["operation"], 2)
        self.assertEqual(vertex["allocation"]["kind"], "buffer_recreate")
        self.assertFalse(vertex["declared_contents_apply"])
        self.assertEqual(vertex["latest_mutation"]["operation"], 3)
        self.assertEqual(vertex["latest_mutation"]["kind"], "buffer_update")
        self.assertEqual(vertex["mutation_count"], 1)
        self.assertNotIn("mutations", vertex)

        # A long mutation history is summarized, not nested into every state.
        patch = {"kind": "buffer_update", "buffer": "vertices", "offset": 0, "data": "patch"}
        document["operations"] = [draw] + [dict(patch)] * 300 + [draw]
        support.write_workload(directory, document)
        selected = inspect(directory, operation=301)["selected"]
        vertex = next(entry for entry in selected["effective_resource_inputs"]["entries"]
                      if entry["resource"] == "vertices")
        self.assertEqual(vertex["mutation_count"], 300)
        self.assertNotIn("mutations", vertex)
        self.assertLessEqual(len(selected["preceding_resource_writes"]["entries"]), 64)

        # Transfer operations participate in target and texture dependency tracking.
        support.add_resource(directory, document, "tex-seed", bytes([0, 0, 255, 255]) * 16)
        document["textures"] = [{
            "id": "resolved", "target": 3553, "base_level": 0, "max_level": 0,
            "levels": [{"level": 0, "width": 4, "height": 4, "internal_format": 32856,
                        "layout": "RGBA8", "compressed": False, "row_stride": 16,
                        "data": "tex-seed"}]}]
        document["operations"] = [
            draw,
            {"kind": "transfer", "source_target": "output",
             "destination_texture": "resolved", "destination_level": 0,
             "src_rect": [0, 0, 4, 4], "dst_rect": [0, 0, 4, 4],
             "mask": 16384, "filter": 9728, "framebuffer_srgb": False,
             "scissor": {"enabled": False, "box": [0, 0, 0, 0]}}]
        support.write_workload(directory, document)
        op0 = inspect(directory, operation=0)["selected"]
        self.assertEqual(op0["later_consumers_of_output"]["entries"], [1])
        tr = inspect(directory, operation=1)["selected"]
        self.assertEqual(tr["operation"]["kind"], "transfer")
