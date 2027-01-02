"""One offline assignment of the inner loop: what the agent may touch and which
recorded failures its candidate has to pass.

The controller writes assignment.json into a directory under the evidence root,
outside the agent's reach; the trusted checker writes every outcome beside it.
The agent works in a view that holds only the files listed here: the candidate's
editable bodies and the trusted declarations they compile against.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import time
from typing import NamedTuple
import uuid

from tools import evidence

# What both modes may read: the ABI and contracts the bodies compile against, and
# what is already known about the original functions.
_READABLE = ("renderer/engine/gfx_state_contract.h", "renderer/live/gl_live_sites.h",
             "renderer/live/gl_live_runtime.h", "renderer/live/gl_shadow_sites.h",
             "renderer/live/readable_range.h", "renderer/live/shadow_contract.h",
             "renderer/gl/*.h", "docs/knowledge/gfx/*/*.md", "docs/knowledge/gfx/types.md",
             "docs/knowledge/gfx/e0a-draw-abi.md", "docs/knowledge/functions/*/contract.md",
             "docs/knowledge/renderer/e0b-shader-discovery.md",
             "docs/knowledge/renderer/compressed_textures.md",
             "docs/knowledge/renderer/live-seams.md")
_G_BODIES = ("renderer/live/eu4_gl_live.cpp", "renderer/engine/gfx_*.cpp",
             "renderer/engine/gfx_*.hpp")


class Mode(NamedTuple):
    """What belongs to the candidate. The checker builds its `editable` files only."""
    editable: tuple[str, ...]
    readable: tuple[str, ...]
    hidden: tuple[str, ...] = ()


MODES = {
    # Reconstructed G bodies and the recovered engine rules they share. Metal is hidden.
    "g": Mode(_G_BODIES, _READABLE, ("renderer/engine/gfx_init_metal.*",)),
    # Metal bodies, adapter, backend, translation and the engine rules G does not
    # compile. G and every file it compiles are the reference and stay read-only.
    "m": Mode(("renderer/live/eu4_metal_live.mm", "renderer/live/metal_live_adapter.*",
               "renderer/metal/*", "renderer/adapter_metal_common.*", "renderer/workload.mm",
               "renderer/engine/gfx_init_metal.*", "renderer/engine/gfx_clear.*",
               "renderer/engine/gfx_draw.cpp"),
              (*_READABLE, *_G_BODIES, "renderer/*.h", "renderer/live/eu4_metal_live.h",
               "renderer/live/live_patch.h")),
}


class AssignmentError(RuntimeError):
    """The assignment or one of its bindings cannot be used."""


def _matching(workspace: Path, patterns: tuple[str, ...]) -> set[str]:
    return {path.relative_to(workspace).as_posix() for pattern in patterns
            for path in workspace.glob(pattern) if path.is_file() and not path.is_symlink()}


def access(workspace: Path, mode: str) -> dict[str, list[str]]:
    """The workspace-relative files one assignment may edit and only read."""
    hidden = _matching(workspace, MODES[mode].hidden)
    editable = _matching(workspace, MODES[mode].editable) - hidden
    return {"editable": sorted(editable),
            "readable": sorted(_matching(workspace, MODES[mode].readable) - editable - hidden)}


def loop_root(mode: str) -> Path:
    return evidence.root() / "loop" / mode


def scenario_identity(acquisition: Path) -> dict:
    """The recorded issue and scenario digest of one retained acquisition."""
    try:
        observation = json.loads((acquisition / "observation.json").read_text())
        issue = observation["gl_shadow"]["issue"]
        row, = [row for row in observation["artifacts"] if row["path"] == "scenario.bin"]
        return {"acquisition": str(acquisition), "scenario_sha256": row["sha256"],
                "issue": issue}
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise AssignmentError(
            f"the acquisition holds no replay scenario: {acquisition}: {error}") from None


def passed(mode: str, excluding: str | None = None) -> list[dict]:
    """Every scenario a trusted check has passed before, once per recording.

    The newest receipt of a recording reaches furthest.
    """
    found: dict[str, dict] = {}
    for path in sorted(loop_root(mode).glob("*/receipt.json")):
        try:
            active = json.loads(path.read_text())["active"]
            scenario = {key: active[key] for key in ("acquisition", "scenario_sha256", "issue")}
        except (OSError, KeyError, TypeError, ValueError) as error:
            raise AssignmentError(f"unreadable trusted receipt: {path}: {error}") from None
        if scenario["scenario_sha256"] != excluding:
            found[scenario["scenario_sha256"]] = {
                **scenario, "until": active.get("until"), "receipt": str(path)}
    return list(found.values())


def create(workspace: Path, acquisition: Path, *, mode: str, deadline: float, checks: int,
           trusted: Path, regressions: list[dict], draws: dict | None = None,
           issue: dict | None = None, until: int | None = None) -> Path:
    """Bind one failing scenario, its view and the fixed regression set.

    `draws` is how its replay drew differently from the reference. An `issue` found
    only offline replaces the recorded one, and the recording counts `until` that call.
    """
    active = {**scenario_identity(acquisition.resolve()), "until": until, "draws": draws}
    active["issue"] = issue or active["issue"]
    name = f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{uuid.uuid4().hex[:8]}"
    directory = loop_root(mode) / name
    directory.mkdir(parents=True)
    workspace = workspace.resolve()
    view = workspace / ".build/inner" / name
    files = {"editable": access(workspace, mode)["editable"],
             "readable": access(trusted, mode)["readable"]}
    for kind, root in (("editable", workspace), ("readable", trusted)):
        for relative in files[kind]:
            target = view / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / relative).read_bytes())
            if kind == "readable":
                target.chmod(0o444)
    write(directory / "assignment.json", {
        "format": 1, "mode": mode, "candidate": str(workspace), "view": str(view),
        "head": git(workspace, "rev-parse", "HEAD").strip(),
        "deadline": deadline, "checks": checks, "active": active,
        "regressions": regressions, **files})
    return directory / "assignment.json"


def load(path: Path) -> dict:
    try:
        document = json.loads(path.read_text())
        if document["format"] != 1 or document["mode"] not in MODES:
            raise AssignmentError(f"unsupported assignment: {path}")
        document["directory"] = str(path.parent)
        return document
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise AssignmentError(f"the assignment is unreadable: {path}: {error}") from None


def write(path: Path, document: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    temporary.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def uncommitted(checkout: Path) -> str:
    """What a correction's commit would mix up or lose: tracked changes, and new
    files among the renderer's."""
    return (git(checkout, "status", "--porcelain", "--untracked-files=no")
            + git(checkout, "status", "--porcelain", "--", "renderer")).strip()


def git(workspace: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["/usr/bin/git", "-C", str(workspace), "-c", "core.hooksPath=/dev/null",
         "-c", "core.fsmonitor=false", *arguments], capture_output=True, text=True, timeout=30)
    if completed.returncode != 0:
        raise AssignmentError(f"git {arguments[0]} failed: {completed.stderr.strip()}")
    return completed.stdout
