# Faithful Metal backend

## Maintained redevelopment backend

The maintained backend executes one typed draw from `Eu4Workload` with a typed
executable description from `renderer/metal/backend.h`. Two producers resolve
into that one description: the manually reconstructed Sprite program, admitted
by the verified original GLSL identities, and a translated implementation
supplied by the native adapter from a derived artifact. One shared Metal
compilation path, one pipeline constructor, one prepared-resource owner and one
draw encoder serve both; there is no second renderer path.

Established semantics:

- **Source identity.** The Sprite program is selected by the SHA-256 of its
  original vertex and fragment GLSL, never by case name, extent or caller. A
  derived artifact records the same original identities, and the adapter
  refuses it unless they equal the validated workload's identities; it also
  verifies the generated MSL digest before execution.
- **Bindings.** The typed description carries one record per required
  attribute (name, captured location and width), a Sprite-only constant binding
  and consumed prefix, and at most one sampled texture at a captured unit in
  the Metal sampler domain 0–15. Captured textures resolve by sampler name and
  captured texture unit; units are never inferred from declaration order.
  Workload and program linkage are compared by name, location and width.
- **Executable interface.** The compiled vertex function's active attributes
  must be declared float inputs of the admitted width. After pipeline
  construction, Metal reflection distinguishes implicit vertex-fetch bindings
  from explicit shader arguments: translated programs accept only implicit
  vertex fetch; the Sprite path accepts its known constant argument and checks
  the reflected required extent against the prepared block. Fragment textures
  must be one read-only, non-depth, non-array `texture2d<float>` at the admitted
  index, with a matching read-only sampler. Unsupported explicit arguments,
  resource types or unprepared bindings are refused.
- **Vertex data.** Enabled attributes are grouped by captured buffer identity and
  effective stride; each distinct captured buffer is uploaded once and assigned
  a Metal vertex-buffer index that avoids the program's constant binding.
- **Seed images.** Captured RGBA8/BGRA8 seeds with either row origin are
  accepted. A single traversal reverses rows where needed and exchanges red and
  blue for RGBA8 input, preserving alpha; the target remains
  `MTLPixelFormatBGRA8Unorm`.
- **Clip space.** OpenGL depth clip space is `[-w, w]`; Metal's is `[0, w]`.
  SPIRV-Cross applies the conversion once in the translated vertex executable.
  The manually reconstructed Sprite shader is left unchanged because its
  emitted position is the reconstructed one.
- **Linkage.** Captured attribute locations and one program-wide varying
  assignment are applied to both stages before compilation.
- **Fail-closed.** State the pipeline does not implement (depth, stencil, alpha
  test, logic ops, sRGB, polygon offset, dithering, non-default depth range,
  non-fill polygon modes) is refused. The pinned Sprite cull exception is
  permitted only through the manually reconstructed program; translated
  programs never inherit it. A program or workload binding that does not match
  is refused rather than ignored.

Development controls (not independent qualification) compare the reconstructed
OpenGL execution with the Metal execution of the same workload: the generic
`tiny-gl` fixture and a changed fragment source, an asymmetric triangle with
sparse attribute locations, two varyings declared in different orders, split
and interleaved vertex layouts, an OpenGL-visible `z = -0.5` vertex, all four
seed layout/origin combinations with a partially painted target, a four-texel
texture sampled through captured unit 3 with an exact expected image,
cross-supplied artifacts, tampered digests, linkage mismatches, explicit
buffers at prepared and unprepared indices, an unsupported texture element type,
the sampler-domain limit, and the Sprite-only culling exception. The authenticated Sprite result remains at its
recorded qualified revision; see [docs/status.md](../../status.md).

Limitations: no depth/stencil, culling, sRGB, polygon offset, alpha test, logic
operations or presentation; one colour attachment; single-level uncompressed
2D textures; sampled-texture origin is established only for the nearest-sampled
2 × 2 control; no multiple render targets, vertex-stage sampling, individual
uniforms, matrices, cube/array textures, geometry or compute stages.

## Historical reconstruction context

The sections below record the historical frame-replay implementation and its
evidence. They are retained as scientific and provenance references; the
maintained execution path is the one described above.

The correctness backend executes captured OpenGL work through Metal and
compares it with the original sealed frame. Qualification covers the named
workload or checkpoint prefix.

## Pipeline

