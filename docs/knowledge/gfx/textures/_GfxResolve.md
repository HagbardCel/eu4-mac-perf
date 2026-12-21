# `_GfxResolve`

entry_rva: `0x00000000015ece13`
name: `_GfxResolve`
instruction_count: 29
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

Non-logging calls, in first-seen order: `_glBindTexture`, `_glCopyTexSubImage2D`, `_glBindTexture`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 29 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `_glBindTexture` at instruction `0x00000000015ece29`. Non-logging calls, in first-seen order: `_glBindTexture`, `_glCopyTexSubImage2D`, `_glBindTexture`.
- `inferred`: Binds the texture and glCopyTexSubImage2D from the origin using the object's width and height at +0x28 and +0x2c.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Round-15 live reach (2026-12-21)

- **O trace:** `dsh-trace-158mdvww` inv 1 at caller `0xed7926`
  (`CEU3GraphicalMap::RenderPostEffects(bool)`), `breakpoint_hit_count=1`,
  `caller_match_count=1`; `rsi` is the texture header, width/height at
  `+0x28/+0x2c`; O calls `glBindTexture(2D, +4)`,
  `glCopyTexSubImage2D(2D,0,0,0,0,0,w,h)`, `glBindTexture(2D,0)`.
- **G:** `eu4_gl_live_resolve` (selector `resolve`, 5-byte prologue
  `48 85 f6 74 4a`) performs those direct GL calls with readable-range guards.
  G `dsh-trace-9ws9kz71` inv 1 ↔ O is `exact` (`.build/r15-resolve-og`,
  findings/exclusions `[]`).
- **M:** `eu4_metal_live_resolve` replaces the former guard (site table
  `repl=39, guard=22`), resolves the bound/default target and calls
  `eu4_live_metal_resolve_texture` → `metal_incremental_resolve_texture`
  blit copy into destination texture level 0; destination target colour is
  marked defined after the copy. Capture `evidence:dsh-metal-b1h6cvg2/metal-live`
  (artifact `ef15c97e...`) passed `_GfxResolve` and executed 897,948 operations
  through `_GfxPresent` (`drawable_blit_submitted`) before the capture deadline
  with no recorded boundary, zero GL traps/prohibited GL and zero invariant
  failures.
  M trace `dsh-trace-eggiy7cn` was incomplete at 93 ops (0 hits), so O/M and
  G/M exactness for this invocation remain open; only O/G exactness and M
  continuation reach are claimed.
