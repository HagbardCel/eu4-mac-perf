# `_GfxUpdateVertexBuffer`

entry_rva: `0x00000000015ebd81`
name: `_GfxUpdateVertexBuffer`
instruction_count: 68
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `indirect`.
Indirect call instructions in the body: 4. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 68 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ebdc3`. Non-logging calls, in first-seen order: `indirect`.
- `inferred`: Binds the buffer name and either replaces the whole store or calls glBufferSubData. A null name is skipped. It also disables vertex attribs on the current shader when that shader exists.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M capability completion (2026-12-20)

- **G/M:** The guard at `0x15ebd81` was replaced by
  `eu4_gl_live_update_vertex_buffer` (G) and exported
  `eu4_metal_live_update_vertex_buffer` (M). The CPU-side buffer name/header
  behavior and the current-shader attribute-disable side effect are retained;
  the upload is issued directly to GL or submitted to the Metal adapter.
  `compare_update_vertex_buffer` in `validation/function_compare.py` checks
  the buffer header/data store, shader pointer clear/attribute handling,
  caller-visible return and preserved bytes.
- **Evidence:** O `dsh-trace-m4x4wsl4`, G `dsh-trace-mqwojud_`, M
  `dsh-trace-ohl8zqri` (caller `0x14bfa60` sequence). Comparisons
  `.build/r9-update-vb-og`, `.build/r9-update-vb-om`, and
  `.build/r9-update-vb-gm` are all `exact`.

## Window 19 current-artifact reviewed vertex-update refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the caller `0x14d2bfa`
  (`CPrimitivesContainer::UpdateVertices`) invocation 1 was re-established on
  current artifacts: O `dsh-trace-m4x4wsl4` (reused authentic O), fresh G
  `dsh-trace-oj7i285a` (library `00235f76…`), fresh M `dsh-trace-bv124i1z`
  (artifact `77362b8c…`, `ops_executed:2`, `events:64`,
  `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi","rdx","rcx","r8","r9"]`,
  `memory:["handle=rdi:0:8","master=rdi:0:376:indirect","buffer=rsi:0:12"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `f44cde98-8634-4188-96e9-9022e022c01c`, G/M
  `3ebe05a8-0790-4c8f-a1a7-f8d01546637c`, O/M
  `18e3683c-927b-40c5-8c52-b2c8a43f1ce4`, all effect
  `["vertex-update-state"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `3c2191a0-9cb0-4a1b-8c72-ebe3665fe989` full
  reviewed `ogm`; CPU buffer-header/data-store and shader-attribute-disable
  state only (GPU buffer content remains outside this CPU trace).
