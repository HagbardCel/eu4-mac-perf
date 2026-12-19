# Stage E.3 — Exclusive Live Metal Integration (E.3a / E.3b / E.3c)

**A0 ownership note (2026-12-09):** E.3 remains the functional and scientific
milestone described here. Development ownership follows
[the autonomous reconstruction handover](autonomous-reconstruction-handover.md).
E.3c presentation is a **demand-driven functional milestone**, not an obligatory
A2/A3 infrastructure deliverable: it is reached when a reconstructed capability
requires presentation. The accepted E.3b integration clear and all outstanding
acceptance requirements are unchanged.

**Status:** Proposed stage plan; requires explicit operator authorization for implementation and for a bounded live EU4 session under `AGENTS.md` §12 (autonomous experiments permitted within an authorized session and scope; no automatic extension).  
**Implementation status (2026-12-09):** E.3a is accepted. E.3b's authentic
first engine-originated clear was observed at the pre-corrective artifact, and
the consolidated T09 artifact `ab7cf76b` reached and retained `_GfxClear` in run
`dsh-metal-jf2potu8`. The V01–V06 final artifact `31fbbc9b` is independently qualified and
executed live in run `dsh-metal-08_85t3f`, which accepted `_GfxClear`; the
prior `ab7cf76b`/`jf2potu8` acceptance remains historical. The authoritative accepted/candidate
identities are in
[status.md](../status-history.md#final-e3b-identities); no merge or E.3c is authorized.
Causal draw qualification, presentation and further rendering expansion remain
open. See
[status.md](../status-history.md#stage-e3b-first-engine-driven-boundary-checkpoint).

The immediate admitted experiment is the **first full clear of the undefined
default back buffer**, retained as an integration checkpoint. Draw checkpoints,
offscreen targets, arbitrary match ordinals and causal omission are deliberately
deferred until an authentic consumer requires them. The accepted integration
clear completes E.3b's boundary requirement; a causally qualified draw
checkpoint and E.3c presentation remain deferred.

The §2.4 prepared shader association and its `uniform_bound` of one belong to
the retained offscreen producer/confirmation evidence. They are **not** assumed
to apply to the loading-screen `CreateEffectFromFileNew` effect; its actual
source, link inputs, uniform-member extent and sampler interface must be
established by the next evidence-first investigation before any shader
extension.

**Depends on:** E.3a depends on **E.0d** (static live ABI & patching verification) + **E.2a-seed** (empty live seed) — **not** E.0b or E.2a-dyn (S04, T18). E.3b depends on **E.0b** (for its first checkpoint shader) + **E.2a-dyn** + **E.2b** if its first op is a clear. Any E.4 capability required by the first live frame is pulled forward on demand (R22).

---

## 1. Objective and Evidence Milestones

- **E.3a — Exclusive Ownership and Initialization (Tightly Scoped — U10):** Prove [docs/knowledge/gfx/metal-init-interface.md](../knowledge/gfx/metal-init-interface.md) postconditions (device, queue, empty context, default states, fallback texture, minimal init pointer mapping), child-view `CAMetalLayer` handoff, verified dispatch-classified GL fail-stop guards, generalized `tools/original_process.py` live launch, and clean process-owner settlement with engine `_GfxShutdown` reported separately when observed (U11). E.3a needs no prepared shader inputs, artifact loading or shader registry.
- **E.3b — First Engine-Driven Live GPU Checkpoint:** Execute a real engine-originated clear or draw through the patched `_Gfx*` seam into `metal_incremental_execute` (adding `adapter_metal_common` extraction, lazy default-target resolution if targeting back buffer, unified texture/target registry, and scoped prepared shader loading when required by the admitted path), retain a boundary-selected checkpoint + payload-verified witness, and fail-stop on unsupported calls. Distinguishes **integration checkpoint** (e.g., full clear of undefined storage, where omission leaves undefined storage and needs no omission image) from **causally qualified rendering checkpoint** (defined pre-op storage with valid pixel-differing omission — U13).
- **E.3c — First Complete Live Presentation & Multi-Frame Transition:** Present complete frames via `_GfxPresent` using an ARC-retained callback-owned `Eu4PresentRecord` (safe even on bounded wait timeout — U12), explicit `metal_incremental_complete` per frame boundary, and verified consecutive `(frame N, frame N+1)` presentation with a retained-resource dependency.

---

## 2. Architectural Design

### 2.1 Dispatch-Classified Exclusive GL Fail-Stop Boundary (Resolves S15 & T12)
Darwin `__DATA,__interpose` intercepts imported symbol stubs, **not** already-resolved or indirect function pointers. Do **not** trap all `dlsym` calls indiscriminately (which risks breaking unrelated host runtime lookups), and do **not** claim that replacing `_GfxInit` + trapping `SDL_GL_GetProcAddress` proves exclusion of every indirect pointer. The [E.0d dispatch audit](../knowledge/gfx/e0d-live-patching-abi.md) identifies distinct imported and in-image routes. E.3a verifies the corresponding bounded controls.

| Dispatch Form | Enforcement Mechanism | Claim Scope |
| --- | --- | --- |
| Imported GL stubs (`glDrawArrays`, `glClear`) | Verified `__DATA,__interpose` fail-stop trap | Verified per trapped import |
| In-image SDL GL entries (`SDL_GL_CreateContext`, `SDL_GL_SwapWindow`) | Guard the pinned entry or a verified enclosing path | Verified per guarded entry or call path |
| Known GL resolver routes (`_glewInit`, `SDL_GL_GetProcAddress`) | Verified elimination/interception | Verified for audited resolver routes only |
| Already-populated GL function pointers | Verify exclusion on admitted paths using the E.0d audit. Guard the enclosing engine entry when coverage is unestablished | Bounded to audited dispatch routes |
| Unreplaced consequential `_Gfx*` entries (`inventory.md`) | Targeted entry-level fail-stop guards installed before continuation at known unsupported RVAs on the admitted path | Explicitly scoped to guarded RVAs + observed interval |

Before authorized continuation, identify the eight installed replacements,
the verified window handoff and swap bypass, the consequential original
entries deliberately retained and their admission conditions, the
unsupported paths with installed guards, and the verified stop boundary
before any further unadmitted path. Arm the `_GfxCreateVertexBuffer` guard
and establish interception or verified elimination for scoped GL import,
SDL and resolver routes. A listed RVA records a site. Enforcement requires
an installed guard or a verified earlier stop. Retain `_GfxBeginScene` only
with its other effects admitted and the null-current-shader condition
established throughout the interval or checked before original entry.

### 2.2 Historical Bootstrap Reuse & Exclusive-Metal Launch Integration (Resolves R17 & T14)
Extract only the minimal verified behavior into maintained code; never depend on the historical checkout at runtime:

| Historical / Existing Mechanism | Treatment in E.3 |
| --- | --- |
| `SDL_GetWindowWMInfo` window lookup & child `NSView`/`CAMetalLayer` attachment | Reuse minimal maintained implementation |
| `SDL_GL_SetSwapInterval` bypass (`0x13cc1e4`) | Preserve where required |
| Historical synthetic clear (`a1`) & terminating `_glewInit` hook (`0x15e91fd`) | **Do not retain** |
| Separate bootstrap `g_queue` | **Remove or transfer** ownership into the one backend queue |
| Existing process owner (`tools/original_process.py:run_capture` — GL-specific: requires `request.json`+`blobs/`, sets `EU4_GL_CAPTURE_REQUEST`, waits for `observation.json`) | **Minimal protocol generalization of `tools/original_process.py` (U11):** extract reusable lifecycle (launch lease, pinned executable + library SHA-256 verification, BetterDisplay placement/isolation, deadline, termination/reaping, cancellation, settings restoration) and accept a small protocol-specific completion predicate + Metal config handoff (`EU4_METAL_LIVE_CONFIG`) / milestone report path. **Never** conflate external process termination/reaping with verified in-process `_GfxShutdown` execution (report engine shutdown, external termination, and failure cleanup as distinct outcomes). |

### 2.3 Named Shared Extractions & Build-Closure Integration (Deferred to E.3b — Resolves S19, T13, U09 & U10)
Do **not** transfer ownership of existing shared helpers (`eu4_io_read_file` stays in `renderer/workload_io.h`; `metal_prepare_readback` stays in `renderer/metal/backend.mm`; `eu4_workload_load` stays in `renderer/workload.mm`), and **defer** extracting shader-artifact loading until **E.3b** (first shader-dependent operation — U10):

| Responsibility | Treatment & Owner |
| --- | --- |
| Program document & MSL artifact parsing (`load_program_document`, `read_document`) | Extract from `renderer/adapter_metal.mm` into `renderer/adapter_metal_common.{h,mm}` when the first shader-dependent path requires it in **E.3b**. Pass an explicit E.0b-established `uniform_bound` (replacing offline future-op `uniform_bound(workload)` — U09) |
| File & digest validation (`eu4_io_read_file`, `sha256.h`) | Reuse existing `renderer/workload_io.h` & `renderer/sha256.h` unchanged |
| Native target initialization & readback preparation (`metal_prepare_readback`) | Keep in `renderer/metal/backend.mm` |
| Common Metal readback extraction & command-buffer submit/wait helper | Reuse any helper already extracted in E.1 (`U02`) / move shared orchestration into `renderer/adapter_metal_common.{h,mm}` |
| Finite replay (`eu4_replay_metal`, `load_program_index`, `uniform_bound`) | Keep strictly offline in `renderer/adapter_metal.mm` (never linked into live dylib) |
| Workload-file loader (`eu4_workload_load`) | Stays in `renderer/workload.mm`; measure actual linked object closure via linker map |

**Required build-closure updates (T13):** When `renderer/adapter_metal_common.mm` is introduced in E.3b, add it to both `CMakeLists.txt` and `compile_metal` in `validation/qualify.py` (trusted validator update).

### 2.4 Ordinary Reserve-Before-Allocate Registry, Unified Texture/Target Records & Scoped Shader Admission (Resolves U07, U08 & U09)
Expose **ordinary direct C functions** on `Eu4LiveMetalAdapter *` (no vtable — T11) with leak-free ordering and unified alias ownership (E.3a uses a fixed single-slot fallback record for reserve-before-allocate and duplicate/occupied refusal without dynamic allocation, expanding to multi-record target/texture storage in E.3b):
1. **Reserve-before-allocate creation (eliminates nonexistent standalone destroy rollback — U07):** Because `renderer/metal/backend.h` has **no** standalone `metal_incremental_destroy_buffer` / `metal_incremental_destroy_texture` functions (buffer/texture destruction happens via `EU4_OP_BUFFER_DESTROY` / `EU4_OP_TEXTURE_DESTROY` on `metal_incremental_execute`), creation functions:
   - Step 1: Validate `engine_ptr` is not already live and **pre-reserve** the registry slot (failing cleanly before any GPU allocation if duplicate/OOM).
   - Step 2: Allocate GPU resource (`metal_incremental_create_*`).
   - Step 3: Fill the pre-reserved slot with the canonical index(es) (infallible publish; on Step 2 failure, simply discard the reserved empty slot).
2. **Normal destruction via existing typed lifecycle ops (U07, V01):** `eu4_live_metal_destroy_buffer` emits `EU4_OP_BUFFER_DESTROY`, and `eu4_live_metal_destroy_texture_or_target` emits `EU4_OP_TEXTURE_DESTROY` (for non-target textures) or calls `metal_incremental_destroy_target` (for target/aliased headers) through `metal_incremental_execute` on the adapter's current command buffer, removing the registry entry only after backend retirement succeeds (`EU4_OK`).
3. **Unified `0x44`-byte texture/target registry record (U08):** Because EU4 uses a single `0x44`-byte header for both textures and render targets (`docs/knowledge/gfx/types.md`) and `_GfxDestroyTexture` delegates to `_GfxClearTexture`, store **one** registry record per engine texture/target pointer containing both `target_index` (or `UINT32_MAX`) and `texture_index` (or `UINT32_MAX`). For a sampleable target: `resolve_target` returns `target_index`, `lookup_texture` returns `texture_index`, and unified destruction retires **both** aliases atomically (exact `_GfxDestroyTexture`/`_GfxClearTexture` original dispatch route recovered before replacing it).
4. **Scoped live shader admission.** A shader-independent checkpoint needs no shader preparation, artifact loading or registry initialization. For an E.3b run that reaches a shader-dependent path, use the [retained witness and artifact joins](../knowledge/renderer/e0b-shader-discovery.md#source-ownership-and-artifact-lookup). Offline preparation verifies the source evidence, and the live run binds the prepared input and artifacts by digest. The adapter validates that binding and owns the associations before admitting the first shader-dependent path. Pick the loading point to suit the verified path. The engine seam validates registered object identity, readable shader and attribute ranges, and actual link inputs. The adapter owns the stage bytes and registration, and looks up the unique association from those bytes' digests and the checked attribute inputs. `Eu4Program` remains the canonical source descriptor. The existing parser receives the retained program's ordinary-member bound of one.

   Follow the [shader ownership and teardown contract](../knowledge/renderer/e0b-shader-discovery.md#live-shader-header-and-retained-readers). Stage-add and link helpers report `Eu4Status` internally. Wrappers return engine success only after admission. Other statuses end the bounded path through the existing fail-stop before original recovery can run. At draw preflight the adapter derives the sampler orientation from the actual canonical resource origins. An incompatible vector returns `EU4_UNSUPPORTED` before encoding and state commit. Preserve E.1's engine-owned original-layout checks and qualification controls when adding typed live input.

   **E.3b finalization gate.** Starting at the accepted E.3a boundary, establish the first reached shader path, source and layout extents, attribute-link values and their correspondence to the selected prepared witness, consequential retained readers, and safe engine/backend release ordering. Finalize the prepared-input binding in the existing E.3a/E.3b protocol. Prefer preserving original `BuildGLSL` and the build-and-add wrappers where their reached effects are admitted for exclusive Metal. Replace the final stage-add boundary and consume the original generated bytes there. Reconstruct source generation only if a demonstrated dependency rules out retaining it. Replace or guard reachable GL-name readers before access. If any input is unestablished, stop at that boundary. Choose the narrow checked helper signatures once the typed live inputs are verified.

### 2.5 Authoritative Init Contract, Seed Lifetime & Lazy Default Back-Buffer (Resolves S18, T08 & U10)
- **[docs/knowledge/gfx/metal-init-interface.md](../knowledge/gfx/metal-init-interface.md) is authoritative** for `_GfxGetGraphicsSettings`, `_GfxInit`, `_GfxSet*State`, `_GfxShutdown`, `_GfxReset`, and `_GfxOnResetMasterContext`.
- **Persistent empty seed ownership (T08):** `Eu4LiveMetalAdapter` owns the empty seed `Eu4Workload` struct until `metal_release()` inside `eu4_live_metal_shutdown()`.
- **Lazy default back-buffer resolution (S18, U10):** Not created in `_GfxInit` and not recreated in `_GfxReset`; implemented as soon as the first default-target clear/draw is reached (potentially **E.3b**, not deferred solely to E.3c). `nullptr` target resolves to the lazily materialized canonical default target, distinguishing window size (`+0xa0/+0xa4`), `CAMetalLayer.drawableSize`, target dimensions, and real resize events.

### 2.6 Explicit Checkpoint Execution Sequence, Failure Outcomes, Safe Async Presentation & Multi-Frame Submission (Resolves T15, U12, U13 & V03)
- **Narrow checkpoint execution & commit sequence (V03):** Every engine-originated live operation follows one strict five-step sequence so engine state never advances ahead of backend execution and `eu4_live_metal_submit_op` never assumes premature state commit:
  1. *Prepare canonical operation* (read-only engine preparation: `gfx_draw_prepare` / clear translation).
  2. *Evaluate diagnostic boundary* (before encoding; `omit_selected_op` suppresses encoding only in an authorized isolated causal control).
  3. *Admit and encode* via the existing incremental backend (`metal_incremental_execute`).
  4. *Commit engine state on `EU4_OK` only* (`gfx_draw_commit_state` — never after failed admission or encoding).
  5. *Observe selected checkpoint* (when boundary matched: `metal_prepare_readback`, commit, verify `MTLCommandBufferStatusCompleted`, write image + witness, `metal_incremental_complete`, clean exit via process owner).
- **Three failure/stop outcomes (V03):**
  1. *Planned stop after successful commit:* Complete and retain verified checkpoint + witness, then exit cleanly.
  2. *Nonterminal preflight refusal before contamination:* Log exact op/RVA/reason; retain an *already-completed* prior observation only if uncontaminated; terminate cleanly.
  3. *Terminal/sticky failure:* Log exact error/RVA and terminate cleanly—**never** claim a newly recovered retrospective checkpoint.
- **Undefined-target omission distinction (U13):**
  - *Integration checkpoint:* If the selected op establishes previously `EU4_ATTACHMENT_UNDEFINED` contents (e.g., first full clear of a newly allocated target), omitting it leaves undefined storage which must refuse readback; the milestone validly proves integration without demanding an impossible omission image.
  - *Causally qualified checkpoint:* Selects an operation whose relevant pre-op attachments (color, and depth/stencil if consumed) are already defined and corresponding, so `omit_selected_op == true` reaches the same boundary, suppresses only that op, and produces a valid pixel-differing readback.
- **Safe async `addPresentedHandler:` ownership & multi-frame lifecycle (U12, V04):**
  - *Transfer contract:* Refuse presenting any target whose color attachment is still `EU4_ATTACHMENT_UNDEFINED` (V04). `CAMetalLayer.pixelFormat = MTLPixelFormatBGRA8Unorm` (matching target format/color-space with zero silent sRGB conversion), top-left row origin, exact back-buffer vs. `drawable.texture` dimension match (fail-stop or explicit resize on mismatch), and `framebufferOnly = NO` only when blit/readback requires it. `nextDrawable == nil` is a fail-stop in accepted runs.
  - *Callback-owned lifetime (fixes U12 use-after-free):* Do **not** rely on a bounded shutdown timeout alone to prevent use-after-free. Allocate a small Objective-C / ARC-retained `Eu4PresentRecord` object (holding a lock and bounded array of `(frame_id, presented_time, status)` records) retained independently by both the adapter and each `addPresentedHandler:` block. After a bounded verification wait in shutdown, verification fails or reports incomplete if callbacks have not arrived, while any late callback writes safely into the retained `Eu4PresentRecord` and **never** touches destroyed adapter or engine memory.
  - *Explicit multi-frame submission sequence (U12):* Each frame strictly follows: encode frame ops → encode drawable transfer → `presentDrawable:` + `addPresentedHandler:` → `commit` → verify `MTLCommandBufferStatusCompleted` → **`metal_incremental_complete`** (releasing submission association before obtaining the next frame's command buffer). E.3c verifies concrete consecutive `(frame_id = N, frame_id = N+1)` presented records plus a retained-resource dependency on frame `N+1`.

---

## 3. Function Classification & Established-Boundary Headers

| Function / Component | Classification | Owner / Location |
| --- | --- | --- |
| `load_program_document`, `read_document`, common Metal readback/submit orchestration | **Existing requiring extension** (extracted in **E.3b** + `CMakeLists.txt` & `qualify.py` update; explicit `uniform_bound` — U09, U10) | `renderer/adapter_metal.mm` → `renderer/adapter_metal_common.{h,mm}` |
| `eu4_io_read_file`, `metal_prepare_readback`, `metal_incremental_*` | **Existing verified** (+ E.2 extensions) | `renderer/workload_io.h`, `renderer/metal/backend.{h,mm}` |
| `Eu4LiveMetalConfig`, `Eu4LiveMetalReport`, `tools/original_process.py:run_capture` Metal protocol & `CMakeLists.txt` x86-64 live dylib target | **Evidence-dependent / E.3a Finalization Gate (U11, V06)** — finalize native dylib target & framework closure, pure-C++ header boundary, `EU4_METAL_LIVE_CONFIG` request/report format, process-identity binding, completion predicate, and `_GfxShutdown` vs. external termination reporting before E.3a coding | `CMakeLists.txt`, `tools/original_process.py`, `renderer/live/metal_live_adapter.h` |
| `eu4_live_metal_{adopt,shutdown,create_*,destroy_*,resolve_target,submit_op,checkpoint_readback,present}` | **Proposed** (split across E.3a / E.3b / E.3c per U10; reserve-before-allocate + unified texture/target record + ARC `Eu4PresentRecord`) | `renderer/live/metal_live_adapter.{h,mm}` |
| Shader admission and draw-preflight helper interfaces | **Evidence-dependent.** §2.4 defines the design. E.3b verifies the first shader route, checked layout inputs, retained readers and safe teardown before fixing signatures. | Engine seam and live adapter |
| Thin x86-64 ABI wrappers & RVA patch/trap shim | **Evidence-dependent**. E.0d supplies the static audit. E.3a verifies the reached patch and guard paths. | `renderer/live/eu4_metal_live.mm` |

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
    const char *prepared_program_dir;  /* Required only for a shader-dependent run. */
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

/* Reserve-before-allocate resource/registry API — no vtable (T11) and no
 * nonexistent standalone buffer/texture destroy functions (U07).
 * - E.3a implements adopt/shutdown and fallback creation. Shutdown owns fallback release.
 * - E.3b adds remaining buffer/texture/target/shader helpers as demanded.
 * - Create reserves registry slot BEFORE backend allocation (eliminating
 *   compensating rollback destruction).
 * - Destroy buffers/textures via EU4_OP_{BUFFER,TEXTURE}_DESTROY through
 *   metal_incremental_execute.
 * - One unified registry record per 0x44 engine texture/target header stores
 *   both target_index and texture_index and retires both aliases (U08). */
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
/* Unified retirement for a 0x44 texture OR sampleable target header (U08):
 * retires both target_index (via metal_incremental_destroy_target) and
 * texture_index (via EU4_OP_TEXTURE_DESTROY if non-target) atomically. */
Eu4Status eu4_live_metal_destroy_texture_or_target(Eu4LiveMetalAdapter *adapter,
                                                   const void *engine_ptr,
                                                   char *reason,
                                                   size_t reason_size);
uint32_t  eu4_live_metal_lookup_texture(const Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr);

Eu4Status eu4_live_metal_create_target(Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr,
                                       const Eu4Target *target, bool sampleable,
                                       uint32_t *out_target_index,
                                       int32_t *out_color_texture_index,
                                       char *reason, size_t reason_size);
/* `engine_ptr == NULL` lazily materializes/resolves the default back buffer
 * (implemented at first default-target op, potentially E.3b — U10). */
Eu4Status eu4_live_metal_resolve_target(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        uint32_t *out_target_index,
                                        char *reason, size_t reason_size);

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

1. **Host controls (V01).** E.3a exercises nil-layer refusal, partial
   initialization cleanup, reservation and backend allocation refusal,
   pointer retry, and teardown of the full fallback ownership chain.
   E.3b adds individual resource retirement and reuse, checkpoint boundary
   and omission controls, and readback refusal after terminal failure.
   E.3c adds undefined-target and nil-drawable refusal and late presentation
   callback ownership.
2. **E.3a acceptance.**
   - **Initialization:** Verify every authoritative init postcondition within the bounded interval, with no original GL operation, unexpected GL or resolver trap, premature guard, or unverified indirect transfer. Any such event invalidates the affected initialization claim. Zero reported traps alone establishes only the observed trap count.
   - **Artifact qualification:** Run both ARM64 and Rosetta hosts and verify
     interposition and executable identity with the x86-64 deployment dylib.
     Bind the controls to the deployed SHA-256 and linker map. Acceptance
     requires an operator-authorized bounded authentic observation on that
     digest, including the native initialization witness, process cleanup and
     display restoration. Verify the retained output with
     `tools.capture verify --current`.
   - **Continuation:** An expected unsupported-entry guard after successful initialization establishes the continuation boundary. Report the entry separately. If external termination ends the interval after successful initialization without reaching a guard, subsequent reachability remains unknown. Neither outcome requires progression beyond the E.3a scope.
   - **Guard controls:** Deliberately exercise each required guard, including the vertex-buffer guard, to verify it stops before consequential effects. Record these as negative controls separate from ordinary initialization.
   - **Operational closure:** Require clean settlement through the §2.2 process owner, including applicable termination and reaping and verified display and settings restoration. Report cleanup failure as failed operational closure even when initialization postconditions passed. Report whether engine `_GfxShutdown` was observed separately from external termination. An otherwise clean bounded run can close without observing natural engine shutdown.

3. **E.3b live control (V02):** Planned checkpoint after commit + single shared payload-verified correspondence witness (reused by Phase F — T16). Report integration vs. causally qualified checkpoint honestly: require a pixel-changing paired `omit_selected_op` readback **only** when the selected operation's pre-operation attachment contents are already defined (never demanding an omission image from `EU4_ATTACHMENT_UNDEFINED` storage).
4. **E.3c live control:** At least two consecutive frames (`frame N` and `frame N+1`) with `frames_presented >= 2` (`last_presented_time > 0`) and persistent resources surviving frame transition. Note: live presentation proves integration viability, not yet Phase F pixel-exact equivalence.

**LOC & deployment-closure accounting (`AGENTS.md` §8 — tightened E.3a scope, exact arithmetic, U10 & U15):**
- **E.3a (init-only scope — U10):** `renderer/live/metal_live_adapter.{h,mm}` (adopt, queue, persistent empty seed, fallback-texture registry: `140–190`); `renderer/engine/gfx_init_metal.{hpp,cpp}` (`180–250`); `renderer/live/eu4_metal_live.mm` init RVA patches + GL guards (`120–180`); `tools/original_process.py` minimal Metal protocol generalization (`70–110` — U11); host/live E.3a tests (`100–140`). **E.3a Repo Net:** `+610` to `+870` LOC.
- **E.3b (first engine checkpoint, shared extraction, lazy default target, witness):** `renderer/adapter_metal_common.{h,mm}` extraction wrapper overhead (`30–50` repo LOC; moved code is `0` net repo LOC, adding existing artifact parsing/readback to live linker closure); `renderer/live/` draw/clear wiring + unified target/texture registry + scoped prepared shader loading + lazy default target + boundary checkpoint + single shared witness (`230–330`); host/live E.3b tests (`70–100`). **E.3b Repo Net:** `+330` to `+480` LOC.
- **E.3c (presentation + ARC `Eu4PresentRecord` + multi-frame):** `renderer/live/` drawable transfer, `Eu4PresentRecord` callback-owned lifetime, `metal_incremental_complete` multi-frame loop + tests (`140–210`). **E.3c Repo Net:** `+140` to `+210` LOC.
- **Removed:** `0` LOC.
- **Live deployment closure impact:** Measured via linker map at E.3a and E.3b (separating newly authored live code from existing shared units linked into the dylib).

---

## 5. Compact 5-Field Work Orders (E.3a, E.3b, E.3c)

### E.3a — Exclusive Init, Fallback Texture, GL Guards & Generalized Live Launch *(Tightened Scope — U10, U11)*
```text
Base and objective:
  Accepted E.2a-seed commit + E.0d static ABI/patching note. Implement ONLY the
  E.3a initialization seam per metal-init-interface.md (adopt, queue, empty
  seed, default states, fallback texture, minimal init registry), GL fail-stop
  guards, and minimal Metal protocol support in tools/original_process.py.
Scope and owner:
  CMakeLists.txt (x86-64 libeu4-metal-live.dylib target & source/framework
  closure — V06), renderer/live/{metal_live_adapter,eu4_metal_live}.{h,mm},
  renderer/engine/gfx_init_metal.{hpp,cpp} (pure C++, no ObjC headers),
  tools/original_process.py (finalized Metal config/report/completion protocol),
  and host tests. Defer adapter_metal_common shader loader & dynamic target/
  shader registries to E.3b; no back-buffer creation in _GfxInit.
Evidence and resources:
  E.0d patching/ABI note, metal-init-interface.md, authorized bounded live
  session under AGENTS.md §12. Requires operator approval (+610-870 net LOC).
Verification:
  Verify the selected patch windows and pre-dispatch controls in §2.1.
  Run nil-layer, partial-init cleanup, reserve-before-allocate and deliberate
  guard controls. In the authorized live run apply §4 acceptance at the
  initialization boundary. Report later guard reachability and observed
  engine shutdown separately. Require clean §2.2 settlement, including
  applicable termination/reaping and display/settings restoration, for
  operational closure. Record the measured linker deployment closure.
Stop/report:
  Stop at the verified boundary before any unadmitted path. A premature
  guard, unexpected GL route or unverified transfer fails the affected init
  claim. Report the interval, postconditions, boundary, RVA/symbol, SHAs,
  added/removed/net LOC and measured deployment closure.
```

### E.3b — First Engine-Driven Live GPU Checkpoint & Witness *(Depends on E.0b, E.2a-dyn & E.3a)*

The [retained shader scope](../knowledge/renderer/e0b-shader-discovery.md) supplies the initial artifact joins and loader bound. The §2.4 gate owns the remaining live-entry and layout decisions.
```text
Base and objective:
  Accepted E.3a + E.2a-dyn commits + E.0b shader/loader note (+ E.2b if first
  op is _GfxClear). Extract renderer/adapter_metal_common.{h,mm} (with explicit
  live uniform_bound), add unified texture/target registry, lazy default target
  (if targeting back buffer), boundary checkpoint and payload-verified
  witness. Use prepared shader loading only for a shader-dependent path.
  Fail-stop on unsupported calls.
Scope and owner:
  renderer/adapter_metal_common.{h,mm} (plus CMakeLists.txt & validation/qualify.py
  compile_metal update), renderer/live/, renderer/engine/, host/live tests.
Evidence and resources:
  For shader-dependent runs, use E.0b prepared source/interface associations
  and the per-program loader bound. Requires an authorized bounded live
  session and operator approval (+330-480 net LOC and validator
  compile_metal update).
Verification:
  Verify the prepared-input binding and §2.4 gate before admitting the first
  shader-dependent path.
  Check provenance binding, partial-create and failed-link cleanup, fail-stop
  before engine recovery, and orientation refusal before encoding or commit.
  Preserve the E.1 original-layout controls. Run unified target/texture
  lookup, retirement and pointer-reuse host tests, then retain a live
  boundary checkpoint + witness (reporting integration vs causal checkpoint
  honestly — U13; paired omit_selected_op only when pre-op storage is defined).
Stop/report:
  Stop at first unsupported call prior to checkpoint; report exact op/RVA,
  checkpoint & witness hashes, SHAs, and added/removed/net LOC.
```

### E.3c — First Complete Live Presentation & Multi-Frame Transition *(Finalized by E.3b)*
```text
Base and objective:
  Accepted E.3b commit (+ any E.4 capability pulled forward for frame 1).
  Implement _GfxPresent drawable transfer, ARC-retained callback-owned
  Eu4PresentRecord (safe on timeout), metal_incremental_complete per frame,
  and sustained frame N -> N+1 transition with retained resource dependency.
Scope and owner:
  renderer/live/metal_live_adapter.mm, renderer/live/eu4_metal_live.mm, and
  host/live tests. Fail-stop on nil drawable, resize mismatch, or unsupported op.
Evidence and resources:
  E.3b observed default-target and frame-1 call sequence; authorized bounded
  live session; operator approval (+140-210 net LOC).
Verification:
  Host nil-drawable failure & late-callback-after-timeout safety tests; live
  E.3c run verifying consecutive presented frame IDs (N, N+1), completed
  submissions, retained-resource use on frame N+1, and zero skipped ops.
Stop/report:
  Stop at first unsupported frame-1/frame-2 op or resize mismatch; report
  exact gap, frame presentation records, SHAs, and added/removed/net LOC.
```
