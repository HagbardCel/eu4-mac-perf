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

## Round-16 O/G/M live verification (2026-12-21)

- **Fresh matched O/G/M observations:** `dsh-trace-i2b6m6dc` (O),
  `dsh-trace-llksv9op` (G, artifact `eeef0dd999281e4002cd7c624364984c2614bc7e84cdab0b0fd1beea1e49e37c`)
  and `dsh-trace-tfsn8jku` (M, artifact
  `4b9119eee1df9cb94de4c78a572ee948c0ae01520ad4d97eb1e4f458f7a26159`) all
  capture invocation 1 at caller `0xed7926`
  (`CEU3GraphicalMap::RenderPostEffects(bool)`), with `caller_match_count=1`.
  G/M report `build_current: true` and the Metal report reaches
  `status: initialized`, 13,558 ops executed and 64 events with no boundary.
- **Reviewed comparisons exact for both required effects**
  (`resolve-arguments`, `resolve-header-preservation`):
  O/G `af0c27da-bab2-4b18-9cdd-cff007fea18f`, O/M
  `81e0f1a7-6701-4ae6-bc64-6f8ef8577f9c`, G/M
  `48916dfd-aff2-4f52-aeb7-cb6dcfd0a793`. All report `findings: []`; O/M and
  G/M exclude offsets `0x4..0x7` (run-local GL texture names) while preserving
  each texture header in-run over all 48 bytes. An initial comparison of stale O
  `dsh-trace-158mdvww` (texture name 452) against fresh G (442)
  `0bacfb85-c219-4875-848a-b646dc390004` was divergent for that run-local GL
  name only and is superseded by the fresh matched O/G pair.
- **Scope limit:** CPU observation contract and M continuation through
  `_GfxResolve`; destination GPU pixel content of the resolve copy remains
  unobserved by this trace.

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
  failures. The earlier M trace `dsh-trace-eggiy7cn` was incomplete at 93 ops
  (0 hits); the Round-16 trace above resolves that pending O/M and G/M check.
