"""Evidence locations and reference metadata.

The evidence root is external to the repository and is selected by
EU4_EVIDENCE_ROOT (default ~/eu4-science). Every workload directory holds
`input/` (candidate-visible) and `reference/` (protected); the one-time import
record names the reference members and the byte/row convention they were
recorded in.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_ROOT = Path.home() / "eu4-science"


class EvidenceError(RuntimeError):
    pass


def root() -> Path:
    """The one canonical resolution of the external evidence root."""
    return Path(os.environ.get("EU4_EVIDENCE_ROOT", DEFAULT_ROOT)).expanduser()


def reference(name: str, member: str) -> dict:
    """Reference image metadata: path, bytes, layout, origin, extent."""
    path = root() / "import" / f"{name}.json"
    if not path.is_file():
        raise EvidenceError(f"no import record for {name!r}")
    record = json.loads(path.read_text())
    for entry in record.get("reference_members", []):
        if entry["file"] != member:
            continue
        path = root() / "workloads" / name / "reference" / member
        target = json.loads(
            (root() / "workloads" / name / "input" / "workload.json").read_text())["target"]
        data = path.read_bytes()
        if len(data) != entry["bytes"]:
            raise EvidenceError(f"reference {member!r} is not the imported size")
        return {"path": path, "data": data, "layout": entry["layout"],
                "origin": entry["origin"], "width": target["width"],
                "height": target["height"]}
    raise EvidenceError(f"workload {name!r} has no reference member {member!r}")
