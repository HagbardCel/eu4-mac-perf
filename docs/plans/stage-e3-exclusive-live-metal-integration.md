# Stage E.3 — Exclusive Live Metal Integration (E.3a / E.3b / E.3c)

**Status:** Proposed stage plan; requires explicit operator authorization for both implementation and every live EU4 launch under BetterDisplay background isolation.  
**Depends on:** Stage E.0 (ABI/trampoline verification, scoped `BuildGLSL` corpus), Stage E.1 (qualified incremental seam), Stage E.2 (incremental clear + dynamic target/program creation).  
**Unblocks:** Stage E.4 & Phase F (representative scope expansion and correspondence-verified acceptance).

---

## 1. Objective and Scope

Stage E.3 achieves the first exclusive, in-process Metal execution inside the real x86-64 EU4 binary under Rosetta—**with zero OpenGL/Metal interoperability and zero silent skipping of consequential unsupported calls**.

To avoid an all-or-nothing cliff on the first live frame without corrupting CPU/GPU state, E.3 is divided into three observable **evidence milestones** (not separate runtime flags or separate renderers):

- **E.3a — Ownership and Initialization:** Prove the exclusive initialization seam (`_GfxGetGraphicsSettings`, `_GfxInit`, `_GfxSetBlendState`, `_GfxSetDepthStencilState`, `_GfxSetRasterizerState`, `_GfxShutdown`, plus `_GfxReset` / `_GfxOnResetMasterContext` if reached), `CAMetalLayer` child-view handoff, master-context postconditions (`0x198` bytes, `+0x180` backend context, default headers `+0x80/+0x88/+0x90`, fallback texture `+0x98`), and clean shutdown/failure cleanup.
- **E.3b — First Engine-Driven Live GPU Checkpoint:** Execute at least one real engine-originated clear or draw through the patched `_GfxClear`/`_GfxDraw` seam into the shared `metal_incremental_execute` backend against a real Metal target, retain the completed readback and input correspondence, and stop cleanly at the first consequential unsupported operation.
- **E.3c — First Complete Live Presentation:** Execute a selected bounded frame through actual engine `_GfxPresent` (`CAMetalLayer.nextDrawable`, command-buffer commit, `presentDrawable:`, completion observation, and `metal_incremental_complete`) with zero omitted required operations and zero GL fallback.

### Non-Negotiable Safety Policy for Unsupported Live Calls
- **Reject blanket skip-and-continue (`--diagnostic-refuse-unsupported`)**: Returning invented error codes or skipping draws/creates/resolves after exclusive Metal takeover corrupts downstream engine pointers and sampled textures.
- **Two-source gap discovery**: Enumerate missing calls, states, formats, and shaders on **separate authorized original-GL observation runs** (where original GL keeps downstream state valid), reproduce isolated gaps in host fixtures, and keep exclusive Metal runs strictly fail-stop at the first consequential unsupported call.

---

## 2. Architectural Design

```mermaid
flowchart TD
  eu4["EU4 x86-64 Process (Rosetta)\nAuthorized BetterDisplay Isolation"]
  patch["Thin Live Interpose / Patch Shim\nrenderer/live/eu4_metal_live.mm\n(patches verified RVAs only)"]
  init["Exclusive Init & Ownership\n_GfxGetGraphicsSettings, _GfxInit,\n_GfxShutdown, CAMetalLayer handoff"]
  eng["Recovered Engine Semantics (SHARED)\nrenderer/engine/gfx_*.{hpp,cpp}"]
  reg["Live Pointer -> Canonical Index Registry\n(owned by live adapter; never in GL-name fields)"]
  mtl["Shared Metal Incremental Backend (ONE IMPL)\nrenderer/metal/backend.{h,mm}\nmetal_prepare_incremental / metal_incremental_*"]
  pres["Adapter-Owned Presentation\n_GfxPresent -> nextDrawable,\ncommit, presentDrawable:, complete"]

  eu4 --> patch
  patch --> init
  patch --> eng
  init --> mtl
  eng --> reg
  reg -->|"canonical Eu4Operation"| mtl
  patch --> pres
  pres -->|"metal_incremental_complete"| mtl
```

### Alignment With `docs/knowledge/gfx/metal-init-interface.md`
- **No GL calls after takeover:** `_GfxInit` never calls `SDL_GL_*`, `_glewInit`, `glGet*`, `InitOpenGLConversionTables`, or `GetOpenGLContext*`.
- **Single layer and queue:** The bootstrap child-view `CAMetalLayer` is handed off once to the live adapter (`adopt`); init never creates a second layer, second hosting view, or second live `MTLCommandQueue`.
- **GPU ownership stays in Metal:** Engine headers (`0x44` texture, `0x78` shader, `0x0c` VB, `0x08` IB, `0x48`/`0x4c`/`0x2c` states) stay engine-allocator owned; Metal object references are **never** stuffed into 32-bit GL-name fields. They live in the adapter's pointer-keyed metadata table mapping engine pointers to canonical incremental backend indices.
- **No disk serialization in the live loop:** Live `_GfxDraw` / `_GfxClear` emit in-memory `Eu4Operation` structs directly into `metal_incremental_execute`.

