# Stage E.1 — Minimal Host-Callable Engine Seam and Independent Incremental Qualification

**Status:** Proposed stage plan; requires E.0a completion and operator approval (LOC envelope, `ALLOWLIST`, `TRUSTED_ABI`, and validator `compile_metal`/`compile_gl` build-closure review) before implementation.  
**Depends on:** Stage E.0a (selected authentic draw, complete `Eu4DrawOperation` field provenance, constant-buffer vs. uniform semantics).  
**Unblocks:** Stage E.2.

---

## 1. Objective and Scope

Stage E.1 delivers two distinct, independently qualified outcomes without live process takeover:

1. **Independent incremental backend qualification:** Qualify both (a) narrow admitted workload replay of the E.0a authentic draw and (b) the existing dynamic create/update/destroy incremental lifecycle (`docs/knowledge/renderer/incremental_execution.md`), using distinct input representations where they genuinely differ (S09) and executing on both `arm64` and `x86_64` Rosetta as applicable (S10).
2. **Engine-owned minimal `_GfxDraw` seam (`renderer/engine/`):** Implement a recovered `_GfxDraw` (`0x15ea789`) preparation + post-execution state-commit seam where **`renderer/engine/` owns the single translation** into `Eu4DrawOperation`—never delegating unresolved state translation to an unspecified callback (S05).

---

## 2. Architectural Design

```mermaid
flowchart TD
  subgraph Trusted["Trusted Validator Boundary (validation/)"]
    qual["validation/qualify.py\n(ALLOWLIST, TRUSTED_ABI,\nupdated compile_metal / compile_gl,\nx86_64 + arm64 mandatory cases)"]
    host["validation/host.mm\n(EXISTING host extended with\n3 distinct input drivers)"]
  end

  subgraph Inputs["Three Distinct Qualification Input Representations (S09)"]
    in1["1. Admitted Workload\n(narrow authentic draw replay)"]
    in2["2. Typed Lifecycle Sequence\n(dynamic create/update/destroy)"]
    in3["3. Explicit Engine-Context Fixture\n(master + typed unrecovered state)"]
  end

  subgraph Candidate["Candidate Scientific Implementation"]
    cb["renderer/engine/gfx_set_constant_buffer.{hpp,cpp}\n(EXISTING verified)"]
    draw["renderer/engine/gfx_draw.{hpp,cpp}\nONE engine-owned translator:\ngfx_draw_prepare() + gfx_draw_commit_state()"]
    mtl["renderer/metal/backend.{h,mm}\n(EXISTING metal_incremental_*)"]
    gl["renderer/gl/backend.{h,c}\n(EXISTING gl_incremental_*)"]
  end

  qual --> host
  host --> in1 & in2 & in3
  in3 --> cb & draw
  draw -->|"complete Eu4Operation\n(borrowing GfxDrawScratch)"| mtl
  in1 & in2 --> mtl & gl
```

### 2.1 Engine-Owned Translation Without Unowned Callbacks (Resolves S05 & S06)
Instead of delegating state construction to an unrestricted `populate_bound_state` callback:
- **`renderer/engine/gfx_draw.{hpp,cpp}` owns the sole conversion** from recovered master-context fields (`+0x08`, `+0x64`, `+0x70`, `+0x78`, `+0xc8`, `+0x128`, `+0x130`, `+0x150`, `+0x160`, `+0x170`) + explicit typed metadata (`GfxDrawInputs`) into `Eu4Operation.value.draw`.
- **Honest separation of recovered vs. unrecovered state:** Where E.1 has not yet recovered an engine object (e.g., blend/depth-stencil/rasterizer state objects or sampler/texture bindings for the first draw), the host fixture passes those values as **plain, read-only typed data** in `GfxDrawInputs` (labeled `synthetic_fixture_fields` in the qualification case), never as a second translation callback. When E.2/E.3 recover those engine objects, the *same* `gfx_draw_prepare` function reads them from engine metadata with zero duplicate translators.
- **Constant-buffer vs. uniform semantics (S06):** E.0a determines whether the selected draw uses:
  1. Captured constant block (`Eu4Program.constants`, Sprite path), or
  2. Translated ordinary uniforms (`Eu4DrawOperation.uniforms` + derived `Eu4MetalProgram.uniforms`).
  - Furthermore, if E.0a shows that original EU4 retains uploaded GL uniform values even when CPU-side source bytes are mutated without setting `+0x128`, `renderer/engine/` retains the last-uploaded effective constant snapshot (updated only when `+0x128 == 1`, then *always* emitted on every draw—even when `+0x128 == 0`) rather than re-reading mutated CPU source bytes. If E.0a shows the selected draw does not exercise constant-buffer mutation, that capability is qualified separately rather than assumed.

