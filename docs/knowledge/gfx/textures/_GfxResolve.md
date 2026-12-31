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

## Caps[10] MSAA/blit parity gap (2026-12-24)

Question `bd6aa271-ab41-4c0d-af3f-546bcfa0677b` (scope `_GfxResolve`
`0x15ece13`, caller `0xed7926`, invocations gl/gl-live 1; effects
`metal-live-msaa-parity`, `metal-rendering-dependency`) tracks the remaining
capability gap. O/G `_GfxGetCaps` bytes are `0040000001010101010101`
(caps[7..10] all 1); `renderer/engine/gfx_init_metal.cpp` sets only caps[4..6],
so exclusive Metal leaves caps[10]=0 and authentic startup avoids MSAA/blit
consumers. Existing evidence: Round-16 O/G/M `_GfxResolve` comparisons are
exact for CPU arguments/header preservation, but explicitly leave destination
GPU pixel content unobserved; offline Metal replay and Gate F tests now prove
4x MSAA resolve and target-to-standalone-texture copy functionally, yet no
authentic live Metal trace has exercised this path with caps[10] enabled and no
O/G trace has compared the GPU destination pixels. Next step: acquire an
in-map O/G trace of the caps[10] consumer and a GPU-content observation of the
resolve/copy destination, then implement/verify M parity before setting
caps[10]=1. No caps change or build edit was made at this checkpoint.

Static confirmation: `eu4_research search_text "Multisample"` excerpt for
`_GfxInit` (`0x15e8ea0`) shows `*(byte *)(master + 0x192) =
(__GLEW_EXT_framebuffer_blit == 1 && __GLEW_EXT_framebuffer_multisample == 1)`;
with `kGfxInitCapsOffset = 0x188`, offset `0x192` is exactly **caps[10]**.
So caps[10] is the combined framebuffer-blit + framebuffer-multisample
capability; setting it in M requires both MSAA target creation/resolve and
blit/copy support to be O/G-parity verified. This confirms the active question
scope; no cap byte was changed.

Callers query `eu4_research callers 0x15ed182` returns eight direct
`_GfxGetCaps` callers (`CMap::AddMapShaderDefines` `0x767d6a`,
`CSettings::TestPOW2TextureCompatibility` `0x99dd68`,
`CEU3GraphicalMap::CEU3GraphicalMap` `0xed18a0`,
`CEU3Graphics::LoadLoadingScreens` `0xedf0ec`,
`CPdxMapBorderLayer::DoInit` `0x10c9d0e`, `CreateTerrainIDTexture`
`0x10dbb5c`, `GetMapTextureSizeReduction` `0x10dbe43`, `BuildGLSL`
`0x15efec7`); none names an MSAA/blit consumer. The caps[10] read is therefore
likely a direct read of `master + 0x192` or occurs in a framebuffer/target
creation path outside these getcaps callers, so the next authentic trace should
target MSAA render-target creation/resolve rather than `_GfxGetCaps` alone.

### Live implementation gap confirmed (2026-12-24)

Inspected `renderer/live/eu4_gl_live.cpp::eu4_gl_live_create_render_target_texture`
and `renderer/live/eu4_metal_live.mm::eu4_metal_live_create_render_target_texture`.
When `samples >= 2`, G checks `master[0x192]` (caps[10]); when set it creates
multisampled color/depth renderbuffers and a multisampled FBO, preserving the
original header fields. M checks the same `master[0x192]` byte but stops with
boundary reason **"multisampled render targets are outside the admitted Metal
path"**. Thus exclusive Metal cannot enable caps[10] today without failing on
the first nonzero-sample render-target creation. Remaining steps for active
question `bd6aa271`: (1) locate/observe an authentic O/G call with `samples >= 2`
once caps[10] is enabled (existing traces saw `samples=0` at `_GfxCreateRenderTargetTexture`),
(2) implement the multisample target path in M and verify resolve/copy GPU
content against O/G, (3) only then set caps[10]=1. No code or capability byte
was changed at this checkpoint.

Adapter-level confirmation: `eu4_live_metal_create_render_target_texture`
(`renderer/live/metal_live_adapter.mm:455`, declared in
`metal_live_adapter.h:134`) accepts width/height/internal_format/depth_bits
but has **no sample-count argument** and hardcodes `target.samples = 1` before
calling `metal_incremental_create_target(..., sampleable=true)`. The Metal
backend itself already admits `target.samples = 4` (used by offline replay and
Gate F 4x MSAA resolve/copy), so the live gap is the missing sample parameter,
MSAA target/attachment wiring, and separate resolved-texture/target mapping in
the live adapter and `eu4_metal_live_create_render_target_texture`; the
boundary refusal is the intentional guard before that implementation. No edit
was attempted in this checkpoint window.

