# Stage E.3 — Exclusive Live Metal Integration (E.3a / E.3b / E.3c)

**Status:** Proposed stage plan; requires explicit operator authorization for implementation and for a bounded live EU4 session under `AGENTS.md` §12 (autonomous experiments permitted within an authorized session and scope; no automatic extension).  
**Depends on:** E.3a depends on **E.0d** (static live ABI & patching verification) + **E.2a-seed** (empty live seed) — **not** E.0b or E.2a-dyn (S04, T18). E.3b depends on **E.0b** (for its first checkpoint shader) + **E.2a-dyn** + **E.2b** if its first op is a clear. Any E.4 capability required by the first live frame is pulled forward on demand (R22).

---

## 1. Objective and Evidence Milestones

- **E.3a — Exclusive Ownership and Initialization:** Prove [docs/knowledge/gfx/metal-init-interface.md](../knowledge/gfx/metal-init-interface.md) postconditions, child-view `CAMetalLayer` handoff, verified dispatch-classified GL fail-stop guards (S15), and clean failure/shutdown cleanup.
- **E.3b — First Engine-Driven Live GPU Checkpoint:** Execute a real engine-originated clear or draw through the patched `_Gfx*` seam and transactional live adapter functions into `metal_incremental_execute`, retain a **scientifically selected pre-planned checkpoint** (T15) + payload-verified correspondence witness (T16, implemented once here and reused by Phase F), and fail-stop at any consequential unsupported operation.
- **E.3c — First Complete Live Presentation & Multi-Frame Transition:** Present a complete bounded frame via `_GfxPresent`, observe **actual presentation** via `MTLDrawable.addPresentedHandler:` (S20), and verify at least one subsequent frame transition (`frame N -> N+1`).

---

## 2. Architectural Design

### 2.1 Dispatch-Classified Exclusive GL Fail-Stop Boundary (Resolves S15 & T12)
Darwin `__DATA,__interpose` intercepts imported symbol stubs, **not** already-resolved or indirect function pointers. Do **not** trap all `dlsym` calls indiscriminately (which risks breaking unrelated host runtime lookups), and do **not** claim that replacing `_GfxInit` + trapping `SDL_GL_GetProcAddress` proves exclusion of every indirect pointer. Instead, maintain bounded dispatch-specific controls verified in E.0d:

| Dispatch Form | Enforcement Mechanism | Claim Scope |
| --- | --- | --- |
| Known direct GL & SDL-GL imports (`glDrawArrays`, `glClear`, `SDL_GL_CreateContext`, etc.) | Verified `__DATA,__interpose` fail-stop trap | Verified per trapped import |
| Known GL resolver routes (`_glewInit`, `SDL_GL_GetProcAddress`) | Verified elimination/interception | Verified for audited resolver routes only |
| Already-populated GL function pointers | Demonstrate via E.0d audit that reached paths cannot dispatch through them; where coverage is unestablished, guard the enclosing engine entry | Bounded to audited dispatch routes |
| Unreplaced consequential `_Gfx*` entries (`inventory.md`) | Targeted entry-level fail-stop guards on reached unreplaced `_Gfx*` RVAs before side effects occur | Explicitly scoped to guarded RVAs + observed interval |

Zero observed trapped calls is reported distinctly from proven exclusion over reached dispatch routes.

### 2.2 Historical Bootstrap Reuse & Exclusive-Metal Launch Integration (Resolves R17 & T14)
Extract only the minimal verified behavior into maintained code; never depend on the historical checkout at runtime:

