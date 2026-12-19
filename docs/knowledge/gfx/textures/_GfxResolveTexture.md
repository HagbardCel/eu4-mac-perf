# `_GfxResolveTexture`

entry_rva: `0x00000000015ece63`
name: `_GfxResolveTexture`
instruction_count: 56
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

Non-logging calls, in first-seen order: `indirect`, `_glViewport`.
Indirect call instructions in the body: 4. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 56 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ece91`. Non-logging calls, in first-seen order: `indirect`, `_glViewport`.
- `static-verified` in the pinned executable's indexed original: RSI is the destination and RDX is the source. When both refer to the same header and byte `+0x1b` is zero, return without issuing a transfer. Otherwise bind the read FBO from source `+0x0c` and the draw FBO from destination `+0x08`. Blit colour with `GL_NEAREST` from the source dimensions to the destination dimensions (width `+0x28`, height `+0x2c`). Rebind the FBO from the current target `(*handle)+0x78` at target `+0x08` and restore its full viewport. These operand roles follow the read and draw target tokens in the original body. The M6 report at `23e8b99c` transposed the source and destination FBO labels.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

The historical Metal no-op relied on single-sample targets. It supplies no
evidence for a distinct-source blit or multisample resolve. A backend
representation derived from a target's contents is valid only for the target
generation it represents. M6 saw stale sampling after abandoned submissions
and missed invalidations. Only completed conversion can publish a reusable
representation, and clear, draw, initialization and resolve writes must
invalidate it in order. The current backend owns the representation.
