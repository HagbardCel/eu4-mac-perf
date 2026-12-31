# `_GfxBeginScene`

entry_rva: `0x00000000015ea6df`
name: `_GfxBeginScene`
instruction_count: 39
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

Non-logging calls, in first-seen order: `indirect`, `_GfxSetBlendState`.
Indirect call instructions in the body: 1. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 39 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `indirect` at instruction `0x00000000015ea71f`. Non-logging calls, in first-seen order: `indirect`, `_GfxSetBlendState`.
- `inferred`: If a shader is current, disables its vertex-attrib arrays, then calls _GfxSetBlendState with the object at master+0x80. Returns 1.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M capability completion (2026-12-20)

- **Static semantics:** If `*(master + 0x70)` is nonnull, the function walks
  `*(shader + 0x18)` attribute records in reverse, records base
  `*(shader + 0x10)` stride `0x28`, calls
  `glDisableVertexAttribArrayARB(*(records + i * 0x28 + 0x0c))`, then clears
  `*(master + 0x70) = 0`. It always calls
  `_GfxSetBlendState(master, *(master + 0x80))` and returns `1`.
- **G:** `eu4_gl_live_begin_scene` (`site: begin_scene`) validates master and
  shader/record pointers, issues direct `glDisableVertexAttribArray` in reverse
  order, clears the master shader pointer, applies the blend snapshot with
  direct GL calls (`gl_apply_blend_state`), and returns `1`.
  `compare_begin_scene` checks master self-preservation, shader entry
  nonnull/exit zero, blend-shadow entry/exit and all other bytes preserved.
- **M:** `eu4_metal_live_begin_scene` is exported and replaces the former
  inside-wrapper refusal. Metal derives enabled attributes from the current
  shader at draw time, so clearing the master current-shader pointer is the
  CPU equivalent of disabling the GL arrays; the wrapper still validates the
  shader attribute header/records and then applies `gfx_apply_blend`.
- **Evidence:** O `dsh-trace-ukwpimoe` (inv 1 count 8, caller `0x149d229`);
  G `dsh-trace-m799j_vm` (inv 1 count 8, `site:begin_scene`, artifact SHA-256
  `6c3633e3...`); M `dsh-trace-lf0lzja0` (inv 1) and `dsh-trace-qxtidjlp`
  (inv 2, artifact SHA-256 `6e786f1b...`). O/G inv 1..8 comparisons
  `.build/r9-begin-scene-og1`..`og8` are `exact`; inv 8 exercises the
  nonnull-shader clear and blend update. O/M inv 1 `.build/r9-begin-scene-om1`,
  O/M inv 2 `.build/r9-begin-scene-om2`, and G/M inv 2
  `.build/r9-begin-scene-gm2` are `exact` (inv 2 observes a nonnull shader at
  entry and cleared at exit). `BeginSceneContractTests` cover exact and
  mutation cases.
