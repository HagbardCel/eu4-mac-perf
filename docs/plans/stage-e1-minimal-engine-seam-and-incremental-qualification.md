# Stage E.1 — Minimal Host-Callable Engine Seam and Independent Incremental Qualification

**Status:** Proposed stage plan; requires operator approval (LOC envelope and `ALLOWLIST` / `TRUSTED_ABI` / validator build-closure review) before implementation.  
**Depends on:** Stage E.0a (selected authentic draw and verified `Eu4DrawOperation` field provenance).  
**Unblocks:** Stage E.2 (empty live seed, dynamic runtime tables, demand-driven clear).

---

## 1. Objective and Scope

Stage E.1 delivers two clearly separated, independently qualified outcomes without live process takeover:

1. **Independent incremental backend qualification:** Promote the existing development-verified incremental lifecycle (`docs/knowledge/renderer/incremental_execution.md`: dynamic buffer/texture creation, draw, updates, destruction, non-recycled identities, intermediate observations) into `validation/qualify.py` using the existing trusted native host (`validation/host.mm`) and adapters (`renderer/adapter_*.mm`).
2. **Minimal host-callable `_GfxDraw` engine seam (`renderer/engine/`):** Implement a recovered `_GfxDraw` (`0x15ea789`) preparation + post-execution state-commit seam that constructs a **complete, self-contained canonical `Eu4DrawOperation`** (with explicit ownership of borrowed arrays) and drives the **existing** incremental backend (`metal_incremental_execute` / `gl_incremental_execute`).

**Explicit exclusions:** No live `DYLD_INSERT_LIBRARIES` hooks, no generalized ordered-to-incremental converter, no `EU4_OP_CLEAR` unless E.0a proves the selected draw requires it, no changes to the ten existing mandatory ordered qualification cases.

---

## 2. Architectural Design

```mermaid
flowchart TD
  subgraph Trusted["Trusted Validator Boundary (validation/)"]
    qual["validation/qualify.py\n(ALLOWLIST, TRUSTED_ABI,\nupdated compile_metal / compile_gl)"]
    host["validation/host.mm\n(EXISTING host extended for\nincremental + engine-seam cases)"]
  end

  subgraph Shared["Shared Adapters & Contract (renderer/)"]
    adp["renderer/adapter_metal.mm & adapter_gl.mm\n(EXISTING — narrowed incremental driver)"]
    wl["renderer/workload.{h,mm}\n(EXISTING eu4_workload_admit_operation)"]
  end

  subgraph Candidate["Candidate Scientific Implementation"]
    cb["renderer/engine/gfx_set_constant_buffer.{hpp,cpp}\n(EXISTING — reused directly)"]
    draw["renderer/engine/gfx_draw.{hpp,cpp}\n1. gfx_draw_prepare() -> complete Eu4Operation\n2. backend admit + execute\n3. gfx_draw_commit_state() on EU4_OK only"]
    mtl["renderer/metal/backend.{h,mm}\n(EXISTING metal_incremental_*)"]
    gl["renderer/gl/backend.{h,c}\n(EXISTING gl_incremental_*)"]
  end

  qual --> host --> adp --> draw
  draw --> cb
  draw -->|"complete Eu4Operation\n(caller-owned GfxDrawScratch)"| adp
  adp --> wl --> mtl
  adp --> wl --> gl
```

### Complete `Eu4DrawOperation` Provenance Contract (Resolves R04)

`Eu4DrawOperation` (`renderer/workload.h`) requires `target`, `program`, `Eu4Draw`, `Eu4State`, `attributes`, `uniforms`, `samplers`, and `texture_bindings`. Stage E.1 never invents missing fields or hides fixture-supplied state as recovered engine behavior. For the E.0a-selected draw, every field has one explicit source:

| `Eu4DrawOperation` Field | Source in E.1 | Qualification Claim Scope |
| --- | --- | --- |
| `target`, `program`, `draw.mode`, `draw.first`, `draw.count` | Recovered from master context (`+0x78`, `+0x70`, `+0x08`, `+0x64` / `count_arg`, `first_arg`) + object-to-index lookup | Recovered engine seam |
| `attributes` (buffer indices, strides, offsets) | Buffer/stride/offset from master context (`+0x130`, `+0x150`, `+0x160`); vertex-layout element types/normalization from verified linked shader/layout metadata | Master + linked metadata |
| `uniforms` (values & bindings) | Constant-buffer slot payloads from master context (`+0xc8`, stride `0x10`, via existing `gfx_set_constant_buffer.hpp`); uniform names/types/offsets from verified linked shader interface (or explicit synthetic fixture for non-CB uniforms if not yet recovered) | Explicit per-field provenance |
| `state` (blend, depth/stencil, rasterizer, scissor, sRGB, viewport) & `samplers`/`texture_bindings` | Supplied from verified engine-object metadata where recovered, or from an **explicitly labeled synthetic host fixture** where engine-side state recovery is deferred to E.2/E.3 | Explicitly scoped (fixture-supplied fields are not claimed as recovered ABI) |

### Dirty-Flag and State-Commit Invariants (Resolves R05 & R06)
1. **Always construct complete effective draw state:** Dirty bytes (`+0x128` constants, `+0x170` vertex attributes) in original EU4 only indicate whether retained GL state needs re-uploading. Because `Eu4DrawOperation` carries complete per-draw state, `gfx_draw_prepare` **always** populates all effective constant/uniform and vertex-attribute bindings even when `+0x128 == 0` or `+0x170 == 0`.
2. **Never commit engine state before backend execution succeeds:** `gfx_draw_prepare` is **read-only** on the master context—it never clears `+0x128` or `+0x170` and never claims GPU submission. Only after `metal_incremental_execute` (or `gl_incremental_execute`) returns `EU4_OK` does the caller invoke `gfx_draw_commit_state` to clear `+0x128` and `+0x170`. If backend admission refuses the draw, engine state remains unadvanced.

---

## 3. Established-Boundary Function Headers and Expected Outputs

### 3.1 Recovered Engine Draw Preparation and Commit (`renderer/engine/gfx_draw.hpp`)

```cpp
#ifndef EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
#define EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP

#include <cstddef>
#include <cstdint>

#include "../workload.h"
#include "gfx_set_constant_buffer.hpp"

namespace eu4::re::gfx {

// Verified master-context offsets (docs/knowledge/gfx/types.md).
inline constexpr std::size_t kMasterPrimitiveOffset = 0x08;
inline constexpr std::size_t kMasterVertexCountOffset = 0x64;
inline constexpr std::size_t kMasterShaderOffset = 0x70;
inline constexpr std::size_t kMasterRenderTargetOffset = 0x78;
inline constexpr std::size_t kMasterVertexBuffersOffset = 0x130;
inline constexpr std::size_t kMasterVertexStridesOffset = 0x150;
inline constexpr std::size_t kMasterVertexOffsetsOffset = 0x160;
inline constexpr std::size_t kMasterVertexDirtyOffset = 0x170;

// Caller-owned backing storage for the borrowed pointer arrays inside one
// Eu4DrawOperation (Resolves R07). Lifetime requirement: caller keeps `scratch`
// alive and unmodified through synchronous eu4_workload_admit_operation() and
// *_incremental_execute(); backends copy any needed metadata/bytes during
// execution. No heap allocation or reference counting.
struct GfxDrawScratch {
    Eu4Attribute attributes[32];
    Eu4Uniform uniforms[64];
    Eu4SamplerBinding samplers[16];
    Eu4TextureBinding texture_bindings[16];
    uint8_t uniform_bytes[4096];
    size_t uniform_bytes_used;
};

// Complete state/metadata context required to populate one canonical
// Eu4DrawOperation for the E.0a-selected draw. Explicitly separates recovered
// engine-pointer lookups from not-yet-recovered state supplied by metadata or
// a labeled host fixture.
struct GfxDrawBindingContext {
    uint32_t (*resolve_program)(const void *shader_ptr, void *user) noexcept;
    uint32_t (*resolve_target)(const void *target_ptr, void *user) noexcept;
    uint32_t (*resolve_vertex_buffer)(const void *vb_ptr, void *user) noexcept;
    // Populates linked shader attribute/uniform/sampler/texture bindings and
    // applicable Eu4State for `program_index` into `scratch` and `op`.
    Eu4Status (*populate_bound_state)(uint32_t program_index,
                                      const void *master,
                                      GfxDrawScratch *scratch,
                                      Eu4DrawOperation *op, void *user,
                                      char *reason, size_t reason_size) noexcept;
    void *user;
};

struct GfxDrawPrepared {
    bool has_operation;     // false with EU4_OK iff master+0x70 == nullptr
    bool clear_cb_dirty;    // whether +0x128 should be cleared on commit
    bool clear_vb_dirty;    // whether +0x170 should be cleared on commit
    Eu4Operation operation; // valid iff has_operation == true; borrows `scratch`
};

// Pure preparation: reads verified master-context fields and `ctx`, builds one
// complete canonical Eu4Operation into `out` (borrowing `scratch`), and does
// NOT mutate the master context.
Eu4Status gfx_draw_prepare(const void *const *handle, int32_t count_arg,
                           int32_t first_arg, const GfxDrawBindingContext *ctx,
                           GfxDrawScratch *scratch, GfxDrawPrepared *out,
                           char *reason, size_t reason_size) noexcept;

// Commits CPU-side engine state transitions (+0x128, +0x170) ONLY after the
// backend has admitted and encoded `prepared->operation` with EU4_OK.
void gfx_draw_commit_state(void *const *handle,
                           const GfxDrawPrepared *prepared) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
```

