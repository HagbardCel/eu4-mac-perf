# Faithful Metal backend

## Maintained redevelopment backend

The maintained backend executes the typed ordered workload from
`Eu4Workload` with a table of typed executable descriptions from
`renderer/metal/backend.h`. One prepared-resource owner, one program-compilation
path, one pipeline constructor and one operation encoder serve the single-draw
form and ordered workloads; there is no second renderer path. The single-draw
form is the one-operation case.

Two producers resolve into each program entry: the manually reconstructed
Sprite program, admitted by the verified original GLSL identities, and a
translated implementation supplied by the native adapter from a derived program
artifact. Persistent resources are allocated once per canonical identity. The
native buffer table, texture table, target table and derived program table are
all indexed by canonical workload identity.

Established semantics:

- **Source identity.** The Sprite program is selected by the SHA-256 of its
  original vertex and fragment GLSL, never by case name, extent or caller. A
  derived artifact records the same original identities, and the adapter
  refuses it unless they equal the validated workload's identities; it also
  verifies the generated MSL digest before execution.
- **Bindings.** Each typed description carries one record per required
  attribute (name, captured location and width), a Sprite-only constant binding
- **Bindings.** Each typed description carries one record per required
  attribute (name, captured location and width), a Sprite-only constant binding
  and consumed prefix, one sampled texture per captured unit in the Metal
  sampler domain 0–15 (multiple units supported), and an ordinary-uniform
  member table. Captured textures resolve by sampler name and captured texture
  unit; units are never inferred from declaration order. Workload and program
  linkage are compared by name, location and width for every draw that references
  a program. A derived sampler record may declare `flip_v`; the backend requires
  it exactly when the bound texture is render-target storage.
- **Executable interface.** The compiled vertex function's active attributes
  must be declared float inputs of the admitted width. After pipeline
  construction, Metal reflection distinguishes implicit vertex-fetch bindings
  from explicit shader arguments: translated programs accept only implicit
  vertex fetch; the Sprite path accepts its known constant argument and checks
  the reflected required extent against the prepared block. Fragment textures
  must be one read-only, non-depth, non-array `texture2d<float>` at the admitted
  index, with a matching read-only sampler. Unsupported explicit arguments,
  resource types or unprepared bindings are refused.
- **Uniforms.** Each member has a canonical GLSL name, an element component
  width, a stage mask, a byte offset and an array extent (`0` for a non-array).
  Every element occupies one 16-byte slot, and offsets are the cumulative
  extents of the preceding members. Each draw packs its own immutable values
  element by element into the leading `components × 4` bytes of the slots;
  small blocks use encoder-owned copied bytes and larger blocks use a prepared
  immutable buffer, so advancing to the next draw never observes stale values.
  A captured name is either the canonical identifier or, for an array, its
  terminal `[0]` alias; both resolve to one binding and ambiguity is refused. A
  non-array member never admits the alias. The captured element count is the
  original active prefix and may be smaller than the derived array extent; the
  derived block keeps the declared extent, packs the captured prefix at its
  offsets and leaves the unobserved tail zero. The original executable never
  reads that tail. The reflected element type, declared length and 16-byte
  stride must all agree. The native layout calculation is independent admission
  of the translator's generated layout, sharing the capture-domain 512-element
  bound.
- **Vertex data.** Workload-wide vertex layouts map one canonical buffer identity
  and effective stride to a stable Metal vertex-buffer index. The same buffer is
  bound at that index for every draw that uses the layout; it is never uploaded
  per draw. Layout indices avoid the Sprite constant binding and the derived
  uniform binding. An enabled but inactive attribute remains captured state and
  may appear in the pipeline descriptor without being consumed by the shader.
  Captured `GL_SHORT` pointers map to `MTLVertexFormatShort2/3/4`, and
  normalized `GL_BYTE`/`GL_UNSIGNED_BYTE`/`GL_SHORT`/`GL_UNSIGNED_SHORT` pointers
  map to the corresponding normalized formats. The shader may consume fewer
  components than the captured pointer. When it consumes more, the derived
  shader reads the captured width and reconstructs the GL default components
  (0, 0, 1). A constant generic attribute is supplied through a constant-step
  vertex buffer. Other pointer types are refused.
