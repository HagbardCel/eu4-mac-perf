"""Evidence root, hashing and output admission.

The evidence root is external and is selected by EU4_EVIDENCE_ROOT (default
~/eu4-science). This module is the one owner of that resolution, of the file
hashing used for evidence identities, and of the output-directory policy shared
by replay and qualification.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

DEFAULT_ROOT = Path.home() / "eu4-science"
PROTECTED_TREES = ("workloads", "import", "original")
# The agent-readable diagnostic class is the research tree. Original evidence,
# import records, workloads and qualification references remain protected.
DIAGNOSTIC_TREE = "research"
DISCOVERY_LIMIT = 40


class EvidenceError(RuntimeError):
    """Requested evidence or output location is not admissible."""


def root() -> Path:
    """The one canonical resolution of the external evidence root."""
    return Path(os.environ.get("EU4_EVIDENCE_ROOT", DEFAULT_ROOT)).expanduser().resolve()


def diagnostic_root() -> Path:
    """The one agent-readable diagnostic reference class."""
    return root() / DIAGNOSTIC_TREE


def _read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _bounded(items: list, limit: int = DISCOVERY_LIMIT) -> list:
    return items[:limit]


def _workload_summary(input_dir: Path) -> dict:
    """Declared counts of one admitted workload; payloads are never read."""
    from tools.workload_view import view

    record = _read_json(input_dir / "workload.json")
    if not isinstance(record, dict):
        raise ValueError("workload.json is not an object")
    document = view(record)
    operations = document.get("operations")
    programs = document.get("programs")
    targets = document.get("targets")
    textures = document.get("textures")
    resources = document.get("resources")
    if not all(isinstance(value, list)
               for value in (operations, programs, targets, textures, resources)):
        raise ValueError("workload tables are not arrays")
    output = document.get("output")
    target = next((item for item in targets if isinstance(item, dict)
                   and item.get("id") == output), None)
    extent = None
    if isinstance(target, dict) and all(
            isinstance(target.get(key), int) and not isinstance(target.get(key), bool)
            for key in ("width", "height")):
        extent = [target["width"], target["height"]]
    return {
        "sha256": sha256_bytes((input_dir / "workload.json").read_bytes()),
        "operations": len(operations),
        "programs": len(programs),
        "targets": len(targets),
        "textures": len(textures),
        "resources": len(resources),
        "output": output if isinstance(output, str) else None,
        "extent": extent,
        "operation_kinds": _operation_kinds(operations),
    }


def _operation_kinds(operations: list) -> dict:
    kinds: dict[str, int] = {}
    for operation in operations:
        kind = operation.get("kind") if isinstance(operation, dict) else None
        if isinstance(kind, str):
            kinds[kind] = kinds.get(kind, 0) + 1
    return kinds


def _verification(path: Path) -> dict:
    record = _read_json(path)
    if not isinstance(record, dict):
        raise ValueError(f"{path} is not an object")
    return {
        "tier": record.get("evidence_tier"),
        "result": record.get("result"),
        "files": record.get("files"),
        "bytes": record.get("bytes"),
        "scope": record.get("scientific_scope"),
        "limitations": record.get("known_limitations", []),
    }


def inventory() -> dict:
    """Enumerate admitted evidence from the existing filesystem records.

    The result is a bounded view over the evidence root's own records: no new
    index is written and no payload is read. Absent libraries are reported as
    empty collections rather than failures.
    """
    evidence = root()
    workloads, functions, rendering, requests = [], [], [], []
    for entry in sorted((evidence / "workloads").glob("*/input/workload.json")):
        name = entry.parent.parent.name
        record = {"name": name, "tier": None, "reference": False,
                  "import_record": False}
        import_path = evidence / "import" / f"{name}.json"
        if import_path.is_file():
            try:
                imported = _read_json(import_path)
                record["import_record"] = True
                record["tier"] = imported.get("evidence_tier")
                record["reference"] = bool(imported.get("reference_members"))
            except (OSError, ValueError):
                record["import_record"] = "invalid"
        record["reference"] = record["reference"] or (
            evidence / "workloads" / name / "reference").is_dir()
        try:
            record.update(_workload_summary(entry.parent))
        except (OSError, ValueError, KeyError, TypeError) as error:
            record["error"] = str(error)
        workloads.append(record)
    for section, target in (("functions", functions), ("rendering", rendering)):
        for manifest in sorted((evidence / "original" / section).glob(
                "*/verification.json")):
            item = {"name": manifest.parent.name,
                    "manifest": str(manifest.relative_to(evidence))}
            try:
                item.update(_verification(manifest))
            except (OSError, ValueError) as error:
                item["error"] = str(error)
            target.append(item)
    for manifest in sorted((evidence / "qualification").glob(
            "*/qualification.json"), key=lambda path: path.stat().st_mtime,
            reverse=True):
        try:
            record = _read_json(manifest)
            requests.append({
                "path": str(manifest.relative_to(evidence)),
                "verdict": record.get("verdict"),
                "candidate_commit": record.get("candidate_commit"),
                "validator_commit": record.get("validator_commit"),
                "independent": record.get("independent"),
                "focused": record.get("focused"),
                "cases": len(record.get("cases", [])),
                "mandatory": record.get("mandatory"),
            })
        except (OSError, ValueError, AttributeError):
            continue
    diagnostics = []
    research = evidence / DIAGNOSTIC_TREE
    if research.is_dir():
        for entry in sorted(research.rglob("*")):
            if len(diagnostics) >= DISCOVERY_LIMIT:
                break
            relative = entry.relative_to(evidence)
            if entry.name in ("input", "reference") and entry.is_dir():
                diagnostics.append({"path": str(relative), "kind": entry.name})
            elif entry.name in ("translation-inventory.json", "dispositions.json",
                                "menu-frame-conversion.json") and entry.is_file():
                diagnostics.append({"path": str(relative), "kind": "diagnostic"})
    return {
        "evidence_root": str(evidence),
        "diagnostic_root": str(diagnostic_root()),
        "workloads": workloads,
        "functions": functions,
        "rendering": rendering,
        "research": _bounded(diagnostics),
        "qualification": _bounded(requests, 10),
        "limits": {"payloads_read": False, "listing_limit": DISCOVERY_LIMIT},
    }


def legacy_gl_context(record: object) -> dict:
    keys = ("vendor", "renderer", "version")
    if (not isinstance(record, dict) or type(record.get("profile")) is not int
            or record["profile"] != 4096 or
            any(not isinstance(record.get(key), str) or not record[key].strip() or "\0" in record[key]
                for key in keys)):
        raise EvidenceError("invalid legacy GL context identity")
    return {**{key: record[key] for key in keys}, "context_profile": str(record["profile"])}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verified_file(directory: Path, relative: str, size: int,
                  sha256: str) -> bytes:
    """Read one confined relative file and verify its extent and identity.

    The one Python implementation of regular-file admission, confinement and
    resource identity verification, shared by workload loading and capture
    verification. Callers own any additional semantic checks.
    """
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise EvidenceError(f"resource {relative} has an unconfined path")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise EvidenceError(f"resource {relative} declares no byte extent")
    if not isinstance(sha256, str):
        raise EvidenceError(f"resource {relative} declares no identity")
    path = admitted_output_file(directory / candidate, directory)
    try:
        data = path.read_bytes()
    except OSError as error:
        raise EvidenceError(
            f"resource {relative} cannot be read: {error}") from error
    if len(data) != size or sha256_bytes(data) != sha256:
        raise EvidenceError(f"resource {relative} does not match its declared identity")
    return data


def workload_record(document: dict, identity: str) -> dict:
    """Resolve exactly one declared workload resource identity."""
    matches = [record for record in document["resources"]
               if record["id"] == identity]
    if len(matches) != 1:
        raise EvidenceError(
            f"expected exactly one resource {identity}, found {len(matches)}")
    return matches[0]


def workload_resource(document: dict, directory: Path, identity: str) -> bytes:
    """Read one declared workload resource, verifying confinement and identity."""
    record = workload_record(document, identity)
    return verified_file(directory, record["blob"], record["bytes"],
                         record["sha256"])


def admitted_output_file(path: Path, directory: Path) -> Path:
    """Admit a regular output file confined to its generated directory."""
    try:
        if path.is_symlink() or not path.is_file():
            raise EvidenceError(f"not a regular output file: {path}")
        resolved = path.resolve(strict=True)
        root = directory.resolve(strict=True)
    except EvidenceError:
        raise
    except OSError as error:
        raise EvidenceError(f"cannot admit output file {path}: {error}") from error
    if root not in resolved.parents:
        raise EvidenceError(f"output file escapes its directory: {path}")
    return resolved


def admit_output(path: Path | str) -> Path:
    """Validate a fresh output destination and return its absolute path.

    Rejects protected evidence trees (existing or future descendants), an
    existing non-directory, and an existing nonempty directory. Unrelated fresh
    directories and the qualification-results area are permitted.
    """
    resolved = Path(path).expanduser().resolve()
    evidence = root()
    for name in PROTECTED_TREES:
        protected = (evidence / name).resolve()
        if resolved == protected or protected in resolved.parents:
            raise EvidenceError(
                f"output {resolved} is inside protected evidence {protected}")
    if resolved.exists():
        if not resolved.is_dir():
            raise EvidenceError(f"output {resolved} is not a directory")
        if any(resolved.iterdir()):
            raise EvidenceError(f"output {resolved} is not fresh")
    return resolved


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Enumerate admitted evidence from its existing records.")
    parser.parse_args(argv)
    try:
        print(json.dumps(inventory(), indent=2, sort_keys=True))
        return 0
    except (EvidenceError, OSError, ValueError) as error:
        print(f"evidence: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
