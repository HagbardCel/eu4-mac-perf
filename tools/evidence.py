"""Evidence root, hashing and output admission.

The evidence root is external and is selected by EU4_EVIDENCE_ROOT (default
~/eu4-science). This module is the one owner of that resolution, of the file
hashing used for evidence identities, and of the output-directory policy shared
by replay and qualification.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

DEFAULT_ROOT = Path.home() / "eu4-science"
PROTECTED_TREES = ("workloads", "import", "original")


class EvidenceError(RuntimeError):
    """Requested evidence or output location is not admissible."""


def root() -> Path:
    """The one canonical resolution of the external evidence root."""
    return Path(os.environ.get("EU4_EVIDENCE_ROOT", DEFAULT_ROOT)).expanduser().resolve()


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
