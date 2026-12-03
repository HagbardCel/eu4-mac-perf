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


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def workload_resource(document: dict, directory: Path, identity: str) -> bytes:
    """Read one declared workload resource, verifying confinement and identity.

    The one Python implementation of this policy, shared by development tools.
    The native loader keeps its own implementation because directly constructed
    native workloads cannot depend on Python.
    """
    matches = [record for record in document["resources"]
               if record["id"] == identity]
    if len(matches) != 1:
        raise EvidenceError(
            f"expected exactly one resource {identity}, found {len(matches)}")
    record = matches[0]
    relative = Path(record["blob"])
    if relative.is_absolute() or ".." in relative.parts:
        raise EvidenceError(f"resource {identity} has an unconfined path")
    path = directory / relative
    resolved = path.resolve()
    root = directory.resolve()
    if path.is_symlink() or not resolved.is_file():
        raise EvidenceError(
            f"resource {identity} is not a regular non-symlink file")
    if resolved == root or root not in resolved.parents:
        raise EvidenceError(
            f"resource {identity} resolves outside the workload directory")
    data = resolved.read_bytes()
    if len(data) != record["bytes"] or sha256_bytes(data) != record["sha256"]:
        raise EvidenceError(
            f"resource {identity} does not match its declared identity")
    return data

def admitted_output_file(path: Path, directory: Path) -> Path:
    """Admit one regular output file confined to its generated directory.

    Candidate execution writes this directory; the trusted reader must not
    follow a terminal symlink or accept a non-regular file before reading or
    hashing it.
    """
    if path.is_symlink() or not path.is_file():
        raise EvidenceError(f"not a regular output file: {path}")
    resolved = path.resolve(strict=True)
    root = directory.resolve(strict=True)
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
