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

### Implementation checklist for next coding window (active bd6aa271)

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

### Observation limit and deferral dossier (2026-12-24)

Fresh matched O/G traces with the master region observed at `_GfxResolve`
invocation 1, caller `0xed7926`, now establish the reachable live state:

- **O:** `dsh-trace-_49ab0kj` (`gl`, entry `0x15ece13`, request regions
  `texture=rsi:0:48` and `master=rdi:0:0x198:indirect`).
- **G:** `dsh-trace-6a_yepp7` (`gl-live`, replacement `eu4_gl_live_resolve`,
  site `resolve`, artifact SHA-256
  `733addd790bc2b2ec46e9fda31ea04237522c9b8d32d99565bc61ab67693d5a7`).
- In both observations the master entry and exit bytes are identical:
  `caps@0x188 = 0040000001010101010101` (caps[4..10] all `1`, including
  caps[10] at `+0x192`), `master+0x78` (bound draw target) is `0`, and the
  destination texture header bytes are
  `00000000ba0100000700000007000000000000000000000000010000000000000000000000000000c00600005d040000`
  (`texture name 442`, `+0x08 = +0x0c = 7`, `+0x19 = 1`, `+0x1b = 0`,
  1728×1117). Thus at the reachable render-post-effects resolve, O/G resolve
  from the unbound default drawable into a separate single-sample
  framebuffer-backed destination texture while supporting MSAA/blit
  capabilities.

The authentic O/G captures already retained (`dsh-capture-wmqm7sic` and
`dsh-gl-b_oyit9c`) show the default drawable target-1 is `samples=4`
1728×1117 and the `glCopyTexSubImage2D` transfer at op285/op613 writes
texture-37 (native name 442; frame-0 divergence under causal omission
1,555,383/1,930,176 pixels). Static research identifies
`C3DCombatResult::CreateRenderTargetTexture` as the only caller passing
`samples >= 2`, and `C3DCombatResult::Render` as the only caller of
`_GfxResolveTexture`; both are in-game/nation-designer paths unreachable in
the authentic no-input main-menu session. All observed
`_GfxCreateRenderTargetTexture` calls in the retained authentic observations
pass `samples = 0`.

The required effects `metal-live-msaa-parity` and
`metal-rendering-dependency` concern GPU destination pixel/content parity of
this MSAA resolve and its rendering dependency. The admitted `eu4_trace`
observation interface exposes only CPU registers and memory at function
entry/exit; the trusted frame capture exposes frames after full presentation
but no intermediate destination-texture content, and live Metal/G wrappers
cannot inject a GPU readback into the original O binary. Offline replay and
candidate native GPU controls are distinct tiers and cannot substitute for
authentic O/G GPU-content observation. Therefore these effects cannot be
established honestly within the current observation interface and no-input
session envelope. The question is deferred with this dossier; `caps[10]` stays
`0`, and the reachable CPU/state parity work (default 4× MSAA drawable and live
resolve/present path) is tracked separately without claiming GPU-content
parity.

### Exclusive Metal MSAA default drawable and caps[10] enablement (2026-12-24)

Active investigation `a2c4bcac-4c52-4c5a-8de5-2af4f21acaa4` (required effects
`resolve-master-capability-and-source`, `resolve-arguments`,
`resolve-header-preservation`) is settled on the candidate worktree.

**Candidate implementation (source, uncommitted).**

- `renderer/engine/gfx_init_metal.cpp`: sets capability byte `caps[10]`
  (`master+0x192`, EXT_framebuffer_blit + EXT_framebuffer_multisample) to `1`,
  matching the O/G `_GfxResolve` master state. Existing `caps[7..9]` remain `0`.
- `renderer/live/metal_live_adapter.mm` / `metal_live_adapter.h`:
  `eu4_live_metal_settings_walk` caches the `CGraphicsSettings` array base
  (`array-0xfc`, cleared on shutdown and via explicit test reset). The lazy
  default target selects `samples=4` when the engine's requested level at
  `+0xec` is `4` and the settings-walk support byte at
  `+0xfc+(level-2)*12+4` is set (same offset semantics as original
  `CGraphicsSettings::GetMultisamplingLevel`), falling back to `samples=1`
  when unsupported or uncached. `eu4_live_metal_present` resolves a
  multisample default target through `metal_prepare_readback` and blits the
  single-sample `target.resolve` texture to the drawable instead of copying a
  raw `MTLTextureType2DMultisample`. Single-sample presentation behavior is
  unchanged.
