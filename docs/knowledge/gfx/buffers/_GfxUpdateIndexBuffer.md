# `_GfxUpdateIndexBuffer`

entry_rva: `0x00000000015ec23c`
name: `_GfxUpdateIndexBuffer`
instruction_count: 31
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `indirect`.
Indirect call instructions in the body: 1. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 31 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ec264`. Non-logging calls, in first-seen order: `indirect`.
- `inferred`: If the buffer name is non-zero, binds it and replaces the store with count*2 bytes. A non-positive count uses the stored count.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Completion (2026-12-20)

- **Original semantics:** the 0x15ec23c body leaves `rdi`/handle unused, reads the
  buffer header `{count, name}` from `rsi` and uploads `count * 2` bytes from
  `rdx` through `glBindBuffer(GL_ELEMENT_ARRAY_BUFFER)` and
  `glBufferData(..., STATIC_DRAW)`. A non-positive signed count uses the header
  count; a zero name is a no-op; the header itself is not modified.
- **G replacement:** `eu4_gl_live_update_index_buffer` (`site:
  update_index_buffer`, prologue `55 48 89 e5 41 56`) validates the header and
  source extent, then issues the same direct GL bind/data upload.
- **M replacement:** exported `eu4_metal_live_update_index_buffer` replaces the
  former guard; it validates the header/payload, looks up the registered Metal
  buffer, and submits `EU4_OP_BUFFER_UPDATE` with `offset=0`. The 111-row site
  table now has 33 replacements and 28 guards.
- **Evidence:** O `dsh-trace-vmdex1dl` ↔ G `dsh-trace-q51iltw5` ↔ M
  `dsh-trace-u6q41g6a`, invocation 1, caller `0x11a2a9f`
  (`CreateStraitVertexBuffer`), header `{count=636, name=3167}`, selected count
  636 and 1272 bytes. Comparisons `.build/r11-update-ib-{og,om,gm}` are all
  `exact`; all three preserve the header and inputs. M captures
  `evidence:dsh-metal-zbew1rt4/metal-live` (710 ops) and
  `evidence:dsh-metal-kojger9w/metal-live` (744 ops, artifact SHA-256
  `60770496...`) continue past this call to `_GfxDestroyShader` (`0x15ebb1c`,
  caller `0x1511e7d`).

## Window 19 current-artifact reviewed index-update refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), caller `0x11a2a9f`
  (`CreateStraitVertexBuffer`) invocation 1 was re-established on current
  artifacts: O `dsh-trace-vmdex1dl` (reused authentic O), fresh G
  `dsh-trace-pwb8dmvy` (library `00235f76…`), fresh M `dsh-trace-fx4dr2v7`
  (artifact `77362b8c…`, `ops_executed:709`, `events:64`,
  `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi","rdx","rcx"]`, `memory:["buffer=rsi:0:8"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `d6dcc12f-6263-4bd4-90f3-58bf9a31ff61`, G/M
  `88247b8f-e24d-4f70-a6b1-224f8e41ae9b`, O/M
  `45f4a717-6ee9-4f44-967e-5f78f94ee706`, all effect
  `["index-update-state"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `14f77631-467b-4900-a50b-2bf63ceb693c` full
  reviewed `ogm`; CPU header/data-store state only (GPU index content remains
  outside this CPU trace).
