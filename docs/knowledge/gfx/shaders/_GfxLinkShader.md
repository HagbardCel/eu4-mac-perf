# `_GfxLinkShader`

entry_rva: `0x00000000015eb884`
name: `_GfxLinkShader`
instruction_count: 5
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The [startup shader audit](../../renderer/e0b-shader-discovery.md#original-link-postconditions) verifies the object register, the caller’s use of the boolean return, and the location writes and their readers.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `SShaderOpenGL::LinkProgram`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 5 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. The tail jump to `SShaderOpenGL::LinkProgram` is at instruction `0x00000000015eb88c`. Non-logging calls, in first-seen order: `SShaderOpenGL::LinkProgram`.
- `static-verified`: Moves the shader pointer from `rsi` to `rdi` and tail-jumps to `SShaderOpenGL::LinkProgram`.
- `unknown`: Startup link lifetimes and branch coverage under live Metal takeover remain unobserved.