---

## 3. Complete Function Headers and Expected Outputs

### 3.1 Live Metal Adapter Context (`renderer/live/metal_live_adapter.h`)

```c
#ifndef EU4_METAL_LIVE_ADAPTER_H
#define EU4_METAL_LIVE_ADAPTER_H

/* Exclusive live adapter for in-process EU4 Metal execution.
 *
 * Owns the CAMetalLayer handoff, MTLDevice, MTLCommandQueue, active frame
 * command buffer, drawable presentation, engine-pointer -> canonical-index
 * metadata table, and pre-warmed translated program lookup.
 *
 * Delegates all rendering semantics and GPU resource preparation to the single
 * shared Metal incremental backend (renderer/metal/backend.h). Never calls
 * OpenGL and never falls back to original GL.
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include "../metal/backend.h"
#include "../workload.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct Eu4LiveMetalAdapter Eu4LiveMetalAdapter;

typedef struct {
    const char *prepared_program_dir; /* E.0 offline-prepared translated corpus */
    const char *checkpoint_out_dir;   /* optional E.3b readback output directory */
    uint32_t max_supported_ops;       /* 0 = unbounded; >0 = explicit E.3b stop boundary */
} Eu4LiveMetalConfig;

typedef struct {
    uint64_t ops_executed;
    uint64_t frames_presented;
    uint32_t last_supported_target;
    bool stopped_on_unsupported;
    char stop_reason[512];
} Eu4LiveMetalReport;

/* E.3a: Adopt the existing child-view CAMetalLayer (never creates a second
 * layer or view), ensure layer.device is populated, create the single
 * MTLCommandQueue, prepare the empty incremental Metal backend seed, and
 * initialize the engine-pointer registry.
 *
 * Returns EU4_INVALID_INPUT if `layer == nil` or `out == NULL`.
 * On failure, releases every Metal object created before failure exactly once
 * and leaves `*out == NULL`. */
Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer,
                               const Eu4LiveMetalConfig *config,
                               Eu4LiveMetalAdapter **out, char *reason,
                               size_t reason_size);

/* E.3b: Execute one engine-translated Eu4Operation against the shared
 * incremental backend, lazily acquiring the current frame's MTLCommandBuffer
 * on the first admitted operation of a frame.
 *
 * On any consequential unsupported operation: records `stop_reason` in the
 * adapter report, flushes/retains the last trustworthy pre-contamination
 * checkpoint if requested, and returns EU4_UNSUPPORTED so the caller stops
 * cleanly at the nearest safe ownership boundary. */
Eu4Status eu4_live_metal_submit_op(Eu4LiveMetalAdapter *adapter,
                                   const Eu4Operation *op, char *reason,
                                   size_t reason_size);

/* E.3b: Optional checkpoint readback of `target_index` before stopping or
 * before presentation. Uses metal_prepare_readback on the active command
 * buffer, commits, waits for completion, writes top-left BGRA8 to
 * `checkpoint_out_dir`, and calls metal_incremental_complete. */
Eu4Status eu4_live_metal_checkpoint_readback(Eu4LiveMetalAdapter *adapter,
                                             uint32_t target_index,
                                             const char *label, char *reason,
                                             size_t reason_size);

/* E.3c: Adapter-owned presentation boundary corresponding to _GfxPresent.
 * Acquires the next CAMetalDrawable, blits/presents the bound back-buffer
 * target into the drawable, commits the active command buffer, observes
 * completion (safe initial one-command-buffer baseline), and releases it via
 * metal_incremental_complete. Does NOT fabricate an ordered EU4_OP_FRAME. */
Eu4Status eu4_live_metal_present(Eu4LiveMetalAdapter *adapter, char *reason,
                                 size_t reason_size);

/* Query cumulative execution/stop diagnostics. */
void eu4_live_metal_get_report(const Eu4LiveMetalAdapter *adapter,
                               Eu4LiveMetalReport *out);

/* E.3a: Release the incremental Metal backend, all pointer-registry metadata,
 * the single MTLCommandQueue, and the adapter handle. Safe after partial init. */
void eu4_live_metal_shutdown(Eu4LiveMetalAdapter *adapter);

#ifdef __cplusplus
}
#endif
#endif
```

### 3.2 Exclusive Engine Init & Lifecycle Entry Points (`renderer/engine/gfx_init_metal.hpp`)

