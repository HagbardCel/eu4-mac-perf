# Stage E.3 — Exclusive Live Metal Integration (E.3a / E.3b / E.3c)

**Status:** Proposed stage plan; requires explicit operator authorization for implementation and for a bounded live EU4 session under `AGENTS.md` §12 (autonomous experiments permitted within an authorized session and scope; no automatic extension).  
**Depends on:** E.3a depends on **E.0d** (live ABI & patching verification) + **E.2a** (empty live seed) — **not** E.0b (S04). E.3b depends on **E.0b** (only for the shader(s) consumed by its first checkpoint) + **E.2b** if its first op is a clear. Any E.4 capability required by the first live frame is pulled forward on demand (R22).

---

## 1. Objective and Evidence Milestones

- **E.3a — Exclusive Ownership and Initialization:** Prove [docs/knowledge/gfx/metal-init-interface.md](../knowledge/gfx/metal-init-interface.md) postconditions, child-view `CAMetalLayer` handoff, verified dispatch-classified GL fail-stop guards (S15), and clean failure/shutdown cleanup.
- **E.3b — First Engine-Driven Live GPU Checkpoint:** Execute a real engine-originated clear or draw through the patched `_Gfx*` seam and `Eu4LiveEngineContext` into `metal_incremental_execute`, retain a **scientifically selected pre-planned checkpoint** (S20) + correspondence witness (S21), and fail-stop at any consequential unsupported operation.
- **E.3c — First Complete Live Presentation & Multi-Frame Transition:** Present a complete bounded frame via `_GfxPresent`, observe **actual presentation** via `MTLDrawable.addPresentedHandler:` (S20), and verify at least one subsequent frame transition (`frame N -> N+1`).

---

## 2. Architectural Design

### 2.1 Dispatch-Classified Exclusive GL Fail-Stop Boundary (Resolves S15)
Darwin `__DATA,__interpose` intercepts imported symbol stubs, **not** necessarily already-resolved GLEW or indirect function pointers. E.3a therefore classifies and guards each dispatch form verified in E.0d:

| Dispatch Form | Enforcement Mechanism | Claim Scope |
| --- | --- | --- |
| Direct GL imports (`glDrawArrays`, `glClear`, etc.) | `__DATA,__interpose` fail-stop trap | Verified per trapped import |
| Direct SDL-GL imports (`SDL_GL_CreateContext`, `SDL_GL_MakeCurrent`, `SDL_GL_SwapWindow`) | `__DATA,__interpose` fail-stop trap | Verified per trapped import |
| Resolver-returned GL pointers (GLEW / `dlsym` / `SDL_GL_GetProcAddress`) | Trap resolver entry (`SDL_GL_GetProcAddress` / `_glewInit` eliminated by replaced `_GfxInit`) so no GL function pointer table is populated | Verified by zero resolver invocations + E.0d audit |
| Unreplaced consequential `_Gfx*` entries (`inventory.md`) | Targeted entry fail-stop guards on reached unreplaced `_Gfx*` RVAs rather than relying solely on underlying GL symbol traps | Explicitly scoped to guarded RVAs + observed interval |

### 2.2 Historical Bootstrap Reuse Inventory (R17)
Extract only the minimal verified behavior into maintained code; never depend on the historical checkout at runtime:

| Historical Mechanism | Treatment in E.3a |
| --- | --- |
| `SDL_GetWindowWMInfo` window lookup & child `NSView`/`CAMetalLayer` attachment | Reuse minimal maintained implementation |
| `SDL_GL_SetSwapInterval` bypass (`0x13cc1e4`) | Preserve where required |
| Historical synthetic clear (`a1`) & terminating `_glewInit` hook (`0x15e91fd`) | **Do not retain** |
| Separate bootstrap `g_queue` | **Remove or transfer** ownership into the one backend queue |
| Historical launch scripts | Reuse existing maintained BetterDisplay bounded process owner |

### 2.3 Named Shared Extractions vs. Live-Only Build Boundary (Resolves S19)
Do **not** link all of `renderer/adapter_metal.mm` blindly into the live dylib. Split shared primitives cleanly so the live deployment closure excludes offline finite-workload code:
- **Extracted into shared `renderer/adapter_metal_common.{h,mm}` (used by both offline `adapter_metal.mm` and `renderer/live/`):**
  - `load_program_document` (single translated program JSON + MSL loader + SHA-256 verification), `read_document`, `eu4_io_read_file`.
  - Shared Metal target-readback encoding (`metal_prepare_readback` + top-left BGRA8 extraction) and command-buffer submission/completion helper.
- **Kept strictly offline in `renderer/adapter_metal.mm` (never linked into live dylib):**
  - `load_program_index` (finite program table), `uniform_bound` (scans future operation array), `eu4_replay_metal`, `eu4_workload_load`.

