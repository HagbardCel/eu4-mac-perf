# Stage E.2 — Empty Live Seed, Dynamic Runtime Tables, and Extracted Incremental Clear

**Status:** E.2a and its review corrections fit the approved +650 LOC envelope. The corrected implementation independently qualified at `b7d1ade` with all 14 mandatory cases exact. See the [implemented scope](../status-history.md#stage-e2a-incremental-metal-lifecycle-and-clear) and [census](../budget-history.md#stage-e2a-census). E.2b remains demand-driven and evidence-dependent.

**Depends on:** Stage E.1.  
**Unblocks:** Stage E.3.

---

## 1. Demand-Driven Capability Split (E.2a-seed / E.2a-dyn / E.2b — Resolves T18 & U04)

| Substage | Capabilities | Trigger |
| --- | --- | --- |
| **E.2a-seed** | Empty live incremental seed admission (`0` targets / `0` programs), native `metal_prepare` null-range safety audit, explicit seed-lifetime contract, and empty-context sampled-texture create/retire verification (R10, T08, U03). | **Required for E.3a** (directly proves readiness for E.3a's fallback texture) |
| **E.2a-dyn** | Authoritative runtime descriptor accessors across all backend consumers (U05), stable program-record ownership, shared descriptor validators extracted from `renderer/workload.mm` (U06), explicit `EU4_ATTACHMENT_UNDEFINED` first-use rules (T07), shared attachment allocation extracted from `prepare_targets` (T08), **native canonical incremental `EU4_OP_CLEAR` via extracted `prepare_clear_op`/`execute_clear_op` (moved here from E.2b to resolve U04 — requires zero sealed binary ABI!)**, sticky-failure reconciliation on existing `create_buffer`/`create_texture` (U07), and transactional dynamic target/program creation & dead-target refusal (S12, S14). | **Required for E.3b / E.3c** |
| **E.2b** | Sealed-ABI `_GfxClear` engine translation (`0x15ea552`) and any demand-driven engine state setters *strictly* after sealed instruction checks confirm exact encodings (no longer blocks E.2a-dyn's native clear!). | **First load-bearing engine `_GfxClear` or setter dependency** (GL dynamic extensions only when needed for a qualified GL reference) |

---

## 2. Architectural Design

### 2.1 Empty Live Seed, Native Preparation Audit & Authoritative Descriptor Accessors (Resolves S10, S11, T08, U03 & U05)
- **Trusted-validator contract change (S10):** Because `validation/qualify.py` compiles `renderer/workload.{h,mm}` from `REPO_ROOT`, E.2a-seed and E.2a-dyn require explicit reviewed validator revisions updating `renderer/workload.{h,mm}`—never moving trusted admission into candidate ownership.
- **Empty live seed & native preparation audit (T08, U03):** Keep ordered `validate_initial` strict (`target_count >= 1`, `program_count >= 1`, valid `output_target`). Allow `eu4_workload_admit_seed` to admit `target_count == 0`, `program_count == 0`, `output_target == UINT32_MAX`. Audit `metal_prepare` (`renderer/metal/backend.mm:3303–3316`) so zero-count/null pointer ranges (`buffers`, `textures`, `programs`, `targets`) never perform `nullptr + 0` pointer arithmetic or invalid `assign(nullptr, nullptr)`. The caller (including `Eu4LiveMetalAdapter`) keeps its empty seed `Eu4Workload` alive until `metal_release`.
- **Authoritative runtime descriptor lookup across ALL native consumers (U05):** Extending only the stack-local `synthetic` `Eu4Workload` inside `metal_incremental_execute` is insufficient because `prepare_program_at` (`:1825`), `ensure_target_initialized` (`:2646`), `execute_draw` (`:2734`), `metal_prepare_readback`, and lazy program resolution (`:3594`) still read `resources->workload->programs` / `resources->workload->targets` directly!
  - **Fix:** Introduce two small internal accessors in `renderer/metal/backend.mm` (`current_program_desc(resources, idx)` and `current_target_desc(resources, idx)` — or explicit descriptor arguments where helpers already receive them) that resolve ordered seed tables vs. incremental runtime tables uniformly across **every** consumer. Never temporarily overwrite `resources->workload` with a stack-local pointer.
  - **Stable program-record ownership (U05):** Store each dynamically registered program's owned descriptors (`Eu4Program` + `Eu4MetalProgram` + deep-copied nested buffers) inside a pointer-stable container (e.g., `std::unique_ptr<Eu4MetalOwnedProgram>` entries in a vector) or resolve by index so growing the vector never invalidates `Eu4MetalProgramState.description` pointers!
  - Add **only** `const Eu4Liveness *program_alive` and `const Eu4Liveness *target_alive` to `Eu4AdmissionState` (one authoritative descriptor view, zero duplicated counts).

### 2.2 Shared Descriptor Admission, Undefined Targets, and Transactional Lifecycle (Resolves S12, S14, T07–T10, U06 & U07)
1. **Shared descriptor admission + preserved native capability checks — zero duplicated validation (U06, V04):** Expose the existing private `validate_program_descriptor` and `validate_target_descriptor` in `renderer/workload.mm` as shared helpers (`eu4_workload_admit_program`, `eu4_workload_admit_target`) and call them alongside **existing native Metal capability checks** (`check_target_supported` at `renderer/metal/backend.mm:670–718` — single-sample only, non-sRGB, admitted RGB8/RGBA8 color domain, 32-bit depth / 8-bit stencil — and `resolve_program`) inside `metal_incremental_create_program` / `metal_incremental_create_target`. Dynamically created targets must never bypass native Metal restrictions.
   - `EU4_ATTACHMENT_UNDEFINED` is admitted **only** by `eu4_workload_admit_target` for incremental dynamic targets; ordered `eu4_workload_load` and `eu4_workload_validate` continue refusing it.
   - Distinguish initial creation admission from stored runtime metadata: after `metal_incremental_create_target` immediately uploads a `SEED` image and clears the borrowed `initial_color.data` pointer, the stored runtime metadata is marked `color_defined = true` and is never re-passed to creation admission.
2. **Unambiguous creation-only `sampleable` parameter (T09):** Require `target->color_texture == -1` on creation input (any other value returns `EU4_INVALID_INPUT`), and pass explicit `bool sampleable` (`false` → private target; `true` → one shared native `id<MTLTexture>` reusing an extracted allocation helper from `prepare_targets`, storing the assigned index in runtime `target.color_texture` and checking both `INT32_MAX` and `uint32_t` bounds).
3. **Explicit `EU4_ATTACHMENT_UNDEFINED` effective-clear tracking (T07, V04):** `ensure_target_initialized` performs **no** implicit clear on `EU4_ATTACHMENT_UNDEFINED`. Track `color_defined`, `depth_defined`, and `stencil_defined` independently, where **defined-state transitions derive strictly from the admitted and successfully encoded effective clear operation** (preserving existing masks, `clear->state.depth_write`, and scissor restrictions from `prepare_clears` — e.g., a depth clear with `depth_write == false` or a partial/masked color clear does **not** establish defined contents). Before an attachment becomes defined, refuse any operation depending on its prior contents (sampling, readback, **presentation**, blending, partial/scissored clear, depth/stencil test). Ordinary draws never implicitly mark an attachment defined.
4. **Dead-target refusal everywhere (S12C):** Refuse `target_alive[i] == 0` / `texture_alive[i] == 0` in `metal_target_texture`, `metal_prepare_readback`, `eu4_workload_admit_operation`, and `metal_incremental_destroy_target`.
5. **Complete nested lifetimes & program retirement scope (T08, T10):** `metal_incremental_create_program` deep-copies GLSL bytes, `Eu4Program.constants` + payloads, MSL bytes, and `Eu4MetalProgram.uniforms` into stable backend-owned storage. Program destruction/relinking remains explicitly unsupported (`EU4_UNSUPPORTED`) in the initial live scope until demanded.
6. **Reconciled sticky-failure & atomic vector publication (S14, U07):**
   - Return `EU4_INVALID_INPUT` when `resources->execution_failed == true` across **all** incremental creation functions—explicitly extending existing `metal_incremental_create_buffer` and `metal_incremental_create_texture` so they match `metal_incremental_execute` and `metal_prepare_readback` (U07).
   - **No standalone buffer/texture destroy functions (U07):** Normal buffer/texture destruction continues reusing `EU4_OP_BUFFER_DESTROY` / `EU4_OP_TEXTURE_DESTROY` via `metal_incremental_execute`.
   - **Atomic multi-vector publication:** Pre-`reserve()` all affected backend vectors before appending (or apply local rollback on failure) so partial allocation failure never leaves tables out of sync.

### 2.3 Mechanical Extraction of Native Per-Operation Clear Helpers (In E.2a-dyn — Resolves S13 & U04)
Because `Eu4Clear` is already fully defined in `renderer/workload.h`, native incremental `EU4_OP_CLEAR` does **not** depend on sealed `_GfxClear` binary ABI recovery:
- Extract `prepare_clear_op` and `execute_clear_op` from `prepare_clears` (`backend.mm:2405`) and `execute_clear` (`:2890`) in **E.2a-dyn** so both ordered and incremental clear share one path, removing the refusal at `backend.mm:3641–3646` while preserving existing Metal clear-domain refusals (e.g., scissored depth/stencil clears).
- **E.2b** then handles only sealed-ABI `_GfxClear` (`0x15ea552`) and demand-driven engine state setters (verifying `_GfxClear` flags/masks/clear values and `_GfxSetViewPort` raw 24-byte dword order from sealed instructions—no invented `GfxClearArgs` or `GfxViewport`).

---

## 3. Function Classification & Established-Boundary Headers

| Function / Component | Classification | Owner / Location |
| --- | --- | --- |
| `eu4_workload_admit_seed`, `eu4_workload_admit_operation`, `Eu4AdmissionState`, extracted `eu4_workload_admit_{program,target}` | **Existing requiring extension** | `renderer/workload.{h,mm}` (trusted validator revision) |
| `metal_prepare` (null-range audit), `metal_incremental_create_{buffer,texture}` (sticky-failure check), `prepare_targets`, `prepare_program_at`, `ensure_target_initialized`, `execute_draw`, `prepare_clears`/`execute_clear`, `metal_target_texture`, `metal_prepare_readback` | **Existing requiring extension** | `renderer/metal/backend.mm` |
| `metal_incremental_create_program`, `metal_incremental_create_target`, `metal_incremental_destroy_target` | **Proposed** | `renderer/metal/backend.{h,mm}` |
| `_GfxClear` flag/mask/value mapping & `_GfxSetViewPort` dword mapping | **Evidence-dependent** | Sealed instruction check prior to E.2b engine seam |

```c
/* renderer/workload.h — E.2a-dyn shared descriptor admission (U06) */
Eu4Status eu4_workload_admit_program(const Eu4Program *program, char *reason,
                                     size_t reason_size);
Eu4Status eu4_workload_admit_target(const Eu4Target *target, bool incremental,
                                    char *reason, size_t reason_size);

/* renderer/metal/backend.h — E.2a-dyn additions */
Eu4Status metal_incremental_create_program(
    Eu4MetalResources *resources, const Eu4Program *program_desc,
    const Eu4MetalProgram *metal_program, uint32_t *index, char *reason,
    size_t reason_size);

Eu4Status metal_incremental_create_target(
    Eu4MetalResources *resources, const Eu4Target *target, bool sampleable,
    uint32_t *target_index, int32_t *out_color_texture_index, char *reason,
    size_t reason_size);

Eu4Status metal_incremental_destroy_target(Eu4MetalResources *resources,
                                           uint32_t target_index, char *reason,
                                           size_t reason_size);
```

---

## 4. Verification, Negative Controls, and LOC Accounting (Reconciled, U03, U04 & U15)

1. **E.2a-seed usable empty context control (U03):** Prepare `0`-target / `0`-program seed → verify missing-resource draw/clear/readback return `EU4_INVALID_INPUT` → create a supported sampled texture (`metal_incremental_create_texture`) → retire it (`EU4_OP_TEXTURE_DESTROY`) → `metal_release()` cleanly; verify ordered `0`-target/`0`-program workloads stay rejected.
2. **E.2a-dyn undefined-target + native clear control (T07, U04):** Create `EU4_ATTACHMENT_UNDEFINED` color+depth target → verify sampling/readback/depth-tested draw refused → execute full color `EU4_OP_CLEAR` (color defined, depth still undefined & depth-tested draw still refused) → execute full depth `EU4_OP_CLEAR` (depth defined) → draw & read back exact image; test clear-omission causality on a defined target.
3. **E.2a-dyn aliased target + vector-growth stability + dead-target controls (U05, U06):** Create `sampleable = true` target `(T1, Tex1)`, create multiple dynamic programs forcing vector reallocation (verifying stable `description` pointers), draw into `T1`, sample `Tex1` into `T2`, destroy `T1`, verify `metal_target_texture(T1) == nil`, `metal_prepare_readback(T1)` fails, sampling `Tex1` fails, and sticky-failure refuses `create_buffer`/`create_texture`/`create_program`/`create_target`.
4. **Independent qualification progression (V05):** Rather than adding a new mandatory case per API or relying on an unchanged aggregate qualification pass, progressively extend the single trusted `incremental-metal-lifecycle` case (with independently pinned expected results while retaining all prior coverage): **E.2a-seed** adds empty-context texture create/retire; **E.2a-dyn** adds dynamic program/target creation, sampleable alias lifetime, undefined-attachment effective-clear transitions, and incremental clear execution.
5. **E.2b sealed-ABI `_GfxClear` control:** Verify recovered `_GfxClear` flag/mask/scissor translation and mask-preservation over non-trivial prior draw.

**LOC & retirement accounting (`AGENTS.md` §8 — exact arithmetic, U15):**
- **E.2a-seed (E.3a prereq):** `renderer/workload.{h,mm}` (`30–50`) + `renderer/metal/backend.mm` null-range audit (`10–20`) + usable empty-context/texture lifecycle test (`30–40`). **Net:** `+70` to `+110` LOC (`+40–70` deployment closure).
- **E.2a-dyn (E.3b/E.3c prereq, incl. native incremental clear):** `renderer/workload.{h,mm}` shared validators + `EU4_ATTACHMENT_UNDEFINED` + liveness (`60–85`); `renderer/metal/backend.{h,mm}` authoritative accessors + stable owned program records + extracted target alloc & `prepare_clear_op`/`execute_clear_op` + sticky-failure guards (`215–305`); tests + `validation/qualify.py` (`100–150`). **Removed:** `0` LOC. **Net:** `+375` to `+540` LOC (`+275–390` deployment closure).
- **E.2b (sealed-ABI `_GfxClear` & setters):** `renderer/engine/gfx_clear.{hpp,cpp}` (`90–140`) + ABI/mask controls (`70–110`). **Removed:** `0` LOC. **Net:** `+160` to `+250` LOC (`+90–140` deployment closure).

---

## 5. Compact 5-Field Work Orders (E.2a-seed, E.2a-dyn, E.2b)

### E.2a-seed — Usable Empty Live Incremental Context (Immediate E.3a Prerequisite)
```text
Base and objective:
  Accepted E.1 commit. Admit empty incremental seeds (0 targets, 0 programs),
  audit metal_prepare for null/zero-count ranges, and verify empty-context
  sampled-texture creation and retirement (E.3a fallback texture readiness).
Scope and owner:
  renderer/workload.{h,mm} (trusted validator update), renderer/metal/backend.mm
  (null-range guards), and unit/lifecycle tests. No dynamic target/program tables.
Evidence and resources:
  renderer/workload.mm (validate_initial) & renderer/metal/backend.mm:3303-3316.
  Requires operator approval (+70-110 net LOC) and trusted validator revision.
Verification:
  Empty seed prepares cleanly (seed owned until metal_release); missing-resource
  ops return EU4_INVALID_INPUT; sampled texture create+retire+release succeeds
  (added to trusted incremental-metal-lifecycle — V05); ordered 0-target/0-program
  workloads remain rejected; full independent qualification passes.
Stop/report:
  Stop if any ordered case changes; report SHAs, validator revision, receipt,
  and exact added/removed/net LOC.
```

### E.2a-dyn — Dynamic Program/Target Lifecycle & Native Incremental Clear (E.3b/E.3c Prerequisite)
```text
Base and objective:
  Accepted E.2a-seed commit. Expose shared program/target descriptor validators,
  route all Metal descriptor consumers through authoritative runtime accessors
  with stable owned program records, add EU4_ATTACHMENT_UNDEFINED + native
  incremental EU4_OP_CLEAR (extracted prepare_clear_op/execute_clear_op), and
  implement transactional metal_incremental_create_{program,target} & destroy_target.
Scope and owner:
  renderer/workload.{h,mm} (trusted validator update), renderer/metal/backend.{h,mm}
  (incl. sticky-failure check on create_buffer/create_texture), tests/, and
  validation/qualify.py. Program destruction/relinking explicitly refused (T10).
Evidence and resources:
  renderer/workload.mm:1115-1275 & renderer/metal/backend.mm (prepare_program_at,
  prepare_targets, ensure_target_initialized, execute_draw, prepare_clears).
  Requires operator approval (+375-540 net LOC) & trusted validator revision.
Verification:
  Undefined-target refusal + effective-clear color/depth independence (incl.
  depth_write=false and masked/scissored clear non-definition — V04); vector
  reallocation stability; native check_target_supported preservation; sampleable
  alias + dead-target refusal everywhere; sticky-failure refusal on all 4
  create_* APIs; extended trusted incremental-metal-lifecycle case (V05) + full
  independent qualification.
Stop/report:
  Stop if any ordered case regresses; report SHAs, validator revision, receipt,
  exact added/removed/net LOC, and deployment closure delta.
```

### E.2b — Sealed-ABI `_GfxClear` & Demand-Driven Setters *(Only When Demanded)*
```text
Base and objective:
  Accepted E.2a-dyn commit + sealed instruction verification of _GfxClear
  (0x15ea552). Implement verified _GfxClear -> Eu4Clear translation (reusing
  E.2a-dyn native incremental clear) and any demanded engine state setters.
Scope and owner:
  renderer/engine/gfx_clear.{hpp,cpp}, tests/, and validation/qualify.py
  (ALLOWLIST/TRUSTED_ABI). Preserve existing Metal clear-domain refusals.
Evidence and resources:
  Sealed instruction verification of _GfxClear flags, color mask, depth/stencil
  clear source, scissor, and sRGB. Requires operator approval (+160-250 net LOC).
Verification:
  Load-bearing clear over non-trivial prior draw; clear-omission negative
  control; mask-preservation check; independent qualification on frozen closure.
Stop/report:
  Stop if sealed _GfxClear uses unmodeled clear values or state; report exact
  unknown, SHAs, receipt, and added/removed/net LOC.
```
