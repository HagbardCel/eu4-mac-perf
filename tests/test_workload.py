"""The serialized workload contract rejects malformed and unsupported input.

Each case mutates a copy of the public fixture and asks the loader. The table
distinguishes a malformed representation (invalid input) from a valid operation
the current backend cannot execute (unsupported).
"""

from __future__ import annotations

import unittest

import json
import struct

from tests import support
from tests.support import FILL_FRAGMENT, FILL_VERTEX
from tools.evidence import EvidenceError, sha256_bytes, workload_resource
from tools.replay import replay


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
            "missing textures collection": (lambda d: d.pop("textures"),
                                            "invalid_input", "textures must be an array"),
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


class OrderedWorkloadContractTests(unittest.TestCase):
    """Temporal and resource references in the ordered form are validated."""

    def setUp(self):
        support.host(self, "gl")

    def ordered(self):
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["programs"] = [dict(document.pop("program"), id="p")]
        document["targets"] = [dict(document.pop("target"), id="t")]
        document["operations"] = [{
            "kind": "draw", "target": "t", "program": "p",
            "state": document.pop("state"), "draw": document.pop("draw"),
            "attributes": document.pop("attributes"),
            "uniforms": [], "samplers": [], "texture_bindings": []}]
        document["output"] = "t"
        for key in ("uniforms", "samplers"):
            document.pop(key, None)
        return directory, document

    def test_ordered_references_are_validated(self):
        sampler = {"min_filter": 9728, "mag_filter": 9728,
                   "wrap_s": 33071, "wrap_t": 33071}
        binding = [{"unit": 0, "texture": "surface", "sampler": sampler}]

        def sampled(document, initialized):
            document["textures"].append(
                {"id": "surface", "target": 3553, "base_level": 0,
                 "max_level": 0, "levels": []})
            document["targets"][0]["color_texture"] = "surface"
            if not initialized:
                document["targets"][0].update(initialization="existing")
                document["targets"][0].pop("initial_color")
                document["targets"].append(
                    {"id": "out", "width": 4, "height": 4,
                     "internal_format": 32856, "samples": 1, "srgb": False,
                     "depth_bits": 0, "stencil_bits": 0,
                     "color_bits": [8, 8, 8, 8], "initialization": "clear",
                     "clear_color": [0, 0, 0, 1]})
                document["operations"][0]["target"] = "out"
            document["operations"][0].update(
                texture_bindings=binding,
                samplers=[{"name": "MapSampler", "unit": 0}])

        def indexed(document):
            document["resources"].append(
                dict(document["resources"][0], id="indices"))
            document["operations"][0]["draw"].update(
                {"indexed": True, "index_type": 5123,
                 "index_buffer": "indices", "index_offset": 0})

        shader = (b"#version 120\nuniform vec4 u_Color;\n"
                  b"void main() { gl_FragColor = u_Color; }\n")

        def missing_uniform(directory, document):
            body = struct.pack("<4f", 1.0, 0.0, 0.0, 1.0)
            (directory / "blobs/u.bin").write_bytes(body)
            (directory / "blobs/shader-uniform.frag").write_bytes(shader)
            document["resources"].extend([
                {"id": "u", "blob": "blobs/u.bin", "bytes": 16,
                 "sha256": sha256_bytes(body)},
                {"id": "shader-uniform",
                 "blob": "blobs/shader-uniform.frag",
                 "bytes": len(shader),
                 "sha256": sha256_bytes(shader)}])
            document["programs"][0]["fragment"] = {"source": "shader-uniform"}
            document["operations"][0]["uniforms"] = [
                {"name": "u_Color", "type": "float", "components": 4,
                 "elements": 1, "buffer": "u"}]
            document["operations"].append(
                dict(document["operations"][0], uniforms=[]))

        array_shader = (b"#version 120\nuniform vec4 u_Colors[2];\n"
                        b"void main() { gl_FragColor = u_Colors[0] + u_Colors[1]; }\n")

        def partial_array(directory, document, rows, elements, payload):
            (directory / "blobs/array.frag").write_bytes(array_shader)
            (directory / "blobs/array.bin").write_bytes(payload)
            document["resources"].extend([
                {"id": "array-shader", "blob": "blobs/array.frag",
                 "bytes": len(array_shader), "sha256": sha256_bytes(array_shader)},
                {"id": "array-values", "blob": "blobs/array.bin",
                 "bytes": len(payload), "sha256": sha256_bytes(payload)}])
            document["programs"][0]["fragment"] = {"source": "array-shader"}
            document["operations"][0]["uniforms"] = [
                {"name": "u_Colors", "type": "float", "components": 4,
                 "elements": 2, "buffer": "full-array"}]
            document["resources"].append(
                {"id": "full-array", "blob": "blobs/full-array.bin",
                 "bytes": 32, "sha256": ""})
            full = struct.pack("<8f", 1, 0, 0, 1, 0, 1, 0, 1)
            (directory / "blobs/full-array.bin").write_bytes(full)
            document["resources"][-1]["sha256"] = sha256_bytes(full)
            second = dict(document["operations"][0], uniforms=[
                {"name": "u_Colors", "type": "float", "components": rows,
                 "elements": elements, "buffer": "array-values"}])
            document["operations"].append(second)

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
                lambda directory, d: (indexed(d), d["operations"].insert(
                    0, {"kind": "buffer_update", "buffer": "indices",
                        "offset": 0, "data": "wide"})),
                "invalid_input", "span runs past"),
            "existing attachment execution": (
                lambda directory, d: sampled(d, False), "unsupported",
                "not reconstructed"),
            "feedback alias": (
                lambda directory, d: sampled(d, True), "invalid_input",
                "samples the attachment it writes"),
            "unevidenced texture update": (
                lambda directory, d: d["operations"].append({
                    "kind": "texture_update", "texture": "pre-color",
                    "level": 0, "width": 2, "height": 2,
                    "internal_format": 32856, "layout": "RGBA8",
                    "compressed": False, "row_stride": 8,
                    "data": "pre-color"}),
                "unsupported", "no admitted execution semantics"),
            "missing active uniform": (
                missing_uniform, "unsupported", "not supplied"),
            "partial uniform array": (
                lambda directory, d: partial_array(
                    directory, d, 4, 1, struct.pack("<4f", 1, 0, 0, 1)),
                "unsupported", "disagrees with the linked interface"),
            "incompatible uniform width": (
                lambda directory, d: partial_array(
                    directory, d, 3, 2, struct.pack("<6f", 1, 0, 0, 1, 0, 1)),
                "unsupported", "disagrees with the linked interface"),
            "unevidenced texture copy": (
                lambda directory, d: d["operations"].append(
                    {"kind": "copy", "source": "t", "texture": "pre-color",
                     "level": 0, "source_rect": [0, 0, 1, 1],
                     "offset": [0, 0]}),
                "unsupported", "no admitted execution semantics"),
        }
        wide = b"\xe8\x03"
        for name, (mutate, status, fragment) in cases.items():
            with self.subTest(case=name):
                directory, document = self.ordered()
                (directory / "blobs/wide.bin").write_bytes(wide)
                document["resources"].append(
                    {"id": "wide", "blob": "blobs/wide.bin", "bytes": 2,
                     "sha256": sha256_bytes(wide)})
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
        quad_zero = [(-1.0, -1.0), (-0.5, -1.0), (-1.0, -0.5),
                     (-1.0, -0.5), (-0.5, -1.0), (-0.5, -0.5)]
        quad_one = [(-0.5, -1.0), (0.0, -1.0), (-0.5, -0.5),
                    (-0.5, -0.5), (0.0, -1.0), (0.0, -0.5)]
        vertices = b"".join(struct.pack("<2f", *vertex)
                            for vertex in quad_zero + quad_one)
        bad = struct.pack("<6H", 1000, 1000, 1000, 1000, 1000, 1000)
        good_a = struct.pack("<6H", 0, 1, 2, 3, 4, 5)
        indices_b = struct.pack("<6H", 6, 7, 8, 9, 10, 11)
        colours = {"red": struct.pack("<4f", 1, 0, 0, 1),
                   "green": struct.pack("<4f", 0, 1, 0, 1),
                   "blue": struct.pack("<4f", 0, 0, 1, 1)}
        support.add_resource(directory, document, "vertices", vertices)
        for identity, body in (("bad-indices", bad), ("good-indices", good_a),
                               ("indices-b", indices_b)):
            support.add_resource(directory, document, identity, body)
        support.add_resource(directory, document, "shader-fill-vertex",
                          FILL_VERTEX)
        support.add_resource(directory, document, "shader-fill-fragment",
                          FILL_FRAGMENT)
        for identity, body in colours.items():
            support.add_resource(directory, document, f"u-{identity}", body)
        attribute = {"location": 0, "name": "in_POSITION", "enabled": True,
                     "components": 2, "gl_type": 5126, "normalized": False,
                     "integer": False, "stride": 8, "offset": 0, "divisor": 0,
                     "buffer": "vertices"}

        def draw(index_buffer, colour, count=6, first=0):
            geometry = {"mode": 4, "first": first, "count": count,
                        "indexed": index_buffer is not None,
                        "base_vertex": 0, "instance_count": 1}
            if index_buffer is not None:
                geometry.update(index_type=5123, index_buffer=index_buffer,
                                index_offset=0)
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
            {"kind": "buffer_update", "buffer": "bad-indices", "offset": 0,
             "data": "good-indices"},
            draw("bad-indices", "red"),
            draw(None, "green"),
            draw("indices-b", "blue")]
        support.write_workload(directory, document)
        out = support.scratch(self)
        report = replay("gl", directory, out)
        self.assertTrue(report["ok"], report)
        black = bytes([0, 0, 0, 0])
        green = bytes([0, 255, 0, 255])
        blue = bytes([255, 0, 0, 255])
        expected = (green + blue + black + black) + black * 12
        self.assertEqual((out / "result.bgra").read_bytes(), expected)
        rows = {row["transition"]: row for row in
                (json.loads(line) for line in report["stdout"].splitlines()
                 if line.strip()) if row["phase"] == "post"}
        self.assertEqual(sorted(rows), [0, 1, 2])
        first, middle, last = rows[0], rows[1], rows[2]
        self.assertTrue(first["rendering"]["draw"]["indexed"])
        self.assertFalse(middle["rendering"]["draw"]["indexed"])
        self.assertTrue(last["rendering"]["draw"]["indexed"])
        self.assertEqual(len(middle["native"]["buffers"]), 1)
        self.assertNotEqual(first["native"]["buffers"][1],
                            last["native"]["buffers"][1])

        def observed_index_digest(row):
            rendering = row["rendering"]
            return next(item["sha256"] for item in rendering["resources"]
                        if item["id"] == "buffer-1")

        self.assertEqual(observed_index_digest(first), sha256_bytes(good_a))
        self.assertEqual(observed_index_digest(last), sha256_bytes(indices_b))
