# Stage E.2 — Incremental Clear and Demand-Driven Resource/State Expansion

**Status:** Proposed stage plan; requires operator approval and bottom-up LOC estimate before implementation.  
**Depends on:** Stage E.1 (independently qualified incremental execution and minimal `_GfxDraw` seam).  
**Unblocks:** Stage E.3 (exclusive live Metal initialization, checkpoint, and presentation).

---

## 1. Objective and Scope

Stage E.2 closes the exact incremental backend and engine-state gaps demanded by the next real rendering sequence (multi-operation clear + draw + dynamic target/program creation), **strictly on demand**:

1. **Incremental `EU4_OP_CLEAR` (`_GfxClear`, RVA `0x15ea552`):** Remove the current incremental refusal for `EU4_OP_CLEAR` in `renderer/gl/backend.c` and `renderer/metal/backend.mm` by reusing the existing ordered clear execution path and `eu4_workload_admit_operation`, and add the recovered `_GfxClear` engine seam in `renderer/engine/`.
2. **Dynamic program and target creation on the incremental path:** Live EU4 creates shaders (`_GfxCreateShader` / `_GfxLinkShader`) and render targets (`_GfxCreateRenderTargetTexture`) *after* `_GfxInit`, whereas `metal_prepare_incremental` currently declares all programs and targets up front in the seed. Add narrow incremental program and target creation entry points using the exact same non-recycled index allocation model as `metal_incremental_create_buffer` / `metal_incremental_create_texture`.
3. **Demand-driven engine state/resource setters (`renderer/engine/`):** Implement only the `_Gfx*` setters directly consumed by the E.3a/E.3b target scope (`_GfxSetViewPort`, `_GfxSetRenderTarget`, `_GfxSetShader`, `_GfxSetVertexBuffers`, `_GfxSetIndexBuffer`, `_GfxSetPrimitiveType`, `_GfxSetTextures`, `_GfxCreateVertexBuffer`/`_GfxUpdateVertexBuffer`/`_GfxDestroyVertexBuffer`, `_GfxCreateIndexBuffer`/`_GfxUpdateIndexBuffer`/`_GfxDestroyIndexBuffer`), reusing existing verified offsets in `docs/knowledge/gfx/types.md`.

**Explicit exclusions:** No live process injection or `CAMetalLayer` takeover (E.3), no speculative implementation of all 92 `_Gfx*` functions, no runtime GLSL compiler, no `_GfxResolve`/blit unless demanded by the selected E.3b checkpoint.

---

## 2. Architectural Design

```mermaid
flowchart TD
  subgraph Engine["renderer/engine/ (Recovered EU4 State & Calls)"]
    setters["Demand-driven setters\n_GfxSetViewPort, _GfxSetShader,\n_GfxSetRenderTarget, _GfxSetVertexBuffers,\n_GfxSetPrimitiveType, _GfxSetTextures"]
    clear_eng["_GfxClear (RVA 0x15ea552)\ngfx_clear_translate()"]
    draw_eng["_GfxDraw / _GfxDrawIndexed\ngfx_draw_translate() (from E.1)"]
  end

  subgraph Contract["renderer/workload.{h,mm} (Shared Admission)"]
    admit["eu4_workload_admit_operation()\n(EXISTING — validates EU4_OP_CLEAR,\nEU4_OP_DRAW, BUFFER/TEXTURE ops)"]
  end

  subgraph Backends["Shared Backends (Ordered + Incremental Reuse Same Core)"]
    mtl["renderer/metal/backend.{h,mm}\n+ metal_incremental_create_program()\n+ metal_incremental_create_target()\n+ EU4_OP_CLEAR in metal_incremental_execute()"]
    gl["renderer/gl/backend.{h,c}\n+ gl_incremental_create_program()\n+ gl_incremental_create_target()\n+ EU4_OP_CLEAR in gl_incremental_execute()"]
  end

  setters -->|"mutates verified master offsets"| clear_eng
  setters -->|"mutates verified master offsets"| draw_eng
  clear_eng -->|"EU4_OP_CLEAR"| admit
  draw_eng -->|"EU4_OP_DRAW"| admit
  admit --> mtl
  admit --> gl
```

