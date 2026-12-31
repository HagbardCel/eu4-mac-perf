# `_GfxDestroyShader`

entry_rva: `0x00000000015ebb1c`
name: `_GfxDestroyShader`
instruction_count: 14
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

Non-logging calls, in first-seen order: `SShaderOpenGL::UnloadAll`, `/usr/lib/libc++.1.dylib::operator.delete`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 14 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `SShaderOpenGL::UnloadAll` at instruction `0x00000000015ebb2a`. Non-logging calls, in first-seen order: `SShaderOpenGL::UnloadAll`, `/usr/lib/libc++.1.dylib::operator.delete`.
- `inferred`: Calls SShaderOpenGL::UnloadAll, then deletes the object. A null pointer returns.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M replacement (2026-12-20)

- **G/M:** `eu4_gl_live_destroy_shader` (G, site `destroy_shader`) and
  `eu4_metal_live_destroy_shader` (M, replacement at `0x15ebb1c`) preserve the
  null-return guard, issue direct GL stage/program cleanup in G (freeing the
  attribute array and `0x78`-byte header), and delete the header object. In M
  the adapter `eu4_live_metal_destroy_shader` retires the registered shader
  record, CPU stage sources and translated program wrapper (the deep-copied
  compiled `resources->programs[index]` entry stays allocated until adapter
  shutdown, avoiding any use-after-free while deferring GPU pipeline slot
  reclamation); the Metal guard for this entry was removed.
- **Comparator and evidence:** `compare_destroy_shader` in
  `validation/function_compare.py` normalizes the program/stage/attribute and
  active-location header contract. O `dsh-trace-yj6er8b0` ↔ G
  `dsh-trace-8tk1krai` ↔ M `dsh-trace-qjiwmkme` invocation 1 are all `exact`
  in `.build/r11-destroy-shader-{og,om,gm}`.
- **Continuation:** The clean exclusive-M capture following this capability
  (`evidence:dsh-metal-6q366792/metal-live`, artifact `bdb45f40...`) advanced
  to 755 ops and stopped at `_GfxCreateRenderTargetTexture`; shader
  destruction's runtime qualification beyond this scoped invocation remains
  open.