- **Attachment initialization.** Captured RGBA8/BGRA8 seeds with either row
  origin are accepted. A single traversal reverses rows where needed and
  exchanges red and blue for RGBA8 input, preserving alpha; the target remains
  `MTLPixelFormatBGRA8Unorm`. A clear-initialized target is initialized once by
  a native clear load action before its first use, including depth/stencil
  values. `EU4_ATTACHMENT_EXISTING` is refused.
- **Clip space.** OpenGL depth clip space is `[-w, w]`; Metal's is `[0, w]`.
  SPIRV-Cross applies the conversion once in the translated vertex executable.
  The manually reconstructed Sprite shader is left unchanged because its
  emitted position is the reconstructed one.
- **Linkage.** Captured attribute locations and one program-wide varying
  assignment are applied to both stages before compilation.
- **Raster state.** A translated program applies the captured cull face and
  front-face winding (`GL_FRONT`/`GL_BACK` mapped to `MTLCullModeFront`/`Back`,
  `GL_CW`/`GL_CCW` to `MTLWindingClockwise`/`CounterClockwise`); the
  SPIRV-Cross clip-space fixup keeps the framebuffer winding equivalent to GL's
  window winding. `GL_FRONT_AND_BACK` and an unknown winding are refused. The
  manually reconstructed Sprite program retains its pinned "culling disabled"
  assumption and never inherits this path.
- **Dither.** The qualified legacy CGL context does not dither its 8-bit RGBA8
  single-sample non-sRGB target. The maintained differential renders a
  spatially varying fill whose fragment values are not representable in 8 bits,
  confirms the recorded dither state was applied in both executions and requires
  byte-identical output. The earlier constant-fill observation is not the
  maintained control. The captured flag is not an observable operation in this
  domain, and Metal renders the quantized value without a dither stage. This is
  a driver-context finding, not a claim about other targets or drivers.
- **Fail-closed.** State the pipeline does not implement (depth, stencil, alpha
  test, logic ops, sRGB, polygon offset, non-default depth range, non-fill
  polygon modes) is refused. A program or workload binding that does not match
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

These limitations describe that historical M7 subset; the current admitted
scope is in [docs/status.md](../../status.md).

Limitations: no depth/stencil, sRGB, polygon offset, alpha test, logic
operations or presentation; `GL_FRONT_AND_BACK` culling; one colour attachment;
single-level uncompressed 2D textures; sampled-texture origin is established
only for the nearest-sampled 2 × 2 control; no multiple render targets,
vertex-stage sampling, individual uniforms, matrices, cube/array textures,
geometry or compute stages.

### Ordered execution additions

The ordered backend adds:

- Persistent one-per-identity buffers, textures, targets and compiled programs;
  one pipeline per program, vertex layout, attachment format and blend/mask
  configuration. Depth/stencil comparison state is currently still included in
  that key; separating it into a depth/stencil cache remains a review item.
- Draw-local vertex-buffer binding slots. Resource identity never enters the
  pipeline key, and the 0–30 Metal slot domain is consumed per draw rather than
  across the workload.
- Indexed 16/32-bit submission against persistent buffers; GPU-ordered blit
  updates; per-operation immutable ordinary uniforms; blend, colour mask,
  viewport, scissor, cull and winding state per operation.
- One target initialization, `Load`/`Store` continuity, full/partial/scissored
  colour clears and recorded depth/stencil clears. Recorded-clear scissor
  rectangles use the shared draw admission helper.
- RGB8 colour targets use four-channel storage with the alpha channel absent:
  alpha writes are masked off, initial and recorded clear colours and seeds force
  alpha to one, and target-backed sampling and readback observe one.