### Zero-Duplication Rules
- **One clear implementation:** `metal_incremental_execute` and `gl_incremental_execute` dispatch `EU4_OP_CLEAR` to the *same* internal clear helper already used by `metal_execute_operation` and `gl_execute_operation`. Color/depth/stencil masks, scissor rectangle, and clear values follow identical semantics.
- **One resource-lifetime invariant:** Dynamically created programs and targets earn strictly monotonic, non-recycled `uint32_t` indices, matching `metal_incremental_create_buffer` and `metal_incremental_create_texture`. Destroyed indices stay dead forever.
- **No seed-table mutation:** Dynamic allocations extend the backend's internal runtime descriptor tables; the caller's original seed `Eu4Workload` remains immutable.

---

## 3. Complete Function Headers and Expected Outputs

### 3.1 Dynamic Incremental Program and Target Creation (`renderer/metal/backend.h` & `renderer/gl/backend.h`)

```c
/* Dynamically register one translated program into an incremental Metal
 * context after preparation. Structural admission runs before any Metal
 * object is allocated; pipeline compilation remains lazy at first use.
 * `program_desc` and `metal_program` metadata/bytes are copied into backend-
 * owned storage so the caller need not keep them alive after return. */
Eu4Status metal_incremental_create_program(
    Eu4MetalResources *resources, const Eu4Program *program_desc,
    const Eu4MetalProgram *metal_program, uint32_t *index, char *reason,
    size_t reason_size);

/* Dynamically allocate one offscreen render target (colour + optional
 * depth/stencil attachment) into an incremental Metal context. Supported
 * formats and initialization modes match the ordered target contract. */
Eu4Status metal_incremental_create_target(Eu4MetalResources *resources,
                                          const Eu4Target *target,
                                          uint32_t *index, char *reason,
                                          size_t reason_size);

/* Destroy a dynamically created target; its index remains permanently dead. */
Eu4Status metal_incremental_destroy_target(Eu4MetalResources *resources,
                                           uint32_t index, char *reason,
                                           size_t reason_size);
```

Matching OpenGL reference declarations in `renderer/gl/backend.h`:

```c
Eu4Status gl_incremental_create_program(Eu4GlResources *resources,
                                        const Eu4Program *program_desc,
                                        uint32_t *index, char *reason,
                                        size_t reason_size);

Eu4Status gl_incremental_create_target(Eu4GlResources *resources,
                                       const Eu4Target *target,
                                       uint32_t *index, char *reason,
                                       size_t reason_size);

Eu4Status gl_incremental_destroy_target(Eu4GlResources *resources,
                                        uint32_t index, char *reason,
                                        size_t reason_size);
```

**Expected output and postconditions:**
- **Ordered-context guard:** Calling any `*_incremental_create_*` or `*_incremental_destroy_*` on an ordered context returns `EU4_INVALID_INPUT` without modifying state.
- **Sticky-failure guard:** If a prior terminal native preparation failure occurred, returns `EU4_EXECUTION_ERROR` immediately.
- **Preflight refusal (nonterminal):** Invalid dimensions (`0`), unsupported pixel format, unsupported shader attribute/uniform/sampler binding, or null required pointers return `EU4_INVALID_INPUT` or `EU4_UNSUPPORTED`, write a precise diagnostic to `reason`, allocate **zero** native GPU objects, and leave `*index` untouched and the context usable.
- **Success (`EU4_OK`):** Writes the newly assigned monotonic `uint32_t` index to `*index`. The resource is immediately addressable by subsequent `Eu4Operation` records (`EU4_OP_DRAW`, `EU4_OP_CLEAR`, or as a sampled target-backed texture).
- **Destruction (`*_destroy_target`):** Refuses out-of-range, seed-owned (if protected), or already-destroyed indices with `EU4_INVALID_INPUT`; on `EU4_OK`, releases native attachment storage and marks the index permanently dead (`Eu4Liveness == 0`).

### 3.2 Incremental `EU4_OP_CLEAR` Execution (`metal_incremental_execute` / `gl_incremental_execute`)

No new public function header is required—`metal_incremental_execute` and `gl_incremental_execute` already accept `const Eu4Operation *operation`.