- `validation/live_host.mm`: new `control_default_msaa_selection` exercises a
  15-record settings walk (samples 2..16, level 4), creates the default target
  with depth 32/stencil 8, clears and presents through the live adapter, and
  verifies `target.color.sampleCount == 4` before and after presentation.
  `control_settings_walk` clears the cache; the init ABI control checks
  `caps[7..9]=0`, `caps[10]=1`.

**Native checks.** Release builds succeed for `arm64` and `x86_64`.
`eu4-live-host` passes **420 checks / 0 failures** (`arm64`) and
**424 / 0** (`x86_64`), including `control_default_msaa_selection` and
`control_incremental_msaa_and_standalone_transfer` (existing unreachable
sampleable 4× creation refusal retained). `python3.14 -m unittest
tests.test_trace` passes 144 tests (10 skipped).

**Fresh exclusive-Metal observation.**

- M trace `dsh-trace-e93yn89i` (`metal-live`, `_GfxResolve` `0x15ece13`,
  caller `0xed7926` invocation 1, replacement `eu4_metal_live_resolve`, artifact
  SHA-256 `abf209a1c60c36a0aa8dbd26194c7f14aef16e08955c0962bee7d65bc4a0ece8`,
  selectors `texture=rsi:0:48`, `master=rdi:0:0x198:indirect`, registers
  `rdi/rsi`, dirty candidate at `b4cd150`, build_current true).
- `metal-report.json`: `status=initialized`, `caps_hex` init witness
  `0040000001010100000001` (caps[10]=1), `ops_executed=13558`, `events=64`,
  `present_count=70`, `presented_reached=true`, `checkpoint_reached=true`,
  `boundary=null`, `terminal_failure=false`, `gl_trap_count=0`,
  `invariant_failure_count=0`, `prohibited_gl_count=0`; full-size
  `checkpoint-clear.bgra` and `checkpoint-present.bgra` (7,720,704 bytes each)
  were written. This live run traversed the 4× MSAA default drawable and
  resolve/present path across 70 presentations with no boundary or stop.

**Matched comparisons (candidate comparator contract
`35bcdf4279c2590cbd42077d2f379fdc270a6983f9200bff8661a1b7418f1cef`,
negative control `64af2a83-e427-4cc9-8be5-032004c52237`).**

- O/G base: O `dsh-trace-_49ab0kj` vs G `dsh-trace-6a_yepp7`, candidate
  comparison `2291f86f-1490-418f-9cf5-e48a36671a6f`.
- G/M: G `dsh-trace-6a_yepp7` vs M `dsh-trace-e93yn89i`, comparison
  `12271b29-9616-46b9-af06-eb9a72e43af4`
  (`.build/gm-resolve-msaa-state7/live-differential.json`) — **exact**,
  findings `[]`, effects `resolve-arguments`, `resolve-header-preservation`,
  `resolve-master-capability-and-source`; excluded offsets `0x4..0x7`
  (run-local GL texture names) only.
- O/M: O `dsh-trace-_49ab0kj` vs M `dsh-trace-e93yn89i`, comparison
  `db4ec332-cb96-41e3-8098-371e233400c9`
  (`.build/om-resolve-msaa-state7/live-differential.json`) — **exact**,
  same three effects, findings `[]`, same run-local-name exclusions.
- In all three modes master entry==exit with `caps[10]=1`, `master+0x78=0`
  (unbound default drawable source), and the 48-byte destination texture
  header is preserved entry==exit.

