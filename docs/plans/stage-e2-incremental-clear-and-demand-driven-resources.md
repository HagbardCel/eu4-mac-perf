# Stage E.2 — Empty Live Seed, Dynamic Runtime Tables, and Extracted Incremental Clear

**Status:** Proposed stage plan; requires operator approval (including a **trusted validator update** for `renderer/workload.{h,mm}` — S10 — and bottom-up LOC envelope) before implementation.  
**Depends on:** Stage E.1.  
**Unblocks:** Stage E.3.

---

## 1. Demand-Driven Capability Split (E.2a / E.2b)

| Substage | Capabilities | Trigger |
| --- | --- | --- |
| **E.2a** | Empty live incremental seed admission (R10), single authoritative runtime program/target descriptor view + liveness (S11), transactional dynamic target/program creation & dead-target refusal across all read/execute paths (S12, S14). | **Required for E.3a / E.3b** |
| **E.2b** | Mechanical extraction of per-operation Metal clear helpers (`prepare_clear_op`, `execute_clear_op`) enabling incremental `EU4_OP_CLEAR` (S13), plus recovered `_GfxClear` / state setters *strictly* after sealed ABI checks confirm exact encodings. | **First load-bearing clear or state dependency** (GL dynamic extensions added only when needed for a qualified GL reference) |

---

## 2. Architectural Design

### 2.1 Empty Live Seed & Single Authoritative Descriptor View (Resolves S10 & S11)
- **Trusted-validator contract change (S10):** Because `validation/qualify.py` compiles `renderer/workload.{h,mm}` from the trusted validator checkout (`REPO_ROOT`), E.2a requires an explicit reviewed validator revision updating `renderer/workload.h` and `renderer/workload.mm`—never moving trusted admission into candidate ownership.
- **Empty live seed:** Keep ordered `validate_initial` strict (`target_count >= 1`, `program_count >= 1`, valid `output_target`). Allow `eu4_workload_admit_seed` to admit `target_count == 0`, `program_count == 0`, `output_target == UINT32_MAX`; draws, clears, and readbacks continue to refuse missing identities.
- **Single descriptor view (S11):** In `metal_incremental_execute` (`renderer/metal/backend.mm`), `Eu4Workload synthetic` already supplies the live `buffers` and `textures` pointers/counts. Extend `synthetic` to also supply the backend's current `programs`/`program_count` and `targets`/`target_count`, and add **only** `const Eu4Liveness *program_alive` and `const Eu4Liveness *target_alive` to `Eu4AdmissionState`. Result: **one** authoritative pointer/count source (`synthetic`), zero risk of contradictory counts.

### 2.2 Dynamic Target Initialization, Aliasing, Lifetime, and Failure Contract (Resolves S12 & S14)
1. **No redundant `sampleable` flag (S12B):** Remove the redundant `bool sampleable` parameter. `Eu4Target.color_texture` is the single authority:
   - Caller passes `target->color_texture = -1` for private (non-sampleable) target storage (`out_color_texture_index` set to `-1` if non-NULL).
   - Caller passes `target->color_texture = 0` (sentinel requesting a newly assigned aliased texture index; any other non-negative input is refused as `EU4_INVALID_INPUT`) to allocate one shared native `id<MTLTexture>` and receive both monotonic `*target_index` and aliased `*out_color_texture_index` (zero duplicate GPU storage).
2. **Undefined initial live target contents (S12A):** Live dynamically created render targets do not necessarily start cleared or seeded. Support `EU4_ATTACHMENT_EXISTING` (or explicit `EU4_ATTACHMENT_UNDEFINED` enum value in `workload.h` if clearer) for dynamically created targets whose contents must become fully defined (by full clear or full overwrite) before sampling or readback; never invent an implicit clear or synthetic seed image.
3. **Dead-target refusal everywhere (S12C):** Update `metal_target_texture`, `metal_prepare_readback`, `eu4_workload_admit_operation` (draw, clear, sampled texture bindings), and `metal_incremental_destroy_target` to refuse any index where `target_alive[i] == 0` or `texture_alive[i] == 0`.
4. **Descriptor lifetimes (S12D):**
   - `metal_incremental_create_program`: deep-copies `Eu4Program` metadata, `Eu4MetalProgram` descriptors, and MSL bytes (small metadata/source); caller may free inputs immediately.
   - `metal_incremental_create_target`: copies `Eu4Target` metadata; any `EU4_ATTACHMENT_SEED` initial bytes are uploaded immediately to GPU storage (or explicitly refused if deferred lazy-seed copying would retain large CPU payloads), never storing dangling caller pointers.
