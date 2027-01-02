# Stage E.1 — Minimal Host-Callable Engine Seam and Independent Incremental Qualification

**Status:** Implementation complete and independently qualified (`14/14` mandatory cases `exact`, aggregate verdict `pass` at candidate and approved validator commit `0032129b06c2414661ab9f1dbdb38989f95559b3`; receipt `$EU4_EVIDENCE_ROOT/qualification/stage-e1-0032129b/qualification.json`, SHA-256 `afbaa0f1f2d27d6418c430d816d123c24182c61a5f296c926d887ea5f750754d`) under the operator-approved `+2,079` LOC exception (`docs/budget.md`).  
*(Planning history: preceded by E.0a discovery; prior to execution, required operator approval of the LOC envelope, `ALLOWLIST`, `TRUSTED_ABI`, and validator `compile_metal` build closure.)*

**Discovery:** [Selected draw, field provenance and finalized E.1 seam](../knowledge/gfx/e0a-draw-abi.md).

**Unblocks:** Stage E.2.

---

## 1. Objective and Scope

Stage E.1 delivers two distinct, independently qualified outcomes without live process takeover:

1. **Independent incremental backend qualification:** Qualify both (a) narrow admitted workload replay of the E.0a authentic draw and (b) the existing dynamic create/update/destroy incremental lifecycle (`docs/knowledge/renderer/incremental_execution.md`), using distinct input representations where they genuinely differ (S09) and four concrete single-architecture cases covering `x86_64` Rosetta and `arm64` (S10, T05). Omit `eu4_replay_gl_incremental` until an approved qualification case actually consumes it (T06).
2. **Engine-owned minimal `_GfxDraw` seam (`renderer/engine/`):** Implement a recovered `_GfxDraw` (`0x15ea789`) preparation and post-encoding state-commit seam where **`renderer/engine/` owns the single translation** into `Eu4DrawOperation`—completely independent of Objective-C/Metal backend headers (T01) and never delegating unresolved state translation to an unspecified callback (S05).

---

## 2. Architectural Design

```mermaid
flowchart TD
  subgraph Trusted["Trusted Validator Boundary (validation/)"]
    qual["validation/qualify.py\n(ALLOWLIST, TRUSTED_ABI,\nupdated compile_metal,\nx86_64 + arm64 mandatory cases)"]
    host["validation/host.mm\n(EXISTING host extended with\n3 distinct input drivers)"]
  end

  subgraph Inputs["Three Distinct Qualification Input Representations (S09)"]
    in1["1. Admitted Workload\n(narrow authentic draw replay)"]
    in2["2. Typed Lifecycle Sequence\n(dynamic create/update/destroy)"]
    in3["3. Explicit Engine-Context Fixture\n(master + typed unrecovered state)"]
  end

  subgraph Shared["Shared Adapters & Contract (renderer/)"]
    adp["renderer/adapter_metal.mm\n(existing adapter, proposed narrow driver)"]
    wl["renderer/workload.{h,mm}\n(EXISTING eu4_workload_admit_operation)"]
  end

  subgraph Candidate["Candidate Scientific Implementation"]
    cb["renderer/engine/gfx_set_constant_buffer.{hpp,cpp}\n(EXISTING verified)"]
    draw["renderer/engine/gfx_draw.{hpp,cpp}\nONE backend-independent translator:\ngfx_draw_prepare() + gfx_draw_commit_state()"]
    mtl["renderer/metal/backend.{h,mm}\n(EXISTING metal_incremental_*)"]
  end

  qual --> host
  host --> in1 & in2 & in3
  in3 --> cb & draw
  draw -->|"complete Eu4Operation\n(borrowing GfxDrawScratch)"| mtl
  in1 & in2 --> mtl
```

### 2.1 Engine-owned translation and commit

