# `_GfxUpdateTexture`

entry_rva: `0x00000000015ec66f`
name: `_GfxUpdateTexture`
instruction_count: 44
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

Non-logging calls, in first-seen order: `_glBindTexture`, `_glPixelStorei`, `_glTexImage2D`, `_glPixelStorei`, `_glBindTexture`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 44 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `_glBindTexture` at instruction `0x00000000015ec698`. Non-logging calls, in first-seen order: `_glBindTexture`, `_glPixelStorei`, `_glTexImage2D`, `_glPixelStorei`, `_glBindTexture`.
- `inferred`: Binds the name at object+4, sets unpack alignment to 1, calls glTexImage2D with the object's format fields and the new pointer, restores alignment to 4, and unbinds.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

The archived Metal implementation at `23e8b99c`
(`renderer/metal/eu4_gfx_texture.mm`) used the header's format and bytes per
pixel at `+0x30` and `+0x34`, converted some source channels into native
storage, and uploaded mip level zero after draining queued readers.
`glTexImage2D` redefines storage. An in-place upload into an existing
Metal level is suitable only when the observed dimensions, format, levels and
other effects correspond. Preserve the texture header identity, subresources
and data consumed by earlier draws. A live scope that can redefine allocation
needs matching original observations and a lifetime test across draws.
