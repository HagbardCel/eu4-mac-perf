# Stage E.3 — Exclusive Live Metal Integration (E.3a / E.3b / E.3c)

**Status:** Proposed stage plan; requires explicit operator authorization for implementation and for a bounded live EU4 session under `AGENTS.md` §12 (autonomous experiments permitted within an authorized session and scope; no automatic extension).  
**Depends on:** Stage E.0b (scoped `BuildGLSL` discovery), Stage E.1, Stage E.2 (empty live seed + dynamic program/target tables).  
**Unblocks:** Stage E.4 & Phase F.

---

## 1. Objective and Evidence Milestones

Stage E.3 achieves exclusive in-process Metal execution inside x86-64 EU4 under Rosetta—**zero OpenGL/Metal interop, zero silent skipping of consequential unsupported calls**.

E.3a, E.3b, and E.3c are **evidence milestones within a demand-driven integration loop** (not rigid feature buckets or runtime modes). If the first real frame requires a capability listed under E.4 (e.g., indexed draw, texture update, resolve), that capability is pulled forward on demand rather than blocked by stage numbering (Resolves R22):

- **E.3a — Exclusive Ownership and Initialization:** Prove the complete initialization contract in [docs/knowledge/gfx/metal-init-interface.md](../knowledge/gfx/metal-init-interface.md), `CAMetalLayer` child-view handoff, enforceable zero-GL boundary, and clean failure/shutdown cleanup.
- **E.3b — First Engine-Driven Live GPU Checkpoint:** Execute a real engine-originated clear or draw through the patched `_Gfx*` seam into `metal_incremental_execute`, retain a pre-planned checkpoint readback and input correspondence, and fail-stop at any consequential unsupported operation.
- **E.3c — First Complete Live Presentation (Plus Multi-Frame Transition):** Present a complete bounded frame via `_GfxPresent` (`CAMetalLayer.nextDrawable`, transfer/present, completion, `metal_incremental_complete`) **and** verify at least one subsequent frame transition (`frame N -> N+1`) to expose retained-state, reinitialization, or submission-association defects.

---

## 2. Architectural Design

### 2.1 Enforceable Exclusive Metal / Zero-GL Boundary (Resolves R16)
Patching a handful of `_Gfx*` entry points does not by itself prove zero OpenGL calls: an unreplaced `_Gfx*` body, an indirect call site, or a non-`_Gfx*` caller could still invoke GL or SDL-GL.
- **Enforcement mechanism:** Using the existing 92-function static census (`docs/knowledge/gfx/inventory.md`) and Darwin `__DATA,__interpose` (already proven in `tools/capture/`), install a minimal **fail-stop trap** on consequential GL/SDL-GL entry points (`SDL_GL_CreateContext`, `SDL_GL_MakeCurrent`, `SDL_GL_SwapWindow`, `glDrawArrays`, `glDrawElements`, `glClear`, `glTexImage2D`, `glBufferData`, `glUseProgram`, etc.) active during exclusive Metal runs.
- **Indirect calls:** Because indirect calls inside unreplaced engine bodies still land on imported OpenGL/SDL symbols, the symbol-level trap catches them before they can silently execute GL or produce a false success, logs the exact symbol + return address, and terminates cleanly.
- **Honest claim scoping:** Any "zero-GL" claim is scoped explicitly to the trapped symbol set and observed execution interval, alongside loaded-library and zero-GL-context checks.

### 2.2 Historical Bootstrap Reuse Inventory (Resolves R17)
Extract only the minimal verified behavior from historical knowledge (`metal-init-interface.md`); never introduce a runtime dependency on the historical checkout:

| Historical Mechanism | Treatment in E.3a |
| --- | --- |
| SDL window identification (`SDL_GetWindowWMInfo`) | Reuse verified behavior |
| Child `NSView` + `CAMetalLayer` attachment | Reuse minimal maintained implementation |
| `SDL_GL_SetSwapInterval` bypass (`0x13cc1e4`) | Preserve where required |
| Historical synthetic clear (`a1`) | **Do not retain** as production behavior |
| Terminating `_glewInit` hook (`0x15e91fd`) | **Do not retain** |
| Separate bootstrap `g_queue` | **Remove or transfer** ownership into the one backend queue |
| Historical launch scripts | Reuse existing maintained BetterDisplay launch mechanism |

### 2.3 Shared vs. Live-Only Adapter Split (Resolves R18)
Avoid duplicating device/queue setup, derived shader loading/digest verification, submission, completion, or readback between `renderer/adapter_metal.mm` and `renderer/live/`:

| Responsibility | Canonical Owner |
| --- | --- |
| Engine ABI & semantic state | `renderer/engine/` |
| Resource & operation admission | `renderer/workload.{h,mm}` |
| GPU preparation & rendering | `renderer/metal/backend.{h,mm}` (one implementation) |
| Common Metal submission, completion, readback, and derived-program loading primitives | `renderer/adapter_metal.mm` (extracted as ordinary shared C functions) |
| Live `CAMetalLayer` adoption, back-buffer/drawable presentation, and engine-pointer registry | Thin `renderer/live/metal_live_adapter.{h,mm}` |
| Original x86-64 RVA patching & fail-stop GL trap | Thin `renderer/live/eu4_metal_live.mm` |

