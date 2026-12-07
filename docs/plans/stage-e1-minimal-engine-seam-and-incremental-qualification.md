# Stage E.1 — Minimal Host-Callable Engine Seam and Independent Incremental Qualification

**Status:** Proposed stage plan; requires operator approval (including `ALLOWLIST` / `TRUSTED_ABI` review and bottom-up LOC envelope approval) before implementation.  
**Depends on:** Stage E.0 (confirmed base SHA, selected admitted draw, verified `_GfxDraw` ABI offsets).  
**Unblocks:** Stage E.2 (incremental clear and demand-driven state/resource expansion).

---

## 1. Objective and Scope

Stage E.1 establishes two foundational capabilities without touching live EU4 process takeover:

1. **Minimal host-callable engine seam (`renderer/engine/`):** Implement a recovered engine-facing draw entry (`_GfxDraw`, RVA `0x15ea789`) and minimal engine-context translation layer that maps verified master-context fields (`+0x08` primitive type, `+0x64` vertex count, `+0x70` shader, `+0x78` render target, `+0xc8` constant-buffer slots, `+0x128` constant dirty byte, `+0x130/+0x150/+0x160` vertex buffers, `+0x170` vertex-attrib dirty byte) directly into a canonical `Eu4Operation` (`EU4_OP_DRAW`) and submits it through the **existing** incremental backend (`metal_incremental_execute` / `gl_incremental_execute`).
2. **Independent incremental qualification (`validation/qualify.py`, `validation/host.mm`, `renderer/adapter_*.mm`):** Promote incremental execution from development-only synthetic acceptance to independently qualified status by extending the **existing** trusted native host and adapter—never creating a second renderer, second host executable, or second workload representation.

**Explicit exclusions:** No live `DYLD_INSERT_LIBRARIES` takeover, no `_GfxInit`/`_GfxPresent`, no general dynamic shader/target creation, no `EU4_OP_CLEAR` unless the E.0-selected draw strictly requires it (otherwise slotted in E.2), no changes to the ten existing mandatory ordered qualification cases.

---

## 2. Architectural Design

```mermaid
flowchart TD
  subgraph Trusted["Trusted Validator Boundary (validation/)"]
    qual["validation/qualify.py\n(ALLOWLIST, TRUSTED_ABI, CASES)"]
    host["validation/host.mm\n(existing native host, extended with\n--incremental / --engine-seam mode)"]
  end

  subgraph Shared["Shared Adapters & Contract (renderer/)"]
    adp["renderer/adapter_metal.mm & adapter_gl.mm\n(device/context, command buffer,\nsubmission, readback)"]
    wl["renderer/workload.h / workload.mm\n(eu4_workload_admit_seed,\neu4_workload_admit_operation)"]
  end

  subgraph Candidate["Candidate Scientific Implementation"]
    eng["renderer/engine/gfx_draw.{hpp,cpp}\n(recovered _GfxDraw -> Eu4Operation)"]
    cb["renderer/engine/gfx_set_constant_buffer.{hpp,cpp}\n(EXISTING — reused directly)"]
    mtl["renderer/metal/backend.{h,mm}\n(EXISTING metal_incremental_*)"]
    gl["renderer/gl/backend.{h,c}\n(EXISTING gl_incremental_*)"]
  end

  qual --> host
  host --> adp
  adp --> eng
  adp --> wl
  eng --> cb
  eng -->|"emits canonical Eu4Operation"| adp
  adp --> mtl
  adp --> gl
```

