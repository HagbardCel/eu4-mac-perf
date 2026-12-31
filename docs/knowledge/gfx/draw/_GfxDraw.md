# `_GfxDraw`

entry_rva: `0x00000000015ea789`
name: `_GfxDraw`
instruction_count: 106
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

Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::EnableVertexAttribArrays`, `_glDrawArrays`.
Indirect call instructions in the body: 2. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 106 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `indirect` at instruction `0x00000000015ea806`. Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::EnableVertexAttribArrays`, `_glDrawArrays`.
- `static-verified`: Requires the shader at master `+0x70`. A missing shader logs once and returns. Dirty uniform and vertex state are applied before the draw. The slot upload gates, retained uniform behavior and attribute layout are documented in the [first-draw ABI](../e0a-draw-abi.md).
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Phase 7 candidate evidence (2026-12-19)

The following observations apply to the unmerged Phase 7 candidate retained at
`5ef6735d`. The admitted acquisitions identify the observed artifacts.
Source-to-binary associations were unverified and several acquisitions used a
dirty worktree. The current integrated frontier is recorded in
[status](../../../status.md#migration-orientation).

The earlier unmerged candidate (not present in this worktree) replaced `_GfxDraw` (`0x15ea789`) in both live
libraries: `eu4_gl_live_draw` (`gl-live`, site `draw`) and
`eu4_metal_live_draw` (`metal-live`, prepared association
`e3b-consolidated-association`). The Metal replacement decodes the retained
master blend/depth/raster snapshots and viewport, gathers the program-required
attribute records, uniform slots and sampler/texture bindings from the
adapter's retained tables, and submits one native non-indexed draw. After a
successful submission it clears the two dirty bytes at `master+0x128` and
`master+0x170`.

Loading-screen invocation-1 observations (caller
`CEU3Graphics::ShowBasicLoadText(CString const&, bool, bool)`, return RVA
`0xed7ba9`) agree on draw mode `5`, count argument `0` with master fallback
`master+0x64`, first argument `0`, a non-null current shader, the two dirty
bytes, and preservation of every other captured master byte:

- O `dsh-trace-3zyp9_dl` (`gl`): observation SHA-256
  `064dbb43f6a90218a6d455e3682450c43881e7b98dd0f42d2c6e12875e75bca5`,
  request SHA-256
  `f5709ae85eefead48b5e48783f7d1950d7248c498dd4dc8cea326cbdbf44505`.
- G `dsh-trace-p0s_pi7a` (`gl-live`, replacement `eu4_gl_live_draw`):
  observation SHA-256
  `d894e84d5107126ebc66b6a316c8958f63283cd0f007af2cc3fe9ffe45bc2d88`,
  request SHA-256
  `d96cc39348ae38ef7be3981f5ff5e842ccf42eca094e495ec68c1b7a78600252`.
- M `dsh-trace-tbemufjp` (`metal-live`, replacement
  `eu4_metal_live_draw`, artifact `libeu4-metal-live.dylib` SHA-256
  `c49ade7a4c863bb6eebc4cca6e92226075077b69e39367bc2584bffdb7da5fe1`):
  observation SHA-256
  `30ec3f9c014a753e1ff1064feadb10e348638a0a863f3f48e7ee8e517de747be`,
  request SHA-256
  `dffbc3b4327f3e4545238905b8fe88570ffde16f2f6146b3c173768f7d9d5516`.

`eu4_live_compare` reports `exact` for O/G, G/M and O/M with no
`input_differences` (retained differentials
`.build/live-draw-og2/live-differential.json`,
`.build/live-draw-gm2/live-differential.json` and
`.build/live-draw-om2/live-differential.json`). Exclusive Metal capture
`dsh-metal-qp5vypj9` (prepared association SHA-256
`d3e347143812540e4436569faecc25859d86dbd443c34d6199d9ad5a8e4bef34`,
artifact SHA-256
`c49ade7a4c863bb6eebc4cca6e92226075077b69e39367bc2584bffdb7da5fe1`)
continued past `_GfxDraw` and stopped at the next engine boundary
`_GfxSetDepthStencilState` (`0x15ea261`, `engine_invariant_failure`) with an
active Metal context. The observed scope covers this loading-screen draw's
ABI inputs, master fallback and dirty-state transition, program/attribute and
uniform/sampler binding decode, and successful native submission. GPU
attachment equality for this live draw, later depth-stencil and rendering
paths, other `_GfxDraw` invocations and independent qualification remain
open.

## Current candidate round-4 evidence (2026-12-19)

The current worktree is candidate HEAD `9737633` plus uncommitted round-4
edits (worktree dirty; source-to-binary association unverified). The shared
engine seam `renderer/engine/gfx_draw.{hpp,cpp}` now admits the observed
loading draw's active uniform slot in `0..5` (default slot 1 preserves the
earlier fixture; slot 0 is admitted and named `UNIFORM0[0]`), up to 16 slot-0
vertex layout records, and a null engine target pointer resolved through the
adapter's default target. `Eu4LiveMetalAdapter` retains the shared ordinary
uniform bytes and exposes the linked Metal program for the active shader.
`eu4_metal_live_draw` decodes the master state, gathers program-required
attribute records, uniform slot and retained sampler/texture bindings, submits
one native non-indexed draw, and clears dirty bytes `master+0x128` and
`master+0x170` only after successful submission.

Loading-screen invocation 1 (caller `CEU3Graphics::ShowBasicLoadText(CString
const&, bool, bool)`, return RVA `0xedfcd1`) was acquired with matching
selectors (`handle=rdi:0:8`, `master=rdi:0:369`, registers
`rdi,rsi,rdx,rax`):

- O `dsh-trace-7mrgqt_j` (`gl`): observation SHA-256
  `a0b1189e7e146f36a6b2fe10ddf056be1f8b9c8ea65653f30222ab0061ac5cf2`,
  request SHA-256
  `de61912c720b4e0840c4ce724b740b3600d1a37f3f5aed59681ac50244a91fd4`.
- G `dsh-trace-dr2sdpxk` (`gl-live`, replacement `eu4_gl_live_draw`, artifact
  SHA-256
  `6184db4211cb66afec5fdaea21bd9d0be57212d2a46dcd6fd0e11c992778ab3b`):
  observation SHA-256
  `e5942a3035b543d6ba307940fc49be35432e213a1c994fe3aeb77c28e1e3d645`,
  request SHA-256
  `c959b2632f5df6012d753725ed5d68d021f2b0e5267c175754e14a75e757b2f5`.
- M `dsh-trace-na_zpj_l` (`metal-live`, replacement
  `eu4_metal_live_draw`, prepared association
  `e3b-consolidated-association` SHA-256
  `d3e347143812540e4436569faecc25859d86dbd443c34d6199d9ad5a8e4bef34`,
  artifact SHA-256
  `53e4df458ed690b6c5fabc0b97a67419cdfb797c7726cb026208a21123df241e`):
  observation SHA-256
  `983c754672a67309f1dd6410c6bcca271318eb09e360feb6955c87ac314c345c`,
  request SHA-256
  `8b1bdcf2e093b80aad6fb1c96520bf4ef34233a0c6ce5324a3319ac05f867f33`.

The observed draw has mode `5`, count argument `0` with master fallback
`master+0x64 = 4`, first argument `0`, a non-null shader and a null engine
target pointer (default back buffer, 1728×1117 viewport at `(0,0)`). The
active shader uniform slot is slot 0 (locations at shader
`+0x1c + 4*slot`): master slot `0` has `word_count=4` and a non-null CB header,
while slot 1 is empty (`+0xd8=0`, `+0xe0=0`). The linked program requires
three attributes (`in_POSITION` location 0, 3 components; `in_TEXCOORD0`
location 1, 2 components; `in_PDX_COLOR` location 2, 4 components), one
`UNIFORM0` constant array of 4 vec4s, and one sampler `tex0` at unit 0. The
master's slot-0 vertex buffer is bound with offset `0` and stride `24`.
Master blend state is disabled with color mask all ones, alpha test disabled;
depth test and depth write are enabled with `depth_func=0x203`; stencil test
is disabled; raster state has cull mode `GL_BACK (0x405)`, fill polygon mode
`0x1b02`, front face `GL_CW (0x900)`, cull enabled and scissor disabled.
Entry dirty bytes `master+0x128` and `master+0x170` are both 1 and both are 0
on exit; every other captured master byte is preserved.