**Limits.** This settlement covers the reachable CPU master/header/argument
state, 4× MSAA default-drawable presentation resolve, and the live
`_GfxResolve` path into a live single-sample render-target texture. It does
not admit `_GfxCreateRenderTargetTexture` with `samples >= 2` (live wrapper
still stops at the caps[10] boundary if reached), `_GfxInitializeRenderTargetTexture`
(`0x15ec8e2` guard), or `_GfxResolveTexture` (`0x15ece63` guard); retained
authentic observations call `_GfxCreateRenderTargetTexture` with `samples=0`,
and static callers of the unreached functions remain in in-game
`C3DCombatResult` paths unreachable in the no-input session. It also does not
establish GPU pixel/content parity of the MSAA resolve copy or qualify the
candidate; native MSAA pixel controls and the report's 70 presentations are
candidate-development evidence, not authentic O/G pixel observation. The
earlier `bd6aa271` GPU-content deferral above remains open.

### Invocation 2 follow-up after first MSAA presentation (2026-12-24)

Active investigation `8ccfd877-0ccb-4156-94aa-b89d2ac3bbe7` (same three
effects, scope entry `0x15ece13`, caller `0xed7926`, invocations gl/gl-live/
metal-live 2) verifies that the correspondence persists at the next
`_GfxResolve` after the first MSAA presentation cycle.

- **Fresh observations:**
  - O `dsh-trace-m8ia3r7j` (`gl`, invocation 2, caller
    `0xed7926`, selectors `texture=rsi:0:48`, `master=rdi:0:0x198:indirect`,
    registers `rdi/rsi`).
  - G `dsh-trace-ektxec33` (`gl-live`, site `resolve`, replacement
    `eu4_gl_live_resolve`, artifact SHA-256
    `733addd790bc2b2ec46e9fda31ea04237522c9b8d32d99565bc61ab67693d5a7`,
    build_current true, invocation 2).
  - M `dsh-trace-e5kpb_m9` (`metal-live`, replacement
    `eu4_metal_live_resolve`, prepared association
    `evidence:e3b-consolidated-association`, artifact SHA-256
    `abf209a1c60c36a0aa8dbd26194c7f14aef16e08955c0962bee7d65bc4a0ece8`,
    build_current true, invocation 2). `metal-report.json`:
    `status=initialized`, caps init witness `0040000001010100000001`,
    `ops_executed=13588`, `present_count=71`, `presented_reached=true`,
    `checkpoint_reached=true`, `boundary=null`, `terminal_failure=false`,
    `gl_trap_count=0`, `invariant_failure_count=0`, `prohibited_gl_count=0`.
- **Control and comparisons (contract
  `35bcdf4279c2590cbd42077d2f379fdc270a6983f9200bff8661a1b7418f1cef`):**
  - Negative control retained under this investigation:
    `97e7012a-5c27-4783-b4b5-172673689508` comparing O `_49ab0kj` vs
    reconstructed-GL defect `28g29v_l`, failed all three effects
    (`resolve-arguments`, `resolve-header-preservation`,
    `resolve-master-capability-and-source`).
  - O/G `9015b057-4463-4249-ba15-d79c671b22b3`
    (`.build/og-resolve-inv2-msaa-state8/live-differential.json`) — exact,
    all three effects, findings `[]`, no exclusions.
  - G/M `fc48a2e9-6328-46b0-b517-fb0839434787`
    (`.build/gm-resolve-inv2-msaa-state1/live-differential.json`) — exact,
    all three effects, findings `[]`, excluded `0x4..0x7` run-local GL names.
  - O/M `f1918fdc-33dc-4100-8951-758326dfa7af`
    (`.build/om-resolve-inv2-msaa-state1/live-differential.json`) — exact,
    all three effects, findings `[]`, same run-local-name exclusion.
- **Corroboration:** invocation 2 occurs after an additional presentation
  (`present_count` 70 → 71; `ops_executed` 13558 → 13588) and still reports
  `caps[10]=1`, `master+0x78=0`, preserved master and destination header, no
  boundary or trap. The 4× MSAA default-drawable resolve/present path is
  therefore stable across frames up to the observed invocation.
- **Limits:** same as the invocation-1 settlement above: GPU pixel/content
  parity of MSAA resolve and unreachable `samples >= 2` offscreen target
  creation paths remain outside this CPU observation scope.

### Later-frame invocation 302 trace reach bound (2026-12-24)

