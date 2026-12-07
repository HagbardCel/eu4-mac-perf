# Stage E.0 — Feasibility, Shader Discovery, and Measurement Readiness

**Status:** Proposed stage plan; requires operator approval before execution (and explicit authorization for any live original-EU4 observation run).  
**Depends on:** Accepted `origin/redevelopment` base (`dd523c37`, post-PR `#340`).  
**Unblocks:** Stage E.1 (host-callable engine seam) and Stage E.3 (live Metal takeover).

---

## 1. Objective and Scope

Stage E.0 resolves four concrete unknowns *before* writing production engine-hook or live-adapter code, preventing speculative architecture:

1. **First E.1 draw selection:** Identify one already-admitted authentic original draw (starting from `offscreen-isolated-capture`, caller `0xed7ba9`, `glDrawArrays(5, 0, 4)`, 864×558 RGBA8 texture 447) and verify every dependency between `_GfxDraw` (`0x15ea789`) and the existing incremental backend (`metal_prepare_incremental` / `metal_incremental_execute`).
2. **Dynamic `BuildGLSL` shader discovery:** Observe how many unique shader sources and linked interfaces original EU4 creates in a bounded startup/menu scope, and measure coverage against existing admitted translated artifacts (`tools/shader_translate.py`).
3. **x86-64 ABI and trampoline feasibility:** Confirm exact register/stack layouts and patching constraints for the E.1/E.3a entry RVAs (`_GfxDraw`, `_GfxClear`, `_GfxInit`, `_GfxGetGraphicsSettings`, `_GfxShutdown`, `_GfxSet*State`) without assuming unverified decompiler signatures.
4. **Rosetta profiler availability check:** Verify which timing and profiling primitives (`sample`, Xcode/Instruments/`xctrace`, `MTLCommandBuffer.GPUStartTime`/`GPUEndTime`, `mach_absolute_time()`) produce usable signal on an x86-64 process under Rosetta on the current host.

**Explicit exclusions:** No production Metal takeover, no runtime shader compiler (`glslang`/`spirv-cross`), no new profiler framework, no changes to `renderer/metal/backend.mm` or `validation/qualify.py`.

---

## 2. Architectural Design

Stage E.0 is **read-only research plus bounded, existing-tool observation**. It introduces zero permanent production subsystems.

```mermaid
flowchart TD
  subgraph Existing["Reused Existing Infrastructure"]
    ghidra["Static contracts & dossiers\ndocs/knowledge/gfx/*"]
    ev["Admitted evidence & workloads\noffscreen-isolated-capture, sprite"]
    trans["Existing translator\ntools/shader_translate.py"]
    obs["Authorized GL-only observer\n(existing capture/interpose route)"]
  end

  subgraph E0["Stage E.0 Outputs (Docs & Ordinary JSON/Markdown)"]
    abi["1. E.1 Draw & ABI Verification Note\n(confirmed offsets, calling conventions, gaps)"]
    shd["2. Scoped BuildGLSL Census\n(unique sources, linked interfaces, cache key)"]
    prof["3. Rosetta Profiler Availability Report\n(actual signal, permissions, overhead)"]
  end

  ghidra --> abi
  ev --> abi
  obs --> shd
  trans --> shd
  obs --> prof
```

### Leverage Existing Assets (Zero Duplication)
- Reuse `docs/knowledge/gfx/types.md`, `docs/knowledge/gfx/metal-init-interface.md`, `docs/knowledge/gfx/draw/_GfxDraw.md`, and `docs/knowledge/functions/_GfxSetConstantBuffer/contract.md`.
- Reuse existing BetterDisplay background isolation and host-wide launch lease if an authorized original-EU4 observation run is approved.
- Reuse `tools/shader_translate.py` to test offline translation admissibility of any newly observed `BuildGLSL` shader sources; do not write a second shader parser.

---

## 3. Function / Tool Interfaces and Expected Outputs

Stage E.0 should avoid adding permanent C/C++ code. If small inspection helpers are needed in existing Python tooling (`tools/`), they must be thin, pure functions operating on ordinary data structures.

### 3.1 Scoped Shader Corpus Coverage Check (Python — extends `tools/` only if needed, or standalone read-only script in report)

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

@dataclass(frozen=True)
class ObservedShaderProgram:
    """One linked program observed at original GL link/use boundary."""
    vertex_sha256: str
    fragment_sha256: str
    active_attributes: tuple[tuple[str, int, int], ...]   # (name, location, components)
    active_uniforms: tuple[tuple[str, int, int, int], ...] # (name, gl_type, size, location)
    active_samplers: tuple[tuple[str, int, int], ...]      # (name, unit, gl_type)
    flip_v_units: tuple[int, ...]                          # units bound to render-target textures
    relink_count: int
    unknown_interface_fields: tuple[str, ...]              # explicit unknowns; never invented

@dataclass(frozen=True)
class ShaderCoverageResult:
    """Coverage verdict for one observed program against admitted translated artifacts."""
    program_key_sha256: str                                # hash of (vs, fs, interface, flip_v, translator_ver)
    status: Literal["admitted_hit", "translatable_offline", "refused", "interface_incomplete"]
    refusal_reason: str | None                             # exact translator refusal or missing-field note
    matched_artifact: Path | None                          # existing admitted artifact path if admitted_hit

