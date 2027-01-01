"""Candidate executable admission for one live experiment.

One owner for the A1 invariants applied to a mutable candidate artifact:
authorized-output confinement, an immutable per-run snapshot, the Mach-O
dependency closure, candidate source context and the retained
submitted/effective provenance record. Rendering capture and function
observation both admit through it; mode-specific request transformation and
prepared shader association handling stay with their existing owners.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import time
from functools import cache
from tempfile import mkdtemp, gettempdir

from tools import process as bounded_run
from tools.evidence import EvidenceError, admitted_output_file, root as evidence_root, sha256_bytes, sha256_file

SYSTEM_DEPENDENCIES = ("/System/Library/", "/usr/lib/", "/Library/Apple/")
SITE_SELECTOR = re.compile(r"[A-Za-z0-9_.-]{1,64}")
GIT_HEAD = re.compile(r"[0-9a-f]{40}")
GIT_OPTIONS = ("-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
               "-c", "commit.gpgSign=false")


def _gl_site_header() -> str:
    return (Path(__file__).resolve().parents[1] / "renderer/live/gl_live_sites.h").read_text()


def _gl_rows(text: str, macro: str) -> list[list[str]]:
    match = re.search(rf"#define\s+{macro}\(X\)(.*?)(?=\n#|\Z)", text, re.S)
    if not match:
        raise InspectionError(f"the authoritative {macro} rows are missing")
    body = match.group(1).replace("\\\n", " ")
    result: list[list[str]] = []
    cursor = 0
    while (start := body.find("X(", cursor)) >= 0:
        index = start + 2
        depth = 1
        arguments: list[str] = []
        current: list[str] = []
        quoted = False
        while index < len(body):
            char = body[index]
            if quoted:
                current.append(char)
                if char == "\\" and index + 1 < len(body):
                    index += 1
                    current.append(body[index])
                elif char == '"':
                    quoted = False
            elif char in '("':
                if char == '"':
                    quoted = True
                else:
                    depth += 1
                current.append(char)
            elif char == ")":
                depth -= 1
                if depth == 0:
                    arguments.append("".join(current).strip())
                    break
                current.append(char)
            elif char == "," and depth == 1:
                arguments.append("".join(current).strip())
                current = []
            else:
                current.append(char)
            index += 1
        result.append(arguments)
        cursor = index + 1
    if not result:
        raise InspectionError(f"the authoritative {macro} rows are empty")
    return result

def _gl_quoted(value: str) -> str:
    if len(value) < 2 or not (value.startswith('"') and value.endswith('"')):
        raise InspectionError("an authoritative GL registration symbol is malformed")
    return value[1:-1]


def _gl_boundary_spans(value: str) -> list[dict]:
    match = re.fullmatch(r"EU4_BOUNDARY_SPANS\((.*)\)", value.strip(), re.S)
    if not match:
        raise InspectionError("an authoritative boundary span list is malformed")
    body = match.group(1).strip()
    if not body:
        return []
    items = re.findall(r"EU4_BOUNDARY_(HEADER|COUNTED)\(([^)]*)\)", body)
    leftover = re.sub(r"EU4_BOUNDARY_(?:HEADER|COUNTED)\([^)]*\)", "", body)
    if not items or leftover.replace(",", " ").strip():
        raise InspectionError("an authoritative boundary span is malformed")
    spans = []
    for kind, values in items:
        try:
            args = [int(part) for part in values.split(",")]
        except ValueError as error:
            raise InspectionError("an authoritative boundary span is malformed") from error
        if kind == "HEADER" and len(args) == 2:
            spans.append({"kind": "header", "arg": args[0], "size": args[1]})
        elif kind == "COUNTED" and len(args) == 3:
            spans.append({"kind": "counted", "arg": args[0], "count_arg": args[1],
                          "stride": args[2]})
        else:
            raise InspectionError("an authoritative boundary span is malformed")
    return spans


@cache
def gl_live_registration_inventory() -> dict[str, dict]:
    """Parse the authoritative reconstructed-GL rows from gl_live_sites.h.

    The C++ table owns selectors, RVA identities, symbols and wrappers. Python
    derives its expected inventory here; the admitted binary is compared
    against these rows independently after inspection.
    """
    text = _gl_site_header()

    def rows(macro: str) -> list[list[str]]:
        return _gl_rows(text, macro)

    def argument_types(params: str) -> list[str]:
        if not (params.startswith("(") and params.endswith(")")):
            raise InspectionError("an authoritative GL registration parameter list is malformed")
        declarations = params[1:-1].strip()
        if not declarations or declarations == "void":
            return ["none"] * 6
        parts: list[str] = []
        depth = 0
        current: list[str] = []
        for char in declarations:
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            if char == "," and depth == 0:
                parts.append("".join(current).strip())
                current = []
            else:
                current.append(char)
        parts.append("".join(current).strip())
        qualifiers = {"const", "volatile", "restrict", "__restrict", "__restrict__",
                      "struct", "class", "enum", "union", "typename"}
        floats = {"float", "double", "GLfloat", "GLdouble", "GLclampf", "GLclampd"}
        unsigned = {
            "unsigned", "size_t", "uint8_t", "uint16_t", "uint32_t", "uint64_t",
            "uintptr_t", "uintmax_t", "uint_least8_t", "uint_least16_t",
            "uint_least32_t", "uint_least64_t", "uint_fast8_t", "uint_fast16_t",
            "uint_fast32_t", "uint_fast64_t", "bool", "_Bool", "GLenum",
            "GLboolean", "GLuint", "GLushort", "GLubyte", "GLbitfield",
            "GLuint64", "GLuint64EXT",
        }
        signed = {
            "signed", "short", "int", "long", "int8_t", "int16_t", "int32_t",
            "int64_t", "intptr_t", "intmax_t", "ptrdiff_t", "ssize_t",
            "int_least8_t", "int_least16_t", "int_least32_t", "int_least64_t",
            "int_fast8_t", "int_fast16_t", "int_fast32_t", "int_fast64_t",
            "GLint", "GLshort", "GLbyte", "GLsizei", "GLintptr", "GLsizeiptr",
            "GLint64", "GLint64EXT", "GLfixed", "GLclampx",
        }
        type_words = qualifiers | floats | unsigned | signed | {"void"}
        result: list[str] = []
        for part in parts:
            if not part:
                raise InspectionError("an authoritative GL registration parameter is malformed")
            tokens = re.findall(r"[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*|\*", part)
            if not tokens:
                raise InspectionError("an authoritative GL registration parameter is malformed")
            # The final declarator identifier names the parameter; it is not
            # evidence of the parameter's type.
            if tokens[-1] != "*" and tokens[-1].rsplit("::", 1)[-1] not in type_words:
                tokens.pop()
            if "*" in tokens:
                result.append("ptr")
                continue
            names = [token.rsplit("::", 1)[-1] for token in tokens
                     if token not in qualifiers]
            if any(name in floats for name in names):
                result.append("float")
            elif any(name in unsigned for name in names):
                result.append("unsigned")
            elif any(name in signed for name in names):
                result.append("signed")
            else:
                raise InspectionError(
                    "an authoritative GL registration parameter type is unsupported")
        if len(result) > 6:
            raise InspectionError("an authoritative GL registration has too many parameters")
        return result + ["none"] * (6 - len(result))

    live = {}
    for fields in rows("EU4_GL_LIVE_SITES"):
        if len(fields) < 12:
            raise InspectionError("an authoritative gl-live row is malformed")
        selector = fields[0]
        if selector in live:
            raise InspectionError("the authoritative gl-live rows repeat a selector")
        live[selector] = {
            "entry": int(fields[2], 16), "hook": int(fields[3], 16),
            "symbol": _gl_quoted(fields[4]), "live_wrapper": fields[8],
            "shadow_wrapper": fields[9], "arguments": argument_types(fields[10]),
        }
    boundaries = {}
    for macro, columns, kind in (("EU4_GL_OPTIONAL_SITES", 12, "missing"),
                                 ("EU4_GL_SHADOW_UNCERTAIN_SITES", 7, "uncertain")):
        for fields in rows(macro):
            if len(fields) < columns:
                raise InspectionError("an authoritative shadow-boundary row is malformed")
            selector = fields[0]
            if selector in boundaries or selector in live:
                raise InspectionError("the authoritative shadow-boundary rows repeat a selector")
            row = {"entry": int(fields[2], 16), "hook": int(fields[3], 16),
                   "symbol": _gl_quoted(fields[4]), "kind": kind}
            if kind == "missing":
                row.update(body=fields[7], wrapper=fields[8],
                           arguments=argument_types(fields[9]),
                           spans=_gl_boundary_spans(fields[11]))
            else:
                row.update(wrapper=fields[6], arguments=["none"] * 6, spans=[])
            boundaries[selector] = row
    return {"live": live, "boundaries": boundaries}


@cache
def gl_shadow_ownership_rules() -> dict:
    """Read the startup ranges and parent-owned delegation routes from the binding."""
    text = _gl_site_header()
    def body(macro: str) -> str:
        match = re.search(rf"#define\s+{macro}\(X\)(.*?)(?=\n#|\Z)", text, re.S)
        if not match:
            raise InspectionError(f"the authoritative {macro} rows are missing")
        return match.group(1)
    paths = re.findall(r'X\((0x[0-9a-f]+),\s*(0x[0-9a-f]+),\s*"([^"]+)"\)',
                       body("EU4_GL_SHADOW_STARTUP_PATHS"))
    appkit = re.search(r'#define\s+EU4_GL_SHADOW_APPKIT_STARTUP\s+"([^"]+)"', text)
    children = re.findall(r'X\((\w+),\s*(\w+)\)',
                          body("EU4_GL_SHADOW_DELEGATED_CHILDREN"))
    if not paths or not appkit or not children:
        raise InspectionError("the authoritative ownership rules are incomplete")
    delegated: dict[str, set[str]] = {}
    for parent, child in children:
        delegated.setdefault(parent, set()).add(child)
    return {
        "startup_paths": tuple((int(first, 0), int(last, 0), name)
                               for first, last, name in paths),
        "appkit_startup": appkit.group(1),
        "delegated_children": {parent: frozenset(values)
                               for parent, values in delegated.items()},
    }

def gl_shadow_expected_inventory() -> dict[str, dict]:
    """Expected compiled shadow rows: live rows plus callable/uncertain boundaries."""
    inventory = gl_live_registration_inventory()
    expected = {}
    for selector, row in inventory["live"].items():
        expected[selector] = {
            "entry": row["entry"], "hook": row["hook"], "symbol": row["symbol"],
            "wrapper": row["shadow_wrapper"],
        }
    for selector, row in inventory["boundaries"].items():
        expected[selector] = {
            "entry": row["entry"], "hook": row["hook"], "symbol": row["symbol"],
            "wrapper": row["wrapper"],
        }
    return expected


class Refused(RuntimeError):
    """The candidate artifact is not admissible as the executing identity."""


class InspectionError(Refused):
    """A candidate inspection tool failed or returned malformed output."""


def inside(root: Path, path: Path) -> bool:
    return root == path or root in path.parents


def retained_root(prefix: str, workspace: Path | str) -> Path:
    """Allocate one acquisition root outside every candidate-writable location.

    The workspace authorization boundary applies to every trusted acquisition,
    original or reconstructed; it does not depend on a candidate being selected.
    """
    evidence = evidence_root().resolve()
    research = evidence / "research"
    if research.is_symlink() or not research.is_dir():
        raise Refused(f"the retained research destination is not a directory: {research}")
    research = research.resolve(strict=True)
    if evidence not in research.parents:
        raise Refused(f"the retained research destination escapes evidence: {research}")
    temporary = {Path("/tmp").resolve(), Path(gettempdir()).resolve()}
    if any(inside(root, research) or research in root.parents for root in temporary):
        raise Refused("the retained research destination is temporary storage")
    workspace = Path(workspace).resolve()
    if inside(workspace, research) or research in workspace.parents:
        raise Refused("the retained research destination is candidate-controlled")
    root = Path(mkdtemp(prefix=prefix, dir=research)).resolve()
    if research not in root.parents:
        raise Refused("the acquisition root is not inside the retained research destination")
    return root


def _git_observation(workspace: str, *arguments: str) -> str | None:
    git_bin = shutil.which("git") or "/usr/bin/git"
    path_env = os.environ.get("PATH") or "/usr/bin:/bin"
    try:
        completed = bounded_run.run(
            [git_bin, "-C", workspace, *GIT_OPTIONS, *arguments],
            timeout=10, handle_sigterm=False,
            env={"PATH": path_env, "LC_ALL": "C", "HOME": str(Path.home())})
    except (OSError, TimeoutError):
        return None
    return completed.stdout.strip() if completed.returncode == 0 else None


def source(workspace: str) -> dict:
    """Retained source context for one evolving candidate acquisition."""
    head = _git_observation(workspace, "rev-parse", "HEAD")
    status = _git_observation(workspace, "status", "--porcelain")
    return {"workspace": workspace,
            "head": head if head is not None and GIT_HEAD.fullmatch(head) else None,
            "worktree_dirty": None if status is None else bool(status),
            "build_association": "unverified"}


def build_current(path: Path) -> bool:
    """Ask the configured Ninja target whether it needs work."""
    try:
        result = bounded_run.run(["ninja", "-n", "--", path.name], cwd=path.parent, timeout=5, handle_sigterm=False)
    except (OSError, TimeoutError):
        return False
    return result.returncode == 0 and result.stdout.strip() == "ninja: no work to do."


def gl_live_environment(executable_sha256: str, site: str | None = None, *,
                        shadow: bool = False) -> dict:
    """The fixed activation environment for one admitted reconstructed-GL image."""
    if not isinstance(executable_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", executable_sha256):
        raise ValueError("the admitted executable digest is missing")
    environment = {"EU4_GL_LIVE_EXECUTABLE_SHA256": executable_sha256}
    if site is not None:
        if not isinstance(site, str) or SITE_SELECTOR.fullmatch(site) is None:
            raise ValueError("the installation site selector is malformed")
        environment["EU4_GL_LIVE_SITE"] = site
    if shadow:
        if site != "all":
            raise ValueError("shadow mode requires the complete gl-live site selection")
        environment["EU4_GL_SHADOW"] = "1"
    return environment


def gl_installation_entries(record: object, site: str | None) -> dict[str, dict]:
    """Decode bounded committed-slot identities and symbols from the admitted G module."""
    if not isinstance(record, str) or not record.endswith("\n") or len(record) >= 8192:
        raise ValueError("the G installation record is missing or malformed")
    rows = record.splitlines()
    if not 1 <= len(rows) <= 80:
        raise ValueError("the G installation slot count is invalid")
    entries = {}
    seen = set()
    for row in rows:
        match = re.fullmatch(r"([a-z0-9_]+) ([0-9a-f]{8}) (_Gfx[A-Za-z0-9]+)", row)
        if not match:
            raise ValueError("the G installation entry is malformed")
        selector, address, symbol = match.groups()
        rva = int(address, 16)
        if not rva or selector == "all" or selector in entries or rva in seen:
            raise ValueError("the G installation entries are inconsistent")
        seen.add(rva)
        entries[selector] = {"entry": rva, "symbol": symbol}
    if site != "all" and set(entries) != {site or "depth_state"}:
        raise ValueError("the G installation record disagrees with the selector")
    return entries


def gl_installation(record: object, site: str | None) -> dict[str, int]:
    """Decode bounded committed-slot identities from the admitted G module."""
    return {selector: entry["entry"]
            for selector, entry in gl_installation_entries(record, site).items()}

def _embedded_rows(library: Path, section: str, columns: int,
                   *, cancelled=None, deadline=None) -> list[list[str]] | None:
    completed = _run_inspection(
        [_tool("otool"), "-arch", "x86_64", "-s", "__TEXT", section, str(library)],
        cancelled=cancelled, deadline=deadline, label="site index")
    if completed.returncode != 0:
        raise InspectionError(_inspection_failure(completed, "site-index"))
    lines = completed.stdout.splitlines()
    marker = f"Contents of (__TEXT,{section}) section"
    try:
        start = next(i + 1 for i, line in enumerate(lines) if marker in line)
    except StopIteration:
        return None
    raw = bytearray()
    for line in lines[start:]:
        parts = line.split()
        if len(parts) < 2:
            break
        try:
            raw.extend(bytes.fromhex("".join(parts[1:])))
        except ValueError as error:
            raise InspectionError(f"the embedded {section} index is malformed") from error
    rows = []
    for row in raw.decode("utf-8", errors="ignore").replace("\x00", "").splitlines():
        parts = row.split()
        if not parts:
            continue
        if len(parts) != columns:
            raise InspectionError(f"the embedded {section} index is malformed")
        rows.append(parts)
    return rows or None


def gl_shadow_sites(library: Path, *, cancelled=None, deadline=None) -> dict[str, dict[str, object]] | None:
    """Read the compiled shadow library's selector, wrapper, entry and hook index."""
    rows = _embedded_rows(library, "__eu4_gl_shadow", 5,
                          cancelled=cancelled, deadline=deadline)
    if rows is None:
        return None
    entries = {}
    for selector, wrapper, entry_text, hook_text, symbol in rows:
        try:
            entry, hook = int(entry_text, 16), int(hook_text, 16)
        except ValueError as error:
            raise InspectionError("the embedded shadow site index is malformed") from error
        if selector in entries or entry == 0 or hook < entry:
            raise InspectionError("the embedded shadow site index is inconsistent")
        entries[selector] = {"wrapper": wrapper, "entry": entry, "hook": hook,
                             "symbol": symbol}
    return entries or None