| Historical / Existing Mechanism | Treatment in E.3 |
| --- | --- |
| `SDL_GetWindowWMInfo` window lookup & child `NSView`/`CAMetalLayer` attachment | Reuse minimal maintained implementation |
| `SDL_GL_SetSwapInterval` bypass (`0x13cc1e4`) | Preserve where required |
| Historical synthetic clear (`a1`) & terminating `_glewInit` hook (`0x15e91fd`) | **Do not retain** |
| Separate bootstrap `g_queue` | **Remove or transfer** ownership into the one backend queue |
| Existing BetterDisplay bounded process owner (`tools/capture.py` is GL-specific and defaults to `libeu4-gl-capture.dylib`) | **Separate reusable process lifecycle from GL capture (T14):** reuse existing launch lease, BetterDisplay display isolation, deadline, teardown, and settings restoration through one thin operator-side live-Metal invocation helper (not a new campaign platform). Explicitly specifies: (a) x86-64 `libeu4-metal-live.dylib` build/digest admission, (b) config JSON/env handoff (`Eu4LiveMetalConfig`), (c) process-owner launch, (d) structured report/stop-reason + witness output return, and (e) preserved cleanup guarantees. |

### 2.3 Named Shared Extractions & Build-Closure Integration (Resolves S19 & T13)
Do **not** transfer ownership of existing shared helpers (`eu4_io_read_file` stays in `renderer/workload_io.h`; `metal_prepare_readback` stays in `renderer/metal/backend.mm`; `eu4_workload_load` stays in `renderer/workload.mm`):

| Responsibility | Treatment & Owner |
| --- | --- |
| Program document & MSL artifact parsing (`load_program_document`, `read_document`) | Extract from `renderer/adapter_metal.mm` into `renderer/adapter_metal_common.{h,mm}` |
| File & digest validation (`eu4_io_read_file`, `sha256.h`) | Reuse existing `renderer/workload_io.h` & `renderer/sha256.h` unchanged |
| Native target initialization & readback preparation (`metal_prepare_readback`) | Keep in `renderer/metal/backend.mm` |
| Common Metal readback extraction & command-buffer submit/wait helper | Extract genuinely common orchestration into `renderer/adapter_metal_common.{h,mm}` |
| Finite replay (`eu4_replay_metal`, `load_program_index`, `uniform_bound`) | Keep strictly offline in `renderer/adapter_metal.mm` (never linked into live dylib) |
| Workload-file loader (`eu4_workload_load`) | Stays in `renderer/workload.mm`; measure actual linked object closure in deployment report |

**Required build-closure updates (T13):** Add `renderer/adapter_metal_common.mm` to both `CMakeLists.txt` and `compile_metal` in `validation/qualify.py` (trusted validator update) so offline replay, trusted qualification, and the live dylib all compile the single shared unit.

### 2.4 Ordinary Transactional Live Registry & Shader Ownership (Resolves S17, T10 & T11)
Do **not** introduce a 10-function-pointer virtual table (`Eu4LiveEngineContext` removed — T11). Expose **ordinary direct C functions** on `Eu4LiveMetalAdapter *` with explicit transactional ownership across engine allocator, pointer registry, and native backend:
1. **Transactional create (`eu4_live_metal_create_buffer` / `_texture` / `_target`):** Calls `metal_incremental_create_*` → publishes `engine_ptr -> canonical_index` mapping. If mapping publication fails (e.g., duplicate live pointer or allocation failure), the helper immediately retires/destroys the newly created backend resource before returning an error so the caller frees the engine header cleanly with zero leaked GPU resources.
2. **Transactional destroy (`eu4_live_metal_destroy_buffer` / `_texture` / `_target`):** Returns `Eu4Status` (never `void`): looks up mapping → destroys backend allocation → removes mapping consistently.
3. **Linked shader registration & initial retirement policy (T10):** `eu4_live_metal_register_linked_shader` records `(engine_shader_ptr, link_generation, vertex_sha256, fragment_sha256)` in a small engine-owned linked-shader record (binary-facing fields finalized by E.0b). `eu4_live_metal_resolve_program_variant` checks the current bound-texture `flip_v_mask` and resolves/registers the admitted translated artifact. Initial E.3b/E.3c scope supports **1 variant per linked shader and no shader destruction or relinking** (`_GfxDestroyShader`, relink, and orientation switch all fail-stop with `EU4_UNSUPPORTED` until an observed live scope demands `metal_incremental_destroy_program`).

