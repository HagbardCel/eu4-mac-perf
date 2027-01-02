"""The one canonical serialized-workload view and bounded inspection.

The historical single-draw document ends here. Consumers see one program and
operation table over resource identities that remain those of the original
document, so payload lookup is unchanged. This is a view, not a second schema.
Inspection reads the declared metadata only; it never reads a payload blob.
"""

from __future__ import annotations

import bisect
import json
import sys
from pathlib import Path
from typing import NamedTuple

from tools.evidence import (EvidenceError, admit_output, sha256_bytes,
                            verified_file, workload_record)

MAX_REFERENCES = 64
CONVERTER = "tools.workload_view.view:1"


def view(document: dict) -> dict:
    """Normalize a serialized workload to the canonical program/operation view.

    The historical single-draw record is read only here; every later stage sees
    one program and operation table. Resource identities stay those the
    original document declares, so payload lookup is unchanged.
    """
    if "operations" in document:
        return document
    if document.get("format_version") != 1:
        raise ValueError("unsupported workload format version")
    for key, message in (("target", "workload has no target"),
                         ("program", "workload has no program"),
                         ("state", "workload has no state"),
                         ("draw", "workload has no draw description")):
        if not isinstance(document.get(key), dict):
            raise ValueError(message)
    for key, message in (("attributes", "attribute must be an array"),
                         ("uniforms", "uniform must be an array"),
                         ("samplers", "sampler must be an array"),
                         ("textures", "textures must be an array")):
        if not isinstance(document.get(key), list):
            raise ValueError(message)
    if ("texture_bindings" in document and
            not isinstance(document["texture_bindings"], list)):
        raise ValueError("texture binding must be an array")
    if "color_texture" in document["target"]:
        raise ValueError("a single-draw target cannot alias a texture resource")
    program = dict(document["program"], id="program-0")
    target = dict(document["target"], id="target-0")
    textures, bindings = [], []
    if "texture_bindings" in document:
        textures = list(document["textures"])
        bindings = document["texture_bindings"]
    else:
        for index, record in enumerate(document["textures"]):
            if not isinstance(record, dict):
                raise ValueError("historical texture record is not an object")
            for key in ("target", "unit", "levels", "min_filter", "mag_filter",
                        "wrap_s", "wrap_t"):
                if key not in record:
                    raise ValueError(
                        f"historical texture record has no {key}")
            identity = f"texture-{index}"
            if "gl_sampler" in record:
                gl = record["gl_sampler"]
                required = ("wrap_r", "min_lod", "max_lod", "lod_bias",
                            "base_level", "max_level", "compare_mode",
                            "compare_func", "anisotropy")
                if (not isinstance(gl, dict) or
                        any(key not in gl for key in required)):
                    raise ValueError(
                        "legacy texture has incomplete mip level limits")
                base_level, max_level = gl["base_level"], gl["max_level"]
                captured = {key: value for key, value in gl.items()
                            if key not in ("base_level", "max_level")}
            else:
                base_level = max_level = 0
                captured = None
            textures.append({
                "id": identity, "target": record["target"],
                "base_level": base_level, "max_level": max_level,
                "levels": record["levels"]})
            sampler = {key: record[key] for key in
                       ("min_filter", "mag_filter", "wrap_s", "wrap_t")}
            if captured is not None:
                sampler["gl_sampler"] = captured
            bindings.append({"unit": record["unit"], "texture": identity,
                             "sampler": sampler})
    return {
        "format_version": document.get("format_version", 1),
        "programs": [program], "targets": [target], "textures": textures,
        "resources": document.get("resources", []),
        "output": "target-0",
        "operations": [{
            "kind": "draw", "target": "target-0", "program": "program-0",
            "state": document["state"], "draw": document["draw"],
            "attributes": document["attributes"],
            "uniforms": document.get("uniforms", []),
            "samplers": document.get("samplers", []),
            "texture_bindings": bindings}]}


class Prepared(NamedTuple):
    """The effective workload path and the identities preparation established."""
    path: Path
    source_sha256: str
    effective_sha256: str
    converted: bool