The live deployment closure **never** links offline workload serialization (`eu4_workload_load`) or `validation/`.

### 2.4 Authoritative Initialization Contract (Resolves R19)
[docs/knowledge/gfx/metal-init-interface.md](../knowledge/gfx/metal-init-interface.md) is the **sole authoritative specification** for `_GfxGetGraphicsSettings`, `_GfxInit`, `_GfxSet*State`, `_GfxShutdown`, `_GfxReset`, and `_GfxOnResetMasterContext`—including `+0xa8`, capability span `+0x188..+0x192`, engine allocator ownership (`operator.new`/`operator.delete`), original `GetDefault*` helpers, forced state application, fallback texture format verification, and sample-record placement.
- **ABI wrapper vs. internal implementation:** Thin System V x86-64 ABI entry wrappers preserve the exact original calling conventions (`_GfxInit` does **not** take an `adopted_layer` parameter); the wrapper reads the internal bootstrap layer handoff and calls the internal C++ init helper.
- **Success-byte postcondition:** `*success_byte == 1` is set only when every postcondition in `metal-init-interface.md` holds.

### 2.5 Checkpoint and Failure Semantics (Resolves R20)
Because terminal native preparation/execution failures put the Metal backend into a sticky-failure state where `metal_prepare_readback` refuses to run (`renderer/metal/backend.mm`), checkpoints are **never** recovered retrospectively after a failure:

| Outcome | Required Action |
| --- | --- |
| **Planned stop after a successful operation** (E.3b target boundary) | Execute `metal_prepare_readback` on active command buffer, commit, wait for completion, write checkpoint, call `metal_incremental_complete`, exit cleanly. |
| **Nonterminal preflight refusal before state contamination** | Record exact unsupported op/reason; retain an *already-valid* prior prefix only if completion remains valid; terminate cleanly. |
| **Terminal preparation, encoding, or GPU execution failure** | Record exact error/RVA and terminate cleanly. **Do not** claim a newly recovered trustworthy checkpoint. |

For causal negative controls, a separately authorized run may suppress one isolated operation and stop immediately afterward; no skip-and-continue mode exists.

### 2.6 Presentation and Multi-Frame Lifecycle (Resolves R21)
Before E.3c implementation, the following presentation contract governs `_GfxPresent`:
- **Back-buffer identity & sizing:** Track the engine's default/back-buffer render target (created at `_GfxInit` using the verified `+0xa0`/`+0xa4` window dimensions, resized on `_GfxReset` / drawable-size change). If `layer.drawableSize` diverges from the back-buffer target dimensions, handle via explicit resize or fail-stop—never silent mismatched blit.
- **Format, color space, and `framebufferOnly`:** Configure `CAMetalLayer.pixelFormat = MTLPixelFormatBGRA8Unorm` (matching the admitted color attachment format, or verified sRGB/non-sRGB policy without silent conversion) and `framebufferOnly = NO` only if blit/readback requires it (otherwise render/blit via compatible texture usage).
- **`nextDrawable == nil`:** Treat as a bounded frame-presentation failure/skip diagnostic—never dereference nil or hang indefinitely.
- **Completion and state distinction:** Initial conservative baseline uses one in-flight command buffer with synchronous completion (`waitUntilCompleted`, checking `status == MTLCommandBufferStatusCompleted`) before `metal_incremental_complete`. Record **committed**, **GPU-completed**, and **presented** separately.
- **Multi-frame persistence (`frame N -> N+1`):** Persistent engine resources (buffers, textures, shaders, render targets) remain alive across `metal_incremental_complete`; only the per-frame `MTLCommandBuffer` and `CAMetalDrawable` are released. E.3c must verify at least two consecutive frames (`frame N` and `frame N+1`).

---

## 3. Established-Boundary Function Headers and Expected Outputs

### 3.1 Thin Live Adapter (`renderer/live/metal_live_adapter.h`)

