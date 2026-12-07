# Stage E.1 — Minimal Host-Callable Engine Seam and Independent Incremental Qualification

**Status:** E.0a discovery is complete. Implementation requires operator approval of the LOC envelope, `ALLOWLIST`, `TRUSTED_ABI`, and validator `compile_metal` build closure.

**Discovery:** [Selected draw, field provenance and finalized E.1 seam](../knowledge/gfx/e0a-draw-abi.md).

**Unblocks:** Stage E.2.

---

## 1. Objective and Scope

Stage E.1 delivers two distinct, independently qualified outcomes without live process takeover:

1. **Independent incremental backend qualification:** Qualify both (a) narrow admitted workload replay of the E.0a authentic draw and (b) the existing dynamic create/update/destroy incremental lifecycle (`docs/knowledge/renderer/incremental_execution.md`), using distinct input representations where they genuinely differ (S09) and four concrete single-architecture cases covering `x86_64` Rosetta and `arm64` (S10, T05). Omit `eu4_replay_gl_incremental` until an approved qualification case actually consumes it (T06).
2. **Engine-owned minimal `_GfxDraw` seam (`renderer/engine/`):** Implement a recovered `_GfxDraw` (`0x15ea789`) preparation + post-execution state-commit seam where **`renderer/engine/` owns the single translation** into `Eu4DrawOperation`—completely independent of Objective-C/Metal backend headers (T01) and never delegating unresolved state translation to an unspecified callback (S05).

---

## 2. Architectural Design

```mermaid
flowchart TD
  subgraph Trusted["Trusted Validator Boundary (validation/)"]
    qual["validation/qualify.py\n(ALLOWLIST, TRUSTED_ABI,\nupdated compile_metal,\nx86_64 + arm64 mandatory cases)"]
    host["validation/host.mm\n(EXISTING host extended with\n3 distinct input drivers)"]
  end

  subgraph Inputs["Three Distinct Qualification Input Representations (S09)"]
    in1["1. Admitted Workload\n(narrow authentic draw replay)"]
    in2["2. Typed Lifecycle Sequence\n(dynamic create/update/destroy)"]
    in3["3. Explicit Engine-Context Fixture\n(master + typed unrecovered state)"]
  end

  subgraph Shared["Shared Adapters & Contract (renderer/)"]
    adp["renderer/adapter_metal.mm\n(EXISTING — narrowed Metal incremental driver;\nno GL incremental driver until needed)"]
    wl["renderer/workload.{h,mm}\n(EXISTING eu4_workload_admit_operation)"]
  end

  subgraph Candidate["Candidate Scientific Implementation"]
    cb["renderer/engine/gfx_set_constant_buffer.{hpp,cpp}\n(EXISTING verified)"]
    draw["renderer/engine/gfx_draw.{hpp,cpp}\nONE backend-independent translator:\ngfx_draw_prepare() + gfx_draw_commit_state()"]
    mtl["renderer/metal/backend.{h,mm}\n(EXISTING metal_incremental_*)"]
  end

  qual --> host
  host --> in1 & in2 & in3
  in3 --> cb & draw
  draw -->|"complete Eu4Operation\n(borrowing GfxDrawScratch)"| mtl
  in1 & in2 --> mtl
```

### 2.1 Engine-owned translation and commit