Backend wiring check: `metal_incremental_create_target` already takes a full
`Eu4Target` (including `samples`) and creates a sampleable target/texture pair,
and `metal_incremental_resolve_texture` already copies a target's colour storage
into a live texture level 0 through the existing command buffer. The live
adapter therefore only needs to admit `samples >= 2` (passing it into
`Eu4Target.samples` instead of hardcoding 1), wire the multisample
texture/FBO identities in the engine header like G, and route the existing
`_GfxResolve` live path through `metal_incremental_resolve_texture`; O/G/M
runtime comparison with a real `samples >= 2` caller is still required before
enabling caps[10].

Live resolve-path constraints confirmed: `eu4_metal_live_resolve` looks up the
bound target header in the adapter target registry and requires
`load_u32_at(bound_target, 0x0c) == target_index + 1u`; it then looks up the
resolve destination texture header in the adapter texture registry and calls
`eu4_live_metal_resolve_texture`, which already forwards to
`metal_incremental_resolve_texture` on the live command buffer. For a
multisample render-target header, G's +0x0c identity is the multisample FBO and
+0x08 is the texture FBO, so the M implementation must preserve both the
`+0x0c == target_index+1` identity and the texture-header registration while
using the backend's existing MSAA target + resolve storage. No change made.

Additional backend constraint: `metal_incremental_resolve_texture`
(`renderer/metal/backend.mm:4367`) rejects `source.sampleCount != 1` and
`destination.sampleCount != 1` with **"multisampled resolve textures are
unsupported"**, and requires the destination texture's `owner_target` to be a
different live target. The backend's 4x MSAA targets are rasterized into
private multisample storage with a single-sample resolve cache (store-and-
resolve), while the existing transfer path can copy a resolved MSAA source to a
standalone texture. Therefore enabling live MSAA render-target creation also
requires extending `metal_incremental_resolve_texture` (or routing `_GfxResolve`
through the resolved single-sample cache/transfer path) before the live
`_GfxResolve` can succeed against a `samples=4` target. No code change made.

Correction/refinement from `encode_target_color_copy`: the shared copy helper
already detects `src_definition->samples > 1`, calls
`resolve_multisample_target(..., src_entry.resolve)` and copies the resolved
single-sample cache, and the standalone-texture transfer path already resolves
an MSAA source before the flipped fullscreen copy. Thus the backend machinery
exists; the `metal_incremental_resolve_texture` upfront `source.sampleCount != 1`
guard is now a narrow policy gate, and the same-owner target/texture alias
check means a live multisample render-target texture should either expose its
resolve cache as the destination texture without self-copy, or use distinct
registered target/texture identities matching G's +0x0c/+0x08 headers. This is
the concrete implementation plan for the next coding window; no edit started.

### Original implementation checklist for bd6aa271

1. Extend `eu4_live_metal_create_render_target_texture` with an admitted
   `samples` argument (thread it from
   `eu4_metal_live_create_render_target_texture`) and set `Eu4Target.samples`
   to 1 or 4 instead of hardcoding 1; retain refusals outside those counts.
2. Preserve G's render-target header identities: texture FBO at `+0x08`,
   multisample FBO at `+0x0c`, depth renderbuffer at `+0x10`, MSAA color
   renderbuffer at `+0x14`, flags `+0x1b=multisample`; ensure
   `eu4_metal_live_resolve`'s `+0x0c == target_index+1` and texture registry
   lookups work with that wiring.
3. Admit MSAA source in `metal_incremental_resolve_texture` by reusing the
   existing `resolve_multisample_target`/`encode_target_color_copy` path (or
   expose the resolve cache for same-owner render-target textures) while
   keeping destination-owner/alias rules explicit.
4. Acquire authentic O/G `_GfxCreateRenderTargetTexture` `samples >= 2` evidence
   with caps[10] enabled and compare destination GPU pixels/content, then
   rebuild both architectures, run controls, and only then set caps[10]=1 in
   `renderer/engine/gfx_init_metal.cpp`. No step was implemented at this
   checkpoint.

### Incremental MSAA admission & standalone transfer hardening (2026-12-24)

Two incremental Metal backend defects affecting the live MSAA path were fixed
in `renderer/metal/backend.mm` (without altering `backend.h` ABI or enabling
`caps[10]`):

- **Consistent MSAA admission (`metal_incremental_create_target`):** now
  evaluates `check_target_supported()` on the effective descriptor (with
  `color_texture` assigned when `sampleable` is true), refusing direct sampling
  of multisampled storage (`sampleable && samples > 1`) identically to ordered
  workload admission, while continuing to admit non-sampleable `samples=4`
  render targets.
