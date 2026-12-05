"""The one canonical serialized-workload view and bounded inspection.

The historical single-draw document ends here. Consumers see one program and
operation table over resource identities that remain those of the original
document, so payload lookup is unchanged. This is a view, not a second schema.
Inspection reads the declared metadata only; it never reads a payload blob.
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.evidence import EvidenceError, page, sha256_bytes, workload_record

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
        elif kind == "buffer_destroy":
            add(operation.get("buffer"), index, "buffer-destroy", {})
        elif kind == "buffer_recreate":
            add(operation.get("buffer"), index, "buffer-recreate", {})
            add(operation.get("data"), index, "buffer-recreate-data",
                {"buffer": operation.get("buffer")})
        elif kind == "texture_update":
            add(operation.get("data"), index, "texture-update",
                {"texture": operation.get("texture"),
                 "level": operation.get("level")})
        elif kind == "texture_destroy":
            add(operation.get("texture"), index, "texture-destroy", {})
        elif kind == "texture_recreate":
            add(operation.get("texture"), index, "texture-recreate", {})
            add(operation.get("data"), index, "texture-recreate-data",
                {"texture": operation.get("texture")})
    return references


def _bounded(entries: list, limit: int = MAX_REFERENCES,
             offset: int = 0) -> dict:
    return page(entries, limit, offset, maximum=MAX_REFERENCES)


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


def _resource_identities(document: dict, operation: dict) -> list[str]:
    identities = set()

    def add(value: object) -> None:
        if isinstance(value, str):
            identities.add(value)

    draw = operation.get("draw")
    if isinstance(draw, dict):
        add(draw.get("index_buffer"))
    for attribute in operation.get("attributes") or []:
        if isinstance(attribute, dict):
            add(attribute.get("buffer"))
    for uniform in operation.get("uniforms") or []:
        if isinstance(uniform, dict):
            add(uniform.get("buffer"))
    if operation.get("kind") in ("buffer_update", "buffer_recreate",
                                 "texture_update", "texture_recreate"):
        add(operation.get("data"))
    if operation.get("kind") in ("buffer_destroy", "buffer_recreate"):
        add(operation.get("buffer"))
    if operation.get("kind") in ("texture_destroy", "texture_recreate"):
        add(operation.get("texture"))
    for binding in operation.get("texture_bindings") or []:
        if not isinstance(binding, dict) or not isinstance(binding.get("texture"), str):
            continue
        _, texture = _find(_records(document, "textures"), binding["texture"], "texture")
        for level in texture.get("levels") or []:
            if isinstance(level, dict):
                add(level.get("data"))
    return sorted(identities)


def _operation(document: dict, index: int, limit: int = MAX_REFERENCES,
               offset: int = 0) -> dict:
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
        sample = {"unit": binding.get("unit"),
                  "texture": dict(_find(_records(document, "textures"), identity,
                                        "texture")[1]),
                  "sampler": binding.get("sampler")}
        owner = target_owners.get(identity)
        if owner is not None:
            sample["target"] = owner
            producer = producing(owner)
            sample["producer"] = (
                {"operation": producer, "inferred": True,
                 "basis": "latest preceding operation targeting the attached target"}
                if producer is not None else None)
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

    program = operation.get("program")
    program_record = None
    if isinstance(program, str):
        program_record = dict(_find(_records(document, "programs"), program, "program")[1])
    buffers = {entry.get("buffer") for entry in operation.get("attributes") or []
               if isinstance(entry, dict)}
    if isinstance(operation.get("draw"), dict):
        buffers.add(operation["draw"].get("index_buffer"))
    buffers.update(entry.get("buffer") for entry in operation.get("uniforms") or []
                   if isinstance(entry, dict))
    # The effective input of a resource is established by the latest preceding
    # write, not by its initial declaration. Destroy/recreate participate.
    resources = {("buffer", name) for name in buffers if isinstance(name, str)}
    for binding in operation.get("texture_bindings") or []:
        if isinstance(binding, dict) and isinstance(binding.get("texture"), str):
            resources.add(("texture", binding["texture"]))
    resource_writes = []
    for other, candidate in enumerate(operations[:index]):
        kind = candidate.get("kind")
        if kind in ("buffer_update", "buffer_recreate", "buffer_destroy") and \
                ("buffer", candidate.get("buffer")) in resources:
            resource_writes.append(
                {"operation": other, "kind": kind,
                 "resource": candidate.get("buffer"),
                 "replaces": kind == "buffer_recreate",
                 **{key: candidate.get(key) for key in
                    ("offset", "data") if key in candidate}})
        elif kind in ("texture_update", "texture_recreate", "texture_destroy") and \
                ("texture", candidate.get("texture")) in resources:
            resource_writes.append(
                {"operation": other, "kind": kind,
                 "resource": candidate.get("texture"),
                 "replaces": kind == "texture_recreate",
                 **{key: candidate.get(key) for key in
                    ("level", "data") if key in candidate}})
    for sample in textures:
        writes = [write for write in resource_writes
                  if write["resource"] == sample["texture"].get("id")]
        if writes:
            sample["effective"] = {"established_by": writes[-1]["operation"],
                                   "kind": writes[-1]["kind"],
                                   "replaces_declared": writes[-1]["replaces"]}
    effective_inputs = []
    for identity in sorted(resources):
        kind, name = identity
        writes = [write for write in resource_writes if write["resource"] == name]
        latest = writes[-1] if writes else None
        # A whole resource recreation replaces the declared allocation; a
        # texture mip-level update replaces only that level; a partial buffer
        # update composes with the declaration and earlier writes.
        scope = (latest["kind"].removeprefix("texture_").removeprefix("buffer_")
                 if latest else None)
        replaced = (latest["kind"] in ("texture_recreate", "buffer_recreate")
                    if latest else False)
        effective_inputs.append({
            "resource": name, "kind": kind,
            "initial_declaration": latest is None,
            "established_by": latest["operation"] if latest else None,
            "established_kind": latest["kind"] if latest else None,
            "replacement_scope": scope,
            "replaces_declaration": replaced,
        })
    return {
        "index": index,
        "operation": operation,
        "program": program_record,
        "target": (dict(_find(_records(document, "targets"), target, "target")[1])
                   if isinstance(target, str) else None),
        "effective_resource_inputs": _bounded(effective_inputs, limit, offset),
        "declared_resources": _bounded(
            [dict(workload_record(document, identity))
             for identity in _resource_identities(document, operation)],
            limit, offset),
        "sampled_textures": _bounded(textures, limit, offset),
        "preceding_operations_on_target": _bounded(producers, limit, offset),
        "preceding_resource_writes": _bounded(resource_writes, limit, offset),
        "following_operations_on_target": _bounded(later, limit, offset),
        "later_consumers_of_output": _bounded(outputs, limit, offset),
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
              program: str | None, limit: int = MAX_REFERENCES,
              offset: int = 0) -> dict | None:
    selectors = [value for value in (operation, resource, program)
                 if value is not None]
    if len(selectors) > 1:
        raise ValueError("select only one of operation, resource or program")
    if operation is not None:
        return {"selection": "operation", **_operation(document, operation, limit, offset)}
    if resource is not None:
        target_owners = _target_owners(document)
        return {
            "selection": "resource",
            "resource": dict(workload_record(document, resource)),
            "target": target_owners.get(resource),
            "references": _bounded(_references(document).get(resource, []),
                                   limit, offset),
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
                "operations": _bounded(operations, limit, offset)}
    return None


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
    declared = summary(document, payload)
    operations = _records(canonical, "operations")
    programs = _records(canonical, "programs")
    targets = _records(canonical, "targets")
    return {
        "input": str(input_dir),
        **declared,
        "programs": _bounded([dict(record) for record in programs], limit, offset),
        "targets": _bounded([dict(record) for record in targets], limit, offset),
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