### Alignment With Permanent Boundaries
- **Single backend implementation:** `gfx_draw` never calls Metal or OpenGL APIs directly. It reads verified engine context fields, updates CPU-side dirty flags (`+0x128`, `+0x170`) per the `_GfxDraw` contract, and constructs a canonical `Eu4Operation` (`EU4_OP_DRAW`) that passes through `eu4_workload_admit_operation` and `metal_incremental_execute` / `gl_incremental_execute`.
- **Reuses existing engine reconstructions:** Constant-buffer slot layout (`kWordCountBase = 0xc8`, `kSlotStride = 0x10`, `kDirtyOffset = 0x128`) is imported directly from `renderer/engine/gfx_set_constant_buffer.hpp`—zero duplicated offset constants.
- **Trusted independence preserved:** `validation/qualify.py` compiles `validation/host.mm` and `renderer/adapter_*.mm` from the clean validator checkout and links them against the candidate `ALLOWLIST` (`renderer/engine/*`, `renderer/metal/*`, `renderer/gl/*`). Backend incremental qualification and engine-seam qualification are kept explicitly distinct in case definitions.

---

## 3. Complete Function Headers and Expected Outputs

### 3.1 Recovered Engine Draw Seam (`renderer/engine/gfx_draw.hpp`)

```cpp
#ifndef EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
#define EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP

#include <cstddef>
#include <cstdint>

#include "../workload.h"
#include "gfx_set_constant_buffer.hpp"

namespace eu4::re::gfx {

// Verified master-context offsets from docs/knowledge/gfx/types.md.
// Unknown gaps remain opaque; fields are never invented.
inline constexpr std::size_t kMasterPrimitiveOffset = 0x08;
inline constexpr std::size_t kMasterVertexCountOffset = 0x64;
inline constexpr std::size_t kMasterIndexCountOffset = 0x68;
inline constexpr std::size_t kMasterVertexStrideOffset = 0x6c;
inline constexpr std::size_t kMasterShaderOffset = 0x70;
inline constexpr std::size_t kMasterRenderTargetOffset = 0x78;
inline constexpr std::size_t kMasterViewportOffset = 0xac;
inline constexpr std::size_t kMasterVertexBuffersOffset = 0x130;
inline constexpr std::size_t kMasterVertexStridesOffset = 0x150;
inline constexpr std::size_t kMasterVertexOffsetsOffset = 0x160;
inline constexpr std::size_t kMasterVertexDirtyOffset = 0x170;

// Maps engine object pointers (master+0x70, master+0x78, master+0x130[i])
// to canonical incremental backend indices. Owned by the caller/adapter.
struct EngineResourceMap {
    uint32_t (*resolve_program)(const void *shader_ptr, void *user) noexcept;
    uint32_t (*resolve_target)(const void *target_ptr, void *user) noexcept;
    uint32_t (*resolve_vertex_buffer)(const void *vb_ptr, void *user) noexcept;
    void *user;
};

// Narrow, typed output of translating one recovered _GfxDraw call.
// `submitted == false` with `EU4_OK` represents the original's documented
// null-shader early return (master+0x70 == nullptr: no draw submitted).
struct GfxDrawTranslation {
    bool submitted;
    bool constants_uploaded;   // true iff dirty byte +0x128 was 1 and cleared
    bool attribs_rebound;      // true iff dirty byte +0x170 was 1 and cleared
    Eu4Operation operation;    // valid iff submitted == true
};

// Semantic reimplementation of _GfxDraw (RVA 0x15ea789) translating verified
// master-context state into one canonical Eu4Operation (EU4_OP_DRAW).
//
// Parameters:
//   handle     - pointer to master context pointer (*handle == master base).
//   count_arg  - original RSI: positive overrides master+0x64; <= 0 uses master+0x64.
//   first_arg  - original EDX: first vertex index (>= 0).
//   map        - engine-pointer -> canonical resource-index resolver.
//   out        - receives the translated operation and CPU-side side-effect flags.
//   reason     - diagnostic buffer on non-EU4_OK return.
//   reason_size- capacity of `reason`.
Eu4Status gfx_draw_translate(void *const *handle, int32_t count_arg,
                             int32_t first_arg,
                             const EngineResourceMap *map,
                             GfxDrawTranslation *out, char *reason,
                             size_t reason_size) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
```

