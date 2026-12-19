# `_GfxUpdateVertexBufferMultiple`

entry_rva: `0x00000000015ebe5f`
name: `_GfxUpdateVertexBufferMultiple`
instruction_count: 70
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
Indirect call instructions in the body: 3. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 70 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ebe9e`. Non-logging calls, in first-seen order: `indirect`.
- `static-verified` in the pinned executable's indexed original: the vertex
  header's GL name at `+8` gates the body. The caller passes a data-pointer
  array in RDX, signed element counts in RCX and a range count in R8D.
  The signed stride comes from header `+0`. Starting at byte offset zero,
  each upload has length stride × element count and advances the next offset
  by that length. With a nonzero name, the original disables the current
  shader's attribute arrays and sets the dirty byte at `master+0x170`
  even when the upload loop is empty.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

The archived Metal implementation at `23e8b99c`
(`renderer/metal/eu4_gfx_buffers.mm`) validated every span before changing
the allocation and waited for prior GPU readers before copying into shared
storage. Carry forward ordered effects, validation before mutation and the
dirty byte. The current backend can retain the generation seen by prior
draws without adopting the historical global flush or registry.
