"""The serialized workload contract rejects malformed and unsupported input.

Each case mutates a copy of the public fixture and asks the loader. The table
distinguishes a malformed representation (invalid input) from a valid operation
the current backend cannot execute (unsupported).
"""

from __future__ import annotations

import json
import shutil
import unittest
import struct

from tests import support
from tests.support import FILL_FRAGMENT, FILL_VERTEX
from tools.evidence import EvidenceError, sha256_bytes, workload_resource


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
            document["textures"] = [{
                "unit": 0, "target": 0x0DE1, "target_name": "2D",
                "min_filter": 9729, "mag_filter": 9729,
                "wrap_s": 33071, "wrap_t": 33071,
                "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0,
                               "max_lod": 1000.0, "lod_bias": 0.0,
                               "base_level": 0, "max_level": 1000,
                               "compare_mode": 0, "compare_func": 515,
                               "anisotropy": 1.0},
                "levels": [{"level": 0, "width": width, "height": height,
                            "internal_format": internal_format, "layout": layout,
                            "compressed": compressed, "row_stride": row_stride,
                            "data": "pre-color"}]}]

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
            document["draw"].update({"indexed": True, "index_type": 5123,
                                     "index_buffer": "index-buffer",
                                     "index_offset": 0,
                                     "base_vertex": base_vertex})

        cases = {
            "mistyped uniforms collection": (lambda d: d.__setitem__("uniforms", {}),
                                             "invalid_input", "array"),
            "missing attributes collection": (lambda d: d.pop("attributes"),
                                             "invalid_input", "attribute must be an array"),
            "missing uniforms collection": (lambda d: d.pop("uniforms"),
                                           "invalid_input", "uniform must be an array"),
            "missing samplers collection": (lambda d: d.pop("samplers"),
                                           "invalid_input", "sampler must be an array"),
            "negative mip level": (
                lambda d: (texture(d, 0x8058, False, 2, 2, 8),
                           d["textures"][0]["levels"][0].__setitem__(
                               "level", -1)),
                "invalid_input", "negative mip level"),
            "missing base mip limit": (
                lambda d: (texture(d, 0x8058, False, 2, 2, 8),
                           d["textures"][0]["gl_sampler"].pop("base_level")),
                "invalid_input", "incomplete mip level limits"),
            "fractional base mip limit": (
                lambda d: (texture(d, 0x8058, False, 2, 2, 8),
                           d["textures"][0]["gl_sampler"].__setitem__(
                               "base_level", 1.5)),
                "invalid_input", "incomplete resource descriptor"),
            "maximum below base mip limit": (
                lambda d: (texture(d, 0x8058, False, 2, 2, 8),
                           d["textures"][0]["gl_sampler"].update(
                               base_level=2, max_level=1)),
                "unsupported", "invalid level range"),
            "missing textures collection": (lambda d: d.pop("textures"),
                                            "invalid_input", "textures must be an array"),
            "missing format version": (lambda d: d.pop("format_version"),
                                       "invalid_input", "format version"),
            "unsupported format version": (lambda d: d.__setitem__(
                "format_version", 2), "invalid_input", "format version"),
            "single-draw target ownership field": (
                lambda d: d["target"].__setitem__("color_texture", None),
                "invalid_input", "alias a texture resource"),
            "contradictory srgb declaration": (
                lambda d: d["target"].__setitem__("srgb", True),
                "invalid_input", "srgb declaration"),
            "boolean supplied as a float": (
                lambda d: d["state"]["gl_state"]["alpha_test"].__setitem__("ref", True),
                "invalid_input", "alpha test state is incomplete"),
            "missing viewport": (lambda d: d["state"].pop("viewport"),
                                 "invalid_input", "viewport"),
            "incorrect resource digest": (
                lambda d: d["resources"][0].__setitem__("sha256", "0" * 64),
                "invalid_input", "sha256"),
            "incorrect resource byte count": (
                lambda d: d["resources"][0].__setitem__(
                    "bytes", d["resources"][0]["bytes"] + 4), "invalid_input", "bytes"),
            "duplicate resource identity": (
                lambda d: d["resources"].append(dict(d["resources"][0])),
                "invalid_input", "duplicate"),
            "duplicate attribute location": (
                lambda d: d["attributes"].append(dict(d["attributes"][0])),
                "invalid_input", "duplicate attribute"),
            "invalid image layout": (
                lambda d: d["target"]["initial_color"].__setitem__("layout", "RGB565"),
                "invalid_input", "layout"),
            "inconsistent uniform payload size": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "float", "components": 4,
                     "elements": 2, "buffer": "vertex-buffer"}),
                "invalid_input", "payload size"),
            "unknown uniform type": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "vec4", "components": 4,
                     "elements": 1, "buffer": "vertex-buffer"}),
                "invalid_input", "unknown type"),
            "depth attachment without a captured seed": (
                lambda d: d["target"].__setitem__("depth_bits", 32),
                "invalid_input", "depth seed"),
            "missing seed in seed mode": (
                lambda d: d["target"].pop("initial_color"),
                "invalid_input", "initial colour"),
            "resource path outside the input": (
                lambda d: d["resources"][0].__setitem__("blob", str(external)),
                "invalid_input", "unconfined"),
            "resource reached through a symlinked directory": (
                lambda d: d["resources"][0].__setitem__(
                    "blob", f"linkdir/{external.name}"),
                "invalid_input", "resolves outside", symlinked_directory),
            "boolean supplied as an integer field": (
                lambda d: d["target"].__setitem__("width", True),
                "invalid_input", "required field"),
            "truncated vertex payload with consistent identity": (
                truncated_record, "invalid_input", "runs past",
                lambda directory: (directory / "blobs/vertex.bin").write_bytes(truncated_vertex)),
            "non-indexed draw with index buffer": (
                lambda d: d["draw"].update(index_buffer="vertex-buffer"), "invalid_input", "index binding"),
            "non-indexed draw with index offset": (
                lambda d: d["draw"].update(index_offset=0), "invalid_input", "index binding"),
            "unknown texture identity": (lambda d: explicit_texture(d, missing=True),
                                         "invalid_input", "undeclared texture"),
            "duplicate texture identity": (lambda d: explicit_texture(d, duplicate=True),
                                           "invalid_input", "duplicate texture identity"),
            "duplicate binding unit": (
                lambda d: (explicit_texture(d), d["texture_bindings"].extend(d["texture_bindings"][:1])),
                "invalid_input", "duplicate texture unit"),
            "contradictory texture layout": (lambda d: texture(d, 0x8058, False, layout="RGBA16F"),
                                             "invalid_input", "layout disagrees"),
            "indexed draw without index data": (
                lambda d: d["draw"].__setitem__("indexed", True),
                "invalid_input", "index"),
            "missing captured gl state": (lambda d: d["state"].pop("gl_state"),
                                          "unsupported", "captured gl render state"),
            "explicitly empty optional attribute name": (
                lambda d: d["attributes"][1].__setitem__("name", ""),
                "unsupported", "glsl name"),
            "omitted optional attribute name": (
                lambda d: d["attributes"][1].pop("name", None),
                "unsupported", "glsl name"),
            "valid integer attribute": (
                lambda d: (d["attributes"][0].__setitem__("integer", True),
                           d["attributes"][0].__setitem__("gl_type", 5124)),
                "unsupported", "integer"),
            "integer attribute with a float type": (
                lambda d: d["attributes"][0].__setitem__("integer", True),
                "invalid_input", "non-integer type"),
            "indexed draw with an unobserved base vertex": (
                lambda d: indexed(d, base_vertex=1), "unsupported", "base vertex"),
            "instanced draw": (lambda d: d["draw"].__setitem__("instance_count", 2),
                               "unsupported", "instanced"),
            "unrepresented texture format": (lambda d: texture(
                d, 0x8229, False, 2, 2, 8, "RGBA8"), "unsupported", "not represented"),
            "known but unimplemented uniform type": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "int", "components": 4,
                     "elements": 4, "buffer": "pre-color"}),
                "unsupported", "uniform"),
            "existing attachment without a CPU seed": (
                lambda d: (d["target"].__setitem__("initialization", "existing"),
                           d["target"].pop("initial_color")),
                "unsupported", "not reconstructed"),
            "single-draw serialized texture alias": (
                lambda d: d["target"].__setitem__("color_texture", "pre-color"),
                "invalid_input", "alias a texture"),
            "existing attachment with clear values": (
                lambda d: (d["target"].__setitem__("initialization", "existing"),
                           d["target"].pop("initial_color"),
                           d["target"].__setitem__("clear_color", [0, 0, 0, 1])),
                "invalid_input", "cannot carry cpu initialization"),
            "legacy constant object reaches the backend refusal": (
                lambda d: d["program"].__setitem__("constants", {
                    "blob": "shader-vertex", "binding": 1,
                    "consumed_bytes": 1}),
                "unsupported", "constant block"),
            "constant binding array reaches the backend refusal": (
                lambda d: d["program"].__setitem__("constants", [
                    {"blob": "shader-vertex", "binding": 1,
                     "consumed_bytes": 1, "stages": 1},
                    {"blob": "shader-pixel", "binding": 1,
                     "consumed_bytes": 1, "stages": 2}]),
                "unsupported", "constant block"),
        }
        for name, entry in cases.items():
            with self.subTest(case=name):
                support.refused(self, "tiny-gl", "gl", entry[0], entry[1], entry[2],
                                entry[3] if len(entry) > 3 else None)