def prepare(directory: Path | str, destination: Path | str) -> Prepared:
    """Materialize one canonical serialized workload in a fresh directory.

    Historical input is converted once; canonical input is returned unchanged.
    The derived directory contains an independent copy of every declared
    resource, the canonical manifest and a receipt binding the source and
    canonical digests to the converter revision. Undeclared source entries are
    never copied, and generated metadata may not collide with a resource path.
    """
    source = Path(directory)
    try:
        payload = (source / "workload.json").read_bytes()
    except OSError as error:
        raise EvidenceError(f"workload cannot be read: {error}") from error
    try:
        document = json.loads(payload)
    except ValueError as error:
        raise EvidenceError(f"workload.json is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise EvidenceError("workload.json is not an object")
    source_digest = sha256_bytes(payload)
    if "operations" in document:
        return Prepared(source, source_digest, source_digest, False)
    canonical = view(document)
    resources = _records(document, "resources") if "resources" in document else []
    if not resources:
        raise EvidenceError("workload declares no resources")
    destination = admit_output(destination)
    root = source.resolve()
    if destination.resolve() == root or root in destination.resolve().parents:
        raise EvidenceError("the derived workload directory is inside the source")
    blobs = []
    for record in resources:
        identity = record.get("id")
        blob = record.get("blob")
        if not isinstance(identity, str) or not identity:
            raise EvidenceError("a resource record is missing id, blob or sha256")
        if not isinstance(blob, str) or not blob:
            raise EvidenceError("a resource record is missing id, blob or sha256")
        if blob in ("workload.json", "preparation.json"):
            raise EvidenceError(
                f"resource {identity} collides with generated workload metadata")
        blobs.append((identity, blob, record.get("bytes"),
                      record.get("sha256")))
    destination.mkdir()
    written: dict[Path, tuple[int, str]] = {}
    for identity, blob, size, digest in blobs:
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise EvidenceError(f"resource {identity} has no byte count")
        if not isinstance(digest, str):
            raise EvidenceError(f"resource {identity} has no sha256")
        target = destination / blob
        if target in written:
            if written[target] != (size, digest):
                raise EvidenceError(
                    f"resource {identity} collides with another declared file")
            continue
        data = verified_file(source, blob, size, digest)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        written[target] = (size, digest)
    canonical_bytes = json.dumps(canonical, indent=2, sort_keys=True).encode()
    effective_digest = sha256_bytes(canonical_bytes)
    try:
        with open(destination / "workload.json", "xb") as handle:
            handle.write(canonical_bytes)
        with open(destination / "preparation.json", "x", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "converter": CONVERTER,
                "source_workload_sha256": source_digest,
                "canonical_workload_sha256": effective_digest,
            }, indent=2, sort_keys=True))
    except FileExistsError as error:
        raise EvidenceError(
            f"resource collides with generated workload metadata: {error.filename}") from error
    return Prepared(destination, source_digest, effective_digest, True)