**Expected output and postconditions of `gfx_draw_translate`:**
- **Null/invalid arguments** (`handle == nullptr`, `*handle == nullptr`, `map == nullptr`, `out == nullptr`, `first_arg < 0`): returns `EU4_INVALID_INPUT`, leaves master context unmodified, writes non-empty diagnostic to `reason`.
- **Missing shader (`*(void**)(master + 0x70) == nullptr`):** matches original `_GfxDraw` behavior—returns `EU4_OK`, sets `out->submitted = false`, leaves `+0x128` and `+0x170` untouched, submits no draw.
- **Unmapped or unsupported state** (e.g., unknown primitive token at `+0x08`, `resolve_program`/`resolve_target`/`resolve_vertex_buffer` returns `UINT32_MAX`, effective vertex count `<= 0`): returns `EU4_UNSUPPORTED` (or `EU4_INVALID_INPUT` for negative/zero count), does **not** clear `+0x128` or `+0x170`, sets `out->submitted = false`.
- **Admitted draw:**
  - Computes `effective_count = (count_arg > 0) ? count_arg : *(int32_t*)(master + 0x64)`.
  - If `*(uint8_t*)(master + 0x128) != 0`: populates constant-buffer bindings from slots `0..5` (`+0xc8`, stride `0x10`), sets `out->constants_uploaded = true`, and clears `*(uint8_t*)(master + 0x128) = 0`.
  - If `*(uint8_t*)(master + 0x170) != 0`: resolves active vertex buffer slots (`+0x130`, strides `+0x150`, offsets `+0x160`), sets `out->attribs_rebound = true`, and clears `*(uint8_t*)(master + 0x170) = 0`.
  - Populates `out->operation` with `kind = EU4_OP_DRAW`, canonical `program`, `target`, primitive mode, `first = first_arg`, `count = effective_count`, viewport (`+0xac`).
  - Sets `out->submitted = true` and returns `EU4_OK`.

### 3.2 Shared Incremental Replay Adapter Extension (`renderer/adapter.h`)

Extend `renderer/adapter.h` rather than creating a second adapter header:

```c
/* Replay one validated workload through the incremental lifecycle:
 *   1. Derive an incremental seed (programs + targets only) from `workload`.
 *   2. Call gl_prepare_incremental / metal_prepare_incremental.
 *   3. Dynamically create every buffer and sampled texture via
 *      *_incremental_create_buffer / *_incremental_create_texture.
 *   4. Execute every operation via *_incremental_execute (mapping indices).
 *   5. Read back the output target and release via metal_incremental_complete.
 *
 * `omit` prepares the seed and resources, then skips draw operations so the
 * negative control reads back the untouched prepared attachment. */
Eu4Status eu4_replay_gl_incremental(const Eu4Workload *workload,
                                    const char *out_dir,
                                    const Eu4ObservationSchedule *observations,
                                    Eu4GlIdentity *identity, char *reason,
                                    size_t reason_size);

Eu4Status eu4_replay_metal_incremental(
    const Eu4Workload *workload, const char *program_path, bool omit,
    const char *out_dir, const Eu4ObservationSchedule *observations,
    Eu4MetalIdentity *identity, char *reason, size_t reason_size);
```

**Expected output and postconditions:**
- **Return value:** `EU4_OK` iff seed admission, dynamic resource creation, every operation execution, completion (`metal_incremental_complete`), and output readback succeed. Writes `output.bgra` (and any scheduled observation `.bgra` files) to `out_dir` using the exact same `adapter_io.h` writer as ordered replay.
- **Refusal / error propagation:** Any unsupported operation (e.g., `EU4_OP_CLEAR` before E.2, or unsupported texture mip count) returns `EU4_UNSUPPORTED` without leaking native resources and writes no spurious output image.
- **Omission negative control (`omit == true`):** Prepares seed, creates buffers/textures, skips `EU4_OP_DRAW`, calls `metal_prepare_readback` + `metal_incremental_complete`, and writes the untouched attachment so the validator can verify pixel-level draw causality.
- **No duplication:** Reuses `eu4_gl_context_open`, Metal device/queue setup, derived program loading, and `adapter_io.h` readback from `renderer/adapter_gl.mm` and `renderer/adapter_metal.mm`.