Active investigation `6ab04bdc-098c-4a7e-b6b9-2930fda5e67b` attempted to
observe `_GfxResolve` invocation 302 (caller `0xed7926`) under the same
selectors to probe steady-state later frames. Authentic O trace
`dsh-trace-19hynmpx` completed operationally (`operational.ok: true`,
restoration settled) but was scientifically incomplete: the 120.0 s bounded
trace deadline (`native/lifecycle.json deadline_s: 120.0`) elapsed before
invocation 302, with `breakpoint_hit_count: 0`, `requested_invocation: 302`,
`status: no-invocation`, `debuggee_state: running`, and clean owner cleanup.
The scope is deferred rather than weakened; later-frame GPU content remains
open alongside the existing `bd6aa271` MSAA-content limit, and the settled
invocation-1/2 correspondences above remain the verified CPU scope.

### Destination-pixel observation and animated-scene correspondence limit (2026-12-28)

Active investigation `f0361c88-ba25-443a-9e07-b44ecaa6abb9` opened the
PR #378 GPU effect `resolve-destination-pixels` (`entry 0x15ece13`,
`caller 0xed7926`, kind `destination`) with the harness destination selector
(`resource=destination`, `phase=after`, `duration_ms=30000`) at occurrence 1
(and occurrence 60 for an O stability check). Static research confirms
`CEU3GraphicalMap::RenderPostEffects` (`0xed77f6`, callsite `0xed7921`) is the
only caller of `_GfxResolve`. All three modes now produce verified
`destination-post.bgra` (1728x1117 BGRA8/RGBA8, 7,720,704 bytes) and canonical
`eu4-resolve-witness/v1` witnesses; O/G destination reads use
`glCopyTexSubImage2D` from the 4x drawable, M uses
`metal_incremental_resolve_texture` from the 4x default drawable.

**Retained observations.** Every listed live acquisition completed
operatively (`ok: true`, `status=complete` or `status=initialized`, zero
traps/invariant failures/prohibited GL).

| Mode | Acquisition | Occurrence | Resolve source digest (`content_sha256`) | Canonical destination digest |
| --- | --- | --- | --- | --- |
| O | `dsh-capture-rnw7wjmh/acquisition` | 1 | `d7e265ed…` | `d7e265ed…` |
| O | `dsh-capture-z21l5o8y/acquisition` | 1 | `9a388bb9…` | `9a388bb9…` |
| G | `dsh-gl-og3jje7k/gl-live` | 1 | `72aec916…` | `72aec916…` |
| G | `dsh-gl-wwwg83yea/gl-live` | 1 | `4705e9c0…` | `4705e9c0…` |
| O | `dsh-capture-cehnwr1l/acquisition` | 60 | `496d14c5…` | `496d14c5…` |
| O | `dsh-capture-rw_d565i/acquisition` | 60 | `bc6e33e4…` | `bc6e33e4…` |
| M (exploratory) | `dsh-metal-770ob1u6/metal-live` | 1 | `e85297ce…` | `e85297ce…` |
| M (exploratory) | `dsh-metal-dffru9rf/metal-live` | 1 | `f36e7cd6…` | `f36e7cd6…` |

- O/G witnesses: source drawable 1728x1117, 4 samples, format 32856;
  destination single-sample 1728x1117 kind `texture-level`, fully overwritten.
  O/G destination raw layout/origin is BGRA8 lower-left; canonical
  top-left BGRA digest equals the source digest exactly in all four captures.
- M witnesses: source drawable 1728x1117, 4 samples, format 32856; destination
  single-sample texture 622 (target-backed) layout BGRA8 origin top_left. Both
  runs report `source_before_sha256 == destination.sha256 == canonical
  destination digest` (`e85297ce…` ops 15,574 / 78 presents;
  `f36e7cd6…` ops 16,433 / 81 presents). Both M runs were acquired with a
  concrete `explore` question because normal `metal-live` admission requires an
  O/G `resolve-destination-pixels` record that cannot be obtained under the
  animated-scene limit below.
- **Within-run GPU resource equality is exact in all three modes:** the
  resolve destination pixels equal the resolved source pixels bit-for-bit in
  every capture (canonical destination digest == `resolve_witness.source
  .content_sha256`). This is within-run evidence that each mode's resolve/copy
  preserves its own source; it is not cross-mode pixel equality.
