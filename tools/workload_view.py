"""The one canonical serialized-workload view and bounded inspection.

The historical single-draw document ends here. Consumers see one program and
operation table over resource identities that remain those of the original
document, so payload lookup is unchanged. This is a view, not a second schema.
Inspection reads the declared metadata only; it never reads a payload blob.
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.evidence import (EvidenceError, sha256_bytes, workload_record)

MAX_REFERENCES = 64


def view(document: dict) -> dict:
    """Normalize a serialized workload to the canonical program/operation view.

    The historical single-draw record is read only here; every later stage sees
    one program and operation table. Resource identities stay those the
    original document declares, so payload lookup is unchanged.
    """
    if "operations" in document:
        return document
    program = dict(document["program"], id="program-0")
    target = dict(document["target"], id="target-0")
    textures, bindings = [], []
    if "texture_bindings" in document:
        textures = list(document.get("textures", []))
        bindings = document["texture_bindings"]
    else:
        for index, record in enumerate(document.get("textures", [])):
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


def _references(document: dict) -> dict[str, list[dict]]:
    """Declared resource consumers, in operation order, by resource identity."""
    references: dict[str, list[dict]] = {}

    def add(identity: object, operation: int, role: str, detail: dict) -> None:
        if not isinstance(identity, str):
            return
        references.setdefault(identity, []).append(
            {"operation": operation, "role": role, **detail})

    textures = {record.get("id"): record for record in _records(document, "textures")}
    for index, operation in enumerate(_records(document, "operations")):
        kind = operation.get("kind")
        if kind == "draw":
            draw = operation.get("draw")
            if isinstance(draw, dict):
                add(draw.get("index_buffer"), index, "index-buffer", {})
            for attribute in operation.get("attributes") or []:
                if isinstance(attribute, dict):
                    add(attribute.get("buffer"), index, "attribute",
                        {"location": attribute.get("location")})
            for uniform in operation.get("uniforms") or []:
                if isinstance(uniform, dict):
                    add(uniform.get("buffer"), index, "uniform",
                        {"name": uniform.get("name")})
            for binding in operation.get("texture_bindings") or []:
                if not isinstance(binding, dict):
                    continue
                texture = textures.get(binding.get("texture"))
                if not texture:
                    continue
                for level in texture.get("levels") or []:
                    if isinstance(level, dict):
                        add(level.get("data"), index, "texture-level",
                            {"texture": binding.get("texture"),
                             "level": level.get("level")})
        elif kind == "buffer_update":
            add(operation.get("data"), index, "buffer-update",
                {"buffer": operation.get("buffer")})
    return references


def _bounded(entries: list, limit: int = MAX_REFERENCES) -> dict:
    return {"entries": entries[:limit], "count": len(entries)}


def _resource(document: dict, identity: str) -> dict:
    record = workload_record(document, identity)
    return {key: record.get(key) for key in ("id", "bytes", "sha256", "blob")}


def _texture(document: dict, identity: str) -> dict:
    _, record = _find(_records(document, "textures"), identity, "texture")
    levels = [level for level in record.get("levels") or []
              if isinstance(level, dict)]
    return {
        "id": record.get("id"), "target": record.get("target"),
        "base_level": record.get("base_level"),
        "max_level": record.get("max_level"),
        "levels": _bounded([{key: level.get(key) for key in
                             ("level", "width", "height", "internal_format",
                              "layout", "compressed", "row_stride", "data",
                              "faces") if key in level}
                            for level in levels]),
    }


def _target(document: dict, identity: str) -> dict:
    _, record = _find(_records(document, "targets"), identity, "target")
    return {
        key: record.get(key) for key in
        ("id", "width", "height", "internal_format", "samples", "srgb",
         "depth_bits", "stencil_bits", "color_bits", "initialization",
         "clear_color", "color_texture")
        if key in record
    }


def _target_owners(document: dict) -> dict[str, str]:
    owners: dict[str, str] = {}
    for record in _records(document, "targets"):
        color = record.get("color_texture")
        if not isinstance(color, str):
            continue
        if color in owners:
            raise ValueError(f"texture {color!r} is owned by more than one target")
        owners[color] = record["id"]
    return owners


def _operation(document: dict, index: int) -> dict:
    operations = _records(document, "operations")
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ValueError("operation must be a non-negative integer index")
    if index >= len(operations):
        raise ValueError(
            f"operation {index} is outside the {len(operations)}-operation workload")
    operation = operations[index]
    target_owners = _target_owners(document)
    target = operation.get("target")
    producers = [other for other, candidate in enumerate(operations[:index])
                 if isinstance(candidate, dict) and candidate.get("target") == target]
    later = [other for other, candidate in enumerate(operations[index + 1:], index + 1)
             if isinstance(candidate, dict) and candidate.get("target") == target]

    def producing(target_identity: str) -> int | None:
        return next((other for other in range(index - 1, -1, -1)
                     if operations[other].get("target") == target_identity), None)

    textures = []
    for binding in operation.get("texture_bindings") or []:
        if not isinstance(binding, dict):
            continue
        identity = binding.get("texture")
        if not isinstance(identity, str):
            continue
        sample = {"unit": binding.get("unit"), "texture": _texture(document, identity),
                  "sampler": binding.get("sampler")}
        owner = target_owners.get(identity)
        if owner is not None:
            sample["target"] = owner
            sample["producer_operation"] = producing(owner)
        textures.append(sample)
    outputs: list[int] = []
    if isinstance(target, str):
        target_record = next(record for record in _records(document, "targets")
                             if record.get("id") == target)
        color = target_record.get("color_texture")
        if isinstance(color, str):
            for other in range(index + 1, len(operations)):
                candidate = operations[other]
                if any(isinstance(entry, dict) and entry.get("texture") == color
                       for entry in candidate.get("texture_bindings") or []):
                    outputs.append(other)

    attributes = [dict(attribute) for attribute in operation.get("attributes") or []
                  if isinstance(attribute, dict)]
    uniforms = []
    for uniform in operation.get("uniforms") or []:
        if isinstance(uniform, dict):
            entry = dict(uniform)
            if isinstance(uniform.get("buffer"), str):
                entry["resource"] = _resource(document, uniform["buffer"])
            uniforms.append(entry)
    program = operation.get("program")
    program_record = None
    if isinstance(program, str):
        _, raw = _find(_records(document, "programs"), program, "program")
        program_record = {"id": raw.get("id"),
                          "vertex": raw.get("vertex"),
                          "fragment": raw.get("fragment")}
    buffers = {entry.get("buffer") for entry in attributes}
    if isinstance(operation.get("draw"), dict):
        buffers.add(operation["draw"].get("index_buffer"))
    buffers.update(entry.get("buffer") for entry in uniforms)
    buffer_writes = [
        {"operation": other,
         **{key: candidate.get(key) for key in
            ("buffer", "offset", "data") if key in candidate}}
        for other, candidate in enumerate(operations[:index])
        if candidate.get("kind") == "buffer_update"
        and candidate.get("buffer") in buffers
    ]
    return {
        "index": index,
        "kind": operation.get("kind"),
        "target": _target(document, target) if isinstance(target, str) else None,
        "program": program_record,
        "draw": operation.get("draw"),
        "state": operation.get("state"),
        "attributes": _bounded(attributes),
        "uniforms": _bounded(uniforms),
        "samplers": _bounded([dict(entry) for entry in operation.get("samplers") or []
                              if isinstance(entry, dict)]),
        "sampled_textures": _bounded(textures),
        "preceding_operations_on_target": _bounded(producers),
        "preceding_buffer_updates": _bounded(buffer_writes),
        "following_operations_on_target": _bounded(later),
        "later_consumers_of_output": _bounded(outputs),
    }


def summary(document: dict, payload: bytes) -> dict:
    """The one declared workload summary, derived from one parsed payload."""
    canonical = view(document)
    operations = _records(canonical, "operations")
    programs = _records(canonical, "programs")
    targets = _records(canonical, "targets")
    _records(canonical, "textures")
    _records(canonical, "resources")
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
        "sha256": sha256_bytes(payload),
        "counts": {"resources": len(_records(canonical, "resources")),
                   "textures": len(_records(canonical, "textures")),
                   "programs": len(programs), "targets": len(targets),
                   "operations": len(operations)},
        "operation_kinds": kinds,
        "output": output if isinstance(output, str) else None,
        "extent": extent,
    }


def _selected(document: dict, operation: int | None, resource: str | None,
              program: str | None) -> dict | None:
    selectors = [value for value in (operation, resource, program)
                 if value is not None]
    if len(selectors) > 1:
        raise ValueError("select only one of operation, resource or program")
    if operation is not None:
        return {"selection": "operation", **_operation(document, operation)}
    if resource is not None:
        target_owners = _target_owners(document)
        return {
            "selection": "resource",
            "resource": _resource(document, resource),
            "target": target_owners.get(resource),
            "references": _bounded(_references(document).get(resource, [])),
        }
    if program is not None:
        index, record = _find(_records(document, "programs"), program, "program")
        operations = [
            {"index": other, "kind": candidate.get("kind"),
             "target": candidate.get("target")}
            for other, candidate in enumerate(_records(document, "operations"))
            if candidate.get("program") == program
        ]
        return {"selection": "program", "index": index, "program": record,
                "operations": _bounded(operations)}
    return None


def inspect(directory: Path | str, *, operation: int | None = None,
            resource: str | None = None, program: str | None = None) -> dict:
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
    declared = summary(document, payload)
    operations = _records(canonical, "operations")
    programs = _records(canonical, "programs")
    targets = _records(canonical, "targets")
    program_table = []
    for index, record in enumerate(programs):
        entry = {"index": index, "id": record.get("id"),
                 "operations": sum(1 for item in operations
                                   if item.get("program") == record.get("id"))}
        for stage in ("vertex", "fragment"):
            declaration = record.get(stage)
            source_identity = (declaration.get("source")
                               if isinstance(declaration, dict) else None)
            if isinstance(source_identity, str):
                resource_record = workload_record(canonical, source_identity)
                entry[stage] = {"source": source_identity,
                                "sha256": resource_record.get("sha256"),
                                "bytes": resource_record.get("bytes")}
        program_table.append(entry)
    return {
        "input": str(input_dir),
        **declared,
        "workload_sha256": declared["sha256"],
        "programs": _bounded(program_table),
        "targets": _bounded([_target(canonical, record["id"])
                             for record in targets
                             if isinstance(record.get("id"), str)]),
        "selected": _selected(canonical, operation, resource, program),
        "limits": {"payloads_read": False, "listing_limit": MAX_REFERENCES},
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Inspect one serialized workload without reading its payloads.")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--operation", type=int)
    parser.add_argument("--resource")
    parser.add_argument("--program")
    arguments = parser.parse_args(argv)
    try:
        result = inspect(arguments.input, operation=arguments.operation,
                         resource=arguments.resource, program=arguments.program)
    except (EvidenceError, ValueError) as refused:
        print(f"inspect: {refused}")
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