def evaluate_shader_corpus_coverage(
    observed: list[ObservedShaderProgram],
    admitted_artifacts_dir: Path,
) -> list[ShaderCoverageResult]:
    ...
```

**Expected output and postconditions:**
- **Inputs:** A list of authentically observed `ObservedShaderProgram` entries from a bounded startup/menu scope (pinned executable, settings, display geometry, mod state, explicit end boundary) and the directory of existing admitted translated program artifacts.
- **Cache-key rule:** `program_key_sha256` binds `(vertex_sha256, fragment_sha256, active_attributes, active_uniforms, active_samplers, flip_v_units, translator_version)`. Source hash alone is **never** treated as sufficient for linked-program equivalence.
- **Return value:** One `ShaderCoverageResult` per distinct observed program:
  - `"admitted_hit"`: exact key match with an existing admitted translated artifact (`matched_artifact != None`, `refusal_reason == None`).
  - `"translatable_offline"`: no existing artifact, but `tools/shader_translate.py` translates it cleanly with zero unknowns (`refusal_reason == None`).
  - `"refused"`: translator refuses a construct (e.g., unsupported derivative/sampling/array-prefix tail); `refusal_reason` names the exact construct.
  - `"interface_incomplete"`: `unknown_interface_fields` is non-empty; refusal preserved without padding or guessing.
- **Decision gate produced:** Determines which of the four preparation mechanisms applies to E.3: (1) existing pre-warmed corpus, (2) offline corpus extension, (3) record-and-refuse unseen variant in early live runs, or (4) separate operator proposal for on-demand compilation.

### 3.2 Rosetta Profiler Availability Probe (Read-Only CLI / Python Helper)

```python
@dataclass(frozen=True)
class ProfilerProbeResult:
    tool: Literal["sample", "xctrace", "metal_gpu_timestamps", "mach_absolute_time"]
    installed: bool
    executable_path: str | None
    x86_64_rosetta_signal: Literal["verified", "permission_denied", "unsupported_translated", "not_tested"]
    notes: str

def probe_host_profilers(target_pid: int | None) -> list[ProfilerProbeResult]:
    ...
```

**Expected output and postconditions:**
- **Inputs:** Optional `target_pid` of an authorized x86-64 process under Rosetta (may be `None` for installation-only preflight, which must report `"not_tested"` rather than `"verified"`).
- **Return value:** Deterministic list of `ProfilerProbeResult` records:
  - Distinguishes `installed=True` from `x86_64_rosetta_signal="verified"` (executable presence is never reported as working signal).
  - Records exact OS/permission errors (e.g., `DTrace cannot instrument translated processes`, missing Xcode Instruments) in `notes`.
  - Leaves host configuration, SIP, and installed packages untouched.

---

## 4. Deliverables and Verification

| Deliverable | Path | Verification Criterion |
| --- | --- | --- |
| E.0 feasibility & ABI note | `docs/knowledge/gfx/e0-feasibility.md` | Confirms exact base SHA, selected E.1 draw, verified offsets/calling conventions for `_GfxDraw`, and every gap against `metal_prepare_incremental`. |
| Scoped `BuildGLSL` report | `docs/knowledge/renderer/e0-shader-discovery.md` | Counts unique sources, linked interfaces, cache hits, and refusals for the bounded startup/menu scope; states exact coverage limits. |
| Rosetta profiler report | `docs/knowledge/renderer/e0-profiler-availability.md` | Reports actual verified signal (or exact refusal/error) on the current host for x86-64 Rosetta processes. |

**Estimated LOC impact:** `0` net production C/C++/ObjC++ LOC; `0–80` optional Python helper LOC (documentation-only if existing tools suffice). Well below all `AGENTS.md` §8 growth thresholds.

---

## 5. Compact 5-Field Work Order (Ready for Execution Once Approved)

```text
Base and objective:
  origin/redevelopment at dd523c37 (confirm accepted SHA first). Produce the
  E.0 feasibility report selecting one admitted authentic draw for E.1,
  measuring BuildGLSL variant coverage for a bounded startup/menu scope, and
  verifying Rosetta profiler signal on the current host.
Scope and owner:
  Read-only static/evidence inspection (docs/knowledge/gfx/*, renderer/workload.h,
  renderer/metal/backend.h, tools/shader_translate.py) plus one bounded
  authorized GL-only observation if approved. No production renderer edits,
  no live Metal takeover, no runtime compiler, no qualification changes.
Evidence and resources:
  Retained offscreen-isolated-capture and sprite workloads; authorized
  BetterDisplay GL-only observation (separate live-launch approval required).
  LOC envelope: 0 production native LOC, <= 80 helper Python LOC.
Verification:
  Cross-check every ABI offset against existing contracts/dossiers; verify
  shader coverage through tools/shader_translate.py (including refusal cases);
  verify profiler signal on a real x86-64 process (never infer from binary
  presence alone).
Stop/report:
  Stop if selected E.1 draw requires an unverified ABI field or unsupported
  incremental capability not yet scoped; report exact blocker, base SHA,
  observed counts/hashes, and recommended E.1 scope.
```