### 2.2 State-Commit and Scratch-Storage Contract (Resolves S07)
- **Read-only prepare + post-`EU4_OK` commit:** `gfx_draw_prepare` never mutates `master`. Only after `metal_incremental_execute` (or `gl_incremental_execute`) returns `EU4_OK` does the caller invoke `gfx_draw_commit_state` to clear `+0x128` / `+0x170`.
- **Derived scratch capacities & checked writes:** `GfxDrawScratch` derives its array bounds directly from existing contract constants (`EU4_METAL_MAX_BUFFER_INDEX + 1` = 31 attributes, `EU4_METAL_MAX_SAMPLER_INDEX + 1` = 16 samplers and 16 texture bindings; uniform count and byte capacity derived from E.0a workload requirements, checked with overflow-safe arithmetic before every write).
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
| `metal_prepare_incremental`, `metal_incremental_*`, `gl_incremental_*` | **Existing verified** | `renderer/metal/backend.{h,mm}`, `renderer/gl/backend.{h,c}` |
| `eu4_workload_admit_operation` | **Existing verified** | `renderer/workload.{h,mm}` |
| `gfx_draw_prepare`, `gfx_draw_commit_state` | **Proposed** (finalized by E.0a CB finding) | `renderer/engine/gfx_draw.{hpp,cpp}` |
| `eu4_replay_metal_incremental`, `eu4_replay_gl_incremental` | **Proposed** | `renderer/adapter.{h,_metal.mm,_gl.mm}` |
| `validation/host.mm` & `validation/qualify.py` (`compile_metal`, `compile_gl`, `CASES`) | **Existing requiring extension** | `validation/host.mm`, `validation/qualify.py` |

### 3.1 Engine-Owned Draw Preparation and Commit (`renderer/engine/gfx_draw.hpp`)

