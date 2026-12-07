# Stage E.2 — Empty Live Seed, Dynamic Runtime Tables, and Extracted Incremental Clear

**Status:** Proposed stage plan; requires operator approval (including a **trusted validator update** for `renderer/workload.{h,mm}` — S10 — and bottom-up LOC envelope) before implementation.  
**Depends on:** Stage E.1.  
**Unblocks:** Stage E.3.

---

## 1. Demand-Driven Capability Split (E.2a-seed / E.2a-dyn / E.2b — Resolves T18)

| Substage | Capabilities | Trigger |
| --- | --- | --- |
| **E.2a-seed** | Empty live incremental seed admission (`0` targets / `0` programs) + explicit seed-lifetime contract (R10, T08). | **Required for E.3a** (E.3a creates default objects & fallback texture only; does not need dynamic programs/targets yet) |
| **E.2a-dyn** | Single authoritative runtime program/target descriptor view + liveness (S11), explicit `EU4_ATTACHMENT_UNDEFINED` first-use rules (T07), shared attachment allocation extracted from `prepare_targets` (T08), unambiguous `sampleable` request (T09), transactional dynamic target/program creation & dead-target refusal across all read/execute paths (S12, S14). | **Required for E.3b / E.3c** |
| **E.2b** | Mechanical extraction of per-operation Metal clear helpers (`prepare_clear_op`, `execute_clear_op`) enabling incremental `EU4_OP_CLEAR` (S13), plus recovered `_GfxClear` / state setters *strictly* after sealed ABI checks confirm exact encodings. | **First load-bearing clear or state dependency** (GL dynamic extensions added only when needed for a qualified GL reference) |

---

## 2. Architectural Design

### 2.1 Empty Live Seed, Seed Lifetime, and Single Authoritative View (Resolves S10, S11, T08)
- **Trusted-validator contract change (S10):** Because `validation/qualify.py` compiles `renderer/workload.{h,mm}` from the trusted validator checkout (`REPO_ROOT`), E.2a-seed and E.2a-dyn require explicit reviewed validator revisions updating `renderer/workload.{h,mm}`—never moving trusted admission into candidate ownership.
- **Empty live seed & retained seed pointer (T08):** Keep ordered `validate_initial` strict (`target_count >= 1`, `program_count >= 1`, valid `output_target`). Allow `eu4_workload_admit_seed` to admit `target_count == 0`, `program_count == 0`, `output_target == UINT32_MAX`. Because `metal_prepare_incremental` calls `metal_prepare` (`backend.mm:3371`) which retains `resources->workload`, the caller (including `Eu4LiveMetalAdapter`) **must keep its seed `Eu4Workload` struct alive until `metal_release`** (never passing a stack-local temporary).
- **Single descriptor view (S11):** Extend `synthetic` `Eu4Workload` in `metal_incremental_execute` to supply the backend's current `programs`/`program_count` and `targets`/`target_count`, and add **only** `const Eu4Liveness *program_alive` and `const Eu4Liveness *target_alive` to `Eu4AdmissionState`.

### 2.2 Dynamic Target Initialization, Aliasing, Lifetime, and Failure Contract (Resolves S12, S14, T07–T10)
1. **Unambiguous creation-only `sampleable` parameter (T09):** Do **not** overload canonical index `0` in `Eu4Target.color_texture`. Require `target->color_texture == -1` on creation input (any other value returns `EU4_INVALID_INPUT`), and pass an explicit creation-only `bool sampleable` parameter:
   - `sampleable == false`: private target storage (`out_color_texture_index` set to `-1` if non-NULL).
   - `sampleable == true`: allocates one shared native `id<MTLTexture>` (reusing an extracted attachment-allocation primitive from existing `prepare_targets` — T08), stores the assigned index in the runtime `Eu4Target.color_texture`, and writes both monotonic `*target_index` and `*out_color_texture_index` (must be non-NULL).
   - Check overflow against **both** signed `int32_t` bounds (`INT32_MAX` for `color_texture` and backend `owner_target`) and `uint32_t` bounds (T09).