### 2.4 Engine-to-Backend Resource & Pointer Registry Boundary (Resolves S17)
To let recovered `_GfxCreate*`, `_GfxUpdate*`, `_GfxDestroy*`, `_GfxLinkShader`, and `_GfxDraw` implementations compose cleanly with the opaque `Eu4LiveMetalAdapter` **without** duplicating native resource tables or adding dozens of forwarding wrappers, expose one narrow `Eu4LiveEngineContext` (owned inside `Eu4LiveMetalAdapter`):
- **Backend (`Eu4MetalResources *`)** owns all canonical indices and GPU allocations (`metal_incremental_create_*` / `destroy_*` / `execute`).
- **Registry (`Eu4LiveEngineContext`)** owns *only* the engine-pointer ↔ canonical-identity mapping (`buffer`, `texture`, `target`, and `(shader_ptr, link_generation, flip_v_units) -> program_index` per S03) plus retirement on `_GfxDestroy*` (so a later engine allocation at a reused pointer address gets a fresh canonical index and never aliases a dead resource).

### 2.5 Authoritative Init Contract & Lazy Default/Null Back-Buffer (Resolves S18 & R19)
- **[docs/knowledge/gfx/metal-init-interface.md](../knowledge/gfx/metal-init-interface.md) is authoritative** for `_GfxGetGraphicsSettings`, `_GfxInit`, `_GfxSet*State`, `_GfxShutdown`, `_GfxReset`, and `_GfxOnResetMasterContext`. Thin System V ABI wrappers preserve original signatures and supply the internal bootstrap layer handoff.
- **No back-buffer creation in `_GfxInit` and no resource recreation in `_GfxReset` (S18):** E.3a adopts an empty incremental Metal backend (`0` targets, `0` programs). `_GfxSetRenderTarget(nullptr)` (`docs/knowledge/gfx/textures/_GfxSetRenderTarget.md`) binds framebuffer 0 (the default back buffer). The live registry maps engine pointer `nullptr` (the default target sentinel) to a lazily allocated canonical default render target created on the **first consequential default-target clear or draw**, distinguishing:
  - Engine window dimensions (`master + 0xa0/+0xa4`),
  - `CAMetalLayer.drawableSize` pixel dimensions,
  - Canonical default render-target dimensions, and
  - Genuine resize/reset transitions (detected explicitly rather than assumed on `_GfxReset`, which per `metal-init-interface.md` returns 1 leaving master unchanged).

### 2.6 Checkpoint, Presentation, and Bounded-Stop Semantics (Resolves S20 & R20)
- **Three failure/stop outcomes (R20):**
  1. *Planned scientific checkpoint stop (E.3b):* Triggered at a **named observation boundary** (specific target + operation kind, e.g. "after first engine-originated draw to default target", never an arbitrary opaque op count), *after* `gfx_draw_commit_state` succeeds → runs `metal_prepare_readback`, commits, waits for `MTLCommandBufferStatusCompleted`, writes image + minimal correspondence witness (S21), calls `metal_incremental_complete`, exits cleanly via the bounded process owner (which owns external cleanup and settings restoration).
  2. *Nonterminal preflight refusal before contamination:* Logs exact op/RVA/reason; retains an *already-completed* prior prefix only if valid; terminates cleanly.
  3. *Terminal/sticky failure:* Logs exact error/RVA and terminates cleanly without claiming a recovered checkpoint.
- **Actual presentation verification (S20):** E.3c registers `MTLDrawable.addPresentedHandler:` on each acquired `CAMetalDrawable` to record `presentedTime` (proving actual presentation separately from `frames_committed` and `frames_gpu_completed`).
- **`nextDrawable == nil`:** Treated as an explicit presentation failure / fail-stop in accepted exclusive live runs (never silently skipped to continue rendering).

---

## 3. Function Classification & Established-Boundary Headers

| Function / Component | Classification | Owner / Location |
| --- | --- | --- |
| `load_program_document`, Metal readback & submit helpers | **Existing requiring extension** (extract to shared unit) | `renderer/adapter_metal.mm` → `renderer/adapter_metal_common.{h,mm}` |
| `metal_prepare_incremental`, `metal_incremental_*` | **Existing verified** (+ E.2a/E.2b extensions) | `renderer/metal/backend.{h,mm}` |
| `eu4_live_metal_*` & `Eu4LiveEngineContext` registry | **Proposed** | `renderer/live/metal_live_adapter.{h,mm}` |
| Thin x86-64 ABI wrappers & RVA patch/trap shim | **Evidence-dependent** (finalized by E.0d) | `renderer/live/eu4_metal_live.mm` |

