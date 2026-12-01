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