```
EU4 (original OpenGL, authoritative)
  → in-process hook captures ordered events/resources + reference pixels
  → frame seal (session/frame/stream/reference digests)
  → shadow coordinator translates shaders and releases the Metal bridge
  → Metal replay consumes sealed state/resources in the same process
  → readback + checkpoint reconciliation + exact attachment comparison
  → optional offline independent replay of the same seal
```

Entry points: [frame trace](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/benchmark/eu4_gfx_frame_trace.c),
[shadow bridge](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/integration/eu4_gfx_shadow_bridge.mm),
[replay core](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/metal/eu4_gfx_frame_replay.mm),
[independent replay](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/gfx_independent_replay.py),
[continuous supervisor](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/m7_continuous.py).
The [native build closure](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/replay_host_dependencies.py) includes
both replay translation units. [Build tests](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/tests/test_replay_host_dependencies.py)
and [ABI and replay tests](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/tests/test_gfx_metal_replay.py) exercise this path.
The trusted checker selects the two replay translation units from the authorized
candidate baseline. The retained M7 candidates use their original `benchmark/`
layout. The current renderer uses `renderer/metal/` for both units.
[Trusted checker tests](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/tests/test_m7_event20_prefix.py).

[Live draw routing](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/integration/eu4_gfx_draw_route.mm) and
[initialization](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/integration/eu4_gfx_init.mm) also manage live
Metal state and call capture/profiling code in `benchmark/`. The live Metal
resource and draw files use that context. The standalone replay closure uses
engine clear flags and the shared UV2 diagnostic format.

## Contracts

- **Seal binding.** Session, capture frame, event-stream digest, reference
  digest and manifest digest are bound. A receipt without a seal is
  `unverified_session`, not qualified.