**Updated behavior for `operation->kind == EU4_OP_CLEAR`:**
- **Admission:** Calls `eu4_workload_admit_operation` against the live runtime tables (validating target liveness, clear mask subset of `EU4_CLEAR_COLOR | EU4_CLEAR_DEPTH | EU4_CLEAR_STENCIL`, valid scissor bounds if enabled).
- **Pre-association refusal (nonterminal):** Unsupported clear combinations (e.g., depth/stencil clear on a target with no depth/stencil attachment, or unsupported color write mask if outside backend domain) return `EU4_UNSUPPORTED` *before* associating `command`, leaving the context usable.
- **Execution (`EU4_OK`):** Associates `command` under the existing one-command-buffer rule, ensures target lazy initialization, encodes the exact clear (respecting color/depth/stencil masks and optional scissor rectangle), and leaves all unrelated master/pipeline state intact.

### 3.3 Recovered `_GfxClear` Engine Seam (`renderer/engine/gfx_clear.hpp`)

```cpp
#ifndef EU4_RE_RECONSTRUCTION_GFX_CLEAR_HPP
#define EU4_RE_RECONSTRUCTION_GFX_CLEAR_HPP

#include <cstddef>
#include <cstdint>

#include "../workload.h"
#include "gfx_draw.hpp"

namespace eu4::re::gfx {

// Verified _GfxClear (RVA 0x15ea552) flag bits and clear parameters.
// Exact bit assignments must be cross-checked against sealed decompilation
// before enabling non-zero flags.
struct GfxClearArgs {
    uint32_t flags;           // selects color / depth / stencil clear
    float color_rgba[4];      // clear color in [0, 1]
    float depth;              // clear depth value
    uint8_t stencil;          // clear stencil value
    bool use_viewport_scissor;// matches optional glScissor(master+0xac) branch
};

// Semantic reimplementation of _GfxClear (RVA 0x15ea552).
// Preserves the original's mask-save/restore semantics: the clear forces
// color/depth/stencil write masks as specified by `args`, without mutating
// the master context's retained blend/depth-stencil snapshots (+0x0c/+0x30).
Eu4Status gfx_clear_translate(void *const *handle, const GfxClearArgs *args,
                              const EngineResourceMap *map,
                              Eu4Operation *out_op, char *reason,
                              size_t reason_size) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_CLEAR_HPP
```

**Expected output and postconditions of `gfx_clear_translate`:**
- **Invalid/unmapped input:** Null `handle`/`*handle`/`args`/`map`/`out_op`, unknown flag bits, or unmapped current target (`*(void**)(master + 0x78)`) returns `EU4_INVALID_INPUT` or `EU4_UNSUPPORTED` with diagnostic in `reason`.
- **Admitted clear (`EU4_OK`):** Populates `*out_op` with `kind = EU4_OP_CLEAR`, resolved target index, exact `Eu4Clear` mask/color/depth/stencil values, and scissor rectangle derived from `master + 0xac` when `use_viewport_scissor == true`.
- **State preservation invariant:** Master context snapshots (`+0x0c`, `+0x30`, `+0x54`) and dirty bytes (`+0x128`, `+0x170`) are **unmodified** after return, matching the original `_GfxClear` save/restore sequence (`_glColorMask` / `_glDepthMask` / `_glStencilMask` restore).

### 3.4 Demand-Driven Engine State Setters (`renderer/engine/gfx_state_setters.hpp`)

```cpp
#ifndef EU4_RE_RECONSTRUCTION_GFX_STATE_SETTERS_HPP
#define EU4_RE_RECONSTRUCTION_GFX_STATE_SETTERS_HPP

#include <cstdint>

namespace eu4::re::gfx {

struct GfxViewport {
    float x;
    float y;
    float width;
    float height;
    float min_depth;
    float max_depth;
};

// Each setter mutates only the verified master-context offsets recorded in
// docs/knowledge/gfx/types.md. No GL or Metal API is called here.
void gfx_set_primitive_type(void *const *handle, uint32_t primitive_token) noexcept;
void gfx_set_viewport(void *const *handle, const GfxViewport *vp) noexcept;
void gfx_set_shader(void *const *handle, void *shader_ptr) noexcept;
void gfx_set_render_target(void *const *handle, void *target_ptr) noexcept;
void gfx_set_vertex_buffer_slot0(void *const *handle, void *vb_ptr,
                                 uint32_t vertex_count, uint32_t stride,
                                 uint32_t offset) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_STATE_SETTERS_HPP
```

