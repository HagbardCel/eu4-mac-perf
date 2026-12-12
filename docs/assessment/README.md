# Project Assessment: Alignment, Leanness, and Autonomous Migration Readiness

**Assessment date:** 2026-12-12  
**Evaluated revision:** `origin/redevelopment` @ `e251536e` (PR #361; **51,490** maintained source LOC + **20,649** documentation lines across 149 files)  
**Operator approval status:** Realignment decisions **D1–D6 approved on 2026-12-12** (see [Realignment Roadmap & Approved Operator Decisions](realignment-roadmap.md#3-approved-operator-decisions-2026-12-12)).

**Assessment documents:**
1. **Executive Summary (this file)** — Clause-by-clause verdict against the intended scope, exact codebase census, and the 7 structural deviations.
2. [Architecture, Scientific Method & Autonomy Gaps](architecture-and-scope-gaps.md) — Empirical audit of live vs. offline code, the non-scaling per-function LLDB/comparator trap, the shader autonomy deadlock (`A5`), qualification theater, and live Metal performance bottlenecks.
3. [Component Utility, Merge & Removal Audit](component-audit-and-consolidation.md) — Subsystem-by-subsystem disposition of all 51,490 LOC, concrete merge/removal candidates, and a lean target budget (~22–26.5k LOC).
4. [Realignment Roadmap & Approved Operator Decisions](realignment-roadmap.md) — Sequenced plan to re-tune the repository for genuine autonomous live OpenGL-to-Metal migration, with approved operator decisions `D1–D6`.

---

## 1. Executive Verdict

The project has established strong foundations: a 92-function `_Gfx*` static inventory, verified BetterDisplay background isolation, an exact pixel comparator, a working Metal backend for isolated workloads, transactional x86-64 live patching through the loading-screen `_GfxClear` and `_GfxSetVertexBuffers` (reaching `_GfxSetPrimitiveType`), candidate dylib snapshotting (`tools/candidate.py`), and an initial function-level O/G/M proof of concept (PRs #355–#360). PR #361 (`AGENTS.md`) also rightly re-centered project policy on continuous autonomous Metal migration.

**However, the codebase itself has deviated sharply from the intended scope and is growing at an unsustainable rate:**

- **It is 74.5% over budget and accelerating:** Maintained source stands at **51,490 LOC** against the **29,500 LOC** architectural target (`+21,990` LOC), having added **+6,685 LOC in just 11 PRs** (`44,805 → 51,490` across PRs #351–#361) while advancing live EU4 by only two functions past startup (still **0 live draws executed, 0 frames presented**).
- **It is heavily inverted:** **74.1%** of maintained code (`38,162` of `51,490` LOC) is tests, qualification governance, offline capture/workload serialization, LLDB/Ghidra research, shared orchestration, and agent plumbing. Actual EU4 engine reconstruction (`renderer/engine/`) is only **3.5%** (`1,785` LOC).
- **The current O/G/M differential architecture cannot scale to EU4:** Rather than driving `renderer/gl/backend.c` (1,917 LOC, still **0% linked into live**) alongside `renderer/metal/backend.mm` at the rendering/checkpoint seam, A2a/A3a/A4.2 built a one-function-at-a-time LLDB register-scraping pipeline (`renderer/live/eu4_gl_live.cpp` installs at most **one** site via `EU4_GL_LIVE_SITE` with *"no renderer linked"*) backed by bespoke Python byte-offset comparators in `validation/function_compare.py` (905 LOC). Reconstructing a single 125-instruction pointer setter (`_GfxSetVertexBuffers`, narrowed to null-shader only) cost **+907 LOC, 15 commits, 3 review rounds, and 6 qualification receipts**. Extrapolated across ~35–40 remaining `replace-metal` functions, this pattern drives the codebase past **85,000+ LOC** — and **blocks autonomy**, because `dsh/plugin/session.js:18-20` forbids the agent from editing `validation/` or `tools/` where each new function's comparator and oracle live.
- **Unattended live shader advancement remains explicitly blocked:** `tools/shader_translate.py` (1,303 LOC) is still an offline Python regex/CLI pipeline requiring captured GL draw reflection. As [docs/plans/autonomous-reconstruction-handover.md](../plans/autonomous-reconstruction-handover.md#L376) concedes, the retired association builder *"blocks unattended progress through arbitrary shader-dependent Metal paths."*
- **Massive legacy offline & governance debt remains untouched:** `validation/qualify.py` (2,212 LOC) qualifies **0%** of live Metal/GL code (`E.3`/`A1`–`A4.2`), still executes deprecated `sandbox-exec` Seatbelt theater (`worker.py`), self-hashes sibling files (`TYPED_FIXTURE_SOURCES`), duplicates `CMakeLists.txt`, pins `"macos_build": "26A434"` and `"Apple M5 Max"`, and runs 7 synthetic 4×4 toys + 5 duplicates of one single draw (`0xed7ba9`). Meanwhile `tools/live_session.py:48` still imports `automation.{gfx_display, launch_lease}` from an external legacy checkout pinned at `23e8b99c`, violating `AGENTS.md §5`.

---

## 2. Scorecard Against the Intended Scope

| Intended Scope Clause | Current Reality on `origin/redevelopment` (`e251536e`) | Alignment |
| --- | --- | :---: |
| **"fully autonomous migration of EU4 from OpenGL to Metal"** | A1 (`tools/candidate.py`, `dsh/run.py --live-candidate-{metal,gl}`) unlocked candidate dylib execution in DSH, and one bounded O/G/M cycle ran. However, unattended progression stalls on **(a)** every new shader (`A5` offline association gap) and **(b)** every new `_Gfx*` function requiring human-reviewed Python comparators/oracles in `validation/function_compare.py`, `tools/trace.py`, and `tools/original_process.py` (which `session.js` forbids the agent from committing). | **Partial / Blocked** |
| **"preserving the original graphics engine wherever possible and replacing only incompatible OpenGL dependencies"** | Good static inventory (`37 retain-original`, `51 replace-metal`), and `_GfxCreateTexture`, `_GfxSetConstantBuffer`, `_GfxUpdateConstantBuffer` are properly retained. However, `eu4_metal_live.mm` still patches GL-free `retain-original` destructors (`_GfxDestroy*State`, 8-insn `operator delete`) with a 32-slot cap (`kCreatedStateCap = 32`), and reimplements GL-free CPU state/sampler builders without testing whether retaining `InitOpenGLConversionTables` lets original code run unchanged. | **Partial** |
| **"Faithful OpenGL reverse engineering and reconstruction are mandatory for every replaced function, enabling differential testing to isolate reconstruction errors from Metal migration errors"** | **23 of 25** Metal-replaced `_Gfx*` entries in `eu4_metal_live.mm` still have **no** live reconstructed-GL counterpart. `renderer/live/eu4_gl_live.cpp` (145 LOC) links no renderer and runs only **one** function at a time (`_GfxCreateDepthStencilState` or null-shader `_GfxSetVertexBuffers`). `renderer/gl/backend.c` (1,917 LOC) remains 100% offline-only and cannot serve as a live GL differential backend. | **Major Deviation** |
| **"The autonomous agent continuously executes authentic EU4, identifies unsupported operations and rendering discrepancies, investigates their root causes, implements the necessary corrections, validates equivalence and advances execution"** | Live EU4 has advanced only to `_GfxSetPrimitiveType` (`0x15ea76f`) after one loading-screen clear (`0` live draws, `0` frames). Each micro-step currently costs 350–900 LOC and 3–6 human review rounds (A4.1b clear fix: +353 LOC; A4.2 `_GfxSetVertexBuffers`: +907 LOC, 15 commits). | **Stalled by Overhead** |
| **"All scientific investigation, implementation, live experimentation and validation are performed autonomously within the available resource budget"** | Budget exceeded by **+21,990 LOC (+74.5%)** (`51,490` vs `29,500`), with every major stage requiring repeated one-time budget exceptions (`+2,208` A2a, `+400` A3a, `+353` A4.1b, `+907` A4.2). | **Major Deviation** |
| **"prioritizes correctness, simplicity, maximum reuse and minimal maintained code, extending the scientific infrastructure only when demonstrated limitations require it"** | **51,490 LOC** across **7+ native test/validation binaries** (`CMakeLists.txt`), fused ordered+incremental dual backends, 2,212-LOC qualification runner + Seatbelt theater (`worker.py`), 4,200+ LOC offline GL-level workload scraper (`libeu4-gl-capture`), 765-LOC Ghidra P-code emulator (2 `retain-original` setters), 2,066-line self-contradicting `docs/status.md`, 2,707-line tracked legacy JSON payload, and ~137 GB of untracked workspace clutter. | **Major Deviation** |

---

## 3. Quantitative Codebase Snapshot (`origin/redevelopment` @ `e251536e`)

Measured verbatim with the repository's census rules (`docs/budget.md`) at `e251536e`, alongside the 11-PR drift from `feat/stage-e3` (`4b50654a`):

| Responsibility | `feat/stage-e3` | `redevelopment` HEAD | 11-PR Delta | Share | Role in Autonomous Live Migration |
| --- | ---: | ---: | ---: | ---: | --- |
| `tests/` + `dsh/plugin/tests/` | 11,667 | **13,922** | +2,255 | 27.0% | <1% touches authentic EU4; dominated by synthetic 4×4 & mocked JSON/trace tests |
| `qualification` (`validation/`) | 5,381 | **6,591** | +1,210 | 12.8% | `qualify.py` (2,212) covers 0% of live; `live_host.mm` (1,728) misplaced; `function_compare.py` (905) per-fn bloat |
| `acquisition` (`tools/capture*`, `adapter*`, `replay.py`) | 5,808 | **6,232** | +424 | 12.1% | ~85% offline GL-level workload scraping/replay; `adapter_metal_common` (403) loads offline shader associations |
| `metal` (`renderer/metal/`) | 4,432 | **4,432** | 0 | 8.6% | Core GPU backend, inflated by dual ordered/incremental paths, offline reflection policing & hardcoded Sprite |
| `live` (`renderer/live/`) | 2,643 | **3,852** | +1,209 | 7.5% | `eu4_metal_live.mm` (2,185), `metal_live_adapter.mm` (962), `eu4_gl_live.cpp` (145, 1-site CPU-only) |
| `workload` (`renderer/workload*`, `workload_view.py`) | 3,692 | **3,692** | 0 | 7.2% | 1,069-LOC JSON file loader linked dead into live dylib; 630-LOC offline JSON viewer/v1 shim |
| `research` (`research.py`, `ghidra/`, `emulate`, `trace*`, `fn_diff`) | 2,611 | **3,379** | +768 | 6.6% | ~745 LOC static Ghidra queries useful; `trace.py` (1,029) + emulation (765) + fn-diff (397) bloat |
| `shared` (`original_process`, `candidate`, `live_session`, `compare`, `evidence`, `process*`, `window_probe`, `draw_semantics`, `sha256`) | 2,453 | **2,956** | +503 | 5.7% | Core primitives mixed with ~400 LOC hardcoded stage oracles, LLDB runner & offline manifest compare |
| `gl` (`renderer/gl/`) | 1,917 | **1,917** | 0 | 3.7% | **0% linked into live EU4**; offline serialized-workload replay only |
| `engine` (`renderer/engine/`) | 1,661 | **1,785** | +124 | 3.5% | Only 768 LOC linked into live; 1,015 LOC (`gfx_draw`, `gfx_set_constant_buffer`, `gfx_force_wireframe`, adapters) unlinked |
| `shader` (`tools/shader_translate.py`) | 1,303 | **1,303** | 0 | 2.5% | Offline Python regex CLI; explicitly blocks unattended shader advancement (`A5`) |
| `agent` (`dsh/`) | 1,036 | **1,190** | +154 | 2.3% | Bounded DSH wrapper; `session.js:18-20` blocks candidate edits to `tools/`/`validation/` where per-fn oracles live |
| `build` (`CMakeLists.txt`, DSH config) | 201 | **239** | +38 | 0.5% | 7+ native test/validation binaries; links `-framework OpenGL` into `eu4-metal-live` solely for 44 trap symbols |
| **Maintained Source Total** | **44,805** | **51,490** | **+6,685** | **100.0%** | **+21,990 LOC (+74.5%) above the 29,500 architectural target** |
| **Documentation (`docs/`, `README.md`, `AGENTS.md`)** | **17,170** | **20,649** | **+3,479** | *(149 files)* | `status.md` (2,066L) + `budget.md` (1,240L) + 2,707L tracked legacy JSON + 80 template stubs + 15+ contradictions |

```mermaid
flowchart LR
  subgraph Actual["Current Effort Distribution on origin/redevelopment (51,490 LOC)"]
    A["Tests & Qualification Harness\n20,513 LOC (39.8%)"]
    B["Offline Capture, Workload, RE,\nShared & Agent\n17,649 LOC (34.3%)"]
    C["Core Graphics Backends\n(Metal 4,432 + GL 1,917 + Shader 1,303)\n7,652 LOC (14.9%)"]
    D["Live Integration & Engine Semantics\n(Live 3,852 + Engine 1,785 + Build 239)\n5,676 LOC (11.0%)"]
  end
```

---

## 4. The 7 Structural Deviations (Summary)

1. **The Inverted Codebase Grew Worse (+6,685 LOC in 11 PRs for Two Startup Functions).**  
   Nearly three-quarters (`74.1%`) of maintained code is tests, qualification ceremony, offline workload serialization, and per-function tracing/comparison harnesses. Only `3.5%` (`1,785` LOC) is `renderer/engine/`. Meanwhile live EU4 is still pre-first-draw (`_GfxSetPrimitiveType`).
2. **Per-Function LLDB Tracing & Bespoke Python Comparators Do Not Scale and Break Autonomy.**  
   Instead of running reconstructed OpenGL (`renderer/gl/backend.c`) and Metal (`renderer/metal/backend.mm`) side-by-side over shared `renderer/engine/` translations at rendering/checkpoint boundaries, PRs #356–#360 added single-site CPU-only `eu4_gl_live.cpp` + `tools/trace.py` (`1,029` LOC) + hand-coded per-function comparators in `validation/function_compare.py` (`905` LOC) + 3 more trace binaries (`validation/trace_*.cpp`). Cost: **+907 LOC and 15 commits for one pointer setter (`_GfxSetVertexBuffers`)**, and the autonomous agent cannot even edit `validation/` or `tools/` to add the next function's comparator.
3. **23 of 25 Live-Replaced Functions Still Lack Reconstructed OpenGL Counterparts.**  
   `renderer/gl/backend.c` (`1,917` LOC) remains completely disconnected from live EU4, while `eu4_gl_live.cpp` (`145` LOC) links no renderer and substitutes only `_GfxCreateDepthStencilState` or null-shader `_GfxSetVertexBuffers` one at a time.
4. **Offline Shader Translation (`tools/shader_translate.py`) Still Blocks Unattended Autonomous Progress (`A5`).**  
   Because live Metal still relies on digest-bound offline prepared shader associations (with no maintained association builder), every new shader EU4 encounters halts unattended migration. Moving `glslang` + `SPIRV-Cross` into native C++ in-process at `_GfxAdd*Shader`/`_GfxLinkShader` with a runtime `flip_v_mask` uniform eliminates this permanently.
5. **Qualification Governance Is Heavy Theater That Qualifies Zero Live Code.**  
   `validation/qualify.py` (`2,212` LOC) was untouched across all 11 PRs (`#351–#361`), still maintains deprecated `sandbox-exec` Seatbelt rules (`worker.py`), duplicates `CMakeLists.txt`, self-hashes sibling source files (`TYPED_FIXTURE_SOURCES`), pins `"macos_build": "26A434"` and `"Apple M5 Max"`, and tests 7 synthetic 4×4 toys + 5 duplicates of one single draw (`0xed7ba9`) + one `retain-original` CPU setter (`constant-buffer`), while `validation/live_host.mm` (`1,728` LOC) sits uncalled by `qualify.py`.
6. **Live Runtime Still Violates `AGENTS.md §5`, Links Dead Offline Code, and Carries Latent Frame Bottlenecks.**  
   `tools/live_session.py:48` still imports `automation.{gfx_display, launch_lease}` from an external legacy `23e8b99c` checkout; `libeu4-metal-live.dylib` still links 1,069 LOC of dead JSON parser (`workload.mm`) and `-framework OpenGL` (loading OpenGL.framework solely for 44 trap symbols); `eu4_metal_live.mm:135` retains a 32-slot fail-stop cap (`kCreatedStateCap = 32`); and `metal/backend.mm` still creates per-draw uncached samplers/depth states, a new `MTLRenderCommandEncoder` per draw, and 2 render passes per combined clear.
7. **Severe Documentation Drift and ~137 GB Workspace Decay.**  
   `docs/status.md` (`2,066` lines) contradicts itself on the same page (`L1879`/`L2048` claim *"No incremental clear and no general dynamic program or target creation"*; `L1970` names E.1 `0032129b` as authoritative), `README.md:254` still lists 10 mandatory cases, `docs/workload.md:204` claims Metal refuses cube textures, a 2,707-line legacy JSON payload remains tracked in `docs/knowledge/functions/`, 80 of 92 `_Gfx*` dossiers are 34-line generated scaffolds, and the primary checkout accumulates ~137 GB of untracked legacy debris, 408 local branches (326 merged), and 162 worktrees (76 prunable).

---

## 5. Approved Path Forward (`D1–D6`)

With operator approval of **D1–D6** on 2026-12-12, executing the realignment plan in [realignment-roadmap.md](realignment-roadmap.md) will:
- Shrink maintained source from **51,490 LOC** to **~21,900–26,500 LOC** (a **~49–57% reduction**, back comfortably below the `29,500` LOC target).
- Replace non-scaling per-function LLDB comparators with **shared-engine live O/G/M rendering & checkpoint differential** (`renderer/gl/` + `renderer/metal/`).
- Unblock unattended live shader advancement via **native in-process C++ `glslang` + `SPIRV-Cross`** with runtime `flip_v_mask`.
- Eliminate the legacy `23e8b99c` runtime checkout dependency and re-anchor independent qualification on authentic live EU4 equivalence.