- **Shared incremental MSAA resolve & logical format admission (`metal_incremental_resolve_texture`):**
  shares `target_color_copy_compatible()` with ordered
  `check_transfer_supported()`, validating logical `internal_format` and sample
  counts through `current_targets(resources)` (refusing logically incompatible
  `RGBA8` → `RGB8` resolves that share `MTLPixelFormatBGRA8Unorm` and would
  violate `RGB8` opaque-alpha invariants), and admits `source.sampleCount == 4`
  into a separate live single-sample matching-format target via
  `encode_target_color_copy()` → `resolve_multisample_target()`
  (`MTLStoreActionStoreAndMultisampleResolve`), preserving source MSAA contents
  across repeated renders and resolves.
- **Current workload descriptors for standalone transfers
  (`check_transfer_supported`):** now takes the current `const Eu4Workload *`
  passed by `check_operation()` (the synthetic descriptor table in
  `metal_incremental_execute()`) instead of indexing stale
  `resources->workload->textures`, preventing out-of-bounds reads on
  incrementally created standalone textures.
- **Native GPU controls (`validation/live_host.mm::control_incremental_msaa_and_standalone_transfer`):**
  verified on both `arm64` (408/0) and `x86_64` (412/0) with explicit command-
  queue/command-buffer failure checks and a non-bypassable `gpu_checks_ran`
  guard, covering negative `sampleable=true` 4×/8× MSAA and incompatible
  `RGBA8` → `RGB8` resolve refusals, 4× MSAA render + resolve + downstream
  flipped sampling, pre-resolve isolation (modifying the MSAA source does not
  change the previously resolved texture before re-resolving), subsequent
  resolve preserving unmodified MSAA rows, incremental standalone-texture
  `EU4_OP_TRANSFER` (positive + partial refusal), and 11 live C++ translator
  wrapped/mirrored UV boundary checks. `caps[10]` remains `0` pending authentic
  live O/G `samples >= 2` validation (checklist items 1, 2, 4 above).

### Window 11 default-drawable MSAA experiment

The window expired cleanly on candidate checkpoint `04c77db`. Native session
`session-25701214-f059-47df-8723-48eddb1ff29c` preserves 11 reviewed and two
provisional settlements, all scoped to their observed effects. No independent
qualification was run for this checkpoint. The experimental Metal binary was
`abf209a1c60c36a0aa8dbd26194c7f14aef16e08955c0962bee7d65bc4a0ece8`, built with
uncommitted source changes later checkpointed in `12a5001`.

At `_GfxResolve` caller `0xed7926`, all six retained traces have
`master[0x192] = 1` and `master+0x78 = 0` at entry. Each preserves its own
master region and 48-byte destination header through the call. The null
target selects the default drawable. The destination is framebuffer-backed
and single-sample. The retained O/G main-menu workloads
`dsh-capture-wmqm7sic` and `dsh-gl-b_oyit9c` show the 4× default drawable
and the copy into texture 37 at operations 285 and 613.

| Invocation | O trace | G trace | Experimental M trace | M execution reach |
| --- | --- | --- | --- | --- |
| 1 | `dsh-trace-_49ab0kj` | `dsh-trace-6a_yepp7` | `dsh-trace-e93yn89i` | 13,558 operations, 70 presentations |
| 2 | `dsh-trace-m8ia3r7j` | `dsh-trace-ektxec33` | `dsh-trace-e5kpb_m9` | 13,588 operations, 71 presentations |

The master capability/source comparisons (`a2c4bcac`, `8ccfd877`) used the
candidate comparator and are provisional. Its new mandatory master region
would make older header-only observations incomplete. It also labels all
three effects failed when a control changes only master or header
preservation. A reviewed extension needs an explicit scope for the master
effect and controls that detect each credited mismatch. The integrated
comparator at `bd0224c3` returned exact arguments and header preservation in
all six O/G, G/M and O/M pairs for these two invocations.

The production capability byte stays at zero. The experiment advertises the
combined blit/multisample feature while the live create wrapper stops on
`samples >= 2` when the bit is set and the initialize/resolve-texture entries
are still guarded. The fresh creation trace (`dsh-trace-fws_qw00`) used
`samples=0`. The prototype also reconstructs a settings owner address from a
borrowed record-array pointer, then dereferences it during lazy target
creation. Its lifetime and ownership need to be established across that
interval. The GPU contents of the resolve destination remain unobserved in
authentic O/G. The existing backend GPU controls cover synthetic workloads.

The original-mode invocation-302 trace `dsh-trace-19hynmpx` captured no
breakpoint hit within its 120-second window and restored display state.
This attempt leaves later-frame resolve correspondence open. For output that
was actually compared, see [the first presentation experiment](../init/_GfxPresent.md#window-11-first-presentation-on-the-msaa-candidate).