```c
/* renderer/live/metal_live_adapter.h */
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

/* Narrow engine-to-backend boundary (S17): gives recovered _Gfx* functions
 * access to the owned Metal incremental backend and the one pointer-identity
 * registry without duplicating GPU resource tables. */
typedef struct {
    Eu4MetalResources *backend;
    /* Returns UINT32_MAX if unmapped. `engine_ptr == NULL` on target lookup
     * lazily resolves/materializes the canonical default back-buffer target. */
    Eu4Status (*register_buffer)(Eu4LiveMetalAdapter *a, const void *ptr, uint32_t idx);
    uint32_t  (*lookup_buffer)(const Eu4LiveMetalAdapter *a, const void *ptr);
    void      (*retire_buffer)(Eu4LiveMetalAdapter *a, const void *ptr);

    Eu4Status (*register_texture)(Eu4LiveMetalAdapter *a, const void *ptr, uint32_t idx);
    uint32_t  (*lookup_texture)(const Eu4LiveMetalAdapter *a, const void *ptr);
    void      (*retire_texture)(Eu4LiveMetalAdapter *a, const void *ptr);

    Eu4Status (*register_target)(Eu4LiveMetalAdapter *a, const void *ptr,
                                 uint32_t target_idx, int32_t color_tex_idx);
    Eu4Status (*resolve_target)(Eu4LiveMetalAdapter *a, const void *ptr,
                                uint32_t *target_idx, char *reason, size_t reason_size);
    void      (*retire_target)(Eu4LiveMetalAdapter *a, const void *ptr);

    /* Resolves (shader_ptr, link_gen, flip_v_mask) -> canonical program index.
     * Initially supports 1 variant per linked shader and refuses orientation
     * switches with EU4_UNSUPPORTED unless E.0b requires multi-variant support. */
    Eu4Status (*resolve_program_variant)(Eu4LiveMetalAdapter *a, const void *shader_ptr,
                                         uint32_t flip_v_mask, uint32_t *program_idx,
                                         char *reason, size_t reason_size);
} Eu4LiveEngineContext;

typedef struct {
    const char *prepared_program_dir;
    const char *checkpoint_out_dir;       /* optional E.3b planned output dir */
    bool stop_after_first_engine_op;      /* explicit E.3b scientific boundary */
    Eu4OperationKind stop_op_kind;        /* EU4_OP_CLEAR or EU4_OP_DRAW */
} Eu4LiveMetalConfig;

typedef struct {
    uint64_t ops_executed;
    uint64_t frames_committed;
    uint64_t frames_gpu_completed;
    uint64_t frames_presented;            /* incremented via addPresentedHandler: */
    double last_presented_time;           /* <0 if not yet presented */
    bool stopped_on_unsupported;
    bool terminal_failure;
    char stop_reason[512];
} Eu4LiveMetalReport;

Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer,
                               const Eu4LiveMetalConfig *config,
                               Eu4LiveMetalAdapter **out, char *reason,
                               size_t reason_size);
Eu4LiveEngineContext eu4_live_metal_engine_context(Eu4LiveMetalAdapter *adapter);
Eu4Status eu4_live_metal_submit_op(Eu4LiveMetalAdapter *adapter,
                                   const Eu4Operation *op, char *reason,
                                   size_t reason_size);
Eu4Status eu4_live_metal_checkpoint_readback(Eu4LiveMetalAdapter *adapter,
                                             uint32_t target_index,
                                             const char *label, char *reason,
                                             size_t reason_size);
Eu4Status eu4_live_metal_present(Eu4LiveMetalAdapter *adapter, char *reason,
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

## 4. Verification, Negative Controls, and LOC Accounting (Reconciled, S26)

1. **Host controls:** `adopt(nil)` refuses cleanly; partial init cleans up once; terminal failure refuses retrospective `checkpoint_readback`; live pointer-registry reused-address control (register `ptr -> id1`, retire `ptr`, re-register `ptr -> id2 != id1`, verify `id1` dead in backend — S12E); `nextDrawable == nil` fails explicitly.
2. **E.3a live control:** Zero trapped GL calls across verified dispatch forms, complete `metal-init-interface.md` postconditions, clean teardown.
3. **E.3b live control:** Planned checkpoint after first engine-originated draw/clear + correspondence witness; isolated single-op omission run stops immediately and alters checkpoint pixels.
4. **E.3c live control:** At least two consecutive frames (`frame N` and `frame N+1`) with `frames_presented >= 2` (`last_presented_time > 0`) and persistent resources surviving frame transition.

**LOC & retirement accounting (`AGENTS.md` §8 — honest relocation vs. net arithmetic):**
- **E.3a Added:** Shared extraction in `renderer/adapter_metal_common.{h,mm}` (`+30–50` LOC wrapper overhead; moved code is `0` net relocation, not counted as deletion); `renderer/live/metal_live_adapter.{h,mm}` core + init + registry (`220–300` LOC); `renderer/engine/gfx_init_metal.{hpp,cpp}` (`180–250` LOC); `renderer/live/eu4_metal_live.mm` RVA patch + GL trap (`120–180` LOC); host/live tests (`120–160` LOC). **E.3a Net:** `+670` to `+940` LOC.
- **E.3b Added:** Live draw/clear wiring + planned checkpoint + minimal correspondence witness output (`140–220` LOC) + tests (`60–90` LOC). **E.3b Net:** `+200` to `+310` LOC.
- **E.3c Added:** Lazy default back-buffer resolution, `nextDrawable` + `addPresentedHandler:`, multi-frame lifecycle + tests (`150–230` LOC). **E.3c Net:** `+150` to `+230` LOC.
- **Removed:** `0` LOC (relocation into `adapter_metal_common` is net-zero, not deletion).
- **Deployment closure impact:** `~840–1,230` LOC across E.3a+b+c (offline loader and `validation/` excluded and verified via linker map).

---

## 5. Compact 5-Field Work Orders (E.3a, E.3b, E.3c)

### E.3a — Exclusive Init, Layer Handoff & Dispatch-Classified GL Guard
```text
Base and objective:
  Accepted E.2a commit + E.0d ABI/patching note. Implement E.3a exclusive
  Metal init per metal-init-interface.md, child-view CAMetalLayer handoff,
  adapter_metal_common extraction, and dispatch-classified GL fail-stop guard.