The [E.0a handoff](../knowledge/gfx/e0a-draw-abi.md#e1-host-interface-and-acceptance)
defines the pure-C++ prepare/commit signatures, scoped inputs, scratch bounds,
and admission and commit behavior. The seam consumes a single slot-0 vertex
layout and one slot-1 ordinary float vec4 uniform record with up to 144 bytes.
It retains effective uniform bytes for the fixture-linked program and uses
the verified bound byte offset at master `+0x150` and stride at `+0x160`.
`renderer/engine/` owns that conversion. Typed fixture inputs record
unrecovered object state explicitly.

## 3. Function classification and interfaces

| Function / Component | Classification | Owner / Location |
| --- | --- | --- |
| `gfx_set_constant_buffer` / `Context` / `Slot` | Existing verified | `renderer/engine/gfx_set_constant_buffer.{hpp,cpp}` |
| `metal_prepare_incremental`, `metal_incremental_*` | Existing verified | `renderer/metal/backend.{h,mm}` |
| `eu4_workload_admit_operation` | Existing verified | `renderer/workload.{h,mm}` |
| `gfx_draw_prepare`, `gfx_draw_commit_state` | Proposed, [scoped contract](../knowledge/gfx/e0a-draw-abi.md#e1-host-interface-and-acceptance) | `renderer/engine/gfx_draw.{hpp,cpp}` |
| `eu4_replay_metal_incremental` | Proposed | `renderer/adapter.{h,_metal.mm}` |
| `validation/host.mm`, `validation/qualify.py` | Existing requiring extension for the case drivers and trusted build closure below | `validation/` |

### 3.1 Narrow Metal incremental replay driver

`eu4_replay_metal_incremental` is a proposed adapter entry in
`renderer/adapter.{h,_metal.mm}`. It accepts a validated `Eu4Workload`, the
existing program-index path, output directory and omission selector
(`UINT32_MAX` for the draw, 0 to omit it). Return the ordinary
`Eu4MetalIdentity`, the number of successfully encoded draws as a separate
value, and standard status/reason. The adapter shares existing
`eu4_replay_metal` machinery for loading programs, device/queue setup,
submission and readback. The contract is scoped to the descriptor shape
below. The validator owns selection and original identity. The adapter
checks typed inputs for structural and backend admission.

1. The host loads the validator-prepared canonical input via
   `eu4_workload_load`, which also validates it. Require a single nonindexed
   draw of target and program 0, one vertex attribute referencing buffer 0,
   one ordinary uniform record and one unit-0 binding referencing texture
   0. Require these resource tables to contain only the referenced entries.
   The selected draw's full provenance is in the
   [discovery note](../knowledge/gfx/e0a-draw-abi.md#draw-field-provenance).
2. Load the derived program through `load_program_index` and
   `load_program_document` using `uniform_bound(source_workload)` first.
   It returns one record for this input. The operation-free seed would
   return zero. Preserve the same derived program and backing storage
   through `metal_release`.
3. Borrow the original program and target tables into a typed seed with
   output target 0. The normalized target is 864 × 558, single-sample
   `GL_RGBA8`, four 8-bit channels, linear, with no depth or stencil.
   Keep the exact `EU4_ATTACHMENT_SEED` lower-left BGRA8 data. The v1
   target declares no texture alias and canonical load sets
   `color_texture = -1`. Its private color allocation represents the
   captured attachment. Reject source targets with a texture alias in this
   scope. Set operations, buffers and textures to NULL with zero counts
   and leave the seed's loader owner null. The seed and source workload
   remain live through release. [Pinned input and seed](../evidence.md#offscreen-isolated-capture-authentic-eu4-betterdisplay)
4. Validate the original sampled texture as part of the full workload before
   projecting it. Require `GL_TEXTURE_2D`, base level 0, a valid original
   level range, exactly one uncompressed level at zero and the draw's
   non-mipmapped `GL_NEAREST` minification filter. For the selected 1728 × 1117
   `GL_RGBA8` image the recorded max level is 1000, with RGBA8 rows of
   stride 6912. Require `eu4_gfx_mip_chain` on the original descriptor and
   filter to return `EU4_MIP_CHAIN_OK` and required depth zero. This is the
   helper used by Metal's `required_mip_depth`. Refuse mipmapped or otherwise
   incompatible inputs before projecting, even if a mipmapped input would
   yield a depth of zero. Copy the descriptor locally and set only
   `max_level = 0` for `metal_incremental_create_texture`, which uses
   `eu4_workload_admit_texture` and would refuse the original maximum.
   Keep the source descriptor, dimensions, format, layout, stride, image
   bytes, and the draw and sampler fields unchanged.
   Call `metal_prepare_incremental` with the seed, then create the 32-byte
   vertex buffer with `index_buffer=false` and the sampled texture with the
   projected descriptor. Both allocations append at index 0 in their
   respective empty tables. Require both returned indices to match the
   draw. Target/program 0 keep their indices through the borrowed seed.
5. For each fresh run, call `metal_prepare_readback` on target 0 using the
   run's command buffer. Record the real initialized attachment before
   drawing via the existing adapter's texture-to-buffer blit path
   (`restore.bgra`). This both initializes lazy storage and gives the
   validator a separate restoration observation from the ordinary path.
   Call `metal_incremental_execute` with the original operation unchanged
   for the draw mode. Omission takes this same preparation, allocation and
   restoration path and skips only that call. Record the successful
   draw-call count (1 or 0) in the trusted adapter/host. The separate
   `Eu4MetalIdentity.submissions` counts command-buffer submissions.
6. Obtain the actual target with `metal_prepare_readback` on the same
   command buffer, submit via the shared `submit_command`, require
   completed status and no command error, then call
   `metal_incremental_complete` for the associated buffer. Read the
   returned attachment via the existing shared-texture readback path
   (`result.bgra`) and read the encoded restoration observation. The
   incremental omit mode also completes a real command buffer. Failure
   of admission, completion, encoding or readback fails the run.

The authentic cases test rendering equivalence for this effective resource
projection. The original and incremental descriptors differ only in the
maximum level. The host owns seed and output lifetimes and uses the
existing backend lifecycle. Typed synthetic fixtures call that lifecycle
directly.

## 4. Independent qualification

Keep the ten existing mandatory cases. Add the four single-architecture
records below to trusted `CASES` and the three corresponding kinds to
`COMPILERS` and `RUNNERS`. All commands use the existing Metal host, a
fresh `--out <dir>`, and flag/value pairs. The new `--mode` values shown
here are proposed.

| Case and architecture | Trusted input and program | Host dispatch and required observations |
| --- | --- | --- |
| `incremental-metal-draw-x86_64` · x86-64 Rosetta | Pinned `offscreen-isolated-capture` input, seed, original reference and import digest. Existing candidate translator and trusted program-index loader, using the full workload. | `--mode incremental-draw --input <canonical-dir> --program <index>` twice and `--mode incremental-omit` with the same arguments once. Compare both ordinary result images exactly to the original and to each other. Compare all restoration images and omitted result to the seed. Require 1/1/0 encoded draws, successful submission/completion on all paths and 482,112 changed pixels in the ordinary result versus the omitted result. |
| `incremental-metal-draw-arm64` · arm64 | Same pinned artifacts and program path as the x86-64 case. | Same three independent executions and observations with the arm64 build. |
| `incremental-metal-lifecycle` · x86-64 Rosetta | Trusted typed lifecycle fixture, reusing the existing sampled program and descriptor data (§4.3). Pin the fixture source closure and independently derived checkpoints. | `--mode incremental-lifecycle` twice, then `--mode incremental-lifecycle-omit-update` once. The trusted host instantiates typed inputs without `--input` or `--program`. Require exact intermediate/final observations including the omitted-update checkpoint, exact repeats, dead-resource refusals and distinct replacement indices. |
| `engine-seam-gfx-draw` · x86-64 Rosetta | Trusted typed engine fixture and one newly scoped synthetic ordinary-uniform artifact (§4.3). Pin the fixture source closure, translation input identity and independent intermediate (`after-refusal.bgra`) plus A/A/B/B (`result.bgra`) references. | `--mode engine-draw --program <index>` twice. Without `--input`, the host builds its typed seed and master fixture, calls setter, prepare, incremental encode and commit, submits `cmd1` immediately after the refused `program = 99` operation to observe `after-refusal.bgra`, and draws Regions 3–4 on `cmd2` (`submissions = 2`, `encoded_draws = 4`). Require exact repeats, pinned pixels, successful completion and all direct controls. |

### 4.1 Trusted preparation and compilation

`qualify()` selects `MANDATORY` or a focused case. It authenticates
distinct validator/candidate revisions, materializes the candidate closure
and calls `case_evidence` before compilation. For authentic incremental
replay, `case_evidence` continues through `verified_draw_inputs` and
`import_binding` using the pinned `offscreen-metal-translated` evidence
fields. `canonical_input` prepares the native loader's input from the
frozen v1 manifest. Expected bytes stay with the trusted comparator.

Extend `case_evidence` with a synthetic typed-fixture branch before its
replay fallback. Verify the approved trusted fixture source identities
and shader source/interface identities before build. Use them to bind the
typed input in `evidence_sha256` and record their individual digests.
Omit `import_record` for these cases. Bind `reference_sha256` to a
canonical JSON list sorted by mode and phase, with sorted object keys and
compact separators. Each entry names mode, phase, layout, origin, dimensions
and the independently derived image digest.
Require every listed phase in the output and record the list with the
case, along with architecture, build and execution identities. The engine
translation input is separately pinned. Use `translator_context` and
`translate_case` for the authentic and engine artifacts. Confinement gives
translation and execution their required inputs and output directory.
Expected image bytes stay with the trusted comparator.

Use `compile_metal` → `compile_host`, cached by compiler and architecture.
Compile the setter, draw seam and Metal backend from the candidate closure.
Use the approved validator revision for the host, adapter, loader and
fixture definitions. Place only shared lifecycle shader declarations and
typed input construction under `validation/` for use by both Metal
qualification and `tests/direct_workload.mm`. Development-only assertions
and controls stay in `tests/`. `compiler_inputs` already admits
`validation/`. Keep its readable scope and the existing host binaries.
Add `gfx_draw.{hpp,cpp}` to `ALLOWLIST` and `gfx_draw.hpp` to
`TRUSTED_ABI`. Add the candidate setter and seam to CMake's existing Metal
host target and the trusted source list. Select `-std=c++20` explicitly
for the trusted Metal C++/Objective-C++ build to match CMake's existing
settings. Keep the existing OpenGL recipe. Count consolidated fixture
source once.

### 4.2 Execution, comparison and verdict

Extend `validation/host.mm`'s flag/value parser and dispatch typed modes
before the unconditional `eu4_workload_load`. New modes refuse
`--observe` and accept only the arguments in the table. The existing
`draw` and `omit` semantics are preserved. For authentic incremental replay extend `run_metal_draws` and
`execute_metal` to run `--mode incremental-draw` explicitly in fresh
`run-0` and `run-1` directories and `--mode incremental-omit` in a fresh
`omit` directory. Check each declared mode and require successful GPU
completion for all three. Use this same executor and preserve the existing
ordinary-run numbering, omission and completion behavior for the existing
modes. For typed cases add a small runner that supplies fixture modes and phase
lists. Share the existing confined execution, `native_status` and
`read_observation` path and use the case-specific typed inputs and
reference sets. Use `compare_native` for the authentic result and
`compare_image` for seed and synthetic phase images. Both use
`compare_pixels` with exact declared origin/layout. Reuse
`require_exact`, `require_extent` where applicable, `outcome` and
observation collection.

The trusted host checks identity returns, refusal statuses and direct
memory assertions and emits phase-labeled observations from real
attachments. A candidate pass flag supplies no acceptance evidence.
Missing observations, mismatched identities, unsuccessful completion,
failed controls or pixel differences prevent an exact result.
`verdict_for` requires all fourteen mandatory cases exact for an
independent aggregate pass. Focused and self-test runs keep their existing
verdict scope.

### 4.3 Typed qualification fixtures

**Lifecycle.** Reuse the sampled GLSL/MSL pair, typed descriptors and
centre/full geometry from `tests/direct_workload.mm`'s
`run_incremental_scenario`. Use the typed `Eu4MetalProgram` and its source
digests directly. Both 4 × 4 targets start opaque black.

1. On target 0, draw the central 2 × 2 blue (`centre-blue.bgra`). Update
   the same vertex buffer to full coverage and draw full blue
   (`full-blue.bgra`). Update the same texture to green and draw full
   green (`texture-updated.bgra`). Omit only the texture update in the
   control. This checkpoint then stays full blue.
2. On target 1, use full-coverage vertices with six degenerate 16-bit
   indices, so the first indexed draw leaves `index-before.bgra` black.
   Update that same index buffer to indices 0 through 5 and draw with the
   same operation. `index-after.bgra` becomes full green, or full blue in
   the texture-update omission run.
3. Destroy the vertex buffer and sampled texture, allocate replacements at
   fresh indices, and individually test each retired index with the other
   resource's live replacement. Require `EU4_INVALID_INPUT` for each.
   Draw full red on target 0 with both replacements for `result.bgra`.

Read the actual attachment after each draw with successful completion.
Keep the same incremental resource context across checkpoints. After each
successful completion, release the command-buffer association through
`metal_incremental_complete` before using a new command buffer, as in
`tests/direct_workload.mm`'s `run_incremental_scenario`.
The independent references are the corresponding opaque pixel patterns
below. Tests for malformed inputs, additional update ordering and ordered
versus incremental comparisons stay in development coverage.

**Engine.** The existing `synthetic-gl` position shader is suitable. Its
fragment reads `COLOR`, so use a minimal fragment with the same GLSL 120
shape declaring `uniform vec4 UNIFORM1[9]` and returning `UNIFORM1[8]`.
Use the existing translation path with location-0 position, the single
nine-element float vec4 array record and no textures or constant block.
A small trusted shader/interface input to `translate_case` supplies this
metadata using
the current serialized translator contract. It borrows the synthetic
workload's minimal shader input shape and is translation-only. The engine
case itself still uses typed seed, resources and master state. Extract the
existing program-index loading call from the adapter for reuse with
explicit admitted bound 1 (one record, 144 bytes). The existing translator
emits nine captured elements at fragment binding 30. Metal's existing
`check_program_workload` and `uniform_member_reflected` checks cover the
captured shape, reflected length and 16-byte stride. Native reflection
and exact output remain E.1 verification. The fixture's seed uses
the same source digests and a single-sample linear RGBA8 target without
depth/stencil. Use explicit supported GL-state
fields for the translated path with full color mask and disabled blend,
cull and depth/stencil tests. The [four-region control](../knowledge/gfx/e0a-draw-abi.md#four-region-engine-control)
defines the host assertions and render sequence. Seed opaque black and
place A/A in the upper two quadrants and B/B in the lower two of a 4 × 4
target. Use canonical viewport rectangles `(0,2,2,2)`, `(2,2,2,2)`,
`(0,0,2,2)` and `(2,0,2,2)` in draw order. Fill the top two rows of
the top-left BGRA8 reference with opaque red and the bottom two with
opaque green.

| Reference bytes (top-left BGRA8, 4 × 4) | SHA-256 from the prescribed pixel pattern |
| --- | --- |
| Lifecycle full blue, including post-update and post-index-update omission | `fec0f57de0b19bc7dacb5b0fc3de7b56fc68dfdbeeebc8f9f4c506bf6e821c77` |
| Lifecycle full green after texture or index update | `83fd42e005dae0b86d822aca42841f845589041c4031397f06f631b814991e1e` |
| Lifecycle full black before index update | `20e65596fe7c15642996b35ef3054f8c93a772fc0e91f66b3174ae8ff26a2921` |
| Lifecycle central 2 × 2 blue on opaque black before vertex update | `c933ff337c06696e4dbac8e14600be87d7d8afec7f60faf4b2d7aad4cb846805` |
| Lifecycle final full red | `40ec232d5d5d799b4ef08c2459b1109491948123c89ebf704636d85aede601d6` |
| Engine after refused draw (`after-refusal.bgra`, A/A top, opaque-black bottom) | `2239f51eab1f6aaa7bc49be4f1c8367d60f7e1fb140d9bededd1dfdf0b9eaa5a` |
| Engine A/A/B/B (`result.bgra`) | `c95f07c8991217a06951d6dcaeeb9630197fad59401f549b6e7f857b80567507` |

---

## 5. LOC and retirement accounting

> **Executed closure note:** The `+410–575` LOC planning estimate below is
> preserved as historical planning context and was **superseded for Stage E.1
> execution** by the operator-approved exception of **`+2,079` net LOC**
> (`38,109` maintained total; `+401` scientific candidate closure; `+1,401`
> enabling; `+277` tests) at qualified revision
> `0032129b06c2414661ab9f1dbdb38989f95559b3`. See
> [`docs/budget.md`](../budget-history.md#stage-e1-approved-census-and-budget-exception).

The proposed +410–575 LOC envelope describes the maximum anticipated scope
and requires separate operator approval. Implement the smallest complete
change. Reconcile this estimate against the reviewed adapter extraction,
typed preparation branches, restoration observations and lifecycle fixture
consolidation before starting. Those are the main risks to the enabling estimate.
Report any material discrepancy in the approval request before expanding scope.

- **Added:**
  - `renderer/engine/gfx_draw.{hpp,cpp}`: `150–200` LOC (scientific)
  - `renderer/adapter.{h,_metal.mm}`, trusted Metal host and shared fixture: `100–145` LOC (enabling, net of consolidation)
  - `validation/qualify.py`: `70–100` LOC (enabling; 4 cases + dispatch)
  - `tests/` (fast targeted unit controls — retained alongside qualification): `90–130` LOC (tests)
  - **Total added:** `410–575` LOC.
- **Removed:** Baseline estimate `0` LOC. Account for any source moved into the shared loading or fixture closure and any redundant lines retired. Count moved lines once.
- **Net:** `+410` to `+575` LOC (triggers `AGENTS.md` §8 prior operator approval).
- **Deployment closure impact:** `+150–200` LOC (`renderer/engine/gfx_draw.{hpp,cpp}` only).

---

## 6. Compact 5-Field Work Order (Ready Once E.0a & Operator Approval Complete)

```text
Base and objective:
  Use an accepted redevelopment revision containing roadmap merge 8110e76b
  and the merged E.0a discovery. Resolve and report the exact implementation
  base SHA before starting. Implement backend-independent gfx_draw_prepare/gfx_draw_commit_state and add the 4 single-arch
  mandatory incremental & engine-seam Metal cases in validation/qualify.py.
Scope and owner:
  renderer/engine/gfx_draw.{hpp,cpp} (pure C++, no Metal headers),
  renderer/adapter.{h,_metal.mm} (reusing existing Metal orchestration),
  CMakeLists.txt (eu4-metal-host), validation/host.mm, validation/qualify.py
  (ALLOWLIST/TRUSTED_ABI/compile_metal/COMPILERS/RUNNERS + pinned references),
  and targeted unit tests. No live hooks, no GL incremental replay adapter.
Evidence and resources:
  E.0a draw, vertex-slot & uniform-retention note; retained incremental
  fixtures. Requires operator approval of the planning envelope and validator closure.
  Report material estimate deviations before expanding scope.
Verification:
  Four-region and direct host controls, incremental replay and omission,
  typed lifecycle checks, and full independent qualification on both builds.
Stop/report:
  Refuse multi-slot layouts and mutable program constant blocks. Report
  SHAs, receipt, LOC delta, and closure delta.
```