5. **Sticky-failure status & local transactional publication (S14):**
   - Reconcile sticky-failure return status with existing `metal_incremental_execute` and `metal_prepare_readback`: **return `EU4_INVALID_INPUT`** when `resources->execution_failed == true` (distinguished cleanly by reason message and adapter `terminal_failure` flag; no conflicting status codes).
   - **Transactional prepare-then-publish:** Validate arguments and check monotonic `uint32_t` overflow → allocate all required native attachments/descriptors into local variables → append and publish (`alive = 1`) only after every step succeeds. On partial failure (e.g., depth attachment allocation fails after color succeeded, or vector push fails), release all local objects and leave existing runtime tables untouched.
   - **Seed-target & duplicate-destroy protection:** Destroying an out-of-range, already-dead, or seed-owned target returns `EU4_INVALID_INPUT`.
   - **Backend vs. live pointer-reuse testing (S12E):** E.2 tests monotonic canonical index non-reuse and dead-index refusal on `metal_incremental_*`; actual engine-pointer address reuse is tested in E.3 against the live pointer registry.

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
| `prepare_clears`, `execute_clear`, `metal_target_texture`, `metal_prepare_readback` | **Existing requiring extension** | `renderer/metal/backend.mm` |
| `metal_incremental_create_program`, `metal_incremental_create_target`, `metal_incremental_destroy_target` | **Proposed** | `renderer/metal/backend.{h,mm}` |
| `_GfxClear` flag/mask/value mapping & `_GfxSetViewPort` dword mapping | **Evidence-dependent** | Sealed instruction check prior to E.2b engine seam (no invented `GfxClearArgs` / `GfxViewport`) |

```c
/* renderer/metal/backend.h — E.2a additions */

/* Register one translated program in an incremental Metal context.
 * Copies descriptors and MSL bytes; compiles lazily at first use.
 * Nonterminal preflight refusal allocates zero GPU objects.
 * Returns EU4_INVALID_INPUT on ordered context, sticky execution_failed,
 * invalid arguments, or index overflow. */
Eu4Status metal_incremental_create_program(
    Eu4MetalResources *resources, const Eu4Program *program_desc,
    const Eu4MetalProgram *metal_program, uint32_t *index, char *reason,
    size_t reason_size);

/* Transactionally allocate one dynamic render target.
 * `target->color_texture == -1`: private target (*out_color_texture_index = -1).
 * `target->color_texture == 0`: creates one shared MTLTexture and outputs both
 * monotonic `*target_index` and aliased `*out_color_texture_index` (must be non-NULL).
 * Any other `color_texture` value returns EU4_INVALID_INPUT. */
Eu4Status metal_incremental_create_target(
    Eu4MetalResources *resources, const Eu4Target *target,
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

## 4. Verification, Negative Controls, and LOC Accounting (Reconciled, S26)

1. **Empty seed control:** `0` targets / `0` programs seed admits cleanly; immediate draw/clear/readback fails with `EU4_INVALID_INPUT`; after creating target + program, draw succeeds.
2. **Aliased target-backed texture + dead-target controls:** Create aliased `(T1, Tex1)`, draw into `T1`, sample `Tex1` into `T2`, destroy `T1`, verify `metal_target_texture(T1) == nil`, `metal_prepare_readback(T1)` fails, sampling `Tex1` fails, and duplicate destroy fails.
3. **Partial-allocation & sticky-failure controls:** Simulate invalid secondary attachment / overflow and verify existing context remains intact; after terminal failure, verify `create_*` returns `EU4_INVALID_INPUT`.
4. **E.2b load-bearing clear control:** Draw non-trivial geometry → full/supported scissored `EU4_OP_CLEAR` → second draw; verify exact output and clear-omission failure.

**LOC & retirement accounting (`AGENTS.md` §8 — honest arithmetic, no fake removals):**
- **E.2a Added:** `renderer/workload.{h,mm}` (`70–110` LOC), `renderer/metal/backend.{h,mm}` (`200–280` LOC), tests + `validation/qualify.py` (`120–160` LOC). **Removed:** `0–20` LOC (inline seed-lookup simplification). **E.2a Net:** `+370` to `+550` LOC.
- **E.2b Added:** Extracted clear helpers (`30–50` LOC net after extracting from `prepare_clears`/`execute_clear`), verified `_GfxClear` engine seam (`90–140` LOC), clear controls (`70–110` LOC). **Removed:** `0` LOC (helper extraction is relocation, not counted as deletion). **E.2b Net:** `+190` to `+300` LOC.
- **Deployment closure impact:** E.2a `+270–390` LOC; E.2b `+120–190` LOC.

---

## 5. Compact 5-Field Work Orders (E.2a and E.2b)

### E.2a — Empty Live Seed & Transactional Dynamic Program/Target Lifecycle
```text
Base and objective:
  Accepted E.1 commit. Admit empty incremental seeds, extend synthetic runtime
  descriptors + Eu4AdmissionState liveness to programs/targets, and implement
  transactional metal_incremental_create_{program,target} & destroy_target.
Scope and owner:
  renderer/workload.{h,mm} (trusted validator update), renderer/metal/backend.{h,mm},
  tests/, and validation/qualify.py. No clear extraction or engine setters yet.
Evidence and resources:
  renderer/workload.mm (validate_initial) & renderer/metal/backend.mm. Requires
  operator approval for +370-550 net LOC and trusted validator revision.
Verification:
  Empty-seed refusal before create; aliased render-to-texture; dead-target
  refusal in draw/sampling/target_texture/prepare_readback; transactional
  partial-failure & sticky-failure controls; independent qualification.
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
