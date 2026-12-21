# `_GfxSetBlendState`

entry_rva: `0x00000000015ea0bf`
name: `_GfxSetBlendState`
instruction_count: 125
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `_glEnable`, `_glDisable`, `_glEnable`, `_glDisable`, `indirect`, `_glBlendFunc`, `indirect`, `_glAlphaFunc`, `_glColorMask`.
Indirect call instructions in the body: 3. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 125 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_glEnable` at instruction `0x00000000015ea0ee`. Non-logging calls, in first-seen order: `_glEnable`, `_glDisable`, `_glEnable`, `_glDisable`, `indirect`, `_glBlendFunc`, `indirect`, `_glAlphaFunc`, `_glColorMask`.
- `inferred`: Compares the incoming description with bytes already on the master and skips GL calls that would not change those bytes. The calls that do run are blend enable, blend func or blend-func-separate, blend equation, alpha func, and color mask.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M capability completion (2026-12-20)

- **Static/ABI:** `rdi` is the master pointer (or handle whose first word is
  master); `rsi` is the blend-state header, with null selecting `*(master+0x80)`.
  The 125-instruction body compares the state snapshot bytes with the master
  shadow at `master+0x0c..+0x30`, conditionally issues `glEnable/glDisable`
  (`0xbc0` alpha test, `0xbe2` blend), `glBlendFunc` or `glBlendFuncSeparate`,
  `glBlendEquation` or `glBlendEquationSeparate`, `glAlphaFunc(func, 1.0f)`
  (`0x3f800000` at RVA `0x1a1f090`) when the alpha function changes, and
  `glColorMask`, then copies the 0x24-byte snapshot to `master+0x0c`.
- **G:** `eu4_gl_live_set_blend_state` (`site:set_blend_state`, RVA `0x15ea0bf`,
  prologue `55 48 89 e5 41 57`) uses the direct-GL `gl_apply_blend_state`
  reconstruction (now issuing `glAlphaFunc(..., 1.0f)` instead of refusing a
  changed alpha function). `compare_set_blend_state` in
  `validation/function_compare.py` checks handle/master/state preservation,
  exact snapshot copy, and allows changes only to `master+0x0c..+0x30`;
  `SetBlendStateContractTests` covers exact and negative cases.
- **M:** `eu4_metal_live_set_blend_state` is exported and installed at
  `0x15ea0bf`. Exclusive Metal has no GL toggles; it validates master/state and
  copies the 0x24-byte snapshot into the master shadow consumed by the draw
  seam, removing the old pinned-default-only `gfx_apply_blend` restriction for
  this setter.
- **Evidence:** O broad trace `dsh-trace-_4fuzcm0` (inv 1..32; direct
  `CSpriteType::RenderInternal` caller `0x14f6bb4` starts at O inv 6), O
  targeted `dsh-trace-ar05q0zk` (O inv 6, state snapshot blend enabled,
  `src=0x302`, `dst=0x303`, `eq=0x8006`, alpha func `0x206`, mask
  `0x01010101`), G `dsh-trace-lg6oqw_p` (inv 6, artifact SHA-256
  `c70eb931...`), M `dsh-trace-wjh5e0f0` (M inv 1, caller `0x14f6bb4`,
  artifact SHA-256 `e272d279...`). Comparisons
  `.build/r10-set-blend-og6` (`exact`), `.build/r10-set-blend-om6-1` and
  `.build/r10-set-blend-gm6-1` (`explicit_shift` O/G 6 ↔ M 1, both `exact`).
- **Continuation boundary:** M capture `dsh-metal-qrk_3b7z/metal-live`
  (artifact SHA-256 `e272d279...`) advanced to 11 operations and stopped at
  `_GfxDraw` (`0x15ea789`, caller `0x14f6c1b`) with
  `expected_unsupported_engine_boundary` / "retained uniform belongs to another
  program".
