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