def gl_shadow_hooks(record: object, compiled: dict[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    """Validate committed shadow hooks against the compiled site index."""
    if not isinstance(record, str) or not record.endswith("\n") or len(record) >= 8192:
        raise ValueError("the shadow hook record is missing or malformed")
    rows = record.splitlines()
    if len(rows) != len(compiled):
        raise ValueError("the shadow hook record disagrees with the compiled inventory")
    entries = {}
    for row in rows:
        match = re.fullmatch(
            r"([a-z0-9_]+) ([a-z0-9_]+) ([0-9a-f]{8}) ([0-9a-f]{8}) (_Gfx[A-Za-z0-9]+)", row)
        if not match:
            raise ValueError("a shadow hook entry is malformed")
        selector, wrapper, entry_text, hook_text, symbol = match.groups()
        if selector in entries or selector not in compiled:
            raise ValueError("the shadow hook selector disagrees with the compiled index")
        expected = compiled[selector]
        if (wrapper != expected["wrapper"] or int(entry_text, 16) != expected["entry"] or
                int(hook_text, 16) != expected["hook"] or symbol != expected["symbol"]):
            raise ValueError("a shadow hook disagrees with the compiled index")
        entries[selector] = {"wrapper": wrapper, "entry": expected["entry"],
                             "hook": expected["hook"], "symbol": symbol}
    if set(entries) != set(compiled):
        raise ValueError("the shadow hook record is incomplete")
    return entries


def gl_refusal(record: dict, site: str | None) -> int:
    entries = gl_installation(record.get("gl_installation"), site)
    refusing_site = record.get("gl_refusal")
    reason = record.get("reason")
    if (not isinstance(refusing_site, str) or refusing_site not in entries or
            not isinstance(reason, str) or not 1 <= len(reason) <= 511):
        raise ValueError("the G reconstruction refusal does not identify an installed domain")
    return entries[refusing_site]


def _tool(name: str) -> str:
    """The launcher-bound toolchain tool, avoiding the /usr/bin xcrun shim."""
    bound = os.environ.get(f"EU4_{name.upper()}")
    if isinstance(bound, str) and bound:
        return bound
    return shutil.which(name) or f"/usr/bin/{name}"


def _inspection_failure(completed, label: str) -> str:
    detail = " ".join((completed.stderr or completed.stdout or "").split())
    return (f"the candidate {label} inspection failed: {detail[:512]}"
            if detail else f"the candidate {label} inspection failed")


def _run_inspection(command: list[str], *, cancelled=None, deadline=None, label: str):
    """Run one bounded inspection command with the session cancellation and deadline."""
    timeout = 10.0 if deadline is None else min(10.0, deadline - time.monotonic())
    if timeout <= 0:
        raise InspectionError(f"the candidate {label} inspection deadline expired")
    try:
        return bounded_run.run(
            command, timeout=timeout, handle_sigterm=False, cancelled=cancelled)
    except OSError as error:
        raise InspectionError(f"the candidate {label} inspection failed: {error}") from error
    except SystemExit as error:
        if cancelled is not None and cancelled():
            raise InspectionError(f"the candidate {label} inspection was cancelled") from error
        raise


def _exported_symbols(library: Path, *, cancelled=None, deadline=None) -> set[str]:
    completed = _run_inspection(
        [_tool("nm"), "-gU", "-arch", "x86_64", str(library)],
        cancelled=cancelled, deadline=deadline, label="symbol")
    if completed.returncode != 0:
        raise InspectionError(_inspection_failure(completed, "symbol"))
    return {parts[-1] for line in completed.stdout.splitlines()
            if len(parts := line.split()) >= 2}


def verify_exported_symbols(library: Path, symbols: list[str], *, cancelled=None,
                            deadline=None) -> None:
    """Confirm all symbols are defined external exports in one inspection."""
    exported = _exported_symbols(library, cancelled=cancelled, deadline=deadline)
    missing = [name for name in symbols if f"_{name}" not in exported]
    if missing:
        raise ValueError(
            f"candidate symbols are not exported: {', '.join(missing[:4])}")


def verify_exported_symbol(library: Path, symbol: str, *, cancelled=None, deadline=None) -> None:
    """Confirm ``symbol`` is a defined external export of the admitted candidate."""
    exported = _exported_symbols(library, cancelled=cancelled, deadline=deadline)
    if f"_{symbol}" not in exported:
        raise ValueError(f"replacement symbol {symbol!r} is not exported by {library.name}")

def gl_live_sites(library: Path, *, cancelled=None, deadline=None) -> dict[str, tuple[str, int]] | None:
    """Read the embedded ``__TEXT,__eu4_gl_sites`` selector, wrapper and RVA index."""
    rows = _embedded_rows(library, "__eu4_gl_sites", 3,
                          cancelled=cancelled, deadline=deadline)
    if rows is None:
        return None
    sites = {}
    for selector, wrapper, address in rows:
        try:
            sites[selector] = (wrapper, int(address, 16))
        except ValueError as error:
            raise InspectionError("the embedded gl-live site index is malformed") from error
    exported = _exported_symbols(library, cancelled=cancelled, deadline=deadline)
    optional = {row["body"] for row in gl_live_registration_inventory()["boundaries"].values()
                if "body" in row}
    return {selector: row for selector, row in sites.items()
            if row[0] not in optional or f"_{row[0]}" in exported} or None


def verify_gl_live_site(library: Path, site: str | None, *, symbol: str | None = None,
                        rva: str | None = None, cancelled=None, deadline=None) -> None:
    """Validate the selector, installed wrapper and RVA against the embedded index."""
    if symbol is None and site in (None, "all"):
        return
    sites = gl_live_sites(library, cancelled=cancelled, deadline=deadline)
    if sites is None:
        raise ValueError(
            "the candidate GL library has no embedded site index; rebuild it to validate selectors")
    selector = "depth_state" if site is None else site
    if site != "all" and selector not in sites:
        raise ValueError(
            f"unknown gl-live site {site!r}; registered sites: {', '.join(sorted(sites))}")
    if symbol is None:
        return
    expected = None if rva is None else int(rva, 16)
    entries = list(sites.values()) if site == "all" else [sites[selector]]
    if not any(wrapper == symbol and (expected is None or address == expected)
               for wrapper, address in entries):
        raise ValueError(
            f"replacement symbol {symbol!r} does not match gl-live site "
            f"{site or 'depth_state'!r} at RVA {rva!r}")


def verify_snapshot(library: Path, *, mode: str, symbol: str | None = None,
                    site: str | None = None, rva: str | None = None,
                    cancelled=None, deadline=None) -> None:
    """Validate one digest-verified candidate snapshot before any launch."""
    if symbol is not None:
        verify_exported_symbol(library, symbol, cancelled=cancelled, deadline=deadline)
    if mode == "gl-live":
        verify_gl_live_site(library, site, symbol=symbol, rva=rva,
                            cancelled=cancelled, deadline=deadline)
    elif mode == "gl-shadow":
        live = gl_live_sites(library, cancelled=cancelled, deadline=deadline)
        shadow = gl_shadow_sites(library, cancelled=cancelled, deadline=deadline)
        if live is None or shadow is None:
            raise ValueError(
                "the candidate GL library has no complete shadow site index; "
                "rebuild it to shadow reconstructed GL")
        inventory = gl_live_registration_inventory()
        expected_live = {selector: (row["live_wrapper"], row["entry"])
                         for selector, row in inventory["live"].items()}
        expected_live.update(
            {selector: (row["body"], row["entry"])
             for selector, row in inventory["boundaries"].items()
             if "body" in row and selector in live})
        if set(live) != set(expected_live):
            raise ValueError(
                "the compiled shadow and authoritative replacement site indexes disagree")
        for selector, expected in expected_live.items():
            if live[selector] != expected:
                raise ValueError(
                    f"the shadow identity for {selector} disagrees with its authoritative registration")
        expected_shadow = gl_shadow_expected_inventory()
        if set(shadow) != set(expected_shadow):
            missing = sorted(set(expected_shadow) - set(shadow))
            extra = sorted(set(shadow) - set(expected_shadow))
            raise ValueError(
                "the compiled shadow index disagrees with the authoritative inventory: " +
                (f"missing {', '.join(missing)}" if missing else
                 f"extra {', '.join(extra)}"))
        wrappers = [str(row["wrapper"]) for row in shadow.values()]
        if len(wrappers) != len(set(wrappers)):
            raise ValueError("the shadow site index reuses a wrapper identity")
        for selector, expected in expected_shadow.items():
            row = shadow[selector]
            if any(row[key] != expected[key]
                   for key in ("entry", "hook", "symbol", "wrapper")):
                raise ValueError(
                    f"the shadow site {selector} disagrees with its authoritative registration")
        verify_exported_symbols(
            library, wrappers + ["eu4_gl_live_installed", "eu4_gl_live_shadow_installed"],
            cancelled=cancelled, deadline=deadline)

def dependency_closure(dependencies: list[str]) -> None:
    for path in dependencies:
        if path.startswith(("@rpath/", "@loader_path/", "@executable_path/")):
            raise InspectionError(f"the candidate artifact has an unadmitted executable dependency: {path}")
        if not path.startswith(SYSTEM_DEPENDENCIES):
            raise InspectionError(f"the candidate artifact has an unadmitted executable dependency: {path}")
        resolved = str(Path(path).resolve())
        if not resolved.startswith(SYSTEM_DEPENDENCIES):
            raise InspectionError(f"the candidate artifact has an unadmitted executable dependency: {path}")


def verify_dependencies(snapshot: Path, *, cancelled=None) -> None:
    """Admit the x86-64 slice's declared Mach-O dependency closure."""
    def otool(flag: str) -> list[str]:
        completed = _run_inspection(
            [_tool("otool"), "-arch", "x86_64", flag, str(snapshot)],
            cancelled=cancelled, label="dependency closure")
        if completed.returncode != 0 or not completed.stdout.strip():
            raise InspectionError(_inspection_failure(completed, "dependency closure"))
        return [line.strip() for line in completed.stdout.splitlines() if line.strip()]

    install, listing = otool("-D"), otool("-L")
    if len(install) < 2 or len(listing) < 3:
        raise InspectionError("the candidate dependency closure is malformed")
    image = listing[1].split(" (compatibility version", 1)[0].strip()
    if install[1] != image:
        raise InspectionError("the candidate install identity differs from its image")
    dependency_closure([line.split(" (compatibility version", 1)[0].strip()
                        for line in listing[2:]])


def snapshot(binding: dict, submitted: dict, submitted_bytes: bytes, root: Path,
             *, mode: str, cancelled=None) -> tuple[dict, dict]:
    """Admit one candidate output as the immutable artifact this run executes."""
    source_path, build = Path(binding["path"]), Path(binding["root"])
    workspace = Path(binding["workspace"]).resolve()
    submitted_library = submitted.get("library") if isinstance(submitted.get("library"), dict) else {}
    try:
        resolved = source_path.resolve(strict=True)
    except OSError as error:
        raise Refused(f"the candidate output is unavailable: {error}") from error
    if (resolved != source_path or source_path.is_symlink() or not source_path.is_file()
            or not inside(build.resolve(), resolved)
            or not inside(workspace, build.resolve())
            or submitted_library.get("path") != str(source_path)):
        raise Refused("the candidate output is not the authorized regular file")
    digest = sha256_file(source_path)
    if digest != submitted_library.get("sha256"):
        raise Refused("the candidate output does not match the submitted request")
    artifacts = root / "artifacts"
    artifacts.mkdir()
    target = artifacts / source_path.name
    shutil.copyfile(source_path, target)
    if sha256_file(target) != digest:
        raise Refused("the candidate snapshot does not match the submitted request")
    verify_dependencies(target, cancelled=cancelled)
    record = {"format": 1, "mode": mode, "evidence_class": "candidate",
              "submitted_request_sha256": sha256_bytes(submitted_bytes),
              "library": {"submitted_path": str(source_path),
                          "snapshot_path": str(target), "sha256": digest}}
    if binding.get("workspace"):
        record["source"] = {**source(binding["workspace"]), "build_current": build_current(source_path)}
    return {"path": str(target), "sha256": digest}, record


def finalize(record: dict, effective_bytes: bytes) -> dict:
    record["effective_request_sha256"] = sha256_bytes(effective_bytes)
    return record


def verify(root: Path, request: dict, effective_sha256: str, problems: list[str],
           *, modes: tuple[str, ...], derive
           ) -> tuple[dict, dict] | None:
    """Verify one retained submitted/effective provenance record and snapshot.

    ``derive(submitted, admission)`` is the mode owner's exact permitted
    transformation; the effective request must equal its output, so no field can
    change outside the declared derivation. Both documents are returned from the
    single admitted read.
    """
    root = Path(root)
    submitted_path = root / "submitted-request.json"
    admission_path = root / "artifact-admission.json"
    effective_library = request.get("library") if isinstance(request.get("library"), dict) else {}
    snapshot_path = Path(str(effective_library.get("path", "")))
    try:
        snapshot_marker = (root / "artifacts").resolve() in snapshot_path.resolve().parents
    except OSError:
        snapshot_marker = False
    if not submitted_path.is_file() and not admission_path.is_file():
        if snapshot_marker:
            problems.append("the candidate admission record is missing")
        return None
    try:
        submitted_bytes = admitted_output_file(submitted_path, root).read_bytes()
        admission = json.loads(admitted_output_file(admission_path, root).read_bytes())
        submitted = json.loads(submitted_bytes)
    except (EvidenceError, OSError, ValueError) as error:
        problems.append(f"the candidate admission record is unreadable: {error}")
        return None
    if not isinstance(admission, dict) or admission.get("format") != 1 or \
            admission.get("mode") not in modes or \
            admission.get("evidence_class") != "candidate" or \
            not isinstance(submitted, dict):
        problems.append("the candidate admission record is malformed")
        return None
    if admission.get("submitted_request_sha256") != sha256_bytes(submitted_bytes):
        problems.append("the submitted request does not match its admission digest")
    if admission.get("effective_request_sha256") != effective_sha256:
        problems.append("the effective request does not match its admission digest")
    library = admission.get("library") if isinstance(admission.get("library"), dict) else {}
    submitted_library = submitted.get("library") if isinstance(submitted.get("library"), dict) else {}
    if submitted_library != {"path": library.get("submitted_path"),
                             "sha256": library.get("sha256")} or \
            effective_library != {"path": library.get("snapshot_path"),
                                  "sha256": library.get("sha256")}:
        problems.append("the admitted library identities disagree with the requests")
    if submitted_library.get("sha256") != effective_library.get("sha256"):
        problems.append("the submitted and effective library digests differ")
    try:
        expected = derive(submitted, admission)
    except (KeyError, TypeError, ValueError) as error:
        problems.append(f"the submitted request is not the mode's expected shape: {error}")
        expected = None
    if expected is not None and expected != request:
        problems.append("the effective request is not the derived submitted request")
    snapshot = Path(str(library.get("snapshot_path", "")))
    try:
        snapshot_file = admitted_output_file(snapshot, root)
        snapshot_sha = sha256_file(snapshot_file)
    except (EvidenceError, OSError) as error:
        problems.append(f"the retained snapshot is inadmissible: {error}")
    else:
        if (root / "artifacts").resolve() not in snapshot_file.parents:
            problems.append("the retained snapshot is outside the acquisition artifacts")
        if snapshot_sha != library.get("sha256"):
            problems.append("the retained snapshot does not match its admitted digest")
    context = admission.get("source")
    if context is not None and (
            not isinstance(context, dict)
            or set(context) - {"build_current"} != {"workspace", "head", "worktree_dirty", "build_association"}
            or type(context.get("build_current", False)) is not bool
            or not isinstance(context["workspace"], str) or not context["workspace"]
            or context["build_association"] != "unverified"
            or (context["head"] is not None and
                (not isinstance(context["head"], str) or not GIT_HEAD.fullmatch(context["head"])))
            or (context["worktree_dirty"] is not None
                and not isinstance(context["worktree_dirty"], bool))):
        problems.append("the candidate source observation is malformed")
    return admission, submitted
