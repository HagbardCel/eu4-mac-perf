# `_GfxSetVertexBuffers`

entry_rva: `0x00000000015ebf41`
name: `_GfxSetVertexBuffers`
instruction_count: 125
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
Indirect call instructions in the body: 2. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 125 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ebf9d`. Non-logging calls, in first-seen order: `indirect`.
- `static-verified`: For each supplied buffer with a nonzero GL name, the stores
  at `0x15ec0c7`, `0x15ec0d3` and `0x15ec0dc` write the slot pointer at
  master `+0x130`, bound byte offset at `+0x150` and stride at `+0x160`.
  The offset comes from the optional `r8` array or zero. The stride comes
  from the optional `r9` array or the buffer header's first dword. Slot 0
  also writes the header's count to `+0x64` and the selected stride to
  `+0x6c`. The setter disables the current shader's arrays and sets the
  attribute dirty byte at `+0x170`. A null buffer logs once. The draw helper
  consumes the fields as detailed in the [first-draw ABI](../e0a-draw-abi.md#vertex-layout-and-effective-buffer).
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.