- Target-backed sampling through the owner's native texture. The translator
  emits `eu4_target_uv` for a direct target-backed sampler and
  `eu4_orient_uv` for a sampler-typed parameter, evaluates each transformed
  coordinate once, and passes the proven orientation through nested calls as an
  extra bool argument. Indirect provenance is refused. The derived sampler
  record carries the declaring stage mask and the backend binds vertex and/or
  fragment arguments accordingly. Explicit LOD-only, vertex-stage, cube and
  plain-derivative forms are admitted; captured array-prefix extents are
  reconciled only when every source access is inside the prefix. Biased,
  gradient, projective and Fine/Coarse derivative forms are not part of the
  current subset. `dFdy` is negated in the derived fragment stage because the
  clip-space fixup flips the window-origin convention. Functions unreachable
  from `main` are removed before captured array-prefix reconciliation; an
  out-of-prefix access in reachable code is still refused.
- Stencil comparison and write masks, clamped 8-bit reference and 32-bit-only
  depth admission. The visible development fixture separates comparison-mask,
  write-mask, depth-only-clear, stencil-only-clear and target-switch outcomes.
  General depth precision equivalence is not claimed.
- Mixed-layout mip levels are refused; mip-chain completeness is the shared
  `draw_semantics.h` calculation. The clear shader compiles lazily and each
  constituent artifact is read once.
- Metal omission is restricted to seeded single draws; the first admitted
  operation binds one prepared execution to one command buffer, and a rejected
  index does not bind or advance.


## Authentic EU4 program: automatic translation

The retained authentic offscreen draw is the first original EU4 program
translated automatically rather than reconstructed by hand. The execution
identity is unchanged: `_GfxDraw` caller RVA `0xed7ba9`,
`glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)`, RGBA8 864 × 558, no depth or stencil,
864 × 558 viewport, culling enabled with `GL_BACK` and `GL_CW` front faces.

| Item | Value |
| --- | --- |
| Vertex source | `daa5cc914bf99d3d648b406df66944008f094d039f29352302344a871f95e7c2`, 18,623 bytes |
| Fragment source | `4b21816285bcd71041a2c52b8e9b2cc86db71947e6201d455a54b38863c6d4eb`, 18,226 bytes |
| Captured ordinary interface | `UNIFORM1[0]`, `float`, 4 components, 1 column, 9 elements, 144-byte payload |
| Captured sampler | `tex0` on unit 0 |
| Captured vertex input | `in_POSITION`, location 0, 4 captured components, `GL_SHORT`, stride 8 |
| Derived interface | `UNIFORM1` array, 4 components, 9 elements, vertex stage only, offset 0, 144-byte extent |

**Preprocessing semantics actually encountered.** Both original stages begin
with `#version 120`, `#define PDX_OPENGL 1`, `#extension
GL_ARB_shader_texture_lod : enable`, a stage define and the engine's type
aliases (`float4`→`vec4`, `float3`→`vec3`, `float2`→`vec2`, `int4`→`ivec4`,
`float4x4`→`mat4`, and so on). `#if __VERSION__ == 100` is inactive, the
`PDX_OPENGLES` blocks are inactive, `NO_SHADER_TEXTURE_LOD` is undefined, and
`tex2D`/`tex2Dlod`/`texCUBE` expand to the desktop spellings. The effective
sources are 11,018 bytes (vertex) and 10,929 bytes (fragment). The admitted
entry points are a bloom-downsample vertex transform using
`UNIFORM1[8].xy` and a fragment `texture2D(tex0, uv)`.

The sources also declare `uniform vec4 UNIFORM0[23]`. The original program's
active uniform reflection omits it, so it is inactive. The translator preserves
it as an external uniform block at binding 29, which the executable description
never admits and never receives a buffer for. The compiler eliminates every
reference; the block does not appear in the generated entry signature. If the
executable consumed it, the generated interface would bind index 29 and
translation would be refused, with native Metal reflection as an independent
backstop. Dead standard-header helpers contain `texture2DLod` and `textureCube`
text; they are eliminated before the generated SPIR-V. An executable
explicit-LOD, projected, depth-comparison, fetch or gather operation is
refused.

