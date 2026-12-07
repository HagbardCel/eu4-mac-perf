# Stage E.2 — Empty Live Seed, Runtime Program/Target Tables, and Demand-Driven Clear

**Status:** Proposed stage plan; requires operator approval and bottom-up LOC estimate before implementation.  
**Depends on:** Stage E.1 (independently qualified incremental execution and `_GfxDraw` seam).  
**Unblocks:** Stage E.3 (exclusive live Metal initialization, checkpoint, and presentation).

---

## 1. Objective and Demand-Driven Scope

Stage E.2 closes the concrete backend lifecycle prerequisites for exclusive live execution—and adds additional engine operations **strictly when demanded by the next observed rendering milestone**:

| Capability | Trigger / When Implemented |
| --- | --- |
| **Empty live incremental seed admission (R10)** | **Required for E.3a** — live `_GfxInit` starts with zero programs and zero targets. |
| **Runtime program & target descriptor tables + liveness + target-backed texture aliasing (R11, R12)** | **Required for E.3b** — live EU4 creates programs and render targets after `_GfxInit`. |
| **Incremental `EU4_OP_CLEAR` + recovered `_GfxClear` (R13)** | First load-bearing clear dependency (verifying exact ABI flags/masks/clear values from sealed instructions first). |
| **Demand-driven state setters (R14, R15)** | Only when consumed by the next observed live checkpoint; never an upfront batch of unverified setters. |
| **Matching GL dynamic extensions (R15)** | Only where required for an independently qualified GL reference case—not for symmetry alone. |

---

## 2. Architectural Design

### 2.1 Empty Incremental Seed Admission (Resolves R10)
Currently `validate_initial` (`renderer/workload.mm`) rejects `target_count == 0`, `program_count == 0`, or `output_target >= target_count`, and `eu4_workload_admit_seed` calls it.
- **Fix:** Split ordered initial validation (which still requires `>= 1` target, `>= 1` program, valid `output_target`) from incremental seed admission (`eu4_workload_admit_seed`), which permits `target_count == 0` and `program_count == 0` (with `output_target == UINT32_MAX` when `target_count == 0`).
- **Safety preserved:** `eu4_workload_admit_operation`, `*_incremental_execute`, and `metal_prepare_readback` continue to refuse any missing or out-of-range program/target index. No second backend constructor is introduced; `metal_prepare_incremental` is reused directly.

### 2.2 Coherent Runtime Descriptor Tables & Liveness (Resolves R11 & R12)
In `dd523c37`, `metal_incremental_execute` replaces only the buffer and texture tables on the synthetic runtime workload, while `resources->workload->programs`, `resources->workload->targets`, and `Eu4AdmissionState` remain seed-owned.

Stage E.2 extends the **same** runtime descriptor mechanism to programs and targets:
1. **`Eu4AdmissionState` (`renderer/workload.h`):** Add `const Eu4Program *programs`, `const Eu4Liveness *program_alive`, `size_t program_count`, `const Eu4Target *targets`, `const Eu4Liveness *target_alive`, `size_t target_count` (ordered replay supplies all-alive immutable seed tables; incremental supplies live runtime tables).
2. **Backend descriptor lookups (`renderer/metal/backend.mm`, and `renderer/gl/backend.c` where qualified):** Route all program/target metadata reads (`ensure_target_initialized`, draw/clear preparation, target readback) through the backend's current runtime descriptor tables instead of `resources->workload->programs` / `resources->workload->targets`.
3. **Target-backed sampled-texture aliasing (R12):** `Eu4Target.color_texture` aliases a render target's color attachment with a sampled texture index without duplicating GPU image storage. When `metal_incremental_create_target` creates a sampleable target, it allocates **both** a monotonic `target_index` and—when `sampleable == true`—a monotonic `color_texture_index` pointing to the exact same `id<MTLTexture>`.
4. **Destruction and retirement semantics:**
   - Destroying a target retires `target_alive[target_index] = 0` **and**, if it owns a `color_texture_index`, retires `texture_alive[color_texture_index] = 0` atomically so neither identity can be used afterward (nor collide with a later allocation at a reused engine address).
   - Outstanding command-buffer references stay safe via Metal ARC retention on the active command buffer; retired canonical indices are immediately refused for all subsequent operations.
   - `metal_incremental_destroy_program` is added when program destruction is demanded by the live scope (retiring `program_alive[program_index] = 0`); until then, program destruction remains an explicit documented limitation.