### 2.5 Authoritative Init Contract, Seed Lifetime & Lazy Default Back-Buffer (Resolves S18, R19 & T08)
- **[docs/knowledge/gfx/metal-init-interface.md](../knowledge/gfx/metal-init-interface.md) is authoritative** for `_GfxGetGraphicsSettings`, `_GfxInit`, `_GfxSet*State`, `_GfxShutdown`, `_GfxReset`, and `_GfxOnResetMasterContext`. Thin System V ABI wrappers preserve original signatures and supply the internal bootstrap layer handoff.
- **Persistent empty seed ownership (T08):** `Eu4LiveMetalAdapter` owns the empty seed `Eu4Workload` struct for its entire lifetime until `metal_release()` in `eu4_live_metal_shutdown()` (never passing a stack-local temporary to `metal_prepare_incremental`).
- **No back-buffer creation in `_GfxInit` and no resource recreation in `_GfxReset` (S18):** `nullptr` render target (`_GfxSetRenderTarget(nullptr)`) lazily materializes/resolves the canonical default render target on the first consequential default-target operation, distinguishing window size (`+0xa0/+0xa4`), `CAMetalLayer.drawableSize`, canonical default target dimensions, and genuine resize events.

### 2.6 Boundary-Based Checkpoint, Presentation Transfer, and Async Callback Lifecycle (Resolves S20, R20 & T15)
- **Boundary-based E.3b checkpoint & paired omission (T15):** Selection matches the **reached engine operation** (`target_role` — default back buffer vs. named offscreen target + `stop_op_kind` + `op_ordinal`), **not** a counter of succeeded operations. When `omit_selected_op == true`, reaching the exact same semantic boundary suppresses *only* that selected operation, reads back the corresponding target + witness, and stops immediately before downstream execution.
- **Three failure/stop outcomes (R20):** (1) Planned stop *after* `gfx_draw_commit_state` → `metal_prepare_readback`, commit, wait `MTLCommandBufferStatusCompleted`, write image + witness, `metal_incremental_complete`, exit cleanly via bounded process owner; (2) Nonterminal preflight refusal → log op/RVA, retain already-valid prior prefix only if uncontaminated, terminate; (3) Terminal/sticky failure → log and terminate without claiming a recovered checkpoint.
- **Presentation transfer & async `addPresentedHandler:` contract (T15):**
  - *Transfer requirements:* `CAMetalLayer.pixelFormat = MTLPixelFormatBGRA8Unorm` (matching target format/color-space policy with zero silent sRGB mismatch), top-left row origin alignment, exact dimension match between back-buffer target and `drawable.texture` (fail-stop or explicit resize on mismatch—never silent mismatched blit), and `framebufferOnly = NO` only when blit/readback requires it. `nextDrawable == nil` is an explicit fail-stop in accepted runs.
  - *Async handler lifecycle:* Each frame captures its monotonic `frame_id` in the `addPresentedHandler:` block; the block updates `frames_presented` and `last_presented_time` under an internal `os_unfair_lock` (or mutex); `eu4_live_metal_shutdown()` waits up to a bounded verification timeout (e.g., 2 s) for in-flight presentation callbacks to drain before tearing down the adapter and engine headers so no callback ever accesses freed memory.

---

## 3. Function Classification & Established-Boundary Headers

| Function / Component | Classification | Owner / Location |
| --- | --- | --- |
| `load_program_document`, `read_document`, common Metal readback/submit orchestration | **Existing requiring extension** (extract to shared unit + update `CMakeLists.txt` & `qualify.py`) | `renderer/adapter_metal.mm` → `renderer/adapter_metal_common.{h,mm}` |
| `eu4_io_read_file`, `metal_prepare_readback`, `metal_incremental_*` | **Existing verified** (+ E.2 extensions) | `renderer/workload_io.h`, `renderer/metal/backend.{h,mm}` |
| `eu4_live_metal_*` (ordinary direct functions, transactional create/destroy, boundary checkpoint) | **Proposed** (`register_linked_shader` binary fields finalized by E.0b) | `renderer/live/metal_live_adapter.{h,mm}` |
| Thin operator-side live-Metal launch wrapper (reusing BetterDisplay process owner) | **Proposed** (new enabling route separating Metal launch from GL `tools/capture.py` — T14) | `tools/` |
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