- **Exactness.** RGBA attachments require equality on all four channels,
  including alpha. M7 event 1 writes RGB8, so the comparison uses RGB even
  though the transport is BGRA8. Depth and stencil snapshots are separate
  diagnostics. A float32 depth readback does not establish storage equality.
  Policy thresholds have their own verdict. See the
  [frame pixel comparator](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/gfx_frame_pixels.py) and the
  [M7 exactness contract](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m7/m7-exact-prefix-report.md#exactness-contract).
- **Checkpoints.** Request and result are reconciled one-to-one; missing,
  duplicate, substituted or cross-capture evidence fails closed. Writers are
  derived from the resource graph, not by `event - 1`.
- **Coverage.** Operation coverage and rendering-state coverage are separate
  axes. Unsupported state is `unsupported_state`, not a difference.
- **Execution.** `status=ok`, `command_status=4`, encoded==events, failed==0
  and a real readback are required. A completed command buffer is not pixel
  correctness.
- **Producer receipt.** Binds executable/build/capture/result and now the
  effective recipe: consumed `EU4_FRAME_REPLAY_*` overrides, faults, shader
  artifact identity and policy digest. A diagnostic recipe is not correction
  evidence.

## State coverage

Supported and explicitly rejected values are projected through
`state_coverage`. Important current limits:

- dither, multisample, depth/stencil and some blend/format combinations remain
  partial;
- DXT1 RGB (`0x83F0`) uses the decoded representation because Metal has no BC1
  RGB format; DXT1_ALPHA/DXT3/DXT5 map to BC1/BC2/BC3;
- `GL_FRONT_AND_BACK` culling is emulated with an empty scissor;
- sampler identity includes min/mag, S/T/R wrap, LOD clamps, bias and compare
  state;
- signed scissor boxes are intersected from both endpoints.

See [render state](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/renderer-reconstruction-and-differential-validation.md) and
the [review matrix](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/closed/harness-review-20261120/implementation.md).

The direct, independent and trusted single-frame tools share Metal host
invocation and shader translation in [frame execution](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/gfx_frame.py).
The ordered replay supervisor uses the same host with its sequence inputs.
[Portable case tools](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/gfx_replay_case.py) verify Strategy B
v1/v2 and compare legacy dual-run packages through `eu4_replay case`.
Historic absolute frame paths resolve to the copied payloads under `frames/`
after relocation. The reader verifies both packaged digests before reporting
a valid pixel comparison. Independent renderer qualification uses the protected
keyless policy and trusted reference selection. Historical signed evidence
remains verifiable at its pinned revisions. The legacy builder remains
available for dual-run results.

## Qualification

`qualified_match` requires verified identity, complete capture/provenance,
complete operation and state coverage, `ok` checkpoint reconciliation, exact
pixels and no fault experiment. Anything weaker is labelled:

- `qualified_difference` — complete evidence, confirmed difference;
- `difference_with_partial_state_coverage`;
- `unsupported_state`;
- `incomplete_capture` / `incomplete_diagnostics` / `invalid_provenance`;
- `fault_experiment`.

The independent correction checker
([correction_accept.py](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/correction_accept.py)) recomputes
before/after and protected controls. It is separate from PR review and from the
campaign checker.

## Selected-draw OpenGL control

The maintained revision qualifier independently executes a captured-state
OpenGL transaction from caller `0xed7ba9` on one 864×558 RGBA8 level-0
texture. The applicable environment is x86-64 legacy CGL, macOS build
`26A434`, and Apple M5 Max `2.1 Metal - 91.7`. The original and candidate
submit `glDrawArrays(5, 0, 4)`. Qualification checks restoration, effective
state and resources, submission and every post-draw attachment byte,
including alpha. The paired omission restores the same state, submits
zero draws and preserves the initial attachment, which differs from the
original result at all 482,112 pixels.

Use bounded native DSH `eu4_replay` with `op=qualify` and a full candidate commit
for mandatory qualification. The equivalent maintained CLI is
`python3.14 -m automation.agent_tools eu4_qualify --workspace <path> --commit <sha>`.
The operator deployment pins the reference and policy. Candidate inputs
exclude the expected post-draw image. This result covers the captured
transaction. Broader `_GfxDraw` engine behavior, general drawable equivalence,
lossless D32 and stencil reconstruction, and other attachment contracts
remain outside the qualified scope.

[Function dossier](../gfx/draw/_GfxDraw.md) ·
[Revision qualifier](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/gfx_revision.py) ·
[Native executor](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/gl/eu4_gfx_draw_control.c) ·
[Authenticated original and receipts](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#r3-authentic-opengl-selected-draw)

### Historical default-framebuffer evidence

The R2b synthetic fixture covers a 4 × 4 default-framebuffer draw. Its
retained executor reproduced all 16 pixels, and the original signed result
verifies with the public key and verifier pinned at `07453ebc`.
The authentic [`90825686…` control](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m7/gl-control-qualification-90825686.md)
remains unqualified. Drawable equivalence is unproven and the diagnostic
comparison differed at 347 pixels. M7 event 1 targets offscreen framebuffer 6
(`tex:433`) and still lacks a qualified same-target OpenGL control.
[Historical verifier and artifacts](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#r2b-opengl-authority) ·
[Native executor coverage](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/tests/test_gfx_gl_draw_control.py)

## Current verification boundary

- [M6 `menu-occ300`](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m6/qualification-report.md#offline-captured-state-replay)
  replay encoded 326 events with zero differences across 1,930,176 pixels,
  including alpha, against reference `ff2f4e2b…`. Its captured-state result
  leaves upstream terrain re-rendering outside the verified workload.
- M6 `menu-15` is a separate 378-event BGRA workload at 1728 × 1117.
  The retained `m6/frames/menu-15/frame` reference has SHA-256
  `c3dab19cd43b3a6a8eac72b454f0f21eacb8dc884ae2ebdccce3744fe18a0a44`.
  On macOS build `26A434` with candidate `dcb881a7`, the raw replay worker
  exited with status −11 before writing `replay.json`. Native DSH and the
  direct `automation.gfx_frame replay` command reproduced the failure.
  The operator output is retained in `.r5a-verification/direct-menu15-canary.json`
  and the native observation in `.r5a-verification/render-final-trace.jsonl`.
  The cause and first affected revision remain unknown.
- [R0 replay of M7 seal `47590918…`](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r0-audit.md#event-1-observable-matrix)
  verified the prefix through event 0 and found 23 RGB differences at event 1,
  with maximum channel error 1. The [historical precise-default candidate](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r0-evidence.md#event-1-numerical-identity)
  had 20 differences on that seal under a distinct build and recipe. The
  [later sparse seals](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m7/event1-investigation.md) are separate
  observations. They leave contributing-fragment correspondence unresolved.
- Authentic presents 616 and 904 localized the first divergence to the 14→15
  interval. Present 615 remains [14, 17]. The cause remains unresolved.

See [current project status](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/status.md) and [shadow worker](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/metal-shadow-worker.md).