- **Cross-run source content is nondeterministic even between two O runs.**
  O occ-1 pair: 374,872 differing pixels, max channel error 18, mean absolute
  error 0.128 (source digests `d7e265ed…` vs `9a388bb9…`). O occ-60 pair:
  570,837 differing pixels, max 23, mean 0.259 (source digests `496d14c5…` vs
  `bc6e33e4…`; both show winter snow whereas occ-1 runs do not, showing live
  map/season progression). G occ-1 pair: 896,199 differing pixels, max 37,
  mean 0.936 (source digests `72aec916…` vs `4705e9c0…`). M occ-1 pair:
  1,024,885 differing pixels, max 241, mean 5.438 (source digests `e85297ce…`
  vs `f36e7cd6…`).
- **Reviewed comparator outcomes are diagnostic `incomparable`.** O/G occ-1,
  O/O stability, G/G stability, and O/M occ-1 comparisons all return
  `gpu_effect.disposition: "incomparable"` with the finding "the GPU
  observations do not establish corresponding rendering inputs"; none credits
  `resolve-destination-pixels`. O/M occ-1 diagnostic pixels differ at
  1,923,689 / 1,930,176 pixels (mean absolute error 7.172, max 236), and the
  second M run differs at 1,923,753 pixels (mean 7.177, max 235). This
  diagnostic difference is not attributed by this experiment: scene inputs are
  unestablished, and the documented exclusive-M live mip/cube projection to
  base level (`_GfxInitializeTexture.md`) is a possible contributor to map
  aliasing that must not be confused with resolve-copy correctness.

**Disposition.** `resolve-destination-pixels` cannot be established for this
caller with the current canonical witness correspondence contract because its
`source.content_sha256` requires identical rendered 4x drawable content across
independent launches, while the sole reachable caller renders a continuously
animated menu map whose frames vary run-to-run even O/O at occurrences 1 and
60 (and there is no other reachable `_GfxResolve` caller or static frame in the
no-input session). Investigation `f0361c88-ba25-443a-9e07-b44ecaa6abb9` is
therefore deferred without credit; `bd6aa271` remains open for cross-mode GPU
content parity. The retained within-run exact source/destination equality in
O/G/M is recorded above as GPU resource-equality evidence, not settlement.
Next comparison requires either a deterministic live resolve frame/caller
reachable without input or an operator-approved correspondence criterion for
animated scene inputs; the destination selector and witnesses themselves are
operationally verified across all three modes.

### Window 19 current-artifact reviewed resolve-state refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the reviewed two-effect contract on
  reachable `_GfxResolve` invocation 2 was re-established at caller `0xed7926`
  (`CEU3GraphicalMap::RenderPostEffects(bool)`): O `dsh-trace-m8ia3r7j`
  (reused authentic O), G `dsh-trace-2qmjg0xz` (library `00235f76…`), M
  `dsh-trace-qi4x9vya` (artifact `77362b8c…`), selectors
  `registers:["rdi","rsi"]`,
  `memory:["texture=rsi:0:48","master=rdi:0:408:indirect"]`. M report
  `status:"initialized"`, `context_active:true`, `handoff_verified:true`,
  `events:64`, `ops_executed:13588`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `cad29a04-8eb4-4f6c-920c-f9f45208685c` (excluded `[]`), G/M
  `97a0b12a-5b89-49c9-af86-8b421d1303b0` (excluded `0x4..0x7`), O/M
  `2c5ad0e2-d5be-4acf-b807-258f003a0c53` (excluded `0x4..0x7`), all effects
  `["resolve-arguments","resolve-header-preservation"]`, findings `[]`.
- **Settlement:** investigation `fc27d1f7-08b0-4c93-9f0f-62fa79971eaa` full
  reviewed `ogm` for those two CPU effects. The reviewed integration contract
  does not cover `resolve-master-capability-and-source` (candidate-side effect
  in `35bcdf42…`) and the earlier GPU-content/destination-pixel deferrals
  (`bd6aa271`, `f0361c88`, `6ab04bdc`) remain open unchanged.