### 3.3 Independent Qualification Extension (`validation/qualify.py`)

Add two explicit case kinds in `validation/qualify.py` without altering the ten existing mandatory ordered cases:
- `"metal-incremental"` / `"gl-incremental"`: invokes the existing `eu4-metal-host` / `eu4-gl-host` with `--incremental` (calling `eu4_replay_*_incremental`), verifying exact pixel match against the trusted reference, paired `--omit` negative control, and stale/dead-index refusal control.
- `"engine-draw-seam"`: invokes `eu4-metal-host --engine-seam` (or `eu4-function-host` if purely CPU-side translation is isolated first, then `eu4-metal-host --engine-seam` for end-to-end `_GfxDraw` → `metal_incremental_execute` → readback) on a clearly labeled synthetic or authentic-derived fixture.

**`ALLOWLIST` & `TRUSTED_ABI` review delta:**
- Add `renderer/engine/gfx_draw.hpp` and `renderer/engine/gfx_draw.cpp` to `ALLOWLIST`.
- Add `renderer/engine/gfx_draw.hpp` to `TRUSTED_ABI` (requires new approved validator commit).

---

## 4. Verification and Negative Controls

1. **Positive backend incremental control:** Authentic workload (`sprite` or E.0-selected draw) replayed via `eu4_replay_metal_incremental` produces `0` mismatched pixels against the trusted reference.
2. **Positive engine-seam control:** Populating a master context via `gfx_set_constant_buffer` + verified vertex/shader/target offsets and calling `gfx_draw_translate` → `metal_incremental_execute` produces the exact expected image and clears `+0x128` and `+0x170`.
3. **Omission negative control:** Running with `--omit` (or null shader at `+0x70`) submits zero draws and differs from the reference across the drawn pixels.
4. **Stale/dead identity negative control:** Attempting to draw with a destroyed buffer/texture index returns `EU4_INVALID_INPUT` / `EU4_UNSUPPORTED` without corrupting backend state.
5. **Independent qualification:** Run `validation/qualify.py` from a distinct clean validator checkout against the immutable candidate commit; verify `independent: true` and all mandatory cases `exact`.

**Estimated bottom-up LOC envelope (subject to operator approval before coding):**
- `renderer/engine/gfx_draw.{hpp,cpp}`: ~140–190 LOC (scientific)
- `renderer/adapter.{h,_gl.mm,_metal.mm}` & `validation/host.mm`: ~120–170 LOC (enabling)
- `validation/qualify.py`: ~50–80 LOC (enabling)
- Tests (`tests/`): ~120–160 LOC (tests)
- **Estimated total net:** ~430–600 LOC (triggers `AGENTS.md` §8 prior operator approval; must be reconciled against the `36,030` base census).

---

## 5. Compact 5-Field Work Order (Ready for Execution Once Approved)

```text
Base and objective:
  Accepted origin/redevelopment base (confirm dd523c37). Implement one
  host-callable recovered _GfxDraw seam driving existing incremental backends
  and independently qualify incremental execution in validation/qualify.py.
Scope and owner:
  renderer/engine/gfx_draw.{hpp,cpp}, renderer/adapter.{h,_gl.mm,_metal.mm},
  validation/host.mm, validation/qualify.py, and targeted tests. No live
  takeover, no EU4_OP_CLEAR unless E.0 proved required, no new host binary.
Evidence and resources:
  E.0-selected admitted draw and verified _GfxDraw ABI note; label synthetic
  engine-context fields honestly. Requires operator LOC & TRUSTED_ABI approval
  (est. 430-600 net LOC).
Verification:
  Exact pixel match via eu4_replay_metal_incremental and engine-seam draw;
  --omit and null-shader negative controls; destroyed-index refusal; full
  independent qualification from distinct clean validator checkout.
Stop/report:
  Stop if E.0 draw requires dynamic program/target creation or unverified
  master-context fields outside scope; report commit SHAs, qualification
  receipt, LOC delta by responsibility, and remaining limitations.
```