**Translation commands.** For each stage the artifact records the original
validation (`glslangValidator -S vert|frag original.*`), preprocessing
(`glslangValidator -E -S vert|frag original.*`), SPIR-V compilation
(`glslangValidator -V -S vert|frag <stage>.glsl -o <stage>.spv`) and MSL
generation (`spirv-cross <stage>.spv --msl --msl-version 20100
--msl-decoration-binding --rename-entry-point ...`), with
`--fixup-clipspace` on the vertex stage. Eight commands in total. The artifact
format is version 2 and records `original_sha256`, `preprocessed_sha256`,
`effective_sha256`, `spirv_sha256` and `msl_sha256` per stage.

| Derived identity | Value |
| --- | --- |
| Preprocessed vertex / fragment | `4115d4d7…` / `c76f54a1…` |
| Effective vertex / fragment | `76f4811d…` / `34274bf0…` |
| Vertex SPIR-V / MSL | `9dc927ef…` / `9a531591…` |
| Fragment SPIR-V / MSL | `feb5e670…` / `4651f718…` |
| Program manifest | `eb8bba6fbd8b5cc0f4dc0f5486c2f276c3a7ad2ebfa3e23d9912475ee76b5191` |
| Toolchain | glslang 11:16.7.0; spirv-cross 2026-09-16 |

**Rendering comparison.** Translated Metal matches the original EU4 post-draw
reference exactly: 0 / 482,112 pixels, 0 channels, 0 alpha mismatches, maximum
channel error 0. Reconstructed OpenGL and translated Metal canonical images are
byte-identical. Two independent executions are byte-identical. The same artifact
also reproduces the newly admitted `offscreen-isolated-capture` acquisition
(different texture content, identical source identities) exactly. Omitting the
draw after real preparation returns the seed unchanged.

**Failed experiments during implementation.** (1) A textual scan for
`texture2DLod`/`textureCube` refused unreachable standard-header helpers; the
predicate now scans the generated SPIR-V instruction stream instead. (2) The
historical `#define NO_SHADER_TEXTURE_LOD` substitution was not used: it selects
a different program and historically produced washed-out terrain. (3) Requiring
every declared uniform to appear in the captured interface refused the inactive
`UNIFORM0`; the captured active interface is now the authority, with a
compiled-MSL check that refuses a declared-but-uncaptured uniform if the
executable actually reads it. (4) `offset == i × 16` refused arrays; the layout
is cumulative. (5) The Metal backend initially refused the captured `GL_SHORT`
pointer and culling state; those are now admitted at their captured semantics.
(6) Metal initially refused the dither flag; the differential control above
established that the qualified context does not dither the 8-bit target.

**Remaining unsupported constructs.** Executable explicit-LOD, projective,
depth-comparison, fetch or gather image operations; matrix, integer and boolean
uniforms; cube/array/3D textures; multiple fragment outputs; vertex-stage
sampling; external includes and extensions other than
`GL_ARB_shader_texture_lod`; `GL_FRONT_AND_BACK` culling; depth/stencil, sRGB,
polygon-offset, alpha-test and logic-operation state. The
`offscreen-metal-translated` mandatory case is independently qualified at
`a8cce65c`: all eight mandatory cases are `exact`, aggregate `pass`, report
`$EU4_EVIDENCE_ROOT/qualification/e2-final-a8cce65c/qualification.json`
(SHA-256 `e1d43be0…`). The dither differential was also reproduced on the
x86-64 host: 16 distinct colours and byte-identical output with the flag on and
off.
F2’s bounded depth/stencil execution is a separate development scope:
ordered `ordered-gl`/`ordered-metal` cases are declared but not yet
independently qualified, and general fixed-point-versus-float depth equivalence
is not claimed.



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
resource and draw files use that context. The historical standalone replay
closure used engine clear flags and the shared UV2 diagnostic format; the
maintained adapter always consumes an indexed program artifact.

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
- sampler identity includes min/mag, S/T/R wrap, captured LOD clamps and
  anisotropy; a nonzero LOD bias and comparison sampling are refused;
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
