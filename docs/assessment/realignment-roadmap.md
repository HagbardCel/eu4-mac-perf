# Realignment Roadmap and Approved Operator Decisions

This document defines the target architecture, sequenced execution plan, and operator-approved decisions (`D1–D6`) to realign the repository (`origin/redevelopment` @ `e251536e`, **51,490** maintained LOC) with the continuous autonomous OpenGL-to-Metal migration mission in [AGENTS.md](../../AGENTS.md#1-objective).

---

## 1. Target Architecture: Scalable Autonomous Live O/G/M Loop

To scale from 2 Startup CPU setters to full playable EU4 frames without adding ~900 LOC and bespoke trusted Python comparators per function, the workbench converges onto **one closed, live, rendering-and-checkpoint three-way differential loop**:

```mermaid
flowchart TD
  subgraph Session["Bounded Autonomous DSH Session (Operator-Authorized BetterDisplay Window)"]
    Agent["Autonomous Agent (DSH /goal)"]
    Build["CMake Build\n(candidate worktree)"]
    RE["Static Ghidra RE\n(tools.research, on-demand)"]

    subgraph LiveRun["Generic Live Runner (tools/live_run.py + tools/candidate.py + eu4-window-probe)"]
      Orig["O: Authentic Original EU4\n(unpatched GL + checkpoint/present readback)"]
      RecGL["G: Reconstructed-GL Live EU4\n(engine/ + renderer/gl/ via live shim)"]
      Metal["M: Exclusive-Metal Live EU4\n(engine/ + renderer/metal/ + native GLSL->MSL)"]
    end

    Diff["Exact Comparator (tools.compare)\n• O <-> G isolates RE / ABI errors\n• G <-> M isolates Metal migration errors\n• Frontier report names next guarded _Gfx* / RVA"]
  end

  Agent -->|"1. Inspect frontier or pixel diff"| RE
  RE -->|"ABI / offsets / callees"| Agent
  Agent -->|"2. Implement/fix _Gfx* in engine/ + GL + Metal"| Build
  Build -->|"3. Run per-run snapshotted candidate dylibs under BetterDisplay"| LiveRun
  Orig & RecGL & Metal --> Diff
  Diff -->|"4a. Exact + new frontier reached -> commit checkpoint & advance"| Agent
  Diff -->|"4b. Discrepancy localized (O/G vs G/M) -> diagnose & fix"| Agent
```

### Core Design Principles

1. **One shared `_Gfx*` engine layer, two full live backends (`renderer/gl/` and `renderer/metal/`).**  
   Every replaced `_Gfx*` function translates EU4's ABI once inside `renderer/engine/` into typed operations executed by *either* `renderer/gl/backend.c` (`G`) or `renderer/metal/backend.mm` (`M`). Comparing rendered checkpoint/presentation images (and optional structured state dumps) across `O`, `G`, and `M` scales to all remaining `_Gfx*` functions with **zero** bespoke per-function Python comparators.
2. **Preserve the original binary maximally.**  
   Verify pure-CPU helpers (including `InitOpenGLConversionTables`, `_GfxCreate*State`, `_GfxDestroy*State`, `_GfxCreateSampler`) and keep every GL-free function unpatched so only genuine OpenGL/SDL-GL dependencies are replaced.
3. **In-process native shader translation (`glslang` + `SPIRV-Cross`).**  
   Translate EU4's live `BuildGLSL` output directly at `_GfxAddVertexShader` / `_GfxAddPixelShader` / `_GfxLinkShader`, populate `SShaderOpenGL` locations (`+0x1c..+0x74`) from SPIR-V reflection, and pass render-target orientation via a **16-bit runtime `flip_v_mask` uniform** — eliminating the `A5` offline shader-association blocker permanently.
4. **Generic, non-stage-hardcoded live execution.**  
   `tools/live_run.py` owns only launch safety (host lease, BetterDisplay verification, single-owner settings backup/restore, window-placement isolation, timeout/reaping, candidate snapshotting via `tools/candidate.py`, and returning the generic frontier/checkpoint report + BGRA output). It contains **zero** hardcoded stage oracles (`_GfxClear` defaults, historical blue-clear digests, `GetDefault*` hex bytes, or per-function byte comparators), allowing the autonomous agent to advance across consecutive `_Gfx*` frontiers without requiring trusted-tool PRs per function.
5. **Self-contained BetterDisplay & lease ownership.**  
   Inline the minimal display-check, flock lease, and windowed-settings helpers (~100 LOC) directly into `tools/live_run.py`, eliminating the `AGENTS.md §5` runtime dependency on an external checkout of historical commit `23e8b99c`.
6. **Lean CMake-backed qualification anchored on authentic EU4.**  
   Drop Seatbelt theater (`worker.py`), C-source self-hashing (`TYPED_FIXTURE_SOURCES`), raw `clang++` recipe duplication, brittle `"macos_build": "26A434"` / `"Apple M5 Max"` pins, and 4×4 synthetic toys from mandatory qualification; qualify authentic EU4 checkpoints and live three-way differential milestones instead.

---

## 2. Sequenced Realignment Plan

### Phase 0 — Hygiene, Dead Code Removal & Documentation Reconciliation
- **Delete verified dead code:** Remove unused symbols/branches in `tools/shader_translate.py:79,333-337,480-507`, `tools/trace.py:13,19,25`, `tools/capture/gl_observation.c:59,548,1227`, `tools/workload_view.py:271,275`, `renderer/adapter_io.h:36-39`, and unused `adapter->depth_state` (`renderer/metal/internal.h:16-18`).
- **Workspace cleanup (primary checkout hygiene):** Delete `./-l` and untracked `tests/border_loop_*` / `tests/re_fixtures/`; archive or move `.local/` (134 GB) and legacy `23e8b99c` dirs (`results/`, `analysis/`, `artifacts/`, `fixtures/`, `oracle/`, `campaigns/`, hidden `__pycache__` dirs) outside the checkout; run `git worktree prune` (76 dead worktrees), clean stale `.local/worktrees/` (68 detached checkouts), and prune the 326 merged local branches.
- **Documentation reconciliation:** Delete tracked 2,707-line `docs/knowledge/functions/_GfxSetConstantBuffer/pilot/observations-2026-10-18.json` (retained externally in `$EU4_EVIDENCE_ROOT/original/`), fix all 15+ contradictions across `README.md`, `status.md`, `budget.md`, `workload.md`, `evidence.md`, and `knowledge/renderer/*`, fix broken relative links, and compact `docs/status.md` (`2,066` lines) / `docs/budget.md` (`1,240` lines).

### Phase 1 — Generic Live Runner & Removal of Legacy `23e8b99c` Dependency (`D1`, `D6`)
- **Consolidate `tools/live_session.py` + `tools/original_process.py` (Popen path) + `tools/capture.py` (live Metal path) into lean `tools/live_run.py` (~350 LOC):**
  - Inline ~100 LOC of BetterDisplay check, flock lease, and single-owner `settings.txt` backup/restore helpers, removing `sys.path.insert(0, binding["procedure"])` (`tools/live_session.py:48`) and `--live-display-procedure` pinned to `23e8b99c` (`dsh/run.py:331`).
  - Evict the ~400 LOC of hardcoded E.3/A4.1b stage oracles (`ADMITTED_METAL_BOUNDARIES`, `_DEFAULT_DESCRIPTORS`, `_checkpoint_evidence`, hardcoded blue-clear digest exceptions) from process supervision so the agent can advance past `_GfxSetPrimitiveType` → `_GfxDraw` → `_GfxPresent` without human PRs to `tools/` or `validation/`.
  - Reuse `tools/candidate.py` to snapshot and run candidate-built `libeu4-metal-live.dylib` and `libeu4-gl-live.dylib` alongside unpatched `original-gl` checkpoint/frame readback inside one bounded DSH session.

### Phase 2 — Native In-Process Shader Translation (`D2`)
- **Implement `renderer/shader_translate.{h,cpp}` (~400–600 LOC)** linking `glslang` + `SPIRV-Cross` (statically linked so `tools/candidate.py:verify_dependencies` stays clean, or explicitly admitted in `candidate.py`):
  - Normalize EU4's live `BuildGLSL` GLSL 1.20 output (`UNIFORM0..5`, `tex0..15`, `vertextex0`, `dFdy` sign, clip-space depth) using vertex layout records from `_GfxAddVertexLayout`.
  - Compile to SPIR-V and reflect active uniforms, attributes, and samplers via `spirv_cross::CompilerMSL` to populate `SShaderOpenGL` (`+0x1c..+0x74`) directly at `_GfxLinkShader`.
  - Apply a **16-bit runtime `flip_v_mask` uniform** so every linked EU4 shader compiles to one Metal shader pair regardless of whether bound textures are uploaded or render-target-backed.
  - Retire offline `tools/shader_translate.py` (1,303 LOC), `renderer/adapter_metal_common.mm`'s offline prepared-association loader (403 LOC), and the 310-LOC reflection auditor in `renderer/metal/backend.mm` once both live EU4 and offline replay use the native translator.

### Phase 3 — Live Shared-Engine O/G/M Rendering Differential & Metal Hygiene (`D3`)
- **Unify `renderer/engine/` and upgrade `renderer/gl/backend.c` for live differential execution:**
  - Move the 12 inline `_Gfx*` wrappers out of `eu4_metal_live.mm` / `metal_live_adapter.mm` into `renderer/engine/`.
  - Split the 1,069-LOC JSON file loader out of `renderer/workload.mm` so live dylibs link only lightweight runtime validation.
  - Verify whether `InitOpenGLConversionTables` is pure CPU; if so, call it in `_GfxInit` and retain original `_GfxCreate*State`, `_GfxDestroy*State` (removing `kCreatedStateCap = 32`), and `_GfxCreateSampler`.
  - Upgrade `renderer/gl/backend.c` to support empty seeds, dynamic targets/programs, and incremental clears, and link it into `libeu4-gl-live.dylib` so `O ↔ G ↔ M` compares rendered checkpoint and presentation frames across all replaced `_Gfx*` functions.
- **Fix latent `renderer/metal/backend.mm` scalability bottlenecks before full-frame bring-up:**
  - Unify ordered and incremental execution; add `std::unordered_map` caches for samplers, depth-stencil states, PSOs, and handle registries; coalesce sequential draws into open render encoders and combine color+depth+stencil clears into one render pass.

### Phase 4 — Lean Consolidation & Re-Anchored Qualification (`D4`, `D5`)
- **Retire low-ROI & non-scaling subsystems:**
  - Ghidra P-code emulation (`EmulateFunction.java`, `emulate.py`, `research.py` emulate half).
  - Per-function LLDB trace & bespoke Python comparator stack (`tools/trace.py`, `function_trace.py`, `function_differential.py`, `validation/function_{compare.py,host.cpp}`, `validation/trace_*.cpp`, `renderer/engine/{function_*,gfx_set_constant_buffer.*,gfx_force_wireframe.*}`, and their ~2,230 test LOC).
  - Offline GL-level workload scraper (`libeu4-gl-capture`, `gl_interpose.mm`, GL capture/staging paths in `capture.py`, `test_capture.py`).
  - Hardcoded `kSpriteProgram` / `shaders.metal` fork and offline `workload_view.py` inspector / v1 shims.
- **Simplify independent qualification (`validation/qualify.py`, `2,212 → ~650` LOC):**
  - Retire `validation/worker.py` Seatbelt theater and `otool -L` closure builder; invoke `CMakeLists.txt` directly; drop `TYPED_FIXTURE_SOURCES` self-hashing, `_extract_c_shader`, `ORDERED_CONTINUITY`, duplicate `offscreen*`/4×4 synthetic toys, and `"macos_build": "26A434"` / `"Apple M5 Max"` pins.
  - Evict 999 LOC of embedded synthetic C++ unit tests from `validation/host.mm` / `lifecycle_fixture.h`, move `validation/live_host.mm` (1,728 LOC) into `tests/`, collapse the 7+ native binaries down to 1–2, and anchor mandatory qualification on authentic EU4 live O/G/M checkpoints and frames.
- **Target post-Phase 4 footprint:** **~21,900–26,500 maintained LOC** (down from `51,490` LOC, back below the `29,500` LOC architectural target).

### Phase 5 — Autonomous Frontier Advance & Step 2 Metal Optimization
- Run continuous bounded DSH sessions advancing EU4 from `_GfxSetPrimitiveType` → first loading-screen `_GfxDraw` → `_GfxPresent` → multi-frame main menu → representative map scene, resolving each new guarded `_Gfx*` function (`_GfxDrawIndexed`, `_GfxSetTextures`, `_GfxInitializeRenderTargetTexture`, `_GfxResolve`, `_GfxUpdateVertexBuffer`, etc.) through **Ghidra RE → `renderer/engine/` + `G` + `M` → exact live O/G/M diff → commit**.
- Begin measurement-driven Step 2 A/B/A Metal optimization only after full playable scenes render `Exact` (`0` mismatched pixels) on exclusive Metal.

---

## 3. Approved Operator Decisions (2026-12-12)

Operator approval for **D1–D6** was granted on **2026-12-12** to govern the realignment phases above (reconciled against `origin/redevelopment` @ `e251536e`):

| # | Approved Decision | Status on `origin/redevelopment` (`e251536e`) & Approved Action |
| --- | --- | --- |
| **D1** | **Enable frictionless autonomous candidate live execution in DSH** (retaining immutable operator-pinned original EU4 exe, placement/isolation dylibs, `eu4-window-probe`, host lease, and BetterDisplay isolation) | **Approved (2026-12-12).** A1 (`tools/candidate.py`, `dsh/run.py --live-candidate-{metal,gl}`) already implemented candidate dylib snapshotting; remaining D1 scope removes ~400 LOC of hardcoded stage/byte/clear oracles from `tools/original_process.py` and per-function Python comparators from `validation/function_compare.py` so the agent can advance autonomously across `_Gfx*` frontiers without trusted-tool PRs per function. |
| **D2** | **Add native C++ `glslang` + `SPIRV-Cross` library linkage to `CMakeLists.txt`** (`AGENTS.md §8` new runtime dependency) with a 16-bit runtime `flip_v_mask` uniform | **Approved (2026-12-12).** Resolves the open `A5` unattended-shader blocker permanently, replaces offline `tools/shader_translate.py` (1,303 LOC) and `adapter_metal_common.mm` association loading (403 LOC), and links statically (or admits pinned libs in `tools/candidate.py:verify_dependencies`). |
| **D3** | **Mandate live three-way differential (`O ↔ G ↔ M`) over one shared `renderer/engine/` layer feeding both `renderer/gl/` and `renderer/metal/`** | **Approved (2026-12-12).** Replaces the non-scaling 1-site CPU-only `eu4_gl_live.cpp` + per-function LLDB comparator pattern (~900 LOC/function) with full live rendering & checkpoint O/G/M differential, while preserving pure-CPU original functions unmodified wherever verified. |
| **D4** | **Retire low-ROI offline/emulation/per-function-trace/capture subsystems** (Ghidra P-code emulation, per-function LLDB trace & bespoke CPU function-differential harness, `libeu4-gl-capture` offline GL scraper, `workload_view.py` static inspector & v1 shims) | **Approved (2026-12-12)** for phased retirement in Phase 4 once Phases 1–3 establish live replacement coverage. Reclaims **~12,000+ LOC** of production + test code. |
| **D5** | **Simplify independent qualification (`validation/qualify.py`) & collapse duplicate native hosts**: retire Seatbelt theater (`worker.py`), drop `TYPED_FIXTURE_SOURCES` self-hashing & 4×4 synthetic toys from mandatory cases, drop hardcoded `macos_build: "26A434"` / `"Apple M5 Max"` pins, build via `CMakeLists.txt`, collapse 7+ native binaries to 1–2, and qualify live O/G/M milestones | **Approved (2026-12-12)** (accompanied by corresponding `AGENTS.md §10` and approved validator-commit update in Phase 4). Reclaims **~6,000+ LOC** across `validation/` and `tests/`. |
| **D6** | **Inline minimal BetterDisplay verification, host lease & single-owner `settings.txt` helpers (~100 LOC)** into `tools/live_run.py` and retire the runtime dependency on external legacy checkout `23e8b99c` | **Approved (2026-12-12).** Eliminates the `AGENTS.md §5` legacy-checkout violation (`tools/live_session.py:48`, `dsh/run.py:331`) and removes nested duplicate settings restoration. |