**Expected outputs and postconditions:**
- **Invalid inputs** (null pointers, `first_arg < 0`, `effective_count <= 0`): `gfx_draw_prepare` returns `EU4_INVALID_INPUT`, leaves `out->has_operation = false`, writes `reason`.
- **Null shader (`*(void**)(master + 0x70) == nullptr`):** returns `EU4_OK` with `out->has_operation = false`, `clear_cb_dirty = false`, `clear_vb_dirty = false` (matches original `_GfxDraw` early return).
- **Unmapped/unsupported state:** returns `EU4_UNSUPPORTED`, sets `out->has_operation = false`, leaves master untouched.
- **Complete preparation (`EU4_OK`, `out->has_operation == true`):**
  - Always populates complete effective `attributes`, `uniforms` (reading constant slots `+0xc8` regardless of whether `+0x128` is `0` or `1`), `samplers`, `texture_bindings`, and `state`.
  - Sets `out->clear_cb_dirty = (*(uint8_t*)(master + 0x128) != 0)` and `out->clear_vb_dirty = (*(uint8_t*)(master + 0x170) != 0)` without mutating `master`.
  - All array pointers inside `out->operation.draw` point exclusively into `scratch`.
- **`gfx_draw_commit_state`:** Called only after `*_incremental_execute` returns `EU4_OK`; clears `master + 0x128` iff `clear_cb_dirty` and `master + 0x170` iff `clear_vb_dirty`.

### 3.2 Narrow Incremental Replay Driver (`renderer/adapter.h`)

Do **not** implement a general ordered-to-incremental workload converter (Resolves R08). Extend `renderer/adapter.h` with one narrow driver that admits only workloads within the demonstrated incremental domain (preserving target-backed texture aliasing and distinct allocation identities, and refusing multilevel/compressed sampled textures, mipmapped target-backed sampling, ordered same-slot recreation, and unsupported ops):