The [E.0a handoff](../knowledge/gfx/e0a-draw-abi.md#e1-host-interface-and-acceptance)
defines the pure-C++ prepare/commit signatures, scoped inputs, scratch bounds,
and admission and commit behavior. The seam consumes a single slot-0 vertex
layout and one slot-1 ordinary float vec4 uniform record with up to 144 bytes.
It retains effective uniform bytes for the fixture-linked program and uses
the verified bound byte offset at master `+0x150` and stride at `+0x160`.
`renderer/engine/` owns that conversion. Typed fixture inputs record
unrecovered object state explicitly.

## 3. Function classification and interfaces

| Function / Component | Classification | Owner / Location |
| --- | --- | --- |
| `gfx_set_constant_buffer` / `Context` / `Slot` | Existing verified | `renderer/engine/gfx_set_constant_buffer.{hpp,cpp}` |
| `metal_prepare_incremental`, `metal_incremental_*` | Existing verified | `renderer/metal/backend.{h,mm}` |
| `eu4_workload_admit_operation` | Existing verified | `renderer/workload.{h,mm}` |
| `gfx_draw_prepare`, `gfx_draw_commit_state` | Proposed, [scoped contract](../knowledge/gfx/e0a-draw-abi.md#e1-host-interface-and-acceptance) | `renderer/engine/gfx_draw.{hpp,cpp}` |
| `eu4_replay_metal_incremental` | Proposed | `renderer/adapter.{h,_metal.mm}` |
| `validation/host.mm`, `validation/qualify.py` | Existing requiring extension for the case drivers and trusted build closure below | `validation/` |

### 3.1 Narrow Metal Incremental Replay Driver (`renderer/adapter.h` — T06 & U02)

Used **only** for the selected single-draw authentic workload within the admitted incremental domain (`eu4_replay_gl_incremental` is deferred until consumed; no general observation-schedule converter — U02; dynamic create/update/destroy lifecycle uses a separate typed sequence directly in `validation/host.mm` — S09).

**Zero-duplication orchestration reuse (U02):** `eu4_replay_metal_incremental` **must not copy** `eu4_replay_metal`'s boilerplate. It extracts and shares the existing internal `replay` orchestration inside `renderer/adapter_metal.mm` (device/queue creation, derived program loading, command-buffer submission, target readback, and manifest output — reusing that same shared code later in E.3b rather than extracting twice):

```c
/* Replay one validated single-draw workload strictly within the admitted
 * incremental domain by reusing renderer/adapter_metal.mm's existing device,
 * queue, program-loading, submission, readback, and manifest helpers.
 * `omit_operation == UINT32_MAX` executes the draw; `0` suppresses it as the
 * targeted causality negative control. Refuses outside-domain workloads. */
Eu4Status eu4_replay_metal_incremental(
    const Eu4Workload *workload, const char *program_path,
    uint32_t omit_operation, const char *out_dir,
    Eu4MetalIdentity *identity, char *reason, size_t reason_size);
```

---

## 4. Independent Qualification Plan (Resolves S09, S10, T04–T06, U01)

All 10 existing mandatory cases in `validation/qualify.py` remain untouched. Because `validation/qualify.py` selects one `architecture` per case record and dispatches through both `COMPILERS[case["kind"]]` and `RUNNERS[case["kind"]]` (`validation/qualify.py:1621–1626`), Stage E.1 adds **four concrete single-architecture mandatory cases** with **independently established, pinned expected reference images** (T05, U01):

| New Mandatory Case | Case Kind | Architecture | Trusted Verification & Pinned Controls |
| --- | --- | --- | --- |
| `incremental-metal-draw-x86_64` | `metal-incremental-draw` | `x86_64` | Pinned authentic post-draw reference verified via trusted `compare_pixels()` (`0` mismatched pixels) + targeted single-draw `omit_operation` control. |
| `incremental-metal-draw-arm64` | `metal-incremental-draw` | `arm64` | Shares pinned case data/reference with `x86_64` case; verified independently on ARM64. |
| `incremental-metal-lifecycle` | `metal-incremental-lifecycle` | `x86_64` | Typed dynamic lifecycle sequence in trusted `validation/host.mm` emitting intermediate + final `.bgra` images compared against independently pinned expected images via trusted `compare_pixels()` + stale/dead-index refusal + update-omission control. |
| `engine-seam-gfx-draw` | `metal-engine-draw` | `x86_64` | Trusted `validation/host.mm` drives `gfx_set_constant_buffer` + `gfx_draw_prepare` + `metal_incremental_execute` + `gfx_draw_commit_state` on an **ordinary-uniform** fixture (T04) and writes rendered `.bgra` output verified against an independently pinned 4-quadrant reference via trusted `compare_pixels()` (never trusting a candidate pass boolean) + null-shader & failed-admission non-commit controls + explicit record of fixture-supplied fields. |

**Development & trusted build-closure updates (U01):**
- **`CMakeLists.txt` (`eu4-metal-host`, lines 44–46):** Add `renderer/engine/gfx_set_constant_buffer.cpp` and `renderer/engine/gfx_draw.cpp` so the single development/trusted host links cleanly in both CMake and `validation/qualify.py` (no second engine host executable).
- **`validation/qualify.py`:**
  - `ALLOWLIST`: add `renderer/engine/gfx_draw.hpp`, `renderer/engine/gfx_draw.cpp`.
  - `TRUSTED_ABI`: add `renderer/engine/gfx_draw.hpp`.
  - `compile_metal`: compile and link `candidate_sources / "renderer/engine/gfx_set_constant_buffer.cpp"` and `candidate_sources / "renderer/engine/gfx_draw.cpp"` with trusted `validation/host.mm`, `renderer/adapter_metal.mm`, and `renderer/workload.mm`.
  - **`COMPILERS` and `RUNNERS` (V05):** Register `metal-incremental-draw`, `metal-incremental-lifecycle`, and `metal-engine-draw` in **both** `COMPILERS` (pointing to `compile_metal`) and `RUNNERS` (reusing existing `run_metal_draws` / `compare_pixels` / observation verification helpers with explicit host mode flags `--incremental`, `--incremental-lifecycle`, `--engine-draw`). Because `run_metal_draws` (`validation/qualify.py:1499–1537`) currently skips `"omit"` on pinned workloads (`modes = ["draw", "draw"] + ([] if pinned else ["omit"])`), explicitly extend the runner for incremental authentic cases so the targeted `omit_operation` control always executes.

The [four-region control](../knowledge/gfx/e0a-draw-abi.md#e1-host-interface-and-acceptance)
changes CPU bytes while clean before rebinding. It checks retained state and
the dirty upload against the same pinned synthetic reference.

---

## 5. LOC & Retirement Accounting (`AGENTS.md` §8 — Updated Without GL Adapter, T06 & T18)

- **Added:**
  - `renderer/engine/gfx_draw.{hpp,cpp}`: `150–200` LOC (scientific)
  - `renderer/adapter.{h,_metal.mm}` + `validation/host.mm`: `100–145` LOC (enabling; GL adapter omitted)
  - `validation/qualify.py`: `70–100` LOC (enabling; 4 cases + dispatch)
  - `tests/` (fast targeted unit controls — retained alongside qualification): `90–130` LOC (tests)
  - **Total added:** `410–575` LOC.
- **Removed:** `0` LOC (no existing implementation is superseded in E.1; cheap targeted unit tests retain distinct regression value).
- **Net:** `+410` to `+575` LOC (triggers `AGENTS.md` §8 prior operator approval).
- **Deployment closure impact:** `+150–200` LOC (`renderer/engine/gfx_draw.{hpp,cpp}` only).

---

## 6. Compact 5-Field Work Order (Ready Once E.0a & Operator Approval Complete)

```text
Base and objective:
  Roadmap base and the completed E.0a discovery note. Implement backend-
  independent gfx_draw_prepare/gfx_draw_commit_state and add the 4 single-arch
  mandatory incremental & engine-seam Metal cases in validation/qualify.py.
Scope and owner:
  renderer/engine/gfx_draw.{hpp,cpp} (pure C++, no Metal headers),
  renderer/adapter.{h,_metal.mm} (reusing existing Metal orchestration),
  CMakeLists.txt (eu4-metal-host), validation/host.mm, validation/qualify.py
  (ALLOWLIST/TRUSTED_ABI/compile_metal/COMPILERS/RUNNERS + pinned references),
  and targeted unit tests. No live hooks, no GL incremental replay adapter.
Evidence and resources:
  E.0a draw, vertex-slot & uniform-retention note; retained incremental
  fixtures. Requires operator approval for +410-575 net LOC & validator update.
Verification:
  Four-region repeated-draw control including clean CPU-source mutation; failed-admission non-commit; scratch-overflow refusal;
  targeted single-draw omission; full independent qualification (x86_64+arm64).
Stop/report:
  Refuse multi-slot layouts and mutable program constant blocks. Report
  SHAs, receipt, LOC delta, and closure delta.
```