```cpp
#ifndef EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP
#define EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP

#include <cstdint>

namespace eu4::re::gfx {

// Implements the metal-init-interface.md contract for _GfxGetGraphicsSettings.
// Uses a temporary MTLCreateSystemDefaultDevice() (released before return),
// writes byte +0x10 = 1, anisotropy +0x14 = 0, immediates +0x18/+0x20, and
// emits 0xc-byte sample records only for counts accepted by
// supportsTextureSampleCount:.
void gfx_get_graphics_settings_metal(void *settings_out) noexcept;

// Implements the metal-init-interface.md contract for _GfxInit.
// Allocates/initializes the 0x198-byte master block (stored at offset 0 and
// gMasterContext), installs Eu4LiveMetalAdapter* at +0x180, populates window
// (+0x178), size (+0xa0/+0xa4), viewport (+0xac), default state headers
// (+0x80/+0x88/+0x90), fallback texture (+0x98), clears dirty/wireframe bytes
// (+0x128/+0x170/+0x194) and current shader (+0x70 = nullptr).
//
// Postcondition:
//   On success: *success_byte = 1, returns master pointer.
//   On failure: *success_byte = 0, frees any unattached engine headers and
//   calls eu4_live_metal_shutdown once; returned block is safe for caller
//   cleanup.
void *gfx_init_metal(void *sdl_window, const void *init_desc,
                     void *adopted_layer, uint8_t *success_byte) noexcept;

// Releases default state headers, fallback header, and +0x180 adapter once.
void gfx_shutdown_metal(void *master) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP
```

**Expected outputs and postconditions:**
- **E.3a (`gfx_init_metal` / `gfx_shutdown_metal`):** Returns non-null `0x198`-byte master with `*success_byte == 1`, zero GL calls invoked, `+0x180` holding `Eu4LiveMetalAdapter *`, `+0x70 == nullptr`. On failure (e.g., `adopted_layer == nil`), `*success_byte == 0`, zero leaked Metal objects, zero dangling engine headers.
- **E.3b (`eu4_live_metal_submit_op` + `eu4_live_metal_checkpoint_readback`):** Executes real engine-originated operations through `metal_incremental_execute`, writes verifiable top-left BGRA8 readback + `Eu4LiveMetalReport` JSON before stopping cleanly on the first consequential unsupported call or `max_supported_ops` boundary.
- **E.3c (`eu4_live_metal_present`):** Presents one complete bounded frame to the `CAMetalLayer` drawable on the isolated BetterDisplay screen, increments `frames_presented`, observes command-buffer completion (`MTLCommandBufferStatusCompleted`), and releases the command buffer via `metal_incremental_complete`.

---

## 4. Verification and Negative Controls

1. **Host-side unit/integration controls (before any live launch):**
   - `eu4_live_metal_adopt(nil, ...)` returns `EU4_INVALID_INPUT` and leaks zero Metal objects.
   - `gfx_init_metal` failure path sets `*success_byte = 0` and cleans up partial allocations.
   - Submitting an unsupported operation sets `stopped_on_unsupported = true`, populates `stop_reason`, and refuses subsequent operations rather than continuing with corrupted state.
2. **E.3a live verification (authorized BetterDisplay run):** Verify loaded libraries, zero GL context creation, master postconditions, clean termination, and restored display/settings.
3. **E.3b live verification:** Retain pre-contamination readback image, input/resource correspondence witness, and exact stop location; verify omission control (suppressing the engine draw changes the checkpoint pixels).
4. **E.3c live verification:** Complete bounded frame presented with `MTLCommandBufferStatusCompleted`, zero skipped required draws, and clean process teardown.

**Estimated bottom-up LOC envelope (new live adapter subsystem — requires explicit `AGENTS.md` §8 approval before coding):**
- `renderer/live/metal_live_adapter.{h,mm}` + thin RVA patch shim: ~350–500 LOC (scientific + enabling)
- `renderer/engine/gfx_init_metal.{hpp,cpp}`: ~200–300 LOC (scientific)
- Host tests & BetterDisplay live verification controls: ~180–250 LOC (tests)
- **Estimated total net:** ~730–1,050 LOC (must be split into separately approved E.3a, E.3b, E.3c work orders, each reconciled against the aggregate census and deployment-closure view).

---

## 5. Compact 5-Field Work Order (Template for E.3a First Slice)

```text
Base and objective:
  Accepted E.2 commit. Implement E.3a exclusive Metal initialization seam
  (_GfxGetGraphicsSettings, _GfxInit, default state/fallback headers,
  _GfxShutdown, CAMetalLayer handoff) with zero GL context creation.
Scope and owner:
  renderer/live/metal_live_adapter.{h,mm}, renderer/engine/gfx_init_metal.{hpp,cpp},
  thin RVA init patch shim, and host failure/postcondition tests. No draw
  skipping, no GL fallback, no E.3c presentation yet.
Evidence and resources:
  docs/knowledge/gfx/metal-init-interface.md, E.0 ABI verification note,
  authorized BetterDisplay background launch lease (separate approval).
  Requires operator approval for new live adapter and LOC envelope.
Verification:
  Host tests for nil-layer refusal, partial-init cleanup, and master offsets;
  authorized live E.3a run confirming zero GL init calls, master postconditions,
  clean process exit, and unchanged host display/settings.
Stop/report:
  Stop at first unverified indirect call inside _GfxInit or unexpected caller
  reading +0x180 as GL; report exact RVA, commit SHA, LOC delta, and deployment
  closure measurement.
```