```c
/* Replay one workload whose resources and operations lie strictly within the
 * admitted incremental domain. Preserves target-backed texture aliasing and
 * distinct non-recycled allocation indices; refuses any unsupported resource
 * or operation with EU4_UNSUPPORTED before native execution.
 *
 * `omit_operation` == UINT32_MAX executes all operations; a valid operation
 * ordinal suppresses ONLY that specific draw operation as a targeted causality
 * negative control (never silently skipping every draw in a multi-op case). */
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

### 3.3 Independent Qualification & Build Closure (`validation/qualify.py`)

Resolves R09 explicitly:
- **Two distinct qualified outcomes** (reusing existing `eu4-metal-host` / `eu4-gl-host`, no third host binary):
  1. **Incremental backend qualification:** Promotes the existing incremental lifecycle acceptance coverage (`docs/knowledge/renderer/incremental_execution.md`) + E.0a admitted draw through `eu4_replay_*_incremental`.
  2. **Engine-seam qualification:** Drives `gfx_set_constant_buffer` → `gfx_draw_prepare` → `metal_incremental_execute` → `gfx_draw_commit_state` through `eu4-metal-host`, explicitly recording which fields were recovered vs. fixture-supplied.
- **Explicit build-closure update in `validation/qualify.py`:**
  - Add `renderer/engine/gfx_draw.hpp` and `renderer/engine/gfx_draw.cpp` to `ALLOWLIST`; add `renderer/engine/gfx_draw.hpp` to `TRUSTED_ABI`.
  - Update `compile_metal` (and `compile_gl` if GL engine-seam runs) to compile and link `candidate_sources / "renderer/engine/gfx_set_constant_buffer.cpp"` and `candidate_sources / "renderer/engine/gfx_draw.cpp"` alongside `validation/host.mm` and `renderer/adapter_metal.mm`.

---

## 4. Verification, Negative Controls, and LOC Accounting

1. **Repeated-draw dirty-flag control (R05):** Execute 4 consecutive draws: (1) dirty=1, color A → (2) dirty=0, color A (must still render color A, not empty uniforms) → (3) `gfx_set_constant_buffer` sets dirty=1, color B → (4) dirty=0, color B. Verify exact pixels at every step.
2. **Failed-admission non-commit control (R06):** Supply a destroyed buffer/texture index with dirty=1; verify `*_incremental_execute` refuses and `+0x128`/`+0x170` remain `1` because `gfx_draw_commit_state` is not called.
3. **Targeted single-draw omission control (R09):** Set `omit_operation` to the load-bearing draw index (not all draws) and verify pixel difference.
4. **Null-shader early-return & dead-index controls:** `master+0x70 == nullptr` submits zero draws; destroyed buffer/texture indices are refused.
5. **Independent qualification:** Run `validation/qualify.py` from a distinct clean validator checkout (`independent: true`, all mandatory cases `exact`).

**LOC & retirement accounting (`AGENTS.md` §8 — subject to operator approval):**
- **Added:** `renderer/engine/gfx_draw.{hpp,cpp}` (~150–200 LOC scientific); `renderer/adapter.{h,_gl.mm,_metal.mm}` & `validation/host.mm` (~110–150 LOC enabling); `validation/qualify.py` (~50–70 LOC enabling); `tests/` (~100–140 LOC tests).
- **Removed (opportunistic consolidation):** Retire duplicate synthetic incremental driver setup in `tests/` once promoted into `validation/qualify.py` / `eu4_replay_*_incremental` (est. `−60` to `−100` LOC).
- **Net:** ~350–460 LOC (triggers `AGENTS.md` §8 review for `TRUSTED_ABI`/build-closure and cumulative growth).
- **Reused:** `gfx_set_constant_buffer.{hpp,cpp}`, `metal_incremental_*`, `gl_incremental_*`, `eu4_workload_admit_operation`, `adapter_io.h`.
- **Deployment closure impact:** +150–200 LOC (`renderer/engine/gfx_draw.{hpp,cpp}` only).

---

## 5. Compact 5-Field Work Order (Ready Once E.0a & Operator Approval Complete)

```text
Base and objective:
  Accepted origin/redevelopment base (dd523c37) + E.0a note. Implement the
  complete-state _GfxDraw prepare/commit seam and promote incremental execution
  + engine-seam draw into independent qualification in validation/qualify.py.
Scope and owner:
  renderer/engine/gfx_draw.{hpp,cpp}, renderer/adapter.{h,_gl.mm,_metal.mm},
  validation/host.mm, validation/qualify.py (ALLOWLIST/TRUSTED_ABI/compile_*),
  and consolidated tests. No live hooks, no general ordered converter.
Evidence and resources:
  E.0a draw & ABI provenance note; retained incremental acceptance fixtures.
  Requires operator approval for LOC envelope (est. +350-460 net) and new
  validator revision.
Verification:
  4-draw repeated/changed-state dirty-flag control; failed-admission non-commit
  control; targeted single-draw omission; dead-index refusal; independent
  qualification from clean validator checkout.
Stop/report:
  Stop if E.0a draw needs unrecovered state outside declared fixture boundary;
  report SHAs, qualification receipt, added/removed/net LOC, and deployment
  closure delta.
```