class ResourceResolutionTests(unittest.TestCase):
    def test_python_resource_resolution_rejects_duplicate_identity(self):
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["resources"].append(dict(document["resources"][0]))
        identity = document["resources"][0]["id"]
        with self.assertRaises(EvidenceError) as refused:
            workload_resource(document, directory, identity)
        self.assertIn("exactly one", str(refused.exception))


    def test_canonical_view_reports_output_and_resources(self):
        from tools.workload_view import view

        document = json.loads(
            (support.FIXTURES / "tiny-gl/workload.json").read_text())
        document["textures"] = [{
            "unit": 0, "target": 3553, "target_name": "2D",
            "min_filter": 9728, "mag_filter": 9728,
            "wrap_s": 33071, "wrap_t": 33071,
            "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0,
                           "max_lod": 1000.0, "lod_bias": 0.0,
                           "base_level": 2, "max_level": 5,
                           "compare_mode": 0, "compare_func": 515,
                           "anisotropy": 1.0},
            "levels": [{"level": 2, "width": 2, "height": 2,
                        "internal_format": 32856, "layout": "BGRA8",
                        "compressed": False, "row_stride": 8,
                        "data": "pre-color"}]}]
        canonical = view(document)
        self.assertEqual(canonical["output"], "target-0")
        self.assertEqual(canonical["resources"], document["resources"])
        self.assertEqual(canonical["targets"][0]["id"], "target-0")
        self.assertEqual(canonical["programs"][0]["id"], "program-0")
        texture = canonical["textures"][0]
        self.assertEqual((texture["base_level"], texture["max_level"]),
                         (2, 5))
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
            document["textures"].append(
                {"id": "surface", "target": 3553, "base_level": 0,
                 "max_level": 0, "levels": []})
            document["targets"][0]["color_texture"] = "surface"
            document["operations"][0].update(
                texture_bindings=binding,
                samplers=[{"name": "MapSampler", "unit": 0}])

        def indexed(document):
            document["resources"].append(
                dict(document["resources"][0], id="indices"))
            document["operations"][0]["draw"].update(
                {"indexed": True, "index_type": 5123,
                 "index_buffer": "indices", "index_offset": 0})

        array_shader = (b"#version 120\nuniform vec4 u_Colors[2];\n"
                        b"void main() { gl_FragColor = u_Colors[0] + u_Colors[1]; }\n")
        full = struct.pack("<8f", 1, 0, 0, 1, 0, 1, 0, 1)

        def reflected_array(directory, document, rows=4, elements=2,
                            payload=full, name="u_Colors", omit=False):
            support.add_resource(directory, document, "array-shader", array_shader)
            support.add_resource(directory, document, "array-values", payload)
            support.add_resource(directory, document, "full-array", full)
            document["programs"][0]["fragment"] = {"source": "array-shader"}
            document["operations"][0]["uniforms"] = [
                {"name": "u_Colors", "type": "float", "components": 4,
                 "elements": 2, "buffer": "full-array"}]
            supplied = [] if omit else [
                {"name": name, "type": "float", "components": rows,
                 "elements": elements, "buffer": "array-values"}]
            document["operations"].append(dict(
                document["operations"][0], uniforms=supplied))

        cases = {
            "unknown draw target": (
                lambda directory, d: d["operations"][0].__setitem__(
                    "target", "missing"),
                "invalid_input", "undeclared target"),
            "update beyond the allocation": (
                lambda directory, d: d["operations"].append(
                    {"kind": "buffer_update", "buffer": "vertex-buffer",
                     "offset": 100, "data": "pre-color"}),
                "invalid_input", "beyond its buffer extent"),
            "index update invalidates the draw": (
                lambda directory, d: (
                    support.add_resource(directory, d, "wide", b"\xe8\x03"),
                    indexed(d),
                    d["operations"].insert(
                        0, {"kind": "buffer_update", "buffer": "indices",
                            "offset": 0, "data": "wide"})),
                "invalid_input", "span runs past"),
            "existing attachment execution": (
                lambda directory, d: (
                    d["targets"][0].update(initialization="existing"),
                    d["targets"][0].pop("initial_color")),
                "unsupported", "not reconstructed"),
            "feedback alias": (
                lambda directory, d: feedback_alias(d), "invalid_input",
                "samples the attachment it writes"),
            "buffer used after destruction": (
                lambda directory, d: d["operations"].extend([
                    {"kind": "buffer_destroy", "buffer": "vertex-buffer"},
                    dict(d["operations"][0])]),
                "invalid_input", "destroyed"),
            "target-backed texture destruction": (
                lambda directory, d: (
                    d["textures"].append({"id": "surface", "target": 3553,
                                          "base_level": 0, "max_level": 0,
                                          "levels": []}),
                    d["targets"][0].__setitem__("color_texture", "surface"),
                    d["operations"].append(
                        {"kind": "texture_destroy", "texture": "surface"})),
                "unsupported", "target-backed storage"),
            "texture update without identity": (
                lambda directory, d: d["operations"].append(
                    {"kind": "texture_update", "level": 0}),
                "invalid_input", "missing its identity"),
            "missing active uniform": (
                lambda directory, d: reflected_array(directory, d, omit=True),
                "unsupported", "complete active uniform set"),
            "partial uniform array": (
                lambda directory, d: reflected_array(
                    directory, d, elements=1,
                    payload=struct.pack("<4f", 1, 0, 0, 1)),
                "unsupported", "disagrees with the linked interface"),
            "incompatible uniform width": (
                lambda directory, d: reflected_array(
                    directory, d, rows=3,
                    payload=struct.pack("<6f", 1, 0, 0, 1, 0, 1)),
                "unsupported", "disagrees with the linked interface"),
            "nonzero array index": (
                lambda directory, d: reflected_array(
                    directory, d, name="u_Colors[1]"),
                "unsupported", "is not supplied by this draw"),
            "malformed array name": (
                lambda directory, d: reflected_array(
                    directory, d, name="u_Colors[0][0]"),
                "unsupported", "is not supplied by this draw"),
            "contradictory mixed forms": (
                lambda directory, d: d.__setitem__("draw", {}),
                "invalid_input", "cannot also carry"),
            "malformed present collection": (
                lambda directory, d: d["operations"][0].__setitem__(
                    "uniforms", "invalid"),
                "invalid_input", "malformed collection"),
            "unevidenced texture copy": (
                lambda directory, d: d["operations"].append({"kind": "copy"}),
                "unsupported", "no admitted execution semantics"),
        }
        for name, (mutate, status, fragment) in cases.items():
            with self.subTest(case=name):
                directory, document = self.ordered()
                mutate(directory, document)
                support.write_workload(directory, document)
                support.assert_refusal(self, "gl", directory, None, status,
                                       fragment)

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
        support.add_resource(directory, document, "shader-fill-vertex",
                          FILL_VERTEX)
        support.add_resource(directory, document, "shader-fill-fragment",
                          FILL_FRAGMENT)
        for identity, body in colours.items():
            support.add_resource(directory, document, f"u-{identity}", body)
        attribute = support.attribute(buffer="vertices")

        def draw(index_buffer, colour, count=6, first=0):
            geometry = {"mode": 4, "first": first, "count": count,
                        "indexed": index_buffer is not None,
                        "base_vertex": 0, "instance_count": 1}
            if index_buffer is not None:
                geometry.update(index_type=5123, index_buffer=index_buffer,
                                index_offset=4)
            return {"kind": "draw", "target": "t", "program": "fill",
                    "state": document["operations"][0]["state"],
                    "draw": geometry, "attributes": [attribute],
                    "uniforms": [{"name": "u_Color", "type": "float",
                                  "components": 4, "elements": 1,
                                  "buffer": f"u-{colour}"}],
                    "samplers": [], "texture_bindings": []}

        document["programs"] = [{"id": "fill",
                                 "vertex": {"source": "shader-fill-vertex"},
                                 "fragment": {"source": "shader-fill-fragment"}}]
        document["operations"] = [
            {"kind": "buffer_update", "buffer": "bad-indices", "offset": 4,
             "data": "good-indices"},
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
        self.assertEqual(first_image, (bytes([0, 0, 255, 255]) + black
                                       + black * 14))
        first, middle, last = posts[0], posts[1], posts[2]
        self.assertFalse(middle["rendering"]["draw"]["indexed"])
        expected_draw = {"indexed": True, "index_offset": 4,
                         "index_type": 5123, "base_vertex": 0, "count": 6}
        for row in (first, last):
            actual = row["rendering"]["draw"]
            self.assertEqual({key: actual[key] for key in expected_draw},
                             expected_draw)
        self.assertNotEqual(first["native"]["buffers"][1],
                            last["native"]["buffers"][1])

        def observed_index_digest(row):
            rendering = row["rendering"]
            return next(item["sha256"] for item in rendering["resources"]
                        if item["id"] == "buffer-1")

        self.assertEqual(observed_index_digest(first), sha256_bytes(good_a))
        self.assertEqual(observed_index_digest(last), sha256_bytes(indices_b))


class InspectionTests(unittest.TestCase):
    """Bounded inspection reads declared metadata and never a payload."""

    def test_historical_workload_is_summarized_and_selectable(self):
        from tools.workload_view import inspect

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
        from tools.workload_view import inspect

        directory, document, _ = support.ordered_continuity(support.scratch(self))
        indexed = inspect(directory, operation=5)["selected"]
        self.assertTrue(indexed["operation"]["draw"]["indexed"])
        updates = [entry for entry in indexed["preceding_resource_writes"]["entries"]
                   if entry["kind"] == "buffer_update"]
        self.assertEqual([entry["operation"] for entry in updates], [4])
        self.assertFalse(updates[0]["replaces"])
        partial = next(
            entry for entry in indexed["effective_resource_inputs"]["entries"]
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
                     if any(binding.get("texture") == color
                            for binding in document["operations"][other]
                            .get("texture_bindings", []))]
            if not later:
                continue
            selected = inspect(directory, operation=index)["selected"]
            consumers = selected["later_consumers_of_output"]["entries"]
            self.assertEqual(consumers, later)
            return
        self.fail("the ordered fixture has no target output with a later consumer")

    def test_inspection_validates_requests(self):
        from tools.workload_view import inspect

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

    def test_historical_preparation_preserves_source_and_receipt(self):
        from tools.evidence import sha256_file
        from tools.workload_view import prepare

        source, document = support.copy("tiny-gl", support.scratch(self))
        (source / "unrelated.txt").write_text("not a declared resource")
        blob = next(record for record in document["resources"]
                    if record["id"] == "vertex-buffer")["blob"]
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

        resource = next(record for record in document["resources"]
                        if record["id"] == "vertex-buffer")
        resource["blob"] = "./preparation.json"
        shutil.copyfile(source / blob, source / "preparation.json")
        support.write_workload(source, document)
        with self.assertRaisesRegex(EvidenceError, "generated workload metadata"):
            prepare(source, support.scratch(self) / "collision")

    def test_inspection_stores_direct_relationships_only(self):
        from tools.workload_view import _relations, inspect, view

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
        self.assertEqual(sum(len(entries) for entries in
                             relations["by_target"].values()), count)
        self.assertNotIn("producers", relations)
        self.assertNotIn("following", relations)
        selected = inspect(directory, operation=100)["selected"]
        self.assertEqual(selected["preceding_operations_on_target"]["count"], 100)
        self.assertEqual(selected["following_operations_on_target"]["count"], 99)
        self.assertLessEqual(
            len(selected["preceding_operations_on_target"]["entries"]), 64)

    def test_inspection_reports_resource_generations(self):
        from tools.workload_view import inspect

        directory, document = support.ordered_fixture(support.scratch(self))
        support.add_resource(directory, document, "vertices",
                             support.quad_geometry())
        support.add_resource(directory, document, "left-quad",
                             support.quad_geometry(-1.0, -1.0, 0.0, 1.0))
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
            {"kind": "buffer_recreate", "buffer": "vertices",
             "data": "left-quad"},
            {"kind": "buffer_update", "buffer": "vertices", "offset": 0,
             "data": "patch"},
            {"kind": "buffer_update", "buffer": "tints", "offset": 0,
             "data": "patch"},
            draw]
        document["output"] = "output"
        support.write_workload(directory, document)
        selected = inspect(directory, operation=5)["selected"]
        writes = selected["preceding_resource_writes"]["entries"]
        self.assertEqual([(write["operation"], write["resource"]) for write in writes],
                         [(1, "vertices"), (2, "vertices"),
                          (3, "vertices"), (4, "tints")])
        vertex = next(entry for entry in
                      selected["effective_resource_inputs"]["entries"]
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
        patch = {"kind": "buffer_update", "buffer": "vertices", "offset": 0,
                 "data": "patch"}
        document["operations"] = [draw] + [dict(patch)] * 300 + [draw]
        support.write_workload(directory, document)
        selected = inspect(directory, operation=301)["selected"]
        vertex = next(entry for entry in
                      selected["effective_resource_inputs"]["entries"]
                      if entry["resource"] == "vertices")
        self.assertEqual(vertex["mutation_count"], 300)
        self.assertNotIn("mutations", vertex)
        self.assertLessEqual(
            len(selected["preceding_resource_writes"]["entries"]), 64)
