"""The one canonical serialized-workload view and bounded inspection.

The historical single-draw document ends here. Consumers see one program and
operation table over resource identities that remain those of the original
document, so payload lookup is unchanged. This is a view, not a second schema.
Inspection reads the declared metadata only; it never reads a payload blob.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from tools.evidence import EvidenceError, page, sha256_bytes, workload_record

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
    if document["target"].get("color_texture") is not None:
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
    """Return a directory holding one canonical serialized workload.

    This is the sole historical normalization boundary. Canonical input is
    returned unchanged; only the frozen historical single-draw shape is
    converted, once, into the canonical artifact the native loader admits. The
    derived directory shares the immutable source payloads without copying them
    and records the source digest and converter revision.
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
    destination = Path(destination)
    if destination.resolve() == source.resolve():
        raise EvidenceError("the derived workload directory is the source directory")
    destination.mkdir(parents=True, exist_ok=True)
    _share_tree(source, destination)
    (destination / "workload.json").write_text(
        json.dumps(canonical, indent=2, sort_keys=True), encoding="utf-8")
    (destination / "preparation.json").write_text(json.dumps({
        "source_workload_sha256": sha256_bytes(payload),
        "converter": CONVERTER,
        "source": str(source),
    }, indent=2, sort_keys=True), encoding="utf-8")
    return destination