```c
#ifndef EU4_METAL_LIVE_ADAPTER_H
#define EU4_METAL_LIVE_ADAPTER_H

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
    const char *prepared_program_dir; /* offline-prepared translated artifacts */
    const char *checkpoint_out_dir;   /* optional planned E.3b readback dir */
    uint32_t planned_stop_after_ops;  /* 0 = unbounded; >0 = planned E.3b stop */
} Eu4LiveMetalConfig;

typedef struct {
    uint64_t ops_executed;
    uint64_t frames_committed;
    uint64_t frames_gpu_completed;
    uint64_t frames_presented;
    bool stopped_on_unsupported;
    bool terminal_failure;
    char stop_reason[512];
} Eu4LiveMetalReport;

/* E.3a: Adopt child-view CAMetalLayer (never creates a second layer/view),
 * bind layer.device, create the single MTLCommandQueue, prepare an empty
 * incremental Metal backend (E.2), and initialize the engine-pointer registry.
 * Returns EU4_INVALID_INPUT on nil layer; releases all partial resources once
 * on failure. */
Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer,
                               const Eu4LiveMetalConfig *config,
                               Eu4LiveMetalAdapter **out, char *reason,
                               size_t reason_size);

/* E.3b: Execute one engine-prepared Eu4Operation against the shared incremental
 * backend (lazily creating the frame MTLCommandBuffer on first admitted op).
 * Preflight refusals set `stopped_on_unsupported = true`; terminal failures set
 * `terminal_failure = true`. Never continues after consequential refusal. */
Eu4Status eu4_live_metal_submit_op(Eu4LiveMetalAdapter *adapter,
                                   const Eu4Operation *op, char *reason,
                                   size_t reason_size);

/* E.3b: Planned checkpoint readback at a known valid boundary (reusing shared
 * readback primitive in renderer/adapter_metal.mm). Refuses if terminal_failure
 * is already set. */
Eu4Status eu4_live_metal_checkpoint_readback(Eu4LiveMetalAdapter *adapter,
                                             uint32_t target_index,
                                             const char *label, char *reason,
                                             size_t reason_size);

/* E.3c: Present the current back-buffer target to `layer.nextDrawable`,
 * commit, observe MTLCommandBufferStatusCompleted, and release via
 * metal_incremental_complete without fabricating an ordered EU4_OP_FRAME. */
Eu4Status eu4_live_metal_present(Eu4LiveMetalAdapter *adapter,
                                 uint32_t backbuffer_target, char *reason,
                                 size_t reason_size);

void eu4_live_metal_get_report(const Eu4LiveMetalAdapter *adapter,
                               Eu4LiveMetalReport *out);

void eu4_live_metal_shutdown(Eu4LiveMetalAdapter *adapter);

#ifdef __cplusplus
}
#endif
#endif
```

---

## 4. Verification, Negative Controls, and LOC Accounting

1. **Host controls (before live runs):** `eu4_live_metal_adopt(nil)` refuses with zero leaks; partial init failure cleans up once; terminal failure refuses retrospective `checkpoint_readback`; trapped GL call triggers fail-stop.
2. **E.3a live control:** Zero trapped GL calls, complete `metal-init-interface.md` postconditions, clean teardown, unchanged host display/settings.
3. **E.3b live control:** Planned checkpoint readback + correspondence witness; isolated single-op omission run stops immediately and changes checkpoint pixels.
4. **E.3c live control:** At least two consecutive frames (`frame N` and `frame N+1`) presented with `MTLCommandBufferStatusCompleted` and zero skipped required ops.

**LOC & retirement accounting (`AGENTS.md` §8 — split into separately approved E.3a, E.3b, E.3c slices):**
- **Added:** Shared primitive extraction in `renderer/adapter_metal.mm` (~40–60 LOC); `renderer/live/metal_live_adapter.{h,mm}` + thin RVA/trap shim (~280–420 LOC); `renderer/engine/gfx_init_metal.{hpp,cpp}` (~180–260 LOC); host/live tests (~150–210 LOC).
- **Removed:** Deduplicate shared Metal readback/program-loading helpers in `renderer/adapter_metal.mm` (est. `−40` to `−70` LOC); no historical bootstrap scripts copied.
- **Net:** ~610–880 LOC total across E.3a + E.3b + E.3c (each slice approved separately under `AGENTS.md` §8).
- **Deployment closure impact:** ~460–680 LOC (excluding offline loader and `validation/`).

---

## 5. Compact 5-Field Work Order (E.3a First Slice)

```text
Base and objective:
  Accepted E.2 commit. Implement E.3a exclusive Metal initialization seam per
  docs/knowledge/gfx/metal-init-interface.md, child-view CAMetalLayer handoff,
  and fail-stop GL symbol trap.
Scope and owner:
  renderer/live/metal_live_adapter.{h,mm}, renderer/live/eu4_metal_live.mm,
  renderer/engine/gfx_init_metal.{hpp,cpp}, shared helpers in
  renderer/adapter_metal.mm, and host/live E.3a tests. No draw skipping.
Evidence and resources:
  docs/knowledge/gfx/metal-init-interface.md, E.0b shader note, authorized
  bounded live session under AGENTS.md §12. Requires operator approval for
  new live adapter and slice LOC envelope.
Verification:
  Host nil-layer, partial-init cleanup, and GL-trap fail-stop tests; authorized
  live E.3a run verifying zero trapped GL calls, full init postconditions,
  clean teardown, and unchanged host settings.
Stop/report:
  Stop at first unverified indirect call inside _GfxInit or trapped GL call;
  report exact RVA/symbol, commit SHA, added/removed/net LOC, and deployment
  closure measurement.
```