def attribute_manifest(manifest: dict, source: Path | str,
                       prepared: Prepared) -> dict:
    """Return a manifest bound to the workload it verifiably describes.

    The native observation must report the digest of the artifact actually
    executed. Only then may the retained source identity be associated with it;
    a missing or inconsistent identity is refused and never overwritten.
    """
    if not isinstance(manifest, dict):
        raise EvidenceError("the native observation is not an object")
    reported = manifest.get("input_sha256")
    if not isinstance(reported, str) or reported != prepared.effective_sha256:
        raise EvidenceError(
            "the native observation does not identify the prepared workload")
    if not prepared.converted:
        return dict(manifest)
    try:
        receipt = json.loads(
            (prepared.path / "preparation.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise EvidenceError(
            f"the workload derivation receipt is unreadable: {error}") from error
    if (not isinstance(receipt, dict) or
            receipt.get("converter") != CONVERTER or
            receipt.get("source_workload_sha256") != prepared.source_sha256 or
            receipt.get("canonical_workload_sha256") !=
            prepared.effective_sha256):
        raise EvidenceError("the workload derivation receipt is inconsistent")
    attributed = dict(manifest)
    attributed["input"] = str(Path(source).resolve())
    attributed["input_sha256"] = prepared.source_sha256
    attributed["effective_input_sha256"] = prepared.effective_sha256
    attributed["workload_derivation"] = {
        "converter": CONVERTER,
        "source_workload_sha256": prepared.source_sha256,
        "canonical_workload_sha256": prepared.effective_sha256,
    }
    return attributed


def _records(document: dict, key: str) -> list:
    table = document.get(key)
    if not isinstance(table, list):
        raise ValueError(f"workload table {key!r} is not an array")
    for record in table:
        if not isinstance(record, dict):
            raise ValueError(f"workload table {key!r} contains a non-object record")
    return list(table)


def _find(table: list, identity: object, label: str) -> tuple[int, dict]:
    matches = [(index, record) for index, record in enumerate(table)
               if record.get("id") == identity]
    if len(matches) != 1:
        raise ValueError(
            f"expected exactly one {label} {identity!r}, found {len(matches)}")
    return matches[0]


def _relations(document: dict) -> dict:
    """One linear pass of the canonical declared relationships.

    It stores direct relationships only: operations per target and program,
    resource consumers, sampled textures, and mutations per resource. Preceding
    and following relationships are derived for the selected operation, so the
    stored state is linear in operations and declared references rather than
    quadratic in operations that share a target.
    """
    targets = _records(document, "targets")
    programs = _records(document, "programs")
    operations = _records(document, "operations")
    textures: dict = {}
    for record in _records(document, "textures"):
        identity = record.get("id")
        if identity in textures:
            raise ValueError(
                f"expected exactly one texture {identity!r}, found 2")
        textures[identity] = record
    owners: dict[str, str] = {}
    for record in targets:
        identity, color = record.get("id"), record.get("color_texture")
        if isinstance(color, str):
            if color in owners:
                raise ValueError(
                    f"texture {color!r} is owned by more than one target")
            owners[color] = identity
    by_target: dict[str, list[int]] = {}
    by_program: dict[str, list[int]] = {}
    consumers: dict[str, list[dict]] = {}
    references: list[list[tuple[str, str, dict]]] = []
    buffers: list[set] = []
    samples: list[list[dict]] = []
    sample_consumers: dict[str, list[int]] = {}
    target_readers: dict[str, list[int]] = {}
    writes: dict[str, list[dict]] = {}
    for index, operation in enumerate(operations):
        kind, target = operation.get("kind"), operation.get("target")
        refs: list[tuple[str, str, dict]] = []
        used_buffers: set = set()
        used_samples: list[dict] = []

        def add(identity: object, role: str, detail: dict) -> None:
            if isinstance(identity, str):
                refs.append((identity, role, detail))
                consumers.setdefault(identity, []).append(
                    {"operation": index, "role": role, **detail})

        if kind == "draw":
            draw = operation.get("draw")
            if isinstance(draw, dict):
                add(draw.get("index_buffer"), "index-buffer", {})
                used_buffers.add(draw.get("index_buffer"))
            for entry in operation.get("attributes") or []:
                if isinstance(entry, dict):
                    add(entry.get("buffer"), "attribute",
                        {"location": entry.get("location")})
                    used_buffers.add(entry.get("buffer"))
            for entry in operation.get("uniforms") or []:
                if isinstance(entry, dict):
                    add(entry.get("buffer"), "uniform",
                        {"name": entry.get("name")})
                    used_buffers.add(entry.get("buffer"))
            for binding in operation.get("texture_bindings") or []:
                if not isinstance(binding, dict):
                    continue
                identity = binding.get("texture")
                if not isinstance(identity, str):
                    continue
                texture = textures.get(identity)
                if texture is None:
                    raise ValueError(
                        f"expected exactly one texture {identity!r}, found 0")
                sample = {"unit": binding.get("unit"),
                          "texture": dict(texture),
                          "sampler": binding.get("sampler")}
                owner = owners.get(identity)
                if owner is not None:
                    sample["target"] = owner
                used_samples.append(sample)
                sample_consumers.setdefault(identity, []).append(index)
                for level in texture.get("levels") or []:
                    if isinstance(level, dict):
                        add(level.get("data"), "texture-level",
                            {"texture": identity, "level": level.get("level")})
                        for face in level.get("faces") or []:
                            if isinstance(face, dict):
                                add(face.get("data"), "texture-level",
                                    {"texture": identity, "level": level.get("level"),
                                     "face": face.get("face")})
        elif kind == "transfer":
            source = operation.get("source_target")
            if isinstance(source, str):
                target_readers.setdefault(source, []).append(index)
            dst_target = operation.get("destination_target")
            dst_texture = operation.get("destination_texture")
            if isinstance(dst_target, str):
                target = dst_target
            elif isinstance(dst_texture, str):
                texture = textures.get(dst_texture)
                if texture is None:
                    raise ValueError(
                        f"expected exactly one texture {dst_texture!r}, found 0")
                for level in texture.get("levels") or []:
                    if isinstance(level, dict):
                        add(level.get("data"), "texture-level",
                            {"texture": dst_texture, "level": level.get("level")})
                writes.setdefault(dst_texture, []).append(
                    {"operation": index, "kind": "texture_transfer",
                     "replaces": False, "source_target": source,
                     "level": operation.get("destination_level")})
                owner = owners.get(dst_texture)
                if isinstance(owner, str):
                    target = owner
        elif kind == "buffer_update":
            add(operation.get("data"), "buffer-update",
                {"buffer": operation.get("buffer")})
        elif kind == "buffer_destroy":
            add(operation.get("buffer"), "buffer-destroy", {})
        elif kind == "buffer_recreate":
            add(operation.get("buffer"), "buffer-recreate", {})
            add(operation.get("data"), "buffer-recreate-data",
                {"buffer": operation.get("buffer")})
        elif kind == "texture_update":
            add(operation.get("data"), "texture-update",
                {"texture": operation.get("texture"),
                 "level": operation.get("level")})
        elif kind == "texture_destroy":
            add(operation.get("texture"), "texture-destroy", {})
        elif kind == "texture_recreate":
            add(operation.get("texture"), "texture-recreate", {})
            add(operation.get("data"), "texture-recreate-data",
                {"texture": operation.get("texture")})
        if kind in ("buffer_update", "buffer_destroy", "buffer_recreate",
                    "texture_update", "texture_destroy", "texture_recreate"):
            mutation = {"operation": index, "kind": kind,
                        "replaces": kind in ("buffer_recreate",
                                             "texture_recreate")}
            if kind.startswith("buffer_"):
                resource = operation.get("buffer")
                for key in ("offset", "data"):
                    if key in operation:
                        mutation[key] = operation[key]
            else:
                resource = operation.get("texture")
                for key in ("level", "data"):
                    if key in operation:
                        mutation[key] = operation[key]
            if isinstance(resource, str):
                writes.setdefault(resource, []).append(mutation)
        if isinstance(target, str):
            by_target.setdefault(target, []).append(index)
        if isinstance(operation.get("program"), str):
            by_program.setdefault(operation["program"], []).append(index)
        references.append(refs)
        buffers.append(used_buffers)
        samples.append(used_samples)
    return {"operations": operations, "targets": targets, "programs": programs,
            "textures": textures, "owners": owners, "by_target": by_target,
            "by_program": by_program, "consumers": consumers,
            "references": references, "buffers": buffers, "samples": samples,
            "sample_consumers": sample_consumers, "target_readers": target_readers,
            "writes": writes}


def _bounded(entries: list, limit: int = MAX_REFERENCES, offset: int = 0) -> dict:
    """One page of a listing."""
    if type(limit) is not int or not 1 <= limit <= MAX_REFERENCES:
        raise ValueError(f"limit must be an integer from 1 to {MAX_REFERENCES}")
    if type(offset) is not int or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    following = offset + limit
    return {"entries": entries[offset:following], "count": len(entries), "offset": offset,
            "limit": limit, "next": following if following < len(entries) else None}


def _resource_state(writes: list[dict], kind: str, name: str,
                    index: int) -> dict:
    """The current allocation and its latest mutation before one operation."""
    relevant = [write for write in writes
                if write["operation"] < index and
                write["kind"].startswith(kind + "_")]
    structural = [write for write in relevant
                  if write["kind"] in (f"{kind}_destroy",
                                       f"{kind}_recreate")]
    allocation = {"source": "declaration", "operation": None, "kind": None}
    start = -1
    if structural:
        latest = structural[-1]
        if latest["kind"] == f"{kind}_recreate":
            allocation = {"source": "recreation",
                          "operation": latest["operation"],
                          "kind": latest["kind"]}
            start = latest["operation"]
        else:
            return {"resource": name, "kind": kind,
                    "allocation": {"source": "retired",
                                   "operation": latest["operation"],
                                   "kind": latest["kind"]},
                    "latest_mutation": None, "mutation_count": 0,
                    "declared_contents_apply": False}
    mutations = [write for write in relevant
                 if write["kind"] in (f"{kind}_update", f"{kind}_transfer") and
                 write["operation"] > start]
    latest = mutations[-1] if mutations else None
    mutation = None
    if latest is not None:
        mutation = {"kind": latest["kind"], "operation": latest["operation"]}
        for key in ("offset", "level", "data", "source_target"):
            if key in latest:
                mutation[key] = latest[key]
    return {"resource": name, "kind": kind, "allocation": allocation,
            "latest_mutation": mutation,
            "mutation_count": len(mutations),
            "declared_contents_apply": allocation["source"] == "declaration"}


def _operation(document: dict, relations: dict, index: int,
               limit: int = MAX_REFERENCES, offset: int = 0) -> dict:
    """One operation selection, derived from direct relationships only."""
    operations = relations["operations"]
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ValueError("operation must be a non-negative integer index")
    if index >= len(operations):
        raise ValueError(
            f"operation {index} is outside the {len(operations)}-operation workload")
    operation = operations[index]
    target = (operation.get("destination_target")
              or (relations["owners"].get(operation.get("destination_texture"))
                  if isinstance(operation.get("destination_texture"), str) else None)
              if operation.get("kind") == "transfer"
              else operation.get("target"))
    program = operation.get("program")
    positions = relations["by_target"].get(target, []) \
        if isinstance(target, str) else []
    position = bisect.bisect_left(positions, index)
    producers = positions[:position]
    following = positions[position + 1:]
    target_record = (next((record for record in relations["targets"]
                           if record.get("id") == target), None)
                     if isinstance(target, str) else None)
    color = target_record.get("color_texture") if target_record else None
    outputs = sorted(
        ([other for other in relations["sample_consumers"].get(color, [])
          if other > index] if isinstance(color, str) else []) +
        ([other for other in relations["target_readers"].get(target, [])
          if other > index] if isinstance(target, str) else []))
    buffers = relations["buffers"][index]
    samples = [dict(sample) for sample in relations["samples"][index]]
    for sample in samples:
        owner = sample.get("target")
        if not isinstance(owner, str):
            continue
        prior = relations["by_target"].get(owner, [])
        at = bisect.bisect_left(prior, index)
        sample["producer"] = (
            {"operation": prior[at - 1], "inferred": True,
             "basis": "latest preceding operation targeting the attached target"}
            if at else None)
    sampled = {sample["texture"].get("id") for sample in samples}
    used = ({("buffer", name) for name in buffers
             if isinstance(name, str)} |
            {("texture", name) for name in sampled
             if isinstance(name, str)})
    resource_writes = []
    for kind, name in sorted(used):
        for write in relations["writes"].get(name, []):
            if write["operation"] >= index:
                break
            if write["kind"].startswith(kind + "_"):
                resource_writes.append(dict(write, resource=name))
    resource_writes.sort(key=lambda entry: entry["operation"])
    states = {(kind, name): _resource_state(
        relations["writes"].get(name, []), kind, name, index)
        for kind, name in used}
    effective_inputs = [states[key] for key in sorted(states)]
    for sample in samples:
        identity = sample["texture"].get("id")
        if isinstance(identity, str) and ("texture", identity) in states:
            sample["effective"] = dict(states[("texture", identity)])
    return {
        "index": index,
        "operation": operation,
        "program": (dict(_find(relations["programs"], program, "program")[1])
                    if isinstance(program, str) else None),
        "target": (dict(target_record) if target_record is not None else None),
        "declared_resources": _bounded(
            [dict(workload_record(document, identity))
             for identity in sorted({entry[0]
                                     for entry in relations["references"][index]})],
            limit, offset),
        "sampled_textures": _bounded(samples, limit, offset),
        "preceding_operations_on_target": _bounded(producers, limit, offset),
        "preceding_resource_writes": _bounded(resource_writes, limit, offset),
        "effective_resource_inputs": _bounded(effective_inputs, limit, offset),
        "following_operations_on_target": _bounded(following, limit, offset),
        "later_consumers_of_output": _bounded(outputs, limit, offset),
    }


def _declared(document: dict, canonical: dict) -> dict:
    """The one declared summary of a canonical workload."""
    operations = _records(canonical, "operations")
    programs = _records(canonical, "programs")
    targets = _records(canonical, "targets")
    resources = _records(canonical, "resources")
    textures = _records(canonical, "textures")
    kinds: dict[str, int] = {}
    for item in operations:
        kind = item.get("kind")
        if isinstance(kind, str):
            kinds[kind] = kinds.get(kind, 0) + 1
    output = canonical.get("output")
    target = next((item for item in targets if item.get("id") == output), None)
    extent = None
    if isinstance(target, dict) and all(
            isinstance(target.get(key), int) and not isinstance(target.get(key), bool)
            for key in ("width", "height")):
        extent = [target["width"], target["height"]]
    return {
        "format": "ordered" if "operations" in document else "historical-single-draw",
        "counts": {"resources": len(resources), "textures": len(textures),
                   "programs": len(programs), "targets": len(targets),
                   "operations": len(operations)},
        "operation_kinds": kinds,
        "output": output if isinstance(output, str) else None,
        "extent": extent,
    }


def summary(document: dict, payload: bytes) -> dict:
    """The one declared workload summary, derived from one parsed payload."""
    return {"sha256": sha256_bytes(payload),
            **_declared(document, view(document))}


def _selected(document: dict, operation: int | None, resource: str | None,
              program: str | None, limit: int = MAX_REFERENCES,
              offset: int = 0) -> dict | None:
    selectors = [value for value in (operation, resource, program)
                 if value is not None]
    if len(selectors) > 1:
        raise ValueError("select only one of operation, resource or program")
    if not selectors:
        return None
    relations = _relations(document)
    if operation is not None:
        return {"selection": "operation",
                **_operation(document, relations, operation, limit, offset)}
    if resource is not None:
        return {
            "selection": "resource",
            "resource": dict(workload_record(document, resource)),
            "target": relations["owners"].get(resource),
            "references": _bounded(relations["consumers"].get(resource, []),
                                   limit, offset),
        }
    index, record = _find(relations["programs"], program, "program")
    return {"selection": "program", "index": index, "program": record,
            "operations": _bounded(
                relations["by_program"].get(program, []), limit, offset)}


def inspect(directory: Path | str, *, operation: int | None = None,
            resource: str | None = None, program: str | None = None,
            limit: int = MAX_REFERENCES, offset: int = 0) -> dict:
    """Summarize one workload and optionally one operation, resource or program."""
    input_dir = Path(directory)
    source = (input_dir / "workload.json")
    try:
        payload = source.read_bytes()
    except OSError as error:
        raise EvidenceError(f"workload cannot be read: {error}") from error
    try:
        document = json.loads(payload)
    except ValueError as error:
        raise EvidenceError(f"workload.json is not valid JSON: {error}") from error
    if not isinstance(document, dict):
        raise EvidenceError("workload.json is not an object")
    canonical = view(document)
    return {
        "input": str(input_dir),
        "sha256": sha256_bytes(payload),
        **_declared(document, canonical),
        "programs": _bounded([dict(record) for record in
                              _records(canonical, "programs")], limit, offset),
        "targets": _bounded([dict(record) for record in
                             _records(canonical, "targets")], limit, offset),
        "selected": _selected(canonical, operation, resource, program,
                              limit, offset),
        "limits": {"payloads_read": False, "listing_limit": limit,
                   "offset": offset},
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Inspect one serialized workload without reading its payloads.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--operation", type=int)
    parser.add_argument("--resource")
    parser.add_argument("--program")
    parser.add_argument("--limit", type=int, default=MAX_REFERENCES)
    parser.add_argument("--offset", type=int, default=0)
    arguments = parser.parse_args(argv)
    try:
        result = inspect(arguments.input, operation=arguments.operation,
                         resource=arguments.resource, program=arguments.program,
                         limit=arguments.limit, offset=arguments.offset)
    except (EvidenceError, ValueError) as refused:
        print(f"inspect: {refused}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