typedef enum {
    EU4_LIVE_TARGET_ANY = 0,
    EU4_LIVE_TARGET_DEFAULT_BACKBUFFER,
    EU4_LIVE_TARGET_OFFSCREEN
} Eu4LiveTargetRole;

/* Scientific E.3b observation selector (T15): matches the REACHED engine
 * operation (independent of whether `omit_selected_op` suppresses encoding). */
typedef struct {
    bool enabled;
    Eu4OperationKind op_kind;             /* EU4_OP_CLEAR or EU4_OP_DRAW */
    Eu4LiveTargetRole target_role;        /* default back buffer vs offscreen */
    uint32_t match_ordinal;               /* 1-based ordinal among matching ops */
    bool omit_selected_op;                /* paired causal omission control */
} Eu4LiveCheckpointSelector;

typedef struct {
    const char *prepared_program_dir;
    const char *checkpoint_out_dir;       /* optional E.3b image + witness dir */
    Eu4LiveCheckpointSelector checkpoint;
    uint32_t present_drain_timeout_ms;    /* bounded shutdown wait for async handlers */
} Eu4LiveMetalConfig;

typedef struct {
    uint64_t ops_executed;
    uint64_t frames_committed;
    uint64_t frames_gpu_completed;
    uint64_t frames_presented;            /* synced via lock in addPresentedHandler: */
    double last_presented_time;           /* <0 if not yet presented */
    bool checkpoint_reached;
    bool stopped_on_unsupported;
    bool terminal_failure;
    char stop_reason[512];
} Eu4LiveMetalReport;

/* Lifecycle (owns persistent empty seed Eu4Workload until shutdown — T08). */
Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer,
                               const Eu4LiveMetalConfig *config,
                               Eu4LiveMetalAdapter **out, char *reason,
                               size_t reason_size);
void eu4_live_metal_shutdown(Eu4LiveMetalAdapter *adapter);

/* Ordinary transactional resource/registry API — no vtable indirection (T11).
 * Each create helper creates the backend resource and publishes the pointer
 * mapping atomically (retiring backend resource on mapping failure); each
 * destroy helper destroys the backend allocation and removes the mapping. */
Eu4Status eu4_live_metal_create_buffer(Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr, Eu4Bytes payload,
                                       bool index_buffer, uint32_t *out_index,
                                       char *reason, size_t reason_size);
Eu4Status eu4_live_metal_destroy_buffer(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr, char *reason,
                                        size_t reason_size);
uint32_t  eu4_live_metal_lookup_buffer(const Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr);

Eu4Status eu4_live_metal_create_texture(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        const Eu4Texture *texture,
                                        uint32_t *out_index, char *reason,
                                        size_t reason_size);
Eu4Status eu4_live_metal_destroy_texture(Eu4LiveMetalAdapter *adapter,
                                         const void *engine_ptr, char *reason,
                                         size_t reason_size);
uint32_t  eu4_live_metal_lookup_texture(const Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr);

Eu4Status eu4_live_metal_create_target(Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr,
                                       const Eu4Target *target, bool sampleable,
                                       uint32_t *out_target_index,
                                       int32_t *out_color_texture_index,
                                       char *reason, size_t reason_size);
Eu4Status eu4_live_metal_destroy_target(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr, char *reason,
                                        size_t reason_size);
/* `engine_ptr == NULL` lazily materializes/resolves the default back buffer. */
Eu4Status eu4_live_metal_resolve_target(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        uint32_t *out_target_index,
                                        char *reason, size_t reason_size);