def _share_tree(source: Path, destination: Path) -> None:
    """Share every source entry without copying payload bytes.

    Regular files are hard-linked (or copied across devices); directories are
    recreated. A symlink stays a symlink so native path admission still refuses
    an artifact that escapes the input directory.
    """
    for entry in source.iterdir():
        if entry.name == "workload.json":
            continue
        target = destination / entry.name
        if target.exists() or target.is_symlink():
            continue
        if entry.is_symlink():
            os.symlink(os.readlink(entry), target)
        elif entry.is_dir():
            target.mkdir()
            _share_tree(entry, target)
        else:
            try:
                os.link(entry, target)
            except OSError:
                shutil.copy2(entry, target)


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
    """One on-demand traversal of the canonical declared relationships.

    The tables are the canonical records replay and translation consume. One
    operation pass derives resource consumers, program usage, sampled textures,
    target producers and output consumers; every inspection selection is a
    bounded page over this one result.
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
    consumers: dict[str, list[dict]] = {}
    usage: dict[str, list[dict]] = {}
    writes: list[tuple[int, dict]] = []
    on_target: dict[str, list[int]] = {}
    producing: dict[str, list[int]] = {}
    rows: list[dict] = []
    for index, operation in enumerate(operations):
        kind, target = operation.get("kind"), operation.get("target")
        row = {"producers": [], "following": [], "consumers": [],
               "textures": [], "buffers": set(), "references": []}
        references: list[tuple[str, str, dict]] = []

        def add(identity: object, role: str, detail: dict) -> None:
            if isinstance(identity, str):
                references.append((identity, role, detail))
                consumers.setdefault(identity, []).append(
                    {"operation": index, "role": role, **detail})

        if kind == "draw":
            draw = operation.get("draw")
            if isinstance(draw, dict):
                add(draw.get("index_buffer"), "index-buffer", {})
                row["buffers"].add(draw.get("index_buffer"))
            for entry in operation.get("attributes") or []:
                if isinstance(entry, dict):
                    add(entry.get("buffer"), "attribute",
                        {"location": entry.get("location")})
                    row["buffers"].add(entry.get("buffer"))
            for entry in operation.get("uniforms") or []:
                if isinstance(entry, dict):
                    add(entry.get("buffer"), "uniform",
                        {"name": entry.get("name")})
                    row["buffers"].add(entry.get("buffer"))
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
                    prior = on_target.get(owner, [])
                    sample["target"] = owner
                    sample["producer"] = (
                        {"operation": prior[-1], "inferred": True,
                         "basis": "latest preceding operation targeting "
                                  "the attached target"}
                        if prior else None)
                row["textures"].append(sample)
                for other in producing.get(identity, []):
                    rows[other]["consumers"].append(index)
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
            writes.append((index, operation))
        if isinstance(target, str):
            row["producers"] = list(on_target.setdefault(target, []))
            for other in row["producers"]:
                rows[other]["following"].append(index)
            on_target[target].append(index)
            color = colors.get(target)
            if isinstance(color, str):
                producing.setdefault(color, []).append(index)
        if isinstance(operation.get("program"), str):
            usage.setdefault(operation["program"], []).append(
                {"index": index, "kind": kind, "target": target})
        row["references"] = references
        rows.append(row)
    return {"operations": operations, "targets": targets, "programs": programs,
            "textures": textures, "owners": owners, "rows": rows,
            "consumers": consumers, "usage": usage, "writes": writes}


def _bounded(entries: list, limit: int = MAX_REFERENCES,
             offset: int = 0) -> dict:
    return page(entries, limit, offset, maximum=MAX_REFERENCES)


def _operation(document: dict, relations: dict, index: int,
               limit: int = MAX_REFERENCES, offset: int = 0) -> dict:
    """One operation selection, paged from the single relation traversal."""
    operations = relations["operations"]
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ValueError("operation must be a non-negative integer index")
    if index >= len(operations):
        raise ValueError(
            f"operation {index} is outside the {len(operations)}-operation workload")
    operation, row = operations[index], relations["rows"][index]
    target = operation.get("target")
    program = operation.get("program")
    buffers = row["buffers"]
    sampled = {binding.get("texture")
               for binding in operation.get("texture_bindings") or []
               if isinstance(binding, dict)}
    resource_writes = []
    for other, record in relations["writes"]:
        if other >= index:
            continue
        kind = record.get("kind")
        if kind.startswith("buffer_") and record.get("buffer") in buffers:
            resource, fields = record.get("buffer"), ("offset", "data")
        elif kind.startswith("texture_") and record.get("texture") in sampled:
            resource, fields = record.get("texture"), ("level", "data")
        else:
            continue
        resource_writes.append(
            {"operation": other, "kind": kind, "resource": resource,
             "replaces": kind in ("buffer_recreate", "texture_recreate"),
             **{key: record[key] for key in fields if key in record}})
    sampled_textures = [dict(sample) for sample in row["textures"]]
    for sample in sampled_textures:
        writes = [write for write in resource_writes
                  if write["resource"] == sample["texture"].get("id")]
        if writes:
            sample["effective"] = {
                "established_by": writes[-1]["operation"],
                "kind": writes[-1]["kind"],
                "replaces_declared": writes[-1]["replaces"]}
    effective_inputs = []
    for kind, name in sorted({("buffer", name) for name in buffers
                             if isinstance(name, str)}
                             | {("texture", name) for name in sampled
                                if isinstance(name, str)}):
        writes = [write for write in resource_writes
                  if write["resource"] == name]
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
        "program": (dict(_find(relations["programs"], program, "program")[1])
                    if isinstance(program, str) else None),
        "target": (dict(_find(relations["targets"], target, "target")[1])
                   if isinstance(target, str) else None),
        "declared_resources": _bounded(
            [dict(workload_record(document, identity))
             for identity in sorted({entry[0] for entry in row["references"]})],
            limit, offset),
        "sampled_textures": _bounded(sampled_textures, limit, offset),
        "preceding_operations_on_target": _bounded(row["producers"], limit, offset),
        "preceding_resource_writes": _bounded(resource_writes, limit, offset),
        "effective_resource_inputs": _bounded(effective_inputs, limit, offset),
        "following_operations_on_target": _bounded(row["following"], limit, offset),
        "later_consumers_of_output": _bounded(row["consumers"], limit, offset),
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
            "operations": _bounded(relations["usage"].get(program, []),
                                   limit, offset)}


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

