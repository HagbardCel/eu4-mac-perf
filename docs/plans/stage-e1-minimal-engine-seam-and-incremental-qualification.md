# Stage E.1 — Minimal Host-Callable Engine Seam and Independent Incremental Qualification

**Status:** Proposed stage plan; requires E.0a completion and operator approval (LOC envelope, `ALLOWLIST`, `TRUSTED_ABI`, and validator `compile_metal` build-closure review) before implementation.  
**Depends on:** Stage E.0a (selected authentic draw, complete `Eu4DrawOperation` field provenance, constant-buffer vs. uniform semantics).  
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
    draw["renderer/engine/gfx_draw.{hpp,cpp}\nONE backend-independent translator:\ngfx_draw_prepare() + gfx_draw_commit_state()\n(provisional pending E.0a slot/CB findings)"]
    mtl["renderer/metal/backend.{h,mm}\n(EXISTING metal_incremental_*)"]
  end

  qual --> host
  host --> in1 & in2 & in3
  in3 --> cb & draw
  draw -->|"complete Eu4Operation\n(borrowing GfxDrawScratch)"| mtl
  in1 & in2 --> mtl
```

### 2.1 Engine-Owned Translation Without Unowned Callbacks (Resolves S05 & S06)
Instead of delegating state construction to an unrestricted `populate_bound_state` callback:
- **`renderer/engine/gfx_draw.{hpp,cpp}` owns the sole conversion** from recovered master-context fields (`+0x08`, `+0x64`, `+0x70`, `+0x78`, `+0xc8`, `+0x128`, `+0x130`, `+0x150`, `+0x160`, `+0x170`) + explicit typed metadata (`GfxDrawInputs`) into `Eu4Operation.value.draw`.
- **Honest separation of recovered vs. unrecovered state:** Where E.1 has not yet recovered an engine object (e.g., blend/depth-stencil/rasterizer state objects or sampler/texture bindings for the first draw), the host fixture passes those values as **plain, read-only typed data** in `GfxDrawInputs` (labeled `synthetic_fixture_fields` in the qualification case), never as a second translation callback. When E.2/E.3 recover those engine objects, the *same* `gfx_draw_prepare` function reads them from engine metadata with zero duplicate translators.
- **Backend-independent engine header (T01):** `renderer/engine/gfx_draw.hpp` is pure C++ and **never** includes `renderer/metal/backend.h` (which imports `<Metal/Metal.h>` and Objective-C types). Engine scratch capacities are defined in `gfx_draw.hpp` from E.0a's demonstrated bounds, keeping engine reconstruction decoupled from any GPU backend.
- **Vertex-layout-to-engine-slot mapping (T02):** Because `Eu4Attribute` does not carry an original engine vertex-buffer slot, E.0a must establish for the selected draw: `(shader_location, engine_vb_slot, element_offset, bound_buffer_offset, effective_stride, canonical_buffer_index)`. If the selected draw uses only slot `0`, E.1 restricts the admitted domain to slot `0` (computing `canonical_offset = bound_buffer_offset + element_offset` with overflow check) and explicitly refuses multi-slot layouts (`EU4_UNSUPPORTED`) rather than building a speculative layout subsystem.
- **Constant-buffer, uniform, and retained-state ownership (S06, T03, T04):**
  - `renderer/metal/backend.mm` (`:1847–1858`) allocates `Eu4Program.constants` once at program preparation; updating `Eu4DrawOperation.uniforms` does **not** mutate a program-level constant block. E.1 therefore selects an ordinary-uniform workload/fixture (`Eu4DrawOperation.uniforms`) for mutable-constant verification rather than claiming mutable `Eu4Program.constants` support (T04).
  - If E.0a establishes that original EU4 retains uploaded uniform values independently of mutated CPU source bytes when `+0x128 == 0`, E.1 adds an explicit, engine-owned `GfxRetainedUniforms *retained_uniforms` record updated **only** inside `gfx_draw_commit_state` after `EU4_OK` (and read by `gfx_draw_prepare` when `+0x128 == 0`), plus a 5-step mutable-source/unchanged-effective-state negative control. Because E.0a must settle slot and uniform retention semantics first, the `gfx_draw.hpp` signatures below are explicitly **Provisional pending E.0a** (T03).

### 2.2 State-Commit and Scratch-Storage Contract (Resolves S07)
- **Read-only prepare + post-`EU4_OK` commit:** `gfx_draw_prepare` never mutates `master`. Only after `metal_incremental_execute` (or `gl_incremental_execute`) returns `EU4_OK` does the caller invoke `gfx_draw_commit_state` to clear `+0x128` / `+0x170`.
- **Derived scratch capacities & checked writes:** `GfxDrawScratch` defines pure-C++ bounded capacities (`kGfxDrawMaxAttributes = 31`, `kGfxDrawMaxSamplers = 16`, plus E.0a-verified uniform count and byte caps—never importing Objective-C headers), checked with overflow-safe arithmetic before every write.
- **Exact invariants:**
  - `gfx_draw_prepare` resets `scratch->uniform_bytes_used = 0` on entry.
  - Every `Eu4Uniform.data` pointer inside `out->operation.value.draw.uniforms[i]` points exclusively into `scratch->uniform_bytes` (zero external dangling pointers).
  - Exceeding any scratch capacity returns `EU4_UNSUPPORTED` *before* writing out-of-bounds and without mutating `master`.
  - If `out != nullptr`, non-`EU4_OK` returns set `out->has_operation = false`; if `out == nullptr`, returns `EU4_INVALID_INPUT` immediately without dereferencing `out`.

---

## 3. Function Classification & Established-Boundary Headers

| Function / Component | Classification | Owner / Location |
| --- | --- | --- |
| `gfx_set_constant_buffer` / `Context` / `Slot` | **Existing verified** | `renderer/engine/gfx_set_constant_buffer.{hpp,cpp}` |
| `metal_prepare_incremental`, `metal_incremental_*` | **Existing verified** | `renderer/metal/backend.{h,mm}` |
| `eu4_workload_admit_operation` | **Existing verified** | `renderer/workload.{h,mm}` |
| `gfx_draw_prepare`, `gfx_draw_commit_state` | **Evidence-dependent / Provisional** (finalized by E.0a slot & CB/retained-uniform findings — T02, T03) | `renderer/engine/gfx_draw.{hpp,cpp}` |
| `eu4_replay_metal_incremental` | **Proposed** (`eu4_replay_gl_incremental` omitted until consumed — T06) | `renderer/adapter.{h,_metal.mm}` |
| `validation/host.mm` & `validation/qualify.py` (`compile_metal`, `COMPILERS`, `CASES`, case dispatch) | **Existing requiring extension** | `validation/host.mm`, `validation/qualify.py` |

### 3.1 Provisional Engine-Owned Draw Seam (`renderer/engine/gfx_draw.hpp` — Finalized by E.0a)

```cpp
#ifndef EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
#define EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP

