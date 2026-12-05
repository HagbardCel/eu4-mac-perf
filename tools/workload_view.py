"""The one canonical serialized-workload view and bounded inspection.

The historical single-draw document ends here. Consumers see one program and
operation table over resource identities that remain those of the original
document, so payload lookup is unchanged. This is a view, not a second schema.
Inspection reads the declared metadata only; it never reads a payload blob.
"""

from __future__ import annotations

import bisect
import json
from pathlib import Path

from tools.evidence import (EvidenceError, admit_output, page, sha256_bytes,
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


def prepare(directory: Path | str, destination: Path | str) -> Path:
    """Materialize one canonical serialized workload in a fresh directory.

    This is the sole historical normalization boundary. Canonical input is
    returned unchanged; only the frozen historical single-draw shape is
    converted. The derived directory contains an independent copy of every
    declared resource, the canonical manifest and a receipt binding the source
    and canonical digests to the converter revision. Undeclared source entries
    are never copied.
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
    if "operations" in document:
        return source
    canonical = view(document)
    resources = _records(document, "resources") if "resources" in document else []
    if not resources:
        raise EvidenceError("workload declares no resources")
    destination = admit_output(destination)
    root = source.resolve()
    if destination.resolve() == root or root in destination.resolve().parents:
        raise EvidenceError("the derived workload directory is inside the source")
    destination.mkdir()
    for record in resources:
        identity = record.get("id")
        blob = record.get("blob")
        if not isinstance(identity, str) or not identity:
            raise EvidenceError("a resource record is missing id, blob or sha256")
        if not isinstance(blob, str) or not blob:
            raise EvidenceError(
                f"a resource record is missing id, blob or sha256")
        size = record.get("bytes")
        digest = record.get("sha256")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise EvidenceError(f"resource {identity} has no byte count")
        if not isinstance(digest, str):
            raise EvidenceError(f"resource {identity} has no sha256")
        data = verified_file(source, blob, size, digest)
        target = destination / blob
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    canonical_bytes = json.dumps(canonical, indent=2, sort_keys=True).encode()
    (destination / "workload.json").write_bytes(canonical_bytes)
    (destination / "preparation.json").write_text(json.dumps({
        "converter": CONVERTER,
        "source_workload_sha256": sha256_bytes(payload),
        "canonical_workload_sha256": sha256_bytes(canonical_bytes),
    }, indent=2, sort_keys=True), encoding="utf-8")
    return destination


def attribute_manifest(path: Path | str, source: Path | str,
                       prepared: Path | str) -> dict:
    """Bind an observation manifest to the workload it actually describes.

    A canonical artifact derived from historical input is a representation of
    the same workload, so `input_sha256` keeps the source identity and the
    effective canonical identity is recorded separately. The receipt must agree
    with both the source manifest and the executed artifact; a missing or
    inconsistent receipt is refused rather than silently ignored.
    """
    source, prepared = Path(source), Path(prepared)
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    if prepared.resolve() == source.resolve():
        return manifest
    try:
        receipt = json.loads(
            (prepared / "preparation.json").read_text(encoding="utf-8"))
        source_payload = (source / "workload.json").read_bytes()
        canonical_payload = (prepared / "workload.json").read_bytes()
    except (OSError, ValueError) as error:
        raise EvidenceError(
            f"the workload derivation receipt is unreadable: {error}") from error
    source_digest = sha256_bytes(source_payload)
    canonical_digest = sha256_bytes(canonical_payload)
    if (not isinstance(receipt, dict) or
            receipt.get("converter") != CONVERTER or
            receipt.get("source_workload_sha256") != source_digest or
            receipt.get("canonical_workload_sha256") != canonical_digest):
        raise EvidenceError("the workload derivation receipt is inconsistent")
    manifest["input"] = str(source.resolve())
    manifest["input_sha256"] = source_digest
    manifest["effective_input"] = str(prepared.resolve())
    manifest["effective_input_sha256"] = canonical_digest
    manifest["workload_derivation"] = {
        "converter": CONVERTER,
        "source_workload_sha256": source_digest,
        "canonical_workload_sha256": canonical_digest,
    }
    Path(path).write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest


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
    colors: dict[str, str] = {}
    for record in targets:
        identity, color = record.get("id"), record.get("color_texture")
        if isinstance(identity, str) and isinstance(color, str):
            colors[identity] = color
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
            "sample_consumers": sample_consumers, "writes": writes}


def _bounded(entries: list, limit: int = MAX_REFERENCES,
             offset: int = 0) -> dict:
    return page(entries, limit, offset, maximum=MAX_REFERENCES)


def _generation(writes: list[dict], kind: str) -> dict:
    """The generation and mutations established by the writes before an operation."""
    relevant = [write for write in writes
                if write["kind"].startswith(kind + "_")]
    structural = [write for write in relevant
                  if write["kind"] in (f"{kind}_destroy",
                                       f"{kind}_recreate")]
    generation, established_by, established_kind = "original", None, None
    if structural:
        latest = structural[-1]
        if latest["kind"] == f"{kind}_recreate":
            generation, established_by = "recreated", latest["operation"]
            established_kind = latest["kind"]
        else:
            generation = "retired"
    mutations = [] if generation == "retired" else [
        write for write in relevant
        if write["kind"] == f"{kind}_update" and
        (established_by is None or write["operation"] > established_by)]
    return {"generation": generation,
            "generation_established_by": established_by,
            "generation_established_kind": established_kind,
            "declared_contents_apply": generation == "original",
            "mutations": [dict(write) for write in mutations]}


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
    target = operation.get("target")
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
    outputs = ([other for other in relations["sample_consumers"].get(color, [])
                if other > index] if isinstance(color, str) else [])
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
                resource_writes.append(dict(write))
    resource_writes.sort(key=lambda entry: entry["operation"])
    effective_inputs = []
    for kind, name in sorted(used):
        writes = [write for write in relations["writes"].get(name, [])
                  if write["operation"] < index and
                  write["kind"].startswith(kind + "_")]
        latest = writes[-1] if writes else None
        scope = (latest["kind"].removeprefix("texture_")
                 .removeprefix("buffer_") if latest else None)
        effective_inputs.append({
            "resource": name, "kind": kind,
            "initial_declaration": latest is None,
            "established_by": latest["operation"] if latest else None,
            "established_kind": latest["kind"] if latest else None,
            "replacement_scope": scope,
            "replaces_declaration": (latest["kind"] in
                                     ("texture_recreate", "buffer_recreate")
                                     if latest else False),
            **_generation(writes, kind),
        })
    for sample in samples:
        identity = sample["texture"].get("id")
        writes = [write for write in relations["writes"].get(identity, [])
                  if write["operation"] < index and
                  write["kind"].startswith("texture_")]
        latest = writes[-1] if writes else None
        sample["effective"] = {
            "established_by": latest["operation"] if latest else None,
            "kind": latest["kind"] if latest else None,
            "replaces_declared": (latest["kind"] == "texture_recreate"
                                  if latest else False),
            **_generation(writes, "texture"),
        }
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
        print(f"inspect: {refused}")
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