```cpp
#ifndef EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
#define EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP

#include <cstddef>
#include <cstdint>

#include "../metal/backend.h"   // EU4_METAL_MAX_BUFFER_INDEX, EU4_METAL_MAX_SAMPLER_INDEX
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

inline constexpr std::size_t kGfxDrawMaxAttributes = EU4_METAL_MAX_BUFFER_INDEX + 1u;
inline constexpr std::size_t kGfxDrawMaxSamplers = EU4_METAL_MAX_SAMPLER_INDEX + 1u;
inline constexpr std::size_t kGfxDrawMaxUniforms = 64u;     // verified >= E.0a draw need
inline constexpr std::size_t kGfxDrawUniformByteCap = 4096u;// verified >= E.0a draw need

// Caller-owned storage for all borrowed pointer arrays in Eu4Operation.value.draw.
// Caller keeps `scratch` alive through synchronous eu4_workload_admit_operation()
// and *_incremental_execute(). `uniform_bytes_used` is reset on every call.
struct GfxDrawScratch {
    Eu4Attribute attributes[kGfxDrawMaxAttributes];
    Eu4Uniform uniforms[kGfxDrawMaxUniforms];
    Eu4SamplerBinding samplers[kGfxDrawMaxSamplers];
    Eu4TextureBinding texture_bindings[kGfxDrawMaxSamplers];
    uint8_t uniform_bytes[kGfxDrawUniformByteCap];
    size_t uniform_bytes_used;
};

// Plain, read-only typed inputs supplied alongside the master context (S05).
// No unrestricted mutating callback: `gfx_draw_prepare` owns all translation
// into `Eu4Operation.value.draw`. Unrecovered fields supplied by a host fixture
// are passed explicitly here and documented in the qualification case scope.
struct GfxDrawInputs {
    uint32_t program_index;          // resolved canonical index for *(master+0x70)
    uint32_t target_index;           // resolved canonical index for *(master+0x78)
    uint32_t vertex_buffer_indices[4]; // resolved canonical indices for master+0x130[0..3]
    Eu4State state;                  // effective raster/blend/depth/scissor/viewport state
    const Eu4Attribute *layout_template; // attribute locations/types/normalization (buffer/stride/offset filled from master)
    size_t layout_template_count;
    const Eu4SamplerBinding *samplers;
    size_t sampler_count;
    const Eu4TextureBinding *texture_bindings;
    size_t texture_binding_count;
    // Uniform/CB descriptor binding (exact mapping finalized by E.0a — S06).
    const Eu4Uniform *base_uniforms;
    size_t base_uniform_count;
};

struct GfxDrawPrepared {
    bool has_operation;     // false with EU4_OK iff *(master+0x70) == nullptr
    bool clear_cb_dirty;    // true iff *(master+0x128) != 0
    bool clear_vb_dirty;    // true iff *(master+0x170) != 0
    Eu4Operation operation; // valid iff has_operation == true; uses operation.value.draw
};

// Pure preparation: reads verified master fields + plain typed `inputs`,
// builds complete canonical `out->operation` (always populating effective state
// irrespective of dirty bytes) into `scratch`, without mutating `master`.
// Refuses null required pointers (checking `out != nullptr` before writing),
// negative `first_arg`, non-positive effective vertex count, unsupported
// primitive token, or scratch capacity overflow.
Eu4Status gfx_draw_prepare(const void *const *handle, int32_t count_arg,
                           int32_t first_arg, const GfxDrawInputs *inputs,
                           GfxDrawScratch *scratch, GfxDrawPrepared *out,
                           char *reason, size_t reason_size) noexcept;

// Commits CPU-side master dirty-byte clears (+0x128, +0x170) ONLY after the
// backend admitted and executed `prepared->operation` with EU4_OK.
void gfx_draw_commit_state(void *const *handle,
                           const GfxDrawPrepared *prepared) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
```

### 3.2 Narrow Incremental Replay Driver (`renderer/adapter.h`)

Used **only** for admitted single/multi-draw workloads within the incremental domain (dynamic create/update/destroy lifecycle qualification uses a separate typed lifecycle sequence directly inside `validation/host.mm`, avoiding an artificial converter — S09):

```c
/* Replay one validated workload strictly within the admitted incremental
 * domain (preserving target-backed texture aliasing and refusing multilevel,
 * compressed, clear, or ordered-recreation workloads with EU4_UNSUPPORTED).
 * `omit_operation == UINT32_MAX` executes all operations; a valid ordinal
 * suppresses ONLY that draw operation as a targeted causality control. */
Eu4Status eu4_replay_metal_incremental(
    const Eu4Workload *workload, const char *program_path,
    uint32_t omit_operation, const char *out_dir,
    const Eu4ObservationSchedule *observations, Eu4MetalIdentity *identity,
    char *reason, size_t reason_size);

Eu4Status eu4_replay_gl_incremental(
    const Eu4Workload *workload, uint32_t omit_operation, const char *out_dir,
    const Eu4ObservationSchedule *observations, Eu4GlIdentity *identity,
    char *reason, size_t reason_size);
```

---

## 4. Independent Qualification Plan (Resolves S09 & S10)

All 10 existing mandatory cases in `validation/qualify.py` remain untouched. Stage E.1 adds **three new mandatory cases** (requiring a new approved validator revision):