- **Invocation 1 refresh (same window, latest settlement):** invocation 1 at
  caller `0xed7926` was also re-established on current artifacts: O
  `dsh-trace-_49ab0kj` (reused authentic O), G `dsh-trace-abyrtsf2` (library
  `00235f76…`), M `dsh-trace-z26ywqf9` (artifact `77362b8c…`, `ops_executed:
  13558`, `events:64`, `status:"initialized"`), same selectors. Reviewed exact
  (contract `28499874…`): O/G `f7497868-6f67-474f-8eb8-e0d0d08c9989` (excluded
  `[]`), G/M `e131a8cc-d38c-4a0f-b5f4-a63a9c1753bf` and O/M
  `96aaf70e-cf7c-4f9c-afe2-0f73456a93c8` (both excluded `0x4..0x7`), effects
  `["resolve-arguments","resolve-header-preservation"]`, findings `[]`.
  Investigation `bf01c410-9ef0-4af5-a918-64a673472698` is the latest full
  reviewed `ogm` settlement; `fc27d1f7` remains retained inv2 evidence.

### Window 23 offline MSAA resolve parity note (2026-12-30)

- Offline retained replay previously showed MSAA functional parity only. Window
  23 established that legacy GL resolves UNORM8 samples via float32-normalized
  per-sample bytes, left-associative summation, `×0.25f` averaging and exact
  float×255 rounding, whereas Metal's hardware resolve uses integer-average
  rounding at half ties. `renderer/metal/backend.mm` now dispatches a general
  compute kernel for all `BGRA8Unorm` 4× MSAA targets (RGBA8 and alpha-absent
  RGB8); diagnostic probes dropped to 0 px and retained wmqm7sic op19/op20
  residual dropped 868→71 px, with the remaining water/terrain residual attributed
  to varying-interpolation precision (see `docs/knowledge/gfx/init/_GfxPresent.md`
  Window 23). This is offline diagnostic evidence only: `bd6aa271` still
  requires a live caps[10]/MSAA consumer O/G trace and destination-pixel
  correspondence before any capability byte or live adapter change.

### Window 24 matched-input retained resolve destination test (2026-12-30)

- Because fresh pinned-save original GL captures reached gameplay HUD/map but
  their full-frame scene inputs remained unmatched across independent runs (see
  `docs/knowledge/gfx/init/_GfxPresent.md` Window 24), the authorized fallback
  tested this unresolved GPU effect on the matched retained two-frame workload
  `evidence:dsh-capture-wmqm7sic/acquisition` (input SHA-256
  `8e4832a6…`), reusing the prior pre-fix controls `.build/resolve-{g1,m1}`.
- Fresh G replay `.build/w31-resolve-gl` (host `b8d3849d…`, observations
  `285:destination` and `613:destination`) produced texture-37 observations
  `4209d1e8…` and `bdb80e7e…`, byte-identical to `.build/resolve-g1`.
- Fresh current-M replay `.build/w31-resolve-metal2` (host `919a79e9…`,
  translation `.build/w22-wmq-translate/program.json`) produced observations
  `775a0d72…` and `f867ddcb…`. The pre-fix `.build/resolve-m1` observations
  (`62d6ca0a…`, `66ea80dd…`, host `109f1ecc…`) changed at 20,789 / 22,957 px
  (max 75 / 63, MAE 0.006241 / 0.006258, alpha 9 / 7).
- Diagnostic G↔M image comparison (BGRA8 vs RGBA8, both lower-left) remains
  non-exact: op285 **930,311 px, max 75, MAE 1.044546, alpha 0**; op613
  **928,643 px, max 68, MAE 1.038514, alpha 0**; prior pre-fix G↔M values were
  938,971 / 938,635 px, so the Window 23 resolve change improved 8,660 / 7,992
  px but the destination is still dominated by the upstream drawable/source
  residual (documented water/interpolation divergence). No new reviewed GPU
  effect or settlement is claimed: `resolve-destination-pixels` and `bd6aa271`
  still need a matched-source MSAA/caps[10] consumer or controlled drawable to
  isolate the resolve destination from source differences.
