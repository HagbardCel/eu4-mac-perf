# `_GfxCreateBlendState`

entry_rva: `0x00000000015e9d11`
name: `_GfxCreateBlendState`
instruction_count: 26
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLBlendState::Init`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 26 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `/usr/lib/libc++.1.dylib::operator.new` at instruction `0x00000000015e9d20`. Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLBlendState::Init`.
- `inferred`: Allocates 0x48 bytes, copies the description onto the object from +0x24, and calls SOpenGLBlendState::Init.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.


## Live differential and extension evidence (2026-12-18)

`_GfxCreateBlendState` (`0x15e9d11`) is the review-corrected extension example
for the existing live dispatcher. The reconstructed G entry (`gfx_create_blend_state`)
and exclusive M wrapper (`eu4_metal_live_create_blend_state`) are selected
through the bounded registration and exact replacement-symbol rules. The header
is `0x48` bytes; the `0x24`-byte descriptor is copied at `+0x24`; bytes
`0x24..0x47` copy verbatim and padding byte `0x03` is explicitly excluded from
object comparison.

Authentic O/G/M acquisitions from the bounded `eu4_trace` interface are
`dsh-trace-_qhjctvr` (O, `gl`), `dsh-trace-eyvpfz2i` (G, `gl-live`, site
`blend_state`) and `dsh-trace-dt6mc_u4` (M, `metal-live`, replacement
`eu4_metal_live_create_blend_state`). Dedicated `eu4_live_compare` runs
reported `exact` for O/G, G/M and O/M with `excluded_offsets: ["0x3"]` and no
findings. These are diagnostic live equivalence observations for this scoped
effect, not independent qualification of general blend-state behavior.