/* Linked shader registration & draw-time variant lookup (T10; binary fields
 * finalized by E.0b). Relinking and shader destruction return EU4_UNSUPPORTED
 * in initial E.3b/E.3c scope. */
Eu4Status eu4_live_metal_register_linked_shader(
    Eu4LiveMetalAdapter *adapter, const void *shader_ptr,
    const char vertex_sha256[EU4_HASH_CAP],
    const char fragment_sha256[EU4_HASH_CAP], char *reason, size_t reason_size);
Eu4Status eu4_live_metal_resolve_program_variant(
    Eu4LiveMetalAdapter *adapter, const void *shader_ptr, uint32_t flip_v_mask,
    uint32_t *out_program_index, char *reason, size_t reason_size);

/* Execution, planned checkpoint + witness, presentation, diagnostics. */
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

#ifdef __cplusplus
}
#endif
#endif
```

---

## 4. Verification, Negative Controls, and LOC Accounting (Reconciled, T14, T16 & T18)

1. **Host controls:** `adopt(nil)` refuses cleanly; partial init cleans up once; transactional registry failure (simulate mapping fail after backend create → backend index retired, zero leak); pointer-reuse control (`ptr -> id1`, destroy `ptr`, create `ptr -> id2 != id1`, verify `id1` dead); checkpoint boundary + `omit_selected_op` reaches and stops at identical boundary; terminal failure refuses retrospective `checkpoint_readback`; `nextDrawable == nil` fails explicitly; shutdown drains in-flight presentation handler cleanly.
2. **E.3a live control:** Zero trapped GL calls across verified dispatch forms, complete `metal-init-interface.md` postconditions, clean teardown via live launch helper.
3. **E.3b live control:** Planned checkpoint + single shared payload-verified correspondence witness (reused by Phase F — T16); paired `omit_selected_op` run stops at same boundary and alters checkpoint pixels.
4. **E.3c live control:** At least two consecutive frames (`frame N` and `frame N+1`) with `frames_presented >= 2` (`last_presented_time > 0`) and persistent resources surviving frame transition. Note: live presentation proves integration viability, not yet Phase F pixel-exact equivalence.

**LOC & deployment-closure accounting (`AGENTS.md` §8 — single witness budget, relocation vs. deployment closure separated, T18):**
- **E.3a:** Shared extraction overhead in `renderer/adapter_metal_common.{h,mm}` (`+30–50` repo LOC; moved code is `0` net repo LOC, **but adds ~`260–320` LOC of already-existing artifact parsing/hashing/readback code into the live deployment closure**); `renderer/live/metal_live_adapter.{h,mm}` core + direct transactional registry (`190–260` LOC, trimmed by removing vtable); `renderer/engine/gfx_init_metal.{hpp,cpp}` (`180–250` LOC); `renderer/live/eu4_metal_live.mm` RVA patch + GL guards (`120–180` LOC); thin live-Metal launch wrapper in `tools/` (`80–120` LOC — T14); host/live tests (`110–150` LOC). **E.3a Repo Net:** `+710` to `+1,010` LOC.
- **E.3b:** Live draw/clear wiring + boundary checkpoint + **the one shared live correspondence witness** (`190–280` LOC — removes duplicate Phase F witness budget, T16/T18) + tests (`60–90` LOC). **E.3b Repo Net:** `+250` to `+370` LOC.
- **E.3c:** Lazy default back-buffer resolution, `nextDrawable` transfer + locked `addPresentedHandler:` drain, multi-frame lifecycle + tests (`150–230` LOC). **E.3c Repo Net:** `+150` to `+230` LOC.
- **Removed:** `0` LOC.
- **Live deployment closure impact (measured via linker map):** New live code (`~840–1,200` LOC) + shared existing code now linked into live dylib (`workload.{h,mm}` admission subset, `workload_io.h`, `sha256.h`, `adapter_metal_common.{h,mm}` — measured explicitly at E.3a link time rather than guessed).

---

## 5. Compact 5-Field Work Orders (E.3a, E.3b, E.3c)

### E.3a — Exclusive Init, Layer Handoff, GL Guard & Live Launch Helper
```text
Base and objective:
  Accepted E.2a-seed commit + E.0d static ABI/patching note. Implement E.3a
  exclusive Metal init per metal-init-interface.md, child-view CAMetalLayer
  handoff, adapter_metal_common extraction, dispatch-classified GL fail-stop
  guards, and thin live-Metal launcher reusing the BetterDisplay process owner.
