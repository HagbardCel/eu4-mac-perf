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