---

## 3. Established-Boundary Function Headers and Expected Outputs

### 3.1 Dynamic Incremental Program & Target API (`renderer/metal/backend.h`)

```c
/* Register one translated program in an incremental Metal context after
 * preparation. Structural admission runs before any Metal allocation; pipeline
 * compilation remains lazy at first use. Copies descriptors and MSL bytes into
 * backend-owned storage. Returns a monotonic, non-recycled `index`. */
Eu4Status metal_incremental_create_program(
    Eu4MetalResources *resources, const Eu4Program *program_desc,
    const Eu4MetalProgram *metal_program, uint32_t *index, char *reason,
    size_t reason_size);

/* Allocate one offscreen render target in an incremental Metal context.
 * If `sampleable` is true, allocates one shared native MTLTexture and returns
 * both its monotonic `*target_index` and its aliased `*color_texture_index`
 * (zero duplicate GPU storage). If `sampleable` is false, `*color_texture_index`
 * (when non-NULL) is set to -1. */
Eu4Status metal_incremental_create_target(
    Eu4MetalResources *resources, const Eu4Target *target, bool sampleable,
    uint32_t *target_index, int32_t *color_texture_index, char *reason,
    size_t reason_size);

/* Retire a dynamically created target (and its aliased color_texture_index, if
 * any). Both indices remain permanently dead (Eu4Liveness == 0). */
Eu4Status metal_incremental_destroy_target(Eu4MetalResources *resources,
                                           uint32_t target_index, char *reason,
                                           size_t reason_size);
```

**Expected outputs and postconditions:**
- **Ordered-context / sticky-failure guards:** Returns `EU4_INVALID_INPUT` on an ordered context and `EU4_EXECUTION_ERROR` after a terminal sticky failure, leaving out-parameters unmodified.
- **Preflight refusal (nonterminal):** Invalid dimensions, unsupported pixel format, or structural program rejection returns `EU4_INVALID_INPUT` / `EU4_UNSUPPORTED`, allocates zero GPU objects, and leaves the context usable.
- **Success (`EU4_OK`):** Appends descriptors to the runtime tables with `Eu4Liveness == 1` and writes monotonic non-recycled indices.
- **`metal_incremental_destroy_target`:** Refuses out-of-range or already-dead indices with `EU4_INVALID_INPUT`. On `EU4_OK`, marks both `target_alive[target_index] = 0` and (if aliased) `texture_alive[color_texture_index] = 0` and releases the backend's strong reference (ARC keeps any in-flight command-buffer reference alive until completion).

### 3.2 Incremental `EU4_OP_CLEAR` Execution (`metal_incremental_execute`)
- Reuses `eu4_workload_admit_operation` (checking `target_alive`), **both** the existing ordered clear preparation helper and the clear execution helper in `renderer/metal/backend.mm` (removing only the explicit incremental refusal once preparation is shared).
- Unsupported clear domains (e.g., depth/stencil clear on a color-only target) remain nonterminal pre-association refusals (`EU4_UNSUPPORTED`).

