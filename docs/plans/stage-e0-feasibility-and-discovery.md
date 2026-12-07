# Stage E.0 — Decoupled Feasibility and Discovery

**Status:** Proposed stage plan; requires operator approval before execution (and bounded live-session authorization under `AGENTS.md` §12 for any original-EU4 observation run).  
**Base:** `origin/redevelopment` at `dd523c37`.

---

## 1. Objective and Decoupled Tracks

Stage E.0 is split into **three independent discovery tracks** so that no unrelated investigation blocks Stage E.1:

| Track | Question Answered | Blocks |
| --- | --- | --- |
| **E.0a (E.1 prerequisite)** | Select one already-admitted authentic draw (starting from `offscreen-isolated-capture`, caller `0xed7ba9`, `glDrawArrays(5, 0, 4)`, 864×558 RGBA8 texture 447) and verify every state/ABI dependency of `_GfxDraw` (`0x15ea789`) against `Eu4DrawOperation` and `metal_prepare_incremental`. | **Stage E.1** |
| **E.0b (parallel)** | Observe original `BuildGLSL` shader creation and draw-time texture-origin bindings in a bounded startup/menu scope; measure coverage against admitted translated artifacts (`tools/shader_translate.py`). | **Stage E.3** |
| **E.0c (parallel)** | Verify which host profiling primitives (`sample`, `xctrace`, `MTLCommandBuffer.GPUStartTime`/`GPUEndTime`, `mach_absolute_time()`) yield usable signal on an x86-64 process under Rosetta. | **Step 2** |

E.1 begins as soon as **E.0a** completes from existing retained evidence—it does **not** wait for new original-EU4 capture runs (E.0b) or profiler checks (E.0c).

---

## 2. Two-Tier Shader Identity (Critical for E.0b and E.3)

In `tools/shader_translate.py` (`_program_interface`), the executable interface and `flip_v` sampler orientation are derived from **draw-time** texture bindings (whether each sampled unit binds a render-target-backed texture or an uploaded texture). The translator explicitly refuses a sampler whose texture origin switches within a program's observed scope.

At `_GfxLinkShader` time, future draw-time texture bindings are not yet known. Therefore, shader preparation must separate two distinct identities:

| Identity | Established When | Key Components | Purpose |
| --- | --- | --- | --- |
| **Linked engine shader identity** | Shader creation / `_GfxLinkShader` | `(vertex_sha256, fragment_sha256, linked_active_attributes, linked_active_uniforms, linked_active_samplers)` | Identifies the original EU4 shader object without assuming texture origins. |
| **Executable translated variant identity** | Lazily at **first draw use** (when bound textures and `flip_v` origins are known) | Linked engine shader identity + `flip_v_units` + canonicalized translator options/version + toolchain provenance | Selects the admitted `Eu4MetalProgram` artifact. |

**Four distinct artifact states (never conflated):**
1. *Offline translation succeeded* (`tools/shader_translate.py` emitted MSL).
2. *Structural admission passed* (`Eu4MetalProgram` admitted by `renderer/metal/backend.mm`).
3. *Native executable interface verified* (compiled and linked against real Metal device).
4. *Rendering behavior independently qualified* (verified through `validation/qualify.py`).

### Preparation Strategy Selected After E.0b Measurement
- **Small known set with matching admitted interfaces:** Load offline-prepared artifacts lazily at first draw use.
- **Finite missing variants:** Extend the offline corpus via `tools/shader_translate.py`, preserving all translator refusals.
- **Unseen variant in early bounded live run:** Record its linked + draw-time identity and fail-stop; prepare offline and rerun.
- **Truly unbounded dynamic variants:** Submit a separate operator proposal comparing on-demand external preparation vs. an embedded `glslang`/`spirv-cross` dependency on correctness, latency, and LOC.

---

## 3. Tooling Discipline (No Permanent Research Schemas)

Stage E.0 introduces **zero permanent Python dataclasses, schemas, or CLI subcommands** (`ObservedShaderProgram`, `ShaderCoverageResult`, and `ProfilerProbeResult` are deliberately omitted).

- **E.0a** uses existing `docs/knowledge/gfx/*`, `renderer/workload.h`, and retained `offscreen-isolated-capture` / `sprite` evidence.
- **E.0b** uses existing acquisition outputs and `tools/shader_translate.py` directly (with at most a disposable one-off inspection script if needed, not committed to `tools/`).
- **E.0c** runs existing OS commands (`sample`, `xcrun xctrace`) against an authorized x86-64 process under Rosetta and records actual signal, permission errors, and overhead in Markdown. Executable presence is never reported as verified signal.

---

## 4. Deliverables, LOC Accounting, and Verification

| Deliverable | Path | Verification Criterion |
| --- | --- | --- |
| E.0a draw & ABI note | `docs/knowledge/gfx/e0a-draw-abi.md` | Maps every required `Eu4DrawOperation` field for the selected E.1 draw to its exact source (master context, engine metadata, shader interface, or explicit synthetic fixture). |
| E.0b shader discovery note | `docs/knowledge/renderer/e0b-shader-discovery.md` | Counts unique linked shaders vs. draw-time `flip_v` variants, cache hits, and exact translator refusals in the bounded startup/menu scope. |
| E.0c profiler note | `docs/knowledge/renderer/e0c-profiler-availability.md` | Reports verified x86-64 Rosetta signal vs. exact OS/permission failures on the current host. |

**LOC & retirement accounting (`AGENTS.md` §8):**
- **Added:** `0` production, enabling, or test LOC (knowledge-base Markdown only).
- **Removed:** `0` LOC.
- **Net:** `0` LOC.
- **Reused:** `tools/shader_translate.py`, `docs/knowledge/gfx/*`, retained `offscreen-isolated-capture` evidence, existing BetterDisplay isolation.
- **Deployment closure impact:** `0` LOC.

---

## 5. Compact 5-Field Work Order (E.0a — Immediate E.1 Unblocker)

```text
Base and objective:
  origin/redevelopment at dd523c37. Produce docs/knowledge/gfx/e0a-draw-abi.md
  selecting one admitted authentic draw for E.1 and mapping every required
  Eu4DrawOperation field to its verified source or explicit synthetic gap.
Scope and owner:
  Read-only inspection of docs/knowledge/gfx/*, renderer/workload.h,
  renderer/metal/backend.mm, and retained offscreen-isolated-capture / sprite
  workloads. No code changes, no live launch required for E.0a.
Evidence and resources:
  Existing retained evidence and static dossiers only. LOC envelope: 0 source
  LOC (docs only).
Verification:
  Cross-check every field of Eu4DrawOperation against renderer/workload.h and
  renderer/metal/backend.mm draw preparation; mark unverified fields unknown.
Stop/report:
  Report confirmed base SHA, selected draw, complete Eu4DrawOperation field
  provenance table, and exact minimal E.1 scope.
```