2. **Explicit `EU4_ATTACHMENT_UNDEFINED` state (T07):** Do **not** reuse `EU4_ATTACHMENT_EXISTING` for newly allocated live targets (which have undefined contents, and `ensure_target_initialized` at `backend.mm:2646` would otherwise clear depth/stencil implicitly). Add `EU4_ATTACHMENT_UNDEFINED` to `Eu4AttachmentInit` (admitted on dynamic incremental targets only; refused on ordered workloads) with **independent** per-attachment initialized flags (`color_defined`, `depth_defined`, `stencil_defined`):
   - `ensure_target_initialized` performs **no** implicit clear on `EU4_ATTACHMENT_UNDEFINED`.
   - Conservative first-use rule: before an attachment is marked defined by an explicit full-attachment clear (`EU4_OP_CLEAR` covering all channels/bounds of that attachment), refuse any operation depending on its prior contents (sampling, readback, blending, partial/scissored clear, or depth/stencil test/read). Ordinary draws never implicitly mark an attachment defined (blending, depth test, scissor, or discard may leave pixels untouched).
3. **Dead-target refusal everywhere (S12C):** Update `metal_target_texture`, `metal_prepare_readback`, `eu4_workload_admit_operation` (draw, clear, sampled texture bindings), and `metal_incremental_destroy_target` to refuse any index where `target_alive[i] == 0` or `texture_alive[i] == 0`.
4. **Complete nested descriptor lifetimes (T08):**
   - `metal_incremental_create_program` deep-copies **all** nested borrowed pointers into backend-owned storage: `Eu4Program` GLSL stage bytes, `Eu4Program.constants` descriptors and payload bytes, `Eu4MetalProgram` MSL stage bytes, and `Eu4MetalProgram.uniforms` array.
   - `metal_incremental_create_target` copies `Eu4Target` metadata and uploads any `EU4_ATTACHMENT_SEED` image immediately during creation, zeroing the borrowed `initial_color` pointer inside the stored runtime descriptor so no dangling caller pointer is ever retained.
5. **Program retirement scope (T10):** Initial E.2a-dyn / E.3b / E.3c scope does **not** support shader relinking or program destruction (`_GfxDestroyShader` and relinking fail-stop with `EU4_UNSUPPORTED`); `metal_incremental_destroy_program` (setting `program_alive[idx] = 0`) is added only when an observed live scope demands shader destruction/relinking.
6. **Sticky-failure status & local transactional publication (S14):**
   - Reconcile sticky-failure return status with existing `metal_incremental_execute` and `metal_prepare_readback`: **return `EU4_INVALID_INPUT`** when `resources->execution_failed == true`.
   - **Transactional prepare-then-publish:** Validate arguments and signed/unsigned bounds → allocate all native attachments and deep-copied descriptors locally → publish (`alive = 1`) only after every step succeeds. On partial failure, release all local objects and leave existing runtime tables untouched.
   - Destroying an out-of-range, already-dead, or seed-owned target returns `EU4_INVALID_INPUT`.

### 2.3 Mechanical Extraction of Per-Operation Metal Clear Helpers (Resolves S13)
Currently `prepare_clears` (`renderer/metal/backend.mm:2405`) iterates the finite ordered operation array into `resources->clear_records[i]`, and `execute_clear` (`:2890`) indexes `clear_records[index]` and `workload->operations[index]`.
- **E.2b refactoring:** Mechanically extract two internal helpers in `renderer/metal/backend.mm`:
  - `static Eu4Status prepare_clear_op(Eu4MetalResources *resources, const Eu4Target *target, const Eu4Clear *clear, Eu4MetalClearRecord *out_record, char *reason, size_t reason_size)`
  - `static Eu4Status execute_clear_op(Eu4MetalResources *resources, const Eu4Target *target, const Eu4Clear *clear, const Eu4MetalClearRecord *record, id<MTLCommandBuffer> command, char *reason, size_t reason_size)`
- Ordered `prepare_clears` / `execute_clear` and incremental `EU4_OP_CLEAR` both call these exact two helpers.
- **Explicit admitted clear domain:** Preserve existing Metal clear refusals (e.g., scissored depth/stencil clears remain `EU4_UNSUPPORTED` rather than promising arbitrary scissored clear support).

---

## 3. Function Classification & Established-Boundary Headers