Scope and owner:
  renderer/adapter_metal_common.{h,mm}, renderer/live/{metal_live_adapter,
  eu4_metal_live}.{h,mm}, renderer/engine/gfx_init_metal.{hpp,cpp}, host tests.
  No back-buffer creation in _GfxInit; no E.3c presentation yet.
Evidence and resources:
  E.0d patching/ABI note, metal-init-interface.md, authorized bounded live
  session under AGENTS.md §12. Requires operator approval for E.3a LOC envelope.
Verification:
  Host nil-layer, partial-init cleanup, pointer-registry reuse, and GL-trap
  tests; authorized live E.3a run confirming full init postconditions, zero
  trapped GL calls, clean teardown, and verified linker deployment closure.
Stop/report:
  Stop at first unverified indirect call or trapped GL path; report RVA/symbol,
  SHAs, exact added/removed/net LOC, and deployment closure measurement.
```

### E.3b — First Engine-Driven Live GPU Checkpoint *(Finalized by E.0b & E.3a)*
```text
Base and objective:
  Accepted E.3a commit + E.0b shader note (+ E.2b if first op is clear).
  Execute one real engine-originated draw/clear into metal_incremental_execute,
  retain planned post-commit checkpoint + minimal witness, fail-stop otherwise.
Scope and owner:
  renderer/live/, renderer/engine/ (reusing gfx_draw / gfx_clear), host/live
  tests. Pull forward any capability demanded before first checkpoint.
Evidence and resources:
  E.0b prepared shader artifact(s) + _GfxLinkShader postconditions; authorized
  bounded live session; operator approval for E.3b LOC envelope.
Verification:
  Planned checkpoint image + witness JSON; isolated single-op omission run
  stops immediately and changes checkpoint pixels; non-contamination on refusal.
Stop/report:
  Stop at first unsupported call prior to checkpoint; report exact op/RVA,
  checkpoint hashes, SHAs, and added/removed/net LOC.
```

### E.3c — First Complete Live Presentation & Multi-Frame Transition *(Finalized by E.3b)*
```text
Base and objective:
  Accepted E.3b commit (+ any E.4 capability pulled forward for frame 1).
  Implement lazy default back-buffer resolution, _GfxPresent with
  addPresentedHandler: verification, and sustained frame N -> N+1 transition.
Scope and owner:
  renderer/live/metal_live_adapter.mm, renderer/live/eu4_metal_live.mm, and
  host/live tests. Fail-stop on nil drawable or unsupported frame-1 op.
Evidence and resources:
  E.3b observed default-target and frame-1 call sequence; authorized bounded
  live session; operator approval for E.3c LOC envelope.
Verification:
  Host nil-drawable failure test; authorized live E.3c run achieving
  frames_presented >= 2 (last_presented_time > 0) with persistent resources
  surviving frame transition and zero skipped required operations.
Stop/report:
  Stop at first unsupported frame-1/frame-2 op or resize mismatch; report
  exact gap, presentation timestamps, SHAs, and added/removed/net LOC.
```