| New Mandatory Case | Input Representation | Architecture | Reference & Controls |
| --- | --- | --- | --- |
| `incremental-metal-draw` | Admitted E.0a authentic workload (`offscreen-isolated-capture` or `sprite`) via `eu4_replay_metal_incremental` | **`x86_64`** (Rosetta) and `arm64` | Authentic post-draw reference (`0` mismatched pixels) + targeted single-draw `omit_operation` control. |
| `incremental-metal-lifecycle` | Typed incremental lifecycle sequence (dynamic buffer/texture create, draw, update, destroy, new-ID replacement, intermediate observations) | `x86_64` | Known-pixel trusted references + stale/dead-index refusal + update-omission control. |
| `engine-seam-gfx-draw` | Explicit engine-context fixture (`gfx_set_constant_buffer` + `gfx_draw_prepare` + `metal_incremental_execute` + `gfx_draw_commit_state`) | **`x86_64`** (matches live Rosetta ABI) | Known-pixel 4-region repeated-draw reference (S08) + null-shader early-return + failed-admission non-commit control + explicit record of fixture-supplied fields. |

**Build-closure updates in `validation/qualify.py`:**
- `ALLOWLIST`: add `renderer/engine/gfx_draw.hpp`, `renderer/engine/gfx_draw.cpp`.
- `TRUSTED_ABI`: add `renderer/engine/gfx_draw.hpp`.
- `compile_metal` (and `compile_gl` if GL incremental case added): compile and link `candidate_sources / "renderer/engine/gfx_set_constant_buffer.cpp"` and `candidate_sources / "renderer/engine/gfx_draw.cpp"` with trusted `validation/host.mm`, `renderer/adapter_metal.mm`, and `renderer/workload.mm`.

### Distinct-Region Repeated-Draw Control (Resolves S08)
The 4-draw dirty-flag test renders into **four non-overlapping quadrants** of one target so every draw is independently observable in the final image:
1. Quadrant 1: dirty=1, color A → visible A.
2. Quadrant 2: dirty=0, color A → visible A (fails immediately if cleared dirty byte emits empty state).
3. Quadrant 3: `gfx_set_constant_buffer` sets dirty=1, color B → visible B.
4. Quadrant 4: dirty=0, color B → visible B (fails immediately if updated state is not retained).

---

## 5. LOC & Retirement Accounting (`AGENTS.md` §8 — Reconciled Arithmetic, Resolves S26)

- **Added:**
  - `renderer/engine/gfx_draw.{hpp,cpp}`: `150–200` LOC (scientific)
  - `renderer/adapter.{h,_metal.mm,_gl.mm}` + `validation/host.mm`: `130–180` LOC (enabling)
  - `validation/qualify.py`: `60–90` LOC (enabling)
  - `tests/` (fast targeted unit controls for scratch overflow, null-pointer guards, 4-quadrant dirty state — **retaining** cheap unit tests rather than deleting them): `100–140` LOC (tests)
  - **Total added:** `440–610` LOC.
- **Removed:** `0` LOC (no existing implementation is superseded in E.1; existing fast development tests retain distinct regression value).
- **Net:** `+440` to `+610` LOC (triggers `AGENTS.md` §8 prior operator approval).
- **Deployment closure impact:** `+150–200` LOC (`renderer/engine/gfx_draw.{hpp,cpp}` only).

---

## 6. Compact 5-Field Work Order (Ready Once E.0a & Operator Approval Complete)

```text
Base and objective:
  Accepted origin/redevelopment base (dd523c37) + E.0a note. Implement engine-
  owned gfx_draw_prepare/gfx_draw_commit_state and add the 3 mandatory
  incremental & engine-seam qualification cases (including x86_64 Rosetta).
Scope and owner:
  renderer/engine/gfx_draw.{hpp,cpp}, renderer/adapter.{h,_metal.mm,_gl.mm},
  validation/host.mm, validation/qualify.py (ALLOWLIST/TRUSTED_ABI/compile_*),
  and targeted unit tests. No live hooks, no general ordered converter.
Evidence and resources:
  E.0a draw & CB semantics note; retained incremental lifecycle fixtures.
  Requires operator approval for +440-610 net LOC and new validator revision.
Verification:
  4-quadrant repeated/changed-state dirty control; failed-admission non-commit;
  scratch-overflow refusal; targeted single-draw omission; full independent
  qualification from clean validator checkout (x86_64 + arm64).
Stop/report:
  Stop if E.0a reveals CB semantics incompatible with current uniform contract;
  report SHAs, qualification receipt, added/removed/net LOC, and closure delta.
```