| Function / Component | Classification | Owner / Location |
| --- | --- | --- |
| `eu4_workload_admit_seed`, `eu4_workload_admit_operation`, `Eu4AdmissionState` | **Existing requiring extension** | `renderer/workload.{h,mm}` (trusted validator revision) |
| `prepare_targets`, `ensure_target_initialized`, `prepare_clears`, `execute_clear`, `metal_target_texture`, `metal_prepare_readback` | **Existing requiring extension** | `renderer/metal/backend.mm` |
| `metal_incremental_create_program`, `metal_incremental_create_target`, `metal_incremental_destroy_target` | **Proposed** | `renderer/metal/backend.{h,mm}` |
| `_GfxClear` flag/mask/value mapping & `_GfxSetViewPort` dword mapping | **Evidence-dependent** | Sealed instruction check prior to E.2b engine seam (no invented `GfxClearArgs` / `GfxViewport`) |

```c
/* renderer/metal/backend.h — E.2a-dyn additions */

/* Register one translated program in an incremental Metal context.
 * Deep-copies all nested descriptors, GLSL/MSL bytes, constants, and uniform
 * metadata; compiles lazily at first use. Program destruction/relinking is
 * not supported in the initial scope (T10).
 * Returns EU4_INVALID_INPUT on ordered context, sticky execution_failed,
 * invalid arguments, or signed/unsigned index overflow. */
Eu4Status metal_incremental_create_program(
    Eu4MetalResources *resources, const Eu4Program *program_desc,
    const Eu4MetalProgram *metal_program, uint32_t *index, char *reason,
    size_t reason_size);

/* Transactionally allocate one dynamic render target (sharing native allocation
 * logic extracted from prepare_targets).
 * Precondition: `target->color_texture == -1` (any other value returns
 * EU4_INVALID_INPUT — T09).
 * `sampleable == false`: private target (*out_color_texture_index = -1).
 * `sampleable == true`: creates one shared MTLTexture, records its assigned
 * index in runtime target.color_texture, and outputs both monotonic
 * `*target_index` and `*out_color_texture_index` (must be non-NULL, checked
 * against INT32_MAX). Supports EU4_ATTACHMENT_UNDEFINED with independent
 * color/depth/stencil defined tracking (T07). */
Eu4Status metal_incremental_create_target(
    Eu4MetalResources *resources, const Eu4Target *target, bool sampleable,
    uint32_t *target_index, int32_t *out_color_texture_index, char *reason,
    size_t reason_size);

/* Retire a dynamically created target and (if aliased) its color_texture_index
 * atomically. Refuses seed-owned, out-of-range, or already-dead indices with
 * EU4_INVALID_INPUT. Dead indices are refused by draw, clear, sampling,
 * metal_target_texture, and metal_prepare_readback. */
Eu4Status metal_incremental_destroy_target(Eu4MetalResources *resources,
                                           uint32_t target_index, char *reason,
                                           size_t reason_size);
```

---

## 4. Verification, Negative Controls, and LOC Accounting (Reconciled, S26 & T18)

1. **E.2a-seed empty seed control:** `0` targets / `0` programs seed admits cleanly; immediate draw/clear/readback fails with `EU4_INVALID_INPUT`.
2. **E.2a-dyn undefined-target control (T07):** Create an `EU4_ATTACHMENT_UNDEFINED` color+depth target; verify sampling, readback, and depth-tested draw are refused before full clear; verify full color clear defines color *without* defining depth; verify full depth clear defines depth.
3. **E.2a-dyn aliased target-backed texture + dead-target controls:** Create `sampleable = true` target `(T1, Tex1)`, verify non-`-1` input `color_texture` is refused, draw into `T1`, sample `Tex1` into `T2`, destroy `T1`, verify `metal_target_texture(T1) == nil`, `metal_prepare_readback(T1)` fails, sampling `Tex1` fails, and duplicate destroy fails.
4. **Partial-allocation & sticky-failure controls:** Simulate invalid secondary attachment / overflow and verify existing context remains intact; after terminal failure, verify `create_*` returns `EU4_INVALID_INPUT`.
5. **E.2b load-bearing clear control:** Draw non-trivial geometry → full/supported scissored `EU4_OP_CLEAR` → second draw; verify exact output and clear-omission failure.