`eu4_live_compare` reports `exact` with no findings for O/G (retained
`.build/compare-draw-og2/live-differential.json`), O/M
(`.build/compare-draw-om/live-differential.json`) and G/M
(`.build/compare-draw-gm/live-differential.json`). Exclusive Metal capture
`dsh-metal-w1yfnyzk` (`metal-live`, prepared association as above, artifact
SHA-256 `53e4df458ed690b6c5fabc0b97a67419cdfb797c7726cb026208a21123df241e`)
continued past the replaced `_GfxDraw` with an active Metal context
(`context_active=true`, `ops_executed=2`, init/handoff succeeded) and stopped at
the next engine boundary `_GfxSetDepthStencilState` (`0x15ea261`,
`engine_invariant_failure`, caller RVA `0x149d061`: "unsupported state or
wireframe active"). The capture's scientific status is `incomplete` because
that expected terminal unsupported boundary was reached; this is a migration
reach record, not qualification. Covered scope is this loading draw's ABI
inputs, state decode, program/attribute/uniform/sampler binding decode, master
dirty-byte transition and one native submission. Refusals/limits: offscreen
render targets, scissor-enabled state, partial slot uploads, unsupported
layout modes (nonzero slot/divisor/integer/duplicate locations), program
constant blocks, multiple samplers, unbound/non-sampleable textures and clean
draws without matching retained uniforms stop at the boundary. GPU attachment
equality for this live draw, subsequent depth-stencil/rendering paths, other
invocations and independent qualification remain open.

## Round-12 offscreen target support and capture advance (2026-12-20)

- **M offscreen draw path:** `wrapper_draw` no longer stops on offscreen
  targets. When the engine target is null it resolves the adapter default
  target; otherwise it validates the 0x44-byte header, resolves the
  registered nondefault target through
  `eu4_live_metal_render_target_index`, and requires
  `header+0x0c == target_index + 1` before submitting the draw with that
  canonical target. The shared Metal backend already carries target formats,
  attachments, viewport and scissor through `execute_draw`.
- **Capture evidence:** After the offscreen clear capability, M capture
  `dsh-metal-wfq4jmx7/metal-live` (artifact `5190bb37...`) advanced from
  4,681 to 4,684 ops, executing the offscreen-target draw and stopping at
  `_GfxClearTexture` (`0x15ec836`, caller `0x15ec827`) with boundary
  "renderbuffer/framebuffer clear is outside the admitted texture path".
  The presented image remained `c668b054...` and zero GL traps/prohibited GL
  were recorded.
- **Scope and limits:** The O/G `_GfxDraw` comparator contract remains exact
  from the loading/Sprite/RenderToScreen invocations (`dsh-trace-n5dd7sgi`
  inv 1..12; O/G inv 4 and inv 8; G `eu4_gl_live_draw` is target-agnostic),
  but this offscreen draw was not separately O/G traced: its evidence is M
  continuation reach plus the shared target-aware backend and host/draw-unit
  controls. Do not treat this as qualification or as proof of offscreen
  target sampling/content equality.

Both `eu4-live-host` architectures pass (253 arm64 / 257 x86_64 checks), both
`eu4-direct-workload --engine-draw-unit` architectures pass the updated
multi-layout, default-target and slot-0 tests, and focused trace contract tests
pass (12 tests). The full `tests.test_trace` suite retains its pre-existing
environmental failures (`the retained research destination is temporary
storage`: 88 tests, 27 failures, 52 errors, 9 skipped).

## Historical Sprite draw

The M5 original observation `sprite-gl-ref-09` reached the loading-screen
Sprite at caller return RVA `0x14f6c1b` in `CSpriteType::RenderInternal`.
It submitted a four-vertex triangle strip with an 80-byte buffer, 20-byte
stride, position at offset 0 and UV at offset 12. It used a 112-byte constant
block, a 1235×175 RGBA8 texture, linear filtering, clamp-to-edge and the
source-alpha/one-minus-source-alpha blend factors. The shader consumed the
first six vec4 constants. Retain the actual interface of the selected stage
pair when comparing other Sprite draws.

The historical Metal execution `metal-live-final-02` reached and
GPU-completed the draw. Separate replay seeded from the authentic pre-draw
attachment matched all 1,930,176 post-draw pixels and changed 157,254 pixels
from the seed. The live pre-draw background differed because its producer
had not been reconstructed. Compare pre-draw and post-draw attachments to
distinguish a producer discrepancy from a Sprite discrepancy. Use preserved
candidate-produced contents when claiming live composition. See
`23e8b99c:analysis/m5/qualification-report.md` and the
[retained renderer controls](../../renderer/README.md).

## Selected OpenGL submission evidence

- On the pinned x86-64 original, RVA `0x15ea944` tail-jumps to the
  `glDrawArrays` stub at RVA `0x18c2600`. The stub uses Darwin's lazy slot at
  unslid VA `0x101c4e840`. Static argument preparation loads mode from
  `master+0x08`, preserves entry `edx` as first, and chooses positive entry
  `esi` or `master+0x64` for count.
- The retained capture dylib registers an interposer for that import. The
  injected x86-64 fixture observes one invocation and one complete draw's
  worth of samples. This tests the dispatch form and forwarding in the fixture.
- Submission and target continuity in the original incomplete capture remain
  unverified. Its lossless pre/post images differ at all 482,112 pixels after
  normalization. [Capture evidence and investigation](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r3-capture-preparation.md#offline-submission-investigation)
- Two subsequent original runs observed exactly one `(5, 0, 4)` submission
  with matching contexts and recorded target fields. The selected entry
  check returned `GL_INVALID_ENUM` in both runs. The qualifying continuity
  witness remains incomplete, including after correction of two invalid
  resolve-observer queries. [Original run identities and limits](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r3-capture-preparation.md#authoritative-capture-with-submission-diagnostics)
- The maintained redevelopment implementation interposes one `glDrawArrays`
  import through Darwin's `__DATA,__interpose` section, forwards the real call
  exactly once and preserves the GL state it observes. An injected x86-64
  synthetic fixture establishes that dispatch and forwarding form.
- `development` (2026-12-03): the maintained recorder observed one authentic
  transaction from the pinned x86-64 original under Rosetta (macOS build
  `26A434`). The selected caller was `0xed7ba9`, the arguments `(5, 0, 4)`,
  and the attachment was a single 864×558 RGBA8 texture (object 447, level 0,
  no depth or stencil) in the same legacy CGL context before and after. The
  witness records exactly one submission, `main_image_matched`, a nonzero
  image base and continuity established. Vertex shader `daa5cc91…`, fragment
  shader `4b218162…` and the pre-draw attachment `e139eeac…` are byte-identical
  to the retained historical offscreen case; the sampled texture
  (`106b8cd4…`) differs, as its contents are process- and time-dependent.
  Replaying the acquired workload through the existing OpenGL host reproduced
  the authentic post-draw image exactly (0/482,112 pixels, alpha included),
  and the trusted observer's post-draw image was byte-identical. The direct
  launch remains retained development evidence with unverified display
  isolation. [Status](../../../status.md)
- `qualified` (2026-12-03): a second acquisition used the prepared BetterDisplay
  background procedure on the existing `EU4 Test` display with the explicit
  focus guard, inherited launch lease and continuous placement/activation
  monitoring. The run completed in 19.89 s with no observed activation, clean
  termination and unchanged settings. Its canonical workload `4ca5a49d…`,
  seed `e139eeac…` and authentic reference `c1ea2b48…` were admitted as
  `original-eu4`; replay is exact at 0/482,112 pixels including alpha. This is
  the independently qualified `offscreen-isolated-capture` case. The acquired
  vertex/fragment shaders and seed are identical to the historical offscreen
  case; sampled texture contents remain dynamic. [Evidence](../../../evidence.md#offscreen-isolated-capture-authentic-eu4-betterdisplay)
- The independently qualified original transaction at caller `0xed7ba9`
  uses one nonindexed `glDrawArrays(5, 0, 4)` on a single 864×558 RGBA8
  texture attachment. The immutable candidate matched required linked
  program state, inputs, target continuity and all post-draw color bytes.
  A paired omission matched restoration, submitted zero draws and differed
  at every attachment pixel. [Verified scope, original seal and receipts](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r3-capture-preparation.md#authenticated-selected-draw-qualification)

## Sprite draw completion (2026-12-20)

- After the direct `_GfxSetBlendState` call at caller `0x14f6bb4` was
  completed, the next M boundary was the direct Sprite `_GfxDraw` invocation
  (caller `0x14f6c1b`). O/G/M traces at inv 4 are `exact`
  (`.build/r10-draw-sprite-{og4,om4,gm4}`): O `dsh-trace-n5dd7sgi` (inv 1..12,
  first Sprite inv 4), G `dsh-trace-xvtf3bu0` (inv 4), M `dsh-trace-ikctm10a`
  (inv 1..4).
- M had refused the dirty draw because the adapter's single retained-uniform
  record belonged to a previous program; original GL uploads the active
  constant buffer to the current program on a dirty draw regardless of prior
  retained values. M now prepares dirty draws against a fresh record and
  commits the real adapter record after submission.
- The next admission rejected the original engine's 7-vec4 uniform upload
  because the translated Sprite program's active interface consumes 6 vec4s.
  `renderer/metal/backend.mm` now admits a captured uniform element count at
  least the active prefix and packs only that prefix, matching the original's
  extra trailing upload elements being unread. M capture
  `evidence:dsh-metal-dpjq6exp/metal-live` advanced past the draw.
- **Projected texture binding:** the follow-on `_GfxSetTextures` projected
  base-level binding at caller `0xedfcc5` was completed O/G/M `exact` (see
  [`_GfxSetTextures.md`](../textures/_GfxSetTextures.md#projected-base-level-texture-binding-completion-2026-12-20)).
- **Font draw completion:** the next M boundary was the font `_GfxDraw` at
  caller `0x1472daf` (`RenderToScreen`). O/G comparisons at inv 8 are `exact`:
  draw O `dsh-trace-n5dd7sgi` ↔ G `dsh-trace-msax3hmv`
  (`.build/font-draw-og-inv8`), and the paired `_GfxSetTextures`
  O `dsh-trace-bf_otwg4` ↔ G `dsh-trace-mezhv79c`
  (`.build/font-set-tex-og-inv8`). (The separate inv 10 comparisons
  `font-draw-og-inv10`/`inv10b` differed in glyph vertex count — `378`, `210`,
  `180`, each a multiple of 6 — because EU4 selects a random loading-screen tip
  string per launch, not due to a renderer divergence.) The bound font sampler has anisotropy 4,
  `GL_LINEAR` magnification, `GL_NEAREST` base minification, single-level
  texture, and mip-combined min filter `GL_NEAREST_MIPMAP_NEAREST`; GL does not
  apply anisotropic filtering with nearest minification. M now propagates
  `texture_mip_levels` from `_GfxSetTextures` into the Metal texture binding and
  selects the mip-combined min filter only for multi-level textures (base min
  filter otherwise), clamps anisotropy to 1 when minification is not linear
  Metal filtering, and refuses linear-min/non-linear-mag anisotropy. M capture
  `evidence:dsh-metal-0_kru5zl/metal-live` (artifact SHA-256 `054ad3c6...`)
  advanced from 19 to 104 operations with the presented image SHA-256
  `c668b054...`, no GL traps, and no prohibited GL calls.
- **Later frontiers in this worktree:** the 104-op capture stopped at
  `_GfxLinkShader` invocation 101, now O/G/M `exact`
  (see [`_GfxLinkShader.md`](../shaders/_GfxLinkShader.md#round-11-active-sampler-live-translation-2026-12-20)).
  After fixing active sampler unit ownership, capture
  `evidence:dsh-metal-zbew1rt4/metal-live` (artifact SHA-256 `41569d78...`)
  advanced to 710 operations and stopped at `_GfxUpdateIndexBuffer` (caller
  `0x11a2a9f`), now O/G/M `exact` (see
  [`_GfxUpdateIndexBuffer.md`](../buffers/_GfxUpdateIndexBuffer.md#completion-2026-12-20)).
  After implementing it, capture `evidence:dsh-metal-kojger9w/metal-live`
  (artifact SHA-256 `60770496...`) advanced to 744 operations and stopped at
  `_GfxDestroyShader` (`0x15ebb1c`, caller `0x1511e7d`,
  `expected_unsupported_engine_boundary`). Establish O/G trace and comparison
  for `_GfxDestroyShader` before implementing M.

## Round-13 continuation frontier (2026-12-21)

- The shared draw seam (`wrapper_draw_common`) was extended past terrain
  `_GfxDrawIndexed` (O/G/M `exact`, see
  [`_GfxDrawIndexed.md`](_GfxDrawIndexed.md#round-13-ogm-capability-completion-2026-12-21))
  to all active uniform slots, all four vertex streams, up to 16 samplers, and
  per-program retained uniforms. Capture `evidence:dsh-metal-w9ccsbp5/metal-live`
  (artifact `d1aef159...`) then advanced to 13,301 operations (0 GL traps,
  presented image `c668b054...`) and stopped at non-indexed `_GfxDraw`
  (`0x15ea789`), caller `0x150d8bb` in
  `CWrapWorldShadowMap::EndShadowScreenBlur(CGraphics&, bool)`, after three
  `_GfxSetRenderTarget` calls (target indices 1/2/3: 2048×2048 and
  1728×1117 targets). Boundary reason: "the derived program does not
  reconcile the orientation of the render-target texture bound on unit 0"
  from `check_program_workload` (`renderer/metal/backend.mm`): the derived
  program's `flip_v` is false while the unit-0 texture is render-target-backed.
  `_GfxLinkShader` live translation still supplies a zero-filled `flip_v`
  orientation mask; establishing target-backed sampling orientation O/G/M
  remains the next frontier and is not yet claimed.

## Round-14 target-backed orientation continuation (2026-12-21)

- **Clean-HEAD capture:** DSH checkpoint `1887391` (worktree clean) captured
  exclusive-M `evidence:dsh-metal-nswnx4_v/metal-live` with artifact
  `d1aef159ee54061ee2758cf4a53d1150d196516df641d07b8cd55bfc6ad03fc9`,
  `ops_executed=13301`, 0 GL traps, presented image `c668b054...`, same
  orientation boundary at caller `0x150d8bb`. This is a reach capture, not
  qualification.
- **O/G authorization attempt:** `eu4_trace` O `_GfxDraw` with
  `caller_rva=0x150d8bb` (`evidence:dsh-trace-9bc9flyb`) stopped incomplete
  at `breakpoint_hit_count=50`, `caller_match_count=0` under the 120 s session
  cap before the caller was reached. G was not retried because the same
  global-hit ordering/cap applies. The shadow-blur invocation's O/G exact
  comparison is therefore withheld; the M orientation advance below is marked
  **experimental reach** under the concrete question of whether the existing
  translator can reconcile target-backed sampling, with O/G for the invariant
  draw seam already established on loading/Sprite/font invocations and the
  terrain DrawIndexed invocation.
- **M orientation variant:** `Eu4LiveMetalAdapter` now retains the engine
  attribute records (`eu4_live_metal_shader_set_attributes`) and exposes
  `eu4_live_metal_shader_oriented_program`, which translates the retained
  original GLSL stages with a requested flip-V unit mask, admits the variant
  through `metal_incremental_create_program`, and caches it per shader/record.
  `eu4_live_metal_texture_is_target_backed` identifies live render-target
  texture storage. `wrapper_draw_common` computes the target-backed unit mask
  from the bound program samplers and texture bindings and selects the
  oriented variant before the canonical draw prepare; backend admission still
  enforces `program->samplers[unit].flip_v == target_backed`.
- **Sampler-parameter orientation:** live translation previously refused
  `sampler2D` function parameters when any flip mask was active. The bounded
  rewrite from `tools/shader_translate.py` (provenance propagation through
  function signatures, nested calls, and an extra bool orientation parameter,
  refusing unprovable provenance) was ported to
  `renderer/metal/shader_translate.mm`. `validation/live_host.mm` adds
  positive controls for flip-V variant reuse/refusal and sampler-parameter
  translation, plus render-target backing lookup; arm64 `eu4-live-host`
  312/0 and x86_64 316/0 checks pass.
- **Continuation evidence:** experimental capture
  `evidence:dsh-metal-_275w553/metal-live` (artifact `80bb132b...`) executed
  the shadow-blur orientation draw and advanced 13,301 → 13,304 operations,
  then stopped at terrain `_GfxDrawIndexed` caller `0x10d4e50` because the
  translator refused sampler-parameter orientation. After the translator
  port, capture `evidence:dsh-metal-bfdybiqa/metal-live` (artifact
  `5553d1f274b7cd63b3a4049289770855f91c1b3004c2b7cd287571a3826d3346`,
  0 GL traps/prohibited GL, presented image `c668b054...`) advanced
  13,304 → **13,544 operations**. Final build capture
  `evidence:dsh-metal-1gzcv3rk/metal-live` (artifact `ca658fe1...`) reproduces
  the same 13,544-op boundary, 0 traps, and presented image, stopping at
  non-indexed `_GfxDraw` caller `0x10d52fc` in
  `CPdxMapTerrainLayer::DrawWater`: "anisotropic linear minification requires
  linear Metal magnification". O/G/M exactness for the
  shadow-blur, terrain-replay, and water draws plus pixel equality beyond the
  retained presented image remain open.

## Round-15 anisotropy resolution and continuation (2026-12-21)

- macOS OpenGL CGL and Metal probes both showed anisotropic filtering applies
  under linear minification independently of magnification filter (anisotropic
  1/4/16 strip sums `32768/16384/4096` for both nearest and linear mag) and is
  disabled by nearest minification. `renderer/metal/backend.mm` now clamps
  anisotropy only for non-linear minification instead of refusing
  linear-min/nearest-mag; direct-workload controls cover positive linear-min
  nearest-mag, nearest-min clamp, and >16 refusal.
- Capture `evidence:dsh-metal-wg6_bfpo/metal-live` (artifact `2a4e7951...`)
  advanced past the water draw from 13,544 → 13,558 operations and stopped at
  `_GfxResolve` caller `0xed7926`. After the O/G/M resolve work recorded in
  `_GfxResolve.md`, capture `evidence:dsh-metal-b1h6cvg2/metal-live` (artifact
  `ef15c97e...`) executed 897,948 operations without a boundary before the
  capture deadline; no O/G exactness is claimed for the water/shadow draws.

## Round-16 shadow-blur O/G/M caller-gated exactness (2026-12-21)

- With the T1 direct `E8` callsite gate, `_GfxDraw` (`0x15ea789`) at
  `CWrapWorldShadowMap::EndShadowScreenBlur` caller `0x150d8bb` was captured on
  invocation 1 with `caller_match_count=1` for O `dsh-trace-o7brljpd`, G
  `dsh-trace-k9w6oomn` (artifact `eeef0dd...`, `build_current: true`) and M
  `dsh-trace-m0nkzukg` (artifact `4b9119...`, `build_current: true`, 13,300
  ops, `status: initialized`) using `handle=rdi:0:8`,
  `master=rdi:0:369:indirect`, registers `rdi,rsi,rdx`.
- Reviewed comparisons O/G `b1bfca4e-cd3a-4e93-bf98-34823e90ca37`, O/M
  `18eb114b-8ca7-4798-af5f-f89a269c18cc` and G/M
  `025685ac-7893-4502-bd60-f66d96c63663` are all `exact` for `draw-cpu-state`,
  with no findings or excluded offsets. This closes the shadow-blur CPU draw
  seam gap and confirms the M target-backed orientation draw uses the same
  inputs/master transition as O and G. Water `_GfxDraw` (`0x15ea789`) at
  `CPdxMapTerrainLayer::DrawWater` caller `0x10d52fc` was likewise captured on
  invocation 1 with `caller_match_count=1`: O `dsh-trace-jonzkncb`, G
  `dsh-trace-__xgkjbz` (artifact `eeef0dd...`, `build_current: true`) and M
  `dsh-trace-m_2opd63` (artifact `4b9119...`, `build_current: true`, 13,302
  ops, `status: initialized`) with the same `handle`/`master` selectors.
  Reviewed comparisons O/G `dd554660-c232-49de-bb8a-a6f3f77b10a5`, O/M
  `ef2457c3-85ee-4b99-b5c7-edbdf5017282` and G/M
  `ddaf92d0-85bd-4bf6-824e-f635e6516355` are all `exact` for `draw-cpu-state`.
- The font `_GfxDraw` (`0x15ea789`) at `CBitmapFont::RenderToScreen`
  caller `0x1472daf` was also captured on invocation 1 with
  `caller_match_count=1`: O `dsh-trace-4f2fyd2m`, G `dsh-trace-3ho_wi4u`
  (artifact `eeef0dd...`, `build_current: true`) and M `dsh-trace-tnsb2jxy`
  (artifact `4b9119...`, `build_current: true`, 16 ops, `status: initialized`)
  with the same `handle`/`master` selectors. Reviewed comparisons O/G
  `8153f333-8529-4030-86a2-f9f9fdc1dc9b`, O/M
  `2334648c-91d8-48b7-b13e-086101c6527d` and G/M
  `edb2fce3-34e7-4047-9ed5-3cd5b46d5588` are all `exact` for `draw-cpu-state`.
  Later-frame attachment equality, GPU pixel output for these draws, and
  main-menu pixel equality remain open.
- The UI cornered-tile `_GfxDraw` (`0x15ea789`) at
  `CCorneredTileSpriteType::Render` caller `0x1486ad9` was captured on
  invocation 1 with `caller_match_count=1`: O `dsh-trace-ew37927g`, G
  `dsh-trace-lrziol2z` (artifact `eeef0dd...`, `build_current: true`) and M
  `dsh-trace-qwm4cp7m` (artifact `4b9119...`, `build_current: true`, 13,561
  ops, `status: initialized`). Reviewed comparisons O/G
  `55cbe3d2-9cea-45b5-bf92-d13b49e8c1f7`, O/M
  `cadb0ce2-c131-4027-b8dd-a69aa0d13492` and G/M
  `cc6557d7-6844-446d-9e89-2a2bbd5a44fd` are all `exact` for `draw-cpu-state`.
  First cornered-tile draw occurs later than the first font draw (M reached it
  after 13,561 ops); this caller's CPU state is exact, and the Credits/Options
  vertical inversion was subsequently traced to the target-backed CTextSprite
  label path described below rather than this draw.
- The UI sprite `_GfxDraw` (`0x15ea789`) at `CSpriteType::RenderInternal`
  caller `0x14f6c1b` was captured on invocation 1 with
  `caller_match_count=1`: O `dsh-trace-k8r007dd`, G `dsh-trace-23lwg2ja`
  (artifact `eeef0dd...`, `build_current: true`) and M `dsh-trace-9lyxrack`
  (artifact `4b9119...`, `build_current: true`, 8 ops, `status: initialized`).
  Reviewed comparisons O/G `da1bcb02-67b0-496b-ab4b-41830fc95558`, O/M
  `dcd5dc0b-8986-4f3f-a2bc-2ab291d67a64` and G/M
  `35a51051-4b16-48b3-8e2a-0a4a88ed9be0` are all `exact` for `draw-cpu-state`.
  This early sprite caller is distinct from both the font and cornered-tile UI
  callers; later-menu orientation and pixel effects remain open.
- Nondeterminism limit (Round 16): the first `_GfxDraw` at
  `CBitmapFont::RenderToScreen` caller `0x1470f20` varies between authentic
  runs. O runs returned `rsi` (vertex count) 630 (`dsh-trace-nejv6io0`) and
  510 (`dsh-trace-tj52u8cv`); the G run returned 300
  (`dsh-trace-vewrknl1`). Reviewed O/G comparison
  `f70a78a8-0191-4f2e-93f8-25b521fb3c4c` is `divergent` with
  `count_arg differs (630 vs 300)` and `effective_count differs (630 vs 300)`,
  consistent with run-to-run variation in this loading-screen font batch
  rather than a settled renderer defect. Invocation 1 at this caller is
  therefore not a deterministic comparison point. Invocation 2 returned a
  stable vertex count 114 in two authentic O runs (`dsh-trace-dfriw9l8`,
  `dsh-trace-46ims45t`), G (`dsh-trace-7eite0wt`, `caller_match_count=2`) and
  M (`dsh-trace-x_qvemw4`, artifact `4b9119...`, 39 ops,
  `caller_match_count=2`, `status: initialized`). Reviewed comparisons at
  invocation 2 O/G `ae928479-dc36-4922-8323-918dc8b419bd` (superseding divergent
  invocation-1 `f70a78a8-0191-4f2e-93f8-25b521fb3c4c`), G/M
  `e2d44d7b-4428-4f24-a781-f160d5ec981f` and O/M
  `4254ac0b-eae7-4e5f-9000-1356a532f60b` are all `exact` for `draw-cpu-state`.
  Harness note: while an investigation is active, comparing traces whose scope
  does not match it makes `science.observe` return `undefined`, so the tool
  surfaces "value is not lossless JSON" even though the comparator ran; using
  matching scope and explicit invocation fields records the comparison.
- The map-sky `_GfxDraw` (`0x15ea789`) at `CPdxMapSkyLayer::DrawSky` caller
  `0x10d25c3` was captured on invocation 1 with `caller_match_count=1` after
  adding `caller_rva: 0x10d25c3` (without the filter the first `_GfxDraw` hit is
  `CEU3Graphics::ShowBasicLoadText`, `dsh-trace-2f03c8ya`). O is
  `dsh-trace-gz5_xl1e` and the current M trace is `dsh-trace-y44nx678`
  (artifact
  `ead8d39493178ff5a54299cde4727ba9aa2a52dc942fd2c810521a883f5475d4`,
  `build_current: true`, 13,553 ops, `caller_match_count=1`,
  `status: initialized`). After the G vertex-binding edit, the current G trace
  is `dsh-trace-bitkbe2e` (artifact
  `b1d862204a33b9afd161d45ddae6086ab77270236e75e80ee750a6114b6b4d58`,
  `build_current: true`, observation `06cb3857…d2981`, request
  `b89140ab…dcef9`); `dsh-trace-5i35fl0n` (artifact `eeef0dd...`) and
  `dsh-trace-sb10db0q` (artifact `fabc669...`) are superseded by rebuilt
  libraries. Replayed reviewed comparisons at revision
  `5ae2b3079ef4b1ceac9a951dbfe0f8dcaa753db4` are O/G
  `aa0dbe45-3841-417b-b4ce-36c7c99a2d30` (`.build/og-mapsky-10d25c3`), G/M
  `1ac11ba1-ad59-4a85-ac2f-9581381fcf2c` (`.build/gm-mapsky-10d25c3-metal`)
  and O/M `55ba0d91-a03a-4ede-9db7-5c434fca2668`
  (`.build/om-mapsky-10d25c3-metal`), all `exact` for `draw-cpu-state` with no
  findings or excluded offsets. The sky draw reaches the map background path
  after loading; later map/UI orientation and pixel output remain open.

### Target-backed CTextSprite menu labels and orientation rewrite (2026-12-22)

- **Path and pre-fix defect:** the Credits/Options labels are target-backed
  `CTextSprite` draws at `_GfxDraw` caller `0x15048ba`
  (`CTextSprite::RenderToContext` calls `CPrimitivesContainer::Render` at
  `0x1015048b5`, which tail-jumps to `_GfxDraw` at `0x1014d2cad`; there is no
  direct `E8` call to `_GfxDraw` at this caller). Pre-fix diagnostic M capture
  `evidence:dsh-metal-ikxrntcv` (library `d311dbf...`, exploratory probe)
  recorded producer draws at callers `0x146f6a1`/`0x1470479` writing targets
  45/46 for `CBitmapFont::RenderToTexture` (program 2, viewport 168×63, matrix
  `xscale=0.0119047621`, `yscale=-0.0317460336`, translation `(-1,+1)`), and
  consumer draws at caller `0x15048ba` sampling target-backed `t648`/`t649`
  with a target-backed sampler (`tb=1`) and `flip_v` set (`p=150`, `f=1`,
  viewport 1728×1117). The translated MSL for program 43
  (`detail-prog43-frag.metal`) sampled `tex0.sample(tex0Smplr,
  v.vTexCoord)` without applying the orientation helper, so the target
  contents were vertically inverted in the menu.
- **Root cause and fix:** `renderer/metal/shader_translate.mm`
  `rewrite_sampler_orientation` only matched function headers whose `{` was on
  the same line as `)`; Allman-style functions such as program 43's
  `glsl_main` were skipped even though `flip_v` metadata was set. The regex
  now uses `\)\s*([;{])`, matching the offline Python translator. Standalone
  re-translation of program 43 (`.build/r17-menu/diag-prog43-fixed.metal`)
  emits the `eu4_target_uv` helper (`float2(uv.x, 1.0 - uv.y)`) and
  `tex0.sample(tex0Smplr, eu4_target_uv(param))`. `validation/live_host.mm`
  now includes an Allman-style fragment variant and requires the flipped MSL
  to contain `eu4_target_uv` while the linked MSL does not (arm64 329 checks,
  x86_64 333 checks, 0 failures).
- **Clean post-fix pixel evidence:** clean candidate capture
  `evidence:dsh-metal-1lp4u2fl/metal-live` (library SHA-256
  `ead8d39493178ff5a54299cde4727ba9aa2a52dc942fd2c810521a883f5475d4`,
  `build_current: true`, head `065d951`, operational ok/terminated/settled,
  884,882 ops, stopped by the 120 s deadline) retained
  `checkpoint-present-later.bgra` SHA-256
  `7f3df071e04d67c3f43cabf122dea04c2910773e846b7e26c637bfbb87640e59`;
  its first frame `checkpoint-present.bgra` remains SHA-256
  `c668b054e87ea92eea7de6161adc7eeeeef07ea19bfcbde0ef02f069ba77fe14`.
  Against the authentic original menu frame
  `evidence:dsh-capture-v2sve592/acquisition/frame-0-pre.bgra` (upright
  conversion), Credits and Options now render upright. Label-region MAE
  versus O dropped from 25.99 / 23.05 on the pre-fix M frame
  (`.build/r17-menu/M2.bgra`) to 8.94 / 7.80 on the clean post-fix frame
  (whole button crop MAE 13.83 → 4.83). Residual glyph rasterization/color and
  background-map camera differences remain, so no exact main-menu pixel claim
  is made.
- **Trace-acquisition blocker for caller `0x15048ba`:** the trace tool's fast
  `caller_rva` gate (`_direct_callsite`) requires a direct `E8` call to
  `_GfxDraw` from `caller_rva-5`; this caller reaches `_GfxDraw` by tail-jump,
  so the fallback scans every `_GfxDraw` entry. The O attempt
  `dsh-trace-7n83ekzz` (caller_rva `0x15048ba`, 120 s) recorded 61 breakpoint
  hits and 0 caller matches; it never reached the menu draw. Global invocation
  skip is also infeasible: a temporary diagnostic counter (library
  `2bc5176...`, removed and rebuilt to `ead8d394...`) recorded first
  menu-label caller at non-indexed `_GfxDraw` draw index 2042
  (diagnostic counter after completed presents `=161`, ordinal 162; 2 label
  draws per menu frame; the retained ordinal-302 frame drew its labels at
  indices 8482/8483 before its present), and the `invocation=8528` control
  `dsh-trace-oagj4qza` reached only 103 breakpoint hits in 120 s
  (`incomplete`). No O/G/M
  `draw-cpu-state` comparison for caller `0x15048ba` is therefore currently
  obtainable within the 120 s trace budget; active investigation
  `58a2d9e9-dfc5-4d07-bd52-7f4fe10f3444` was deferred with this acquisition
  limit recorded; its direct-call dependencies (producer, texture binding,
  blend-state and vertex binding) are settled and were replayed on current G
  artifact `b1d86220…b6b4d58`.
- **Direct callsite fallback for the label path (2026-12-22):** the caller
  reaches `_GfxDraw` by tail-jump, but `CTextSprite::RenderToContext` directly
  `E8`-calls `CPrimitivesContainer::Render` at `0x1015048b5` (return caller
  `0x15048ba`). Authentic O trace `dsh-trace-caha114t` (`gl`, entry
  `0x14d2c44`, caller `0x15048ba`, invocation 1, count 1, selectors
  `container=rdi:0:48`, `handle=rsi:0:8`, `master=rsi:0:369:indirect`,
  registers `rdi,rsi,rdx,rcx,r8,r9,rax`; observation
  `c97e0ce1080527db59195ce1884e80e1be4061fcce25cc281e951f43f90e8110`)
  hit immediately (`breakpoint_hit_count: 1`, `caller_match_count: 1`,
  `operational.ok: true`, status `observed`). Container bytes at entry:
  `04000000000000001400000000000000509eb7130060000000000000000000000400000000000000000000000000803f`
  (count 4, index pointer at +0x18 null -> non-indexed `_GfxDraw` path,
  primitive type 4 at +0x20), with handle pointer at entry and master region
  captured entry/exit before/after the inner `_GfxSetVertexBuffers`,
  `_GfxSetPrimitiveType`, and `_GfxDraw` calls. `CPrimitivesContainer::Render`
  is a retained original CPU function (not replaced in G/M), so live G/M
  entry observations are unavailable without changing retention; this O trace
  documents reachability and inputs but does not close the missing
  `draw-cpu-state` comparison at `_GfxDraw` caller `0x15048ba`.
- **Producer O/G/M exactness (settled dependency `31bcaf36-2112-46cc-8e85-a4f25e29bab5`):**
  the direct-`E8` `CBitmapFont::RenderToTexture` producer caller
  `0x146f6a1` (`call 0x1015ea789` at `0x10146f69c`) was traced through the
  fast callsite gate. Invocation correspondence: 1 = 629×286 earlier
  render-to-texture, 2–3 = 179×37, 4 = 231×63, 5 = 179×37, 6 = first 168×63
  target-45 Credits label producer, 7 = second 168×63 target-46 Options
  producer. Invocation 6 traces are O `dsh-trace-lzrlsj9y`
  (caller `0x146f6a1`, invocations 4–7 captured/selected 6, `rsi=54`),
  current G `dsh-trace-cqpwnyhy` (invocation 6, site `draw`, artifact
  `b1d86220…b6b4d58`, `build_current: true`, observation `6f9ad434…e5bb`,
  request `f467f7ad…cdc2`; replayed after the vertex-binding G edit) and
  current M `dsh-trace-yf6e5s03` (`caller_match_count=6`, artifact
  `ead8d394...`, `build_current: true`, ops 4,708, status initialized;
  superseded old G `dsh-trace-fdk5hz8a`, artifact `eeef0dd...`). Replayed
  reviewed comparisons at revision `5ae2b3079ef4b1ceac9a951dbfe0f8dcaa753db4`:
  O/G `be26bda3-4fd3-4ed0-b668-a785f13e64a8`
  (`.build/og-producer-146f6a1-inv6`), G/M
  `54d57f4e-6aec-4214-9ba3-4e2a16e9ffdb` (`.build/gm-producer-146f6a1-inv6`)
  and O/M `23105c04-e62b-4160-bf88-61d3ebbb7590`
  (`.build/om-producer-146f6a1-inv6`), all `exact` for `draw-cpu-state` with
  no findings/exclusions/input_differences; this refreshes settled dependency
  `31bcaf36-2112-46cc-8e85-a4f25e29bab5` for the consumer investigation. The
  second glyph-pass caller `0x1470479` (direct `E8` call at `0x101470474`,
  invocation 6 = same Credits 168x63 target sequence, `rsi=42` vs first-pass
  `rsi=54`) is also now O/G/M exact on the current G artifact: O
  `dsh-trace-yy3pixl4` (`gl`), G `dsh-trace-q7ks4ryh` (`gl-live`, artifact
  `b1d86220…b6b4d58`) and M `dsh-trace-_sncvekl` (`metal-live`, artifact
  `ead8d394…f5475d4`, context active, 4,714 ops); reviewed O/G
  `d39f0299-6220-469d-8519-ae2cfca1c395`
  (`.build/og-producer2-1470479-inv6`), G/M
  `fbcf805f-127e-4572-95fc-e1f1f17276e4`
  (`.build/gm-producer2-1470479-inv6`) and O/M
  `c7dedfa3-de2e-4de2-9b17-e291a145b324`
  (`.build/om-producer2-1470479-inv6`) all `exact` for `draw-cpu-state` with
  no findings/exclusions/input_differences.
- **Consumer texture-binding dependency (settled):** the same
  `CTextSprite::RenderToContext` directly calls `_GfxSetTextures` at
  `0x10150488c` (caller `0x1504891`, invocation 1) immediately before the
  tail-jumped `_GfxDraw`. O `dsh-trace-p1088tvd`, current G
  `dsh-trace-u4gsnykd` (artifact `b1d86220…b6b4d58`, count 2 selected 1,
  site `set_textures`, replayed after the vertex-binding G edit) and M
  `dsh-trace-4uzk765l` (artifact `ead8d394...`, `build_current: true`,
  41,071 ops; superseded old G `dsh-trace-kuxfjq8b`) compare exact at
  revision `5ae2b3079ef4b1ceac9a951dbfe0f8dcaa753db4` for
  `single-texture-binding-state` (O/G `60a99df9-b418-4d13-8e02-c1cfe6a61b11`,
  G/M `5941a3a1-4103-40be-9835-e6b8684b2257`, O/M
  `98902cad-71fa-483d-b482-7a73c57d714b`, no findings/input differences),
  refreshing dependency `7bacfcfb-c721-4289-bd62-36d21ad200db`; details in
  `_GfxSetTextures.md`.
- **Settled vertex-binding dependency (2026-12-22):**
  `CPrimitivesContainer::Render` directly calls `_GfxSetVertexBuffers` at
  `0x1014d2c6a` (caller `0x14d2c6f`) just before its tail-jump to `_GfxDraw`.
  The G replacement `eu4_gl_live_set_vertex_buffers` was broadened to preserve
  the original current-shader attribute-disable walk, and
  `compare_set_vertex_buffers` now admits the shader-present, prior-slot-0
  domain with `shader_state`/slot-0 role checks and material negative-control
  `failed_effects`. Fresh observations at caller `0x14d2c6f`, invocation 1:
  O `dsh-trace-9wtc72lr` (`gl`), G `dsh-trace-ts7z3ixt` (`gl-live`, site
  `vertex_buffers`, artifact `b1d86220…b6b4d58`), M `dsh-trace-dm94mvu4`
  (`metal-live`, prepared association `e3b-consolidated-association`, artifact
  `ead8d394…f5475d4`, context active, 13,302 ops); negative control
  `4d6b6d71-773f-4500-929b-c49d0b5858ab` (temporary G count-clobber defect
  `dsh-trace-awi8k9at`, divergent findings `pre_count differs (6 vs 0)`,
  `post_count differs (424 vs 0)`). Candidate comparisons are `exact`
  for O/G `1f728d63-6e37-42e3-88c0-227710cf7954`, G/M
  `20da1baf-fd9b-4435-ac2d-f18005fc6ff2` and O/M
  `55de4b43-9a5c-4354-8960-4fd4720d2324` with no findings, exclusions or
  `input_differences`; common normalized state has shader present, header
  stride/count 28/424, pre count/stride 6/8, post 424/28, slot-0 offset 0,
  stride 28, prior binding present, exit pointer supplied, dirty 1 and all
  other master bytes preserved. Dependency `f95dc243-f741-4347-b127-09f9a1d184e1`
  settled; details and limits (the walk's GL calls are not captured by the
  master-region observation) are in `_GfxSetVertexBuffers.md`.
- **Full `CTextSprite::RenderToContext` pre-draw sequence (static):** direct
  `E8` calls in order: `_GfxUpdateConstantBuffer` `0x101504855` (caller
  `0x150485a`), `_GfxSetConstantBuffer` `0x101504870` (caller `0x1504875`),
  `_GfxSetTextures` `0x10150488c` (caller `0x1504891`),
  `_GfxSetBlendState` `0x101504898` (caller `0x150489d`),
  `_GfxSetShader` `0x1015048a3` (caller `0x15048a8`), then
  `CPrimitivesContainer::Render` `0x1015048b5` (caller `0x15048ba`). Within
  `Render`, direct `E8` calls are `_GfxSetVertexBuffers` `0x1014d2c6a` (caller
  `0x14d2c6f`), `_GfxSetPrimitiveType` `0x1014d2c75` (caller `0x14d2c7a`), and
  optional `_GfxSetIndexBuffer` `0x1014d2c86`; non-indexed labels tail-jump
  `_GfxDraw` at `0x1014d2cad` (indexed tail-jumps `_GfxDrawIndexed` at
  `0x1014d2c98`). Texture binding, shader selection, blend-state
  (`blend-snapshot`, caller `0x150489d` invocation 1 settled reviewed in
  `_GfxSetBlendState.md` with fresh O/G/M traces) and vertex binding are solid
  O/G/M exact and replayed on current G artifact `b1d86220…b6b4d58`; the two
  constant-buffer callsites are intentionally retained original CPU-only
  functions, and `_GfxSetPrimitiveType` at caller `0x14d2c7a` is likewise
  retained original and was observed passing through under M. The subsequent
  `_GfxDraw` entry at caller `0x15048ba` remains deferred on the 120 s trace
  budget.

## Window 9 target-backed producer content diagnostic (2026-12-23)

- **Question and limit:** active investigation `c179d4e0-e255-4f3e-9329-fd57c4a7c293`
  (entry `0x15ea789`, caller `0x146f6a1`, invocation 6) asked whether the
  target45/46 Credits/Options residuals originate in
  `CBitmapFont::RenderToTexture` target content or downstream. Its required
  effects (`target-45-texture-content`, `target-46-texture-content`,
  `producer-output-orientation`, `menu-cell-pixel-residual`) are GPU pixel
  predicates. The reviewed trace comparator exposes only
  `LIVE_EFFECTS[DRAW_ENTRY] = draw-cpu-state`, and no O-side target readback
  exists in the trace contract; the investigation was therefore deferred on
  this contract limit, while the following exploratory diagnostic answers the
  pixel question without progression credit.
- **Exploratory observations (dirty candidate diagnostics, later reverted):**
  G `dsh-trace-wlrrcoag` (`gl-live`, selected caller `0x1470479` invocation 6,
  artifact `e01bd7a3…3a1b0`, worktree dirty) dumped final `glGetTexImage` for
  both 168×63 targets 512/513; a parallel `glReadPixels` dump was byte-exact
  with them (`g-fbo-512/513.bgra == g-target-512/513.bgra`), verifying the GL
  readback. M `dsh-trace-0_7ay_rw` (exploratory `metal-live` at `_GfxPresent`
  invocation 302, artifact `53f66673…42505`, worktree dirty) dumped final
  shared-storage target45/46 through `getBytes`. Scratch dumps are retained in
  candidate `.build/r18-menu/g-target-{512,513}.bgra` and `m-target-{45,46}.bgra`.
- **Producer content result:** M target memory is vertically flipped relative
  to GL `glGetTexImage` (M raw reversed rows). After that flip, M target45 RGB
  equals G target512 RGB and M target46 RGB equals G target513 RGB exactly
  (**10,584/10,584 pixels exact for both**). Thus target background, borders,
  and glyph color content from the producer are identical in G and M; the
  top-strip shift and central-band row duplication outside the glyph rectangle
  cannot originate in producer RGB output.
- **Producer alpha defect found:** M and G alpha differ only inside the
  second glyph-pass rectangle (Credits target columns 50–117, rows 19–44:
  1,494 pixels; Options columns 46–121, rows 19–44: 1,689 pixels), with RGB
  still exact there. Outside it target RGBA is identical. Producer master blend
  snapshot state is `01000000 02030000 03030000 06800000 01000000 00000000 06800000 06020000 01010101`:
  blend enabled, `blend[2]=0` (non-separate), RGB factors
  `GL_SRC_ALPHA/GL_ONE_MINUS_SRC_ALPHA`, equations `GL_FUNC_ADD`; the stored
  alpha-factor fields are `GL_ONE/GL_ZERO`. In G `gl_apply_blend_state` (and
  original GL semantics) `blend[2]==0` issues `glBlendFunc`/`glBlendEquation`,
  so RGB factors also apply to alpha (`dst_a' = s² + dst_a(1-s)`); at
  transparent glyph texels this preserves background alpha 255. The M live
  draw loader read the unused alpha fields directly and emitted alpha factors
  `ONE/ZERO`, producing `dst_a' = s` (`alpha=0` where G preserved 255). This
  is a genuine M producer-draw pipeline defect, not a target-format or
  readback artifact; it explains the glyph-region alpha differences and part
  of the glyph dimming.
- **Fix, native control, and exploratory check:** `renderer/live/eu4_metal_live.mm`
  now copies `blend_src_rgb`/`blend_dst_rgb`/`blend_eq_rgb` into the alpha slots
  when `blend[2]==0`, with positive (`blend[2]==0`) and discriminating negative
  (`blend[2]==1`) GPU draw controls in `validation/live_host.mm`. On candidate
  `011f8fe` (`libeu4-metal-live.dylib` SHA-256
  `a533108599f5459e1a8d586436bb6895d2f54ca5b18c3029dbf972f65147c2a0`),
  exploratory M trace `dsh-trace-_fo33vhl` (same `_GfxPresent` invocation 302,
  worktree dirty pre-commit) reduced target-cell MAE vs O from Credits
  `10.6242` to `9.5587` and Options `10.8138` to `9.6014`; glyph-rectangle MAE
  fell Credits `9.0956` to `4.0479` and Options `9.2766` to `4.0894` (old M
  trace checkpoint `86dbda62…` vs new `05ac703e…`, both exploratory and
  map-camera phase differs outside UI).
- **Remaining consumer residual:** G final frame
  `dsh-gl-7b5q8dv0/gl-live/frame-0-pre.bgra` vs O
  `dsh-capture-v2sve592/acquisition/frame-0-pre.bgra` is **exact over both
  full 168×63 Credits/Options target cells (10,584/10,584 pixels each,
  MAE 0)**. Mapping screen rows to target rows shows a shared O/G consumer
  sampling pattern (target rows 15/31/40 duplicated, 16/32 skipped), while M
  additionally shifts the top strip down one pixel (`y=1052..1063`) and in
  `y=1065..1079` alternates duplicating odd raw rows and skipping even rows
  (row 31/40 duplication and rows ≥1080 agree again). This is downstream of
  producer RGB content (`p150`/target-backed `CTextSprite` consumer sampling),
  not in target45/46 texture production; the producer alpha fix narrows the
  glyph residual but does not remove this consumer mapping defect.
- **Limits/next:** exploratory traces and diagnostic dumps are not reviewed
  progression evidence; the diagnostic edits were removed and clean GL/M
  artifacts restored before the blend-alpha fix, then rebuilt with the fix.
  Existing M trace records built against `ead8d394…5475d4` are superseded for
  the current M artifact. Reacquire affected M traces after progression, and
  next isolate the M target-backed consumer sampling/UV path vs G/O using a
  traceable seam or bounded capture differential.

## Target-backed consumer boundary-sampling fix (2026-12-24)

- **Question and contract limit:** active question
  `5de2ff75-eb6e-4823-99de-dc5825521e08` (entry `0x15ea789`, caller
  `0x15048ba`, invocations `{gl:1, gl-live:1, metal-live:1}`, effects
  `draw-cpu-state`, `target-backed-consumer-sampling`) asks whether the
  exclusive-M target-backed `CTextSprite` consumer matches O/G row sampling at
  exact texel boundaries. The reviewed trace comparator still cannot expose
  this GPU sampling effect, and the caller-`0x15048ba` trace remains outside
  the 120 s tail-jump budget; the question is deferred on that contract limit.
  The exploratory M check below answers the pixel-semantics question without
  reviewed progression credit.
- **Mechanism and fix:** the target-backed shader orientation helper mirrored
  vertex `v` as `vec2(uv.x, 1.0 - uv.y)` before nearest sampling. GL nearest
  partitions `[0,1]` into half-open texels `[k/H,(k+1)/H)`, so exact boundary
  coordinates at `v=k/H` select row `k`. Mirroring produces
  `(1-v)H in (H-k-1,H-k]`: at exact boundaries `floor((1-v)H)` selects one
  row beyond the exact mirror `ceil((1-v)H)-1`, while interpolation ties can
  also duplicate/skip rows. Both translators
  (`renderer/metal/shader_translate.mm` and `tools/shader_translate.py`) then
  nudge the flipped coordinate by `1.0e-6` (`1.0 - uv.y - 0.000001`) so finite
  float sampling implements the half-open mirror of GL nearest: for a 63-row
  target the 1e-6 offset is 6.3e-5 texel, far below the 0.5-texel linear-filter
  scale and below one texel for practical target sizes, while robustly
  selecting `ceil((1-v)H)-1` at exact boundaries. `tests/test_shader_translation.py`
  asserts the generated helper contains the nudge.
- **Build and controls:** candidate `21679cb` plus the shared translator edit
  (worktree dirty, `build_current: true`) built both architectures
  (`libeu4-metal-live.dylib` SHA-256
  `1a8e4551b00785b9db59b3ea3fd7dc0dfb41027c3f3e4ca9c7834b4b964f8699` arm64 and
  x86_64; unchanged G library `733addd7…`). Controls: arm64 `eu4-live-host`
  341 checks/0 failures, x86_64 345 checks/0 failures, `tests.test_shader_translation`
  pass.
- **Exploratory M observation:** `dsh-trace-a9ykyxxj` (`metal-live`, worktree
  dirty, `_GfxPresent` invocation 302, returned true, artifact
  `1a8e4551…`) wrote `checkpoint-present-later.bgra`. Upright conversion
  (`frame-0-pre.bgra` O/G are bottom-up BGRA; flip rows; channel-order-invariant
  BGR comparison, alpha included where noted) against O `dsh-capture-v2sve592`
  and G `dsh-gl-7b5q8dv0` shows:
  - every mapped screen row now selects target raw row `62-r` (the exact
    monotonic mirror; `M[y]` no longer differs from `O[y-1]`), fixing the
    systematic one-row shift;
  - Credits/Options top strip `x=696..1031, y=1052..1062` is **exact,
    0 / 3,696 differing BGRA pixels, MAE 0** (old M `dsh-trace-_fo33vhl`
    differed at 3,694 pixels, MAE 46.15);
  - full 168×63 cells `y=1047..1109` improved Credits from 3,663 differing /
    MAE 9.5587 to 3,011 / 6.3096 and Options from 3,666 / 9.6014 to 3,005 /
    6.3643; glyph bands `y=1064..1094` are 2.3522/2.4629 vs 2.1925/2.2776
    for old M (the glyph band contains more of the remaining tie rows);
  - residual is localized to original GL rasterizer tie selection: O and G
    (identical, 0 / 10,584 differing BGRA pixels per full cell) select target
    raw rows that duplicate the preceding row at screen rows `r16`, `r32` and
    from `r41` onward (`raw = 63-r`), whereas M selects the mathematically
    exact `raw = 62-r` on all 63 rows. G/O's isolated duplicates and the
    persistent one-row lag from `r41` are GL float interpolation-tie behavior
    at exact texel boundaries, not producer content, blend state or M UV
    orientation; forcing a constant bias cannot reproduce GL's non-monotonic
    interpolation error pattern, so pixel-exact equality on those boundary
    rows remains an open GL-rasterizer-parity limit.
- **Limits/next:** exploratory trace/frame and dirty build are not reviewed
  O/G progression evidence; the M consumer sampling needs a comparator or
  traceable seam beyond the current 120 s/call contract, and exact tie-row
  parity would require GL rasterizer interpolation semantics. Producer target
  RGB/alpha remains verified exact after the blend-state fix; next work is
  the broader cumulative menu-region validation / `caps[7..10]` priorities.
- **GPU UV characterization & floating-point-aware mirror fix (2026-12-24):**
  GPU controls comparing GL vs Metal across `H ∈ {63, 64, 558, 1024, 2048, 4096}`
  showed that both fixed-constant nudges had regressions: `- 0.000001` (`1e-6`)
  perturbed high-contrast `GL_LINEAR` filtering at `H = 2048` (`8,188..8,192 / 8,192`)
  and `H = 4096` (`16,380..16,384 / 16,384`), widened the `GL_NEAREST`
  pre-boundary wrong-row band to ~16 ULPs below `k/H`, and worsened authentic
  two-frame Metal replays; a smaller constant `- 0.00000003` (`3e-8`) fell below
  half-ULP at `|1 - v| >= 1.5` (and fast-math reassociation folded
  `(1.0 - uv.y) - c`), regressing wrapped `GL_REPEAT` integers `v ∈ {-2, -1, 2, 3}`
  and `GL_MIRRORED_REPEAT` `v ∈ {-0.5, -1/64}`. Both translators
  (`renderer/metal/shader_translate.mm` and `tools/shader_translate.py`) now
  compute the exact largest float32 strictly below real `1 - uv.y` via Knuth
  `TwoDiff` (`precise`, emitting `#pragma clang fp contract(off)` in MSL) plus
  an IEEE-754 1-ULP step toward `−∞` (`intBitsToFloat(floatBitsToInt(y) + (y > 0.0 ? -1 : 1))`,
  mapping `y == 0.0` to `-5.9604645e-8` = `-2^-24` so `GL_REPEAT` `fract` yields
  `1 - 2^-24`), with `eu4_orient_uv` delegating directly to `eu4_target_uv`.
  - *GPU regressions at the TwoDiff checkpoint (`tests/test_rendering.py::test_target_orientation_and_standalone_nearest_boundaries`,
    offline translator on `arm64`/`x86_64`; `validation/live_host.mm::control_incremental_msaa_and_standalone_transfer`,
    live C++ translator on `arm64`/`x86_64`):* exact across 24 `GL_REPEAT` cases
    (`v ∈ {-2..3}` exact/`±1 ULP` nearest + `-2..3` linear, `H=63`), 24
    `GL_MIRRORED_REPEAT` cases (18 nearest + 6 linear, `H=64`), 7 `GL_CLAMP_TO_EDGE`
    nearest boundary/pre-boundary cases (`H=63/64/1024`), 12 high-contrast
    `GL_LINEAR` cases (`H=2048/4096`, `1:1` clamp/repeat and `v ∈ {-2..3}`), and
    11 live C++ translator wrapped/mirrored GPU checks (`GL_REPEAT -2..3`, `-1-1ulp`;
    `GL_MIRRORED_REPEAT 0.5`, `0.5-1ulp`, `-0.5`, `-0.5-1ulp`).
  - *Exploratory diagnostics (not in the permanent regression suite):* wider
    `H=63/558/1024` stripe/sub-texel sweeps, `|v| = 10/100` repeat probes (exact
    under `GL_NEAREST`), and `H=63` 0.5-px shifted quad diagnostics; authentic
    two-frame Metal replays improve vs `1e-6` (−77/−85 px O, −117/−83 px G).
    Claims stay scoped to these tested coordinate, texture and filtering
    domains; live Credits/Options re-verification awaits the next live capture.

### Trusted ABI restoration for the target-sampling binding (2026-12-28)

- `renderer/metal/backend.h` is a trusted qualification interface. PR #377's
  reconcile commit `47c98f1` had added `EU4_METAL_TARGET_SAMPLING_BINDING`
  (27) and edited the `Eu4MetalSampler.flip_v` comment there. Qualification at
  checkpoint `5cad283` on approved validator commit
  `173b0e75745f2aba5cd80c4210949be524f6bb00` refused with `invalid_provenance`
  at `renderer/metal/backend.h` (report
  `/Users/fabian/eu4-science/qualification/dsh-1798467277756-aebaa50f/qualification.json`).
- The candidate worktree now restores `renderer/metal/backend.h` byte-exact to
  the qualifying `6590d58` revision (all trusted ABI files have empty diff
  against `6590d58`) and keeps the same binding index as an internal
  `kTargetSamplingBinding = 27u` in `renderer/metal/backend.mm` and
  `renderer/metal/shader_translate.mm`; the Python translator already used
  `TARGET_SAMPLING_BINDING = 27`. No rendering behavior changed: both
  architectures rebuilt, arm64 `eu4-live-host` 416/0 and x86_64 420/0, and
  `tests.test_rendering` + `tests.test_shader_translation` pass 63 tests
  (`2 skipped`). The restored trusted header comment still describes the
  earlier fragment `v = 1 - v` rule; the verified draw-parameter orientation
  semantics above are implemented in both translators and the Metal backend.
  Qualification must be rerun after the next clean checkpoint.

### Large wrapped target coordinates

PR #377 R06 was reproduced on the native GPU at the reviewed revision
`7cfe0e40`. With a 4096-row alternating texture and `GL_REPEAT`, linear
samples at `v = 65` and `v = 1025` and a nearest sample at `v = 4097` each
differed from GL in all 16,384 output pixels. Maximum channel differences
were 8, 128 and 255 respectively. The size of the old downward step grew
with the unreduced coordinate.

Both translators now receive the texture height, V address mode and filter
from the shared draw preparation. With matching nearest filters they select
the GL row using the original coordinate, reducing repeat and mirror
coordinates to a signed period before scaling by the texture height. They
pass the reflected row center to the native sampler. The target has one
sampleable level and nearest minification is isotropic. With matching linear
filters, repeat uses `-v` because repeat is invariant under integer
translation. Clamp and mirrored repeat use the affine reflection `1-v`.
Linear coordinates keep the sampling footprint and implicit derivative path
of the hardware sampler. Exact agreement applies to the tested coordinates.

Mixed minification and magnification filters on target-backed textures are
refused before submission. Supporting them would require knowing which
filter the GPU would select at each sample. Standalone textures still use
the native sampler with the captured filters. Previously generated
target-backed artifacts require retranslation for the draw parameter binding.

All 98 GL/Metal cases matched exactly on arm64 and x86_64, including the
three failing baseline probes and a linear draw crossing the repeat seam
at `v = 1025`. The C++ translator's incremental control also checks nearest
and linear repeat at `v = 2^23+1` and detects the mixed-filter refusal. These
are development controls. The retained authentic replay results are recorded
under [`_GfxPresent`](../init/_GfxPresent.md#retained-replay-after-the-wrapped-coordinate-correction).

### Map-sky draw under caps[10] and 4× MSAA default target (2026-12-24)

Active investigation `35100e2d-cc1c-4f88-bbc4-d51fe5d06f2a` re-checks the
map-sky `_GfxDraw` (`0x15ea789`) at invocation 1 for caller
`CPdxMapSkyLayer::DrawSky` return RVA `0x10d25c3` with selectors
`handle=rdi:0:8`, `master=rdi:0:369:indirect`, registers `rdi,rsi,rdx`.

- **Fresh observations:** O `dsh-trace-os2hr_2v`, G `dsh-trace-b1sbxzll`
  (artifact `733addd7…`, build_current true), M `dsh-trace-iga9h1mo`
  (artifact `abf209a1…`, build_current true, `ops_executed=13553`, 64 events,
  `boundary=null`, caps `0040000001010100000001`, zero traps/invariant
  failures/prohibited GL, `present_count=70`, presented image SHA-256
  `c668b054…`).
- **Reviewed comparisons:** O/G
  `63d39bba-0854-4902-b6e6-1babaad2e113`, G/M
  `71040c5c-c497-4a92-95ae-6ed518940fe6`, O/M
  `ae77b84c-4aa5-4973-8c7e-9ae52aa67480`, all **exact** for `draw-cpu-state`
  under integration contract
  `321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`,
  findings `[]`, no excluded offsets.
- **Limits:** CPU draw state and preservation are exact for this reachable
  map-sky draw with the MSAA default drawable active; GPU pixels and later
  in-map draw content remain open.

### Window 19 current-artifact reviewed map-sky draw refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the map-sky `_GfxDraw` (`0x15ea789`)
  invocation 1 at caller `0x10d25c3` (`CPdxMapSkyLayer::DrawSky`) was
  re-established on current artifacts with selectors
  `registers:["rdi","rsi","rdx"]`,
  `memory:["handle=rdi:0:8","master=rdi:0:369:indirect"]`: O
  `dsh-trace-os2hr_2v` (reused authentic O), fresh G `dsh-trace-vjwy0epq`
  (library `00235f76…`), fresh M `dsh-trace-aczz3v_h` (artifact `77362b8c…`,
  `ops_executed:13553`, `events:64`, `status:"initialized"`,
  `handoff_verified:true`, `boundary:null`).
- Reviewed exact comparisons (contract `28499874…`): O/G
  `5b0381cb-92eb-41dc-9228-abae9f62d3c0`, G/M
  `9b911b81-8ec8-414e-b0fe-5bbfaa587565`, O/M
  `056ac3b6-5ff5-4f10-9f8b-0f2599371208`, all effect
  `["draw-cpu-state"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `9c496356-50a3-443c-bb67-a4788830b799` full
  reviewed `ogm`; CPU draw-state/preservation only (no GPU pixel or later
  in-map content claim).