### 3.3 Unverified EU4 Binary ABIs (Deliberately Not Pre-Specified — Resolves R13 & R14)
Per `docs/knowledge/gfx/state/_GfxClear.md` and `_GfxSetViewPort.md`, exact ABI argument encodings are **not invented** here:
- **`_GfxClear` (`0x15ea552`):** Before writing the engine translator, verify from sealed instructions: (a) exact flag-to-mask bit mapping, (b) effective per-channel `glColorMask` arguments, (c) source of depth and stencil clear values (noting `_GfxClear` does not call `glClearDepth`/`glClearStencil`), (d) scissor and sRGB behavior, and (e) return-register usage. Then emit the existing `Eu4Clear` struct directly.
- **`_GfxSetViewPort` (`0x15ea4f8`):** Do **not** assume a 6-float `GfxViewport` struct. Retain the raw 24-byte ABI record at `master + 0xac..+0xc3` for surviving ABI consumers (`_GfxGetViewPort`) and derive canonical viewport coordinates through one mapping helper once sealed instructions confirm the dword component order.

---

## 4. Verification, Negative Controls, and LOC Accounting

1. **Empty live seed control (R10):** Prepare an incremental context with `0` targets and `0` programs; verify draw/clear/readback are refused (`EU4_INVALID_INPUT`), then dynamically create a target + program and execute a valid draw.
2. **Target-backed texture aliasing & address-reuse negative control (R12):** Create a sampleable target `(T1, Tex1)`, draw into `T1`, sample `Tex1` in a second target `T2`, destroy `T1`, create a new target `(T3, Tex3)` (simulating reused engine pointer), and verify that both `T1` and `Tex1` are permanently refused (`EU4_INVALID_INPUT`) and cannot alias `T3`/`Tex3`.
3. **Load-bearing clear control:** Draw non-trivial geometry, execute full and scissored `EU4_OP_CLEAR`, draw again; verify exact pixel match and verify omitting the clear changes output pixels.
4. **Independent qualification:** Re-qualify the frozen closure from a clean validator checkout.

**LOC & retirement accounting (`AGENTS.md` §8 — subject to operator approval; may be split into E.2a empty-seed + runtime tables and E.2b clear):**
- **Added:** `renderer/workload.{h,mm}` (~80–120 LOC scientific: empty seed + `Eu4AdmissionState` program/target liveness); `renderer/metal/backend.{h,mm}` (~180–260 LOC scientific: runtime program/target tables, aliasing, clear prep reuse); demand-driven `renderer/engine/` clear/state (~100–160 LOC scientific); `tests/` + `validation/qualify.py` (~120–170 LOC).
- **Removed (consolidation):** Remove duplicated seed-only lookup branches in `metal_incremental_execute` and any superseded static-seed test scaffolding (est. `−40` to `−80` LOC).
- **Net:** ~440–630 LOC (triggers `AGENTS.md` §8 prior operator approval).
- **Reused:** `eu4_workload_admit_operation`, existing ordered clear prep/execution, `metal_prepare_incremental`.
- **Deployment closure impact:** +320–460 LOC (`workload.{h,mm}`, `metal/backend.{h,mm}`, `engine/`).

---

## 5. Compact 5-Field Work Order (E.2a — Empty Seed & Runtime Program/Target Tables)

```text
Base and objective:
  Accepted E.1 commit. Permit empty incremental seeds, extend runtime
  descriptor tables and Eu4AdmissionState liveness to programs and targets
  with target-backed texture aliasing, and add incremental target/program APIs.
Scope and owner:
  renderer/workload.{h,mm}, renderer/metal/backend.{h,mm}, targeted tests, and
  validation/qualify.py. Defer _GfxClear and state setters until sealed ABI
  checks confirm their exact argument encodings.
Evidence and resources:
  renderer/workload.mm (validate_initial), renderer/metal/backend.mm
  (metal_incremental_execute). Requires operator LOC & TRUSTED_ABI approval.
Verification:
  Empty-seed refusal before creation; dynamic target + aliased sampled texture
  render-to-texture; destroy + reused-address negative control refusing old
  target and texture indices; independent qualification on frozen closure.
Stop/report:
  Stop if any ordered path regresses or hidden seed-table assumption blocks
  dynamic targets; report SHAs, receipt, added/removed/net LOC, and closure.
```