**LOC & retirement accounting (`AGENTS.md` §8 — split by milestone, honest arithmetic):**
- **E.2a-seed (E.3a prereq):** `renderer/workload.{h,mm}` (`30–50` LOC) + tests (`30–40` LOC). **Net:** `+60` to `+90` LOC (`+30–50` deployment closure).
- **E.2a-dyn (E.3b/E.3c prereq):** `renderer/workload.{h,mm}` (`50–70` LOC: `EU4_ATTACHMENT_UNDEFINED` + liveness), `renderer/metal/backend.{h,mm}` (`200–270` LOC: extracted target allocation, deep-copied dynamic program/target tables, undefined-attachment tracking), tests + `validation/qualify.py` (`100–140` LOC). **Removed:** `0–15` LOC. **Net:** `+335` to `+480` LOC (`+250–340` deployment closure).
- **E.2b (first clear prereq):** Extracted clear helpers (`30–50` LOC net; helper extraction is net-zero relocation), verified `_GfxClear` engine seam (`90–140` LOC), clear controls (`70–110` LOC). **Net:** `+190` to `+300` LOC (`+120–190` deployment closure).

---

## 5. Compact 5-Field Work Orders (E.2a-seed, E.2a-dyn, E.2b)

### E.2a-seed — Empty Live Incremental Seed (Immediate E.3a Prerequisite)
```text
Base and objective:
  Accepted E.1 commit. Permit empty incremental seeds (0 targets, 0 programs)
  in eu4_workload_admit_seed while preserving strict ordered validate_initial
  and draw/clear/readback refusal on missing identities.
Scope and owner:
  renderer/workload.{h,mm} (trusted validator update) and unit tests. No
  dynamic target/program tables yet.
Evidence and resources:
  renderer/workload.mm (validate_initial) & renderer/metal/backend.mm
  (metal_prepare_incremental). Requires operator approval (+60-90 net LOC)
  and trusted validator revision.
Verification:
  Empty seed prepares cleanly (seed owned until metal_release); immediate
  draw/clear/readback fails with EU4_INVALID_INPUT; ordered 0-target/0-program
  workloads remain rejected; full independent qualification passes.
Stop/report:
  Stop if any ordered case changes; report SHAs, validator revision, receipt,
  and added/removed/net LOC.
```

### E.2a-dyn — Transactional Dynamic Program/Target Lifecycle (E.3b/E.3c Prerequisite)
```text
Base and objective:
  Accepted E.2a-seed commit. Extend synthetic runtime descriptors + liveness to
  programs/targets, add EU4_ATTACHMENT_UNDEFINED independent attachment tracking,
  extract shared target allocation from prepare_targets, and implement
  transactional metal_incremental_create_{program,target} & destroy_target.
Scope and owner:
  renderer/workload.{h,mm} (trusted validator update), renderer/metal/backend.{h,mm},
  tests/, and validation/qualify.py. Program destruction/relinking explicitly
  refused until demanded (T10).
Evidence and resources:
  renderer/metal/backend.mm (prepare_targets, ensure_target_initialized,
  metal_incremental_execute). Requires operator approval (+335-480 net LOC) &
  trusted validator revision.
Verification:
  Undefined-target refusal (color/depth/stencil independent); sampleable alias
  + non--1 input refusal; dead-target refusal in draw/sampling/target_texture/
  prepare_readback; nested-copy lifetime; transactional partial & sticky-failure
  controls; independent qualification.
Stop/report:
  Stop if any ordered case regresses; report SHAs, validator revision, receipt,
  exact added/removed/net LOC, and deployment closure delta.
```

### E.2b — Extracted Incremental Clear & Sealed-ABI `_GfxClear` (Demand-Driven)
```text
Base and objective:
  Accepted E.2a commit + sealed instruction verification of _GfxClear (0x15ea552).
  Extract per-op prepare_clear_op/execute_clear_op in renderer/metal/backend.mm,
  enable incremental EU4_OP_CLEAR, and implement verified _GfxClear translation.
Scope and owner:
  renderer/metal/backend.mm, renderer/engine/gfx_clear.{hpp,cpp}, tests/, and
  validation/qualify.py (ALLOWLIST/TRUSTED_ABI). Preserve existing clear refusals.
Evidence and resources:
  Sealed instruction verification of _GfxClear flags, color mask, depth/stencil
  clear source, scissor, and sRGB. Requires operator approval for +190-300 net LOC.
Verification:
  Load-bearing clear over non-trivial prior draw; clear-omission negative
  control; mask-preservation check; unsupported scissored depth/stencil refusal;
  independent qualification on frozen closure.
Stop/report:
  Stop if sealed _GfxClear uses unmodeled clear values or state; report exact
  unknown, SHAs, receipt, and added/removed/net LOC.
```