**Expected output and postconditions:**
- `gfx_set_primitive_type`: writes `primitive_token` to `master + 0x08`.
- `gfx_set_viewport`: writes `0x18` bytes (`GfxViewport`) to `master + 0xac..+0xc3` (matching `_GfxGetViewPort` consumer layout).
- `gfx_set_shader`: writes `shader_ptr` to `master + 0x70` and sets dirty byte `master + 0x128 = 1` (per `types.md`).
- `gfx_set_render_target`: writes `target_ptr` to `master + 0x78`.
- `gfx_set_vertex_buffer_slot0`: writes `vb_ptr` (`+0x130`), `vertex_count` (`+0x64`), `stride` (`+0x6c`, `+0x150`), `offset` (`+0x160`), and sets dirty byte `master + 0x170 = 1`.

---

## 4. Verification and Negative Controls

1. **Load-bearing clear control:** Draw non-trivial geometry into a target, execute `EU4_OP_CLEAR` (full and scissored) over that non-trivial image, and draw again; verify exact match between GL and Metal (`0` mismatched pixels). Never test clear solely on an already-identical attachment.
2. **Clear omission negative control:** Omitting `EU4_OP_CLEAR` leaves prior draw pixels visible and fails pixel comparison against the expected output.
3. **Mask-restoration control:** Verify that `gfx_clear_translate` leaves master blend/depth/stencil snapshots untouched.
4. **Dynamic lifecycle controls:** Dynamically create a target and translated program after `metal_prepare_incremental`, render into it, sample it in a second draw, destroy the target, and verify that any subsequent reference to the destroyed target index is refused (`EU4_INVALID_INPUT`).
5. **Independent qualification:** Extend `validation/qualify.py` (`ALLOWLIST` / `TRUSTED_ABI` updated for `gfx_clear.hpp` and `gfx_state_setters.hpp`) and run an independent aggregate qualification from a clean validator checkout.

**Estimated bottom-up LOC envelope (subject to operator approval before coding):**
- `renderer/metal/backend.{h,mm}` & `renderer/gl/backend.{h,c}`: ~180–260 LOC (scientific)
- `renderer/engine/gfx_clear.{hpp,cpp}` & `gfx_state_setters.{hpp,cpp}`: ~160–220 LOC (scientific)
- `tests/` & `validation/qualify.py`: ~150–210 LOC (enabling + tests)
- **Estimated total net:** ~490–690 LOC (triggers `AGENTS.md` §8 prior operator approval; split into E.2a clear + E.2b dynamic target/program if cleaner for review, without circumventing cumulative accounting).

---

## 5. Compact 5-Field Work Order (Ready for Execution Once Approved)

```text
Base and objective:
  Accepted E.1 commit. Enable incremental EU4_OP_CLEAR (_GfxClear), dynamic
  incremental program/target creation, and demand-driven engine setters needed
  for E.3a/E.3b, reusing existing ordered clear and admission code.
Scope and owner:
  renderer/metal/backend.{h,mm}, renderer/gl/backend.{h,c},
  renderer/engine/gfx_clear.{hpp,cpp}, renderer/engine/gfx_state_setters.{hpp,cpp},
  validation/qualify.py, and targeted tests. No live process hooks or present.
Evidence and resources:
  docs/knowledge/gfx/state/_GfxClear.md, docs/knowledge/gfx/types.md, and
  existing ordered clear fixtures. Requires operator LOC & TRUSTED_ABI approval.
Verification:
  Load-bearing full and scissored clear over non-trivial prior draw (GL vs
  Metal exact); clear omission negative control; dynamic program/target create
  and dead-index refusal; independent qualification on frozen closure.
Stop/report:
  Stop if _GfxClear flag encoding or target format requires unverified sealed
  decompilation; report commit SHAs, receipt, LOC delta, and exact blocker.
```