#include <cstddef>
#include <cstdint>

// Pure C++ contract only — NEVER includes renderer/metal/backend.h (T01).
#include "../workload.h"
#include "gfx_set_constant_buffer.hpp"

namespace eu4::re::gfx {

inline constexpr std::size_t kMasterPrimitiveOffset = 0x08;
inline constexpr std::size_t kMasterVertexCountOffset = 0x64;
inline constexpr std::size_t kMasterShaderOffset = 0x70;
inline constexpr std::size_t kMasterRenderTargetOffset = 0x78;
inline constexpr std::size_t kMasterVertexBuffersOffset = 0x130;
inline constexpr std::size_t kMasterVertexStridesOffset = 0x150;
inline constexpr std::size_t kMasterVertexOffsetsOffset = 0x160;
inline constexpr std::size_t kMasterVertexDirtyOffset = 0x170;

inline constexpr std::size_t kGfxDrawMaxAttributes = 31u;   // backend-independent bound
inline constexpr std::size_t kGfxDrawMaxSamplers = 16u;     // backend-independent bound
inline constexpr std::size_t kGfxDrawMaxUniforms = 64u;     // verified >= E.0a draw need
inline constexpr std::size_t kGfxDrawUniformByteCap = 4096u;// verified >= E.0a draw need

// Explicit per-attribute slot binding (T02): maps each shader attribute to its
// original engine vertex-buffer slot and within-vertex element offset.
// Initially restricted to slot 0 if E.0a confirms single-slot draw (multi-slot
// returns EU4_UNSUPPORTED).
struct GfxAttributeLayout {
    Eu4Attribute descriptor;   // location, components, type, normalized
    uint32_t engine_vb_slot;   // original slot index (0..3)
    uint32_t element_offset;   // added to master+0x160[slot] bound offset
};

struct GfxDrawScratch {
    Eu4Attribute attributes[kGfxDrawMaxAttributes];
    Eu4Uniform uniforms[kGfxDrawMaxUniforms];
    Eu4SamplerBinding samplers[kGfxDrawMaxSamplers];
    Eu4TextureBinding texture_bindings[kGfxDrawMaxSamplers];
    uint8_t uniform_bytes[kGfxDrawUniformByteCap];
    size_t uniform_bytes_used;
};

// Optional engine-owned retained effective uniform state (T03): populated and
// updated ONLY inside gfx_draw_commit_state() if E.0a establishes that
// effective uniforms persist independently of mutated CPU source bytes.
struct GfxRetainedUniforms;

// Plain, read-only typed inputs supplied alongside the master context (S05).
// Provisional pending E.0a confirmation of slot and ordinary-uniform mapping.
struct GfxDrawInputs {
    uint32_t program_index;
    uint32_t target_index;
    uint32_t vertex_buffer_indices[4];
    Eu4State state;
    const GfxAttributeLayout *layout;
    size_t layout_count;
    const Eu4SamplerBinding *samplers;
    size_t sampler_count;
    const Eu4TextureBinding *texture_bindings;
    size_t texture_binding_count;
    const Eu4Uniform *ordinary_uniforms; // ordinary uniforms (not Eu4Program.constants — T04)
    size_t ordinary_uniform_count;
};

struct GfxDrawPrepared {
    bool has_operation;     // false with EU4_OK iff *(master+0x70) == nullptr
    bool clear_cb_dirty;    // true iff *(master+0x128) != 0
    bool clear_vb_dirty;    // true iff *(master+0x170) != 0
    Eu4Operation operation; // valid iff has_operation == true; uses operation.value.draw
};

// Pure preparation (read-only on master and retained state).
Eu4Status gfx_draw_prepare(const void *const *handle, int32_t count_arg,
                           int32_t first_arg, const GfxDrawInputs *inputs,
                           const GfxRetainedUniforms *retained,
                           GfxDrawScratch *scratch, GfxDrawPrepared *out,
                           char *reason, size_t reason_size) noexcept;

// Commits master dirty-byte clears (+0x128, +0x170) and (when applicable)
// updates `retained` ONLY after backend admission and execution return EU4_OK.
void gfx_draw_commit_state(void *const *handle,
                           GfxRetainedUniforms *retained,
                           const GfxDrawPrepared *prepared) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
```

### 3.2 Narrow Metal Incremental Replay Driver (`renderer/adapter.h` — T06 & U02)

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

### Distinct-Region Repeated-Draw Control (S08, T04)
The 4-draw dirty-flag test renders into **four non-overlapping quadrants** of one target using **ordinary uniforms** (`Eu4DrawOperation.uniforms`, not `Eu4Program.constants`):
1. Quadrant 1: dirty=1, color A → visible A.
2. Quadrant 2: dirty=0, color A → visible A (fails immediately if cleared dirty byte emits empty state).
3. Quadrant 3: update ordinary uniform / CB source + dirty=1, color B → visible B.
4. Quadrant 4: dirty=0, color B → visible B (fails immediately if updated state is not retained).
- *Conditional 5th step (T04):* If E.0a proves effective uniforms persist independently of mutated CPU source bytes, add a control mutating underlying CPU bytes with dirty=0 (must still render A), then setting dirty=1 (transitions to B).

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
  Accepted origin/redevelopment base (dd523c37) + E.0a note. Implement backend-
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
  4-quadrant repeated/changed-state control (plus mutable-source control if
  E.0a proves retention); failed-admission non-commit; scratch-overflow refusal;
  targeted single-draw omission; full independent qualification (x86_64+arm64).
Stop/report:
  Stop if E.0a shows selected draw needs multi-slot or mutable constant-block
  extensions outside scope; report SHAs, receipt, LOC delta, and closure delta.
```