Scope and owner:
  renderer/adapter_metal_common.{h,mm} (plus CMakeLists.txt & validation/qualify.py
  compile_metal update), renderer/live/{metal_live_adapter,eu4_metal_live}.{h,mm},
  renderer/engine/gfx_init_metal.{hpp,cpp}, thin live launch helper in tools/,
  and host tests. No back-buffer creation in _GfxInit; no E.3c presentation.
Evidence and resources:
  E.0d patching/ABI note, metal-init-interface.md, authorized bounded live
  session under AGENTS.md §12. Requires operator approval for E.3a LOC envelope
  and validator compile_metal update.
Verification:
  Host nil-layer, partial-init cleanup, transactional registry rollback,
  pointer-reuse, and GL-guard tests; authorized live E.3a run confirming full
  init postconditions, zero trapped GL calls, clean teardown, and measured
  linker deployment closure.
Stop/report:
  Stop at first unverified indirect call or trapped GL path; report RVA/symbol,
  SHAs, exact added/removed/net LOC, and measured linker deployment closure.
```

### E.3b — First Engine-Driven Live GPU Checkpoint & Witness *(Finalized by E.0b, E.2a-dyn & E.3a)*
```text
Base and objective:
  Accepted E.3a + E.2a-dyn commits + E.0b shader note (+ E.2b if first op is
  clear). Execute one real engine-originated draw/clear into metal_incremental_execute,
  retain boundary-selected post-commit checkpoint + payload-verified witness,
  fail-stop on unsupported calls.
Scope and owner:
  renderer/live/, renderer/engine/ (reusing gfx_draw / gfx_clear), host/live
  tests. Pull forward any capability demanded before first checkpoint.
Evidence and resources:
  E.0b prepared shader artifact(s) + _GfxLinkShader postconditions; authorized
  bounded live session; operator approval for E.3b LOC envelope.
Verification:
  Boundary checkpoint image + payload-verified witness JSON (T16); paired
  omit_selected_op run reaches & stops at identical boundary and changes pixels;
  non-contamination on refusal.
Stop/report:
  Stop at first unsupported call prior to checkpoint; report exact op/RVA,
  checkpoint & witness hashes, SHAs, and added/removed/net LOC.
```

### E.3c — First Complete Live Presentation & Multi-Frame Transition *(Finalized by E.3b)*
```text
Base and objective:
  Accepted E.3b commit (+ any E.4 capability pulled forward for frame 1).
  Implement lazy default back-buffer resolution, _GfxPresent transfer + locked
  addPresentedHandler: verification + shutdown drain, and frame N -> N+1.
Scope and owner:
  renderer/live/metal_live_adapter.mm, renderer/live/eu4_metal_live.mm, and
  host/live tests. Fail-stop on nil drawable, resize mismatch, or unsupported op.
Evidence and resources:
  E.3b observed default-target and frame-1 call sequence; authorized bounded
  live session; operator approval for E.3c LOC envelope.
Verification:
  Host nil-drawable failure & callback-drain shutdown tests; authorized live
  E.3c run achieving frames_presented >= 2 (last_presented_time > 0) with
  persistent resources surviving frame transition and zero skipped required ops.
Stop/report:
  Stop at first unsupported frame-1/frame-2 op or resize mismatch; report
  exact gap, presentation timestamps, SHAs, and added/removed/net LOC.
```
