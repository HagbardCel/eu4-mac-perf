"""The one canonical serialized-workload view.

The historical single-draw document ends here. Consumers see one program and
operation table over resource identities that remain those of the original
document, so payload lookup is unchanged. This is a view, not a second schema.
"""

from __future__ import annotations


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
