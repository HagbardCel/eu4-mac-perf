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
            identity = f"texture-{index}"
            gl = dict(record.get("gl_sampler", {}))
            textures.append({
                "id": identity, "target": record["target"],
                "base_level": gl.get("base_level", 0),
                "max_level": gl.get("max_level", 0),
                "levels": record["levels"]})
            sampler = {key: record[key] for key in
                       ("min_filter", "mag_filter", "wrap_s", "wrap_t")}
            gl.pop("base_level", None)
            gl.pop("max_level", None)
            if gl:
                sampler["gl_sampler"] = gl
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
