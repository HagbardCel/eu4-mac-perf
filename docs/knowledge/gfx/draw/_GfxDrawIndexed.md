# `_GfxDrawIndexed`

entry_rva: `0x00000000015eaa77`
name: `_GfxDrawIndexed`
instruction_count: 124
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

Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::EnableVertexAttribArrays`, `_glDrawElements`.
Indirect call instructions in the body: 2. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 124 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `indirect` at instruction `0x00000000015eaaf4`. Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::EnableVertexAttribArrays`, `_glDrawElements`.
- `static-verified` in the pinned executable's indexed original: the context is in RDI, the signed count is in ESI, and the signed base vertex is in ECX. A count below 1 selects `master+0x68`. The draw reads mode from `master+8`. Both branches use `GL_UNSIGNED_SHORT` (`0x1403`) at byte offset zero in the bound element buffer. Base zero calls `glDrawElements`. The other branch dispatches through the recovered `glewDrawElementsBaseVertex` slot with the signed base. The dirty uniform and attribute paths are shared with the non-indexed draw.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Recovered implementation findings

The M6 correction at `23e8b99c`, recorded in
`analysis/m6/post-merge-correctness.md`, exercised signed base vertex in a
native GPU control. An effective vertex is `index + base`. Preserve the 16-bit
indices and use the native base-vertex draw where live storage retains its
original origin. For a captured vertex slice, subtract its retained origin
once, after adding the base. Reject negative effective vertices, out-of-range
fetches and arithmetic overflow. Subtracting the base, clamping indices or
assuming that a sparse draw touches `count` consecutive vertices changes
which vertices are fetched.

Derive per-vertex byte spans from the actual sparse indices and per-instance
spans from the divisor and instance count. A non-instanced draw still fetches
element zero of a positive-divisor attribute. Include the binding origin,
element offset, stride and format width in the bounds check. Capture failures
and truncated ranges leave the observation incomplete. The historical tests
separately exercised native indexed fetch, a synthetic replay with a nonzero
origin and an omitted-origin negative control. Authentic nonzero-origin
capture through the current live path remains unverified.

## Retained caller leads

The archived renderer investigations and the follow-up at `bd277442`
(`docs/eu4_macos_rendering_findings.md`) identify three paths beyond the
loading draw. Border mode-0 records keep a zero index value. Their record
`+0x04` is separate from the GL base vertex, and colour-state and VBO changes
split consecutive draws. Mesh rendering reaches the indexed draw at
`0x14c8404` from the subrecord loop in `CPdxMeshObject::RenderBuckets`
(`0x14c7da4`). The 0x50-byte `SFlushData` parent and 0xe8-byte mesh
subrecords have separate producers. Reusing the effect pointer can skip
effect state setup while the subrecord still binds object constants.
`CCountryNameCollection::RenderNames` calls the indexed draw at `0xe11647`
(return `0xe1164c`). Use these as caller identities for observations.
Keep rendering behavior driven by effective state and resources.

## Round-13 O/G/M capability completion (2026-12-21)

- **ABI confirmed at CPdxMapTerrainLayer::DrawTerrain:** O/G/M invocation 1
  caller return RVA `0x10d4e50` has `rsi=24576` (`0x6000`), `rcx=0` base,
  `rdx=0`, mode 4 (`GL_TRIANGLES`), master `+0x64=4225`, `+0x68=24576`;
  master snapshot also carries the non-default CCW front face `0x901`.
- **G:** `eu4_gl_live_draw_indexed` (site `draw_indexed`, 6-byte prologue
  `55 48 89 e5 41 57 41 56`) validates master/shader, falls back to
  `master+0x68` for nonpositive count, uploads dirty uniforms for all active
  shader slots, enables all four vertex attribute slots, and calls
  `glDrawElements` (base 0) or `glDrawElementsBaseVertex` (signed base).
- **M:** `eu4_metal_live_draw_indexed` replaces `0x15eaa77` (same 6-byte
  prologue), sharing `wrapper_draw_common` with `_GfxDraw`: count fallback from
  `master+0x68`, bound Metal index buffer from `_GfxSetIndexBuffer` with
  16-bit indices at offset 0, and backend `drawIndexedPrimitives` with native
  index count. The draw seam now supports all active shader uniform slots
  (up to 6; 64 vec4s per slot, compact staging up to 6 KiB), all four vertex
  streams (slot header pointer, offset, stride, canonical buffer index), up to
  16 program samplers with their bound textures/sampler headers, and
  per-program retained uniform snapshots in the adapter. M still refuses
  nonzero indexed base vertex, divisor/integer attribute layouts, >64
  vec4s/slot, >16 samplers, and unadmitted target/state conditions.
- **Evidence and exactness:** O `dsh-trace-col1q1fw` (artifact observation
  `cc86069f...`), G `dsh-trace-ny62_lca` (artifact `624ffe51...`), M
  `dsh-trace-bp0ffhmv` inv 1 (artifact `d1aef159...`, registers rdi/rsi/rdx/
  rcx/rax, handle/master memory, returned true). O↔G
  `.build/r13-draw-indexed-og`, O↔M `.build/r13-draw-indexed-om`, and G↔M
  `.build/r13-draw-indexed-gm` are all `exact` with `findings: []` and
  `excluded_offsets: []`.
- **Controls and frontier:** `renderer/engine/gfx_draw.hpp/.cpp` gained
  multi-uniform-slot, multi-vertex-stream, multi-sampler and indexed-draw
  fields; host controls pass arm64 307/0 and x86_64 311/0, and both arch
  `eu4-direct-workload --engine-draw-unit` controls pass (including new
  positive two-slot/two-stream/two-sampler prepare, commit, and clean retained
  reuse controls plus negative missing-binding, missing-stream, duplicate-unit
  and 17-sampler capacity refusals). Because the
  allowlisted `renderer/engine/gfx_draw.hpp` ABI was extended, note this
  validator AST/ABI update in the dossier before any future qualification
  (do not blindly `eu4_qualify`). After this replacement, exclusive-M capture
  `evidence:dsh-metal-w9ccsbp5/metal-live` advanced to 13,301 operations and
  discovered the next boundary at non-indexed `_GfxDraw` (`0x15ea789`, caller
  `0x150d8bb`, `CWrapWorldShadowMap::EndShadowScreenBlur`): the derived program
  does not reconcile the orientation of the render-target texture bound on
  unit 0 (`flip_v` is currently false while the texture is target-backed).

## Round-14 continuation past terrain replay (2026-12-21)

- Clean-HEAD capture `evidence:dsh-metal-nswnx4_v/metal-live` at checkpoint
  `1887391` confirmed the 13,301-op orientation boundary with zero GL traps and
  the same presented image (`c668b054...`).
- Experimental orientation capture `evidence:dsh-metal-_275w553/metal-live`
  (artifact `80bb132b...`) executed the shadow-blur orientation draw and
  stopped at a second terrain `_GfxDrawIndexed` caller `0x10d4e50`: live
  translation refused target-backed orientation through `sampler2D` function
  parameters. After porting the bounded sampler-parameter orientation rewrite
  to `renderer/metal/shader_translate.mm` (with a positive host control),
  capture `evidence:dsh-metal-bfdybiqa/metal-live` (artifact
  `5553d1f274b7cd63b3a4049289770855f91c1b3004c2b7cd287571a3826d3346`,
  0 GL traps/prohibited GL, presented image `c668b054...`) advanced
  13,304 → 13,544 operations; final build capture
  `evidence:dsh-metal-1gzcv3rk/metal-live` (artifact `ca658fe1...`) reproduces
  the advance and stops at non-indexed `_GfxDraw` caller `0x10d52fc`
  (`CPdxMapTerrainLayer::DrawWater`) with the anisotropic linear-minification
  boundary.
- **Round-15:** probe-backed anisotropy admission fix (linear minification
  applies anisotropy independently of magnification filter in macOS GL and
  Metal) let `evidence:dsh-metal-wg6_bfpo/metal-live` advance 13,544 → 13,558
  ops to `_GfxResolve`, and after O/G/M resolve work
  `evidence:dsh-metal-b1h6cvg2/metal-live` ran 897,948 operations without a
  boundary before the capture deadline. See `_GfxDraw.md` and `_GfxResolve.md`.
- Invocation-1 DrawIndexed O/G/M comparisons remain `exact` as recorded
  above. O/G invocation traces for the later shadow-blur/terrain/water calls
  are not established under the 120 s caller-filtered session cap; see
  [`_GfxDraw.md`](_GfxDraw.md#round-14-target-backed-orientation-continuation-2026-12-21).

## Open capability parity: `_GfxDrawIndexedInstanced` and caps[7] (2026-12-22)

Static research for `_GfxDrawIndexedInstanced` (`entry_rva: 0x15eac9c`)
establishes the original ABI and body: RDI is the handle, ESI is the signed
index count (nonpositive selects `master+0x68`), EDX is the instance count;
it flushes dirty uniforms across the shader slots, calls
`SShaderOpenGL::EnableVertexAttribArrays` when the shader/dirty flag requires
it, and finishes with `glDrawElementsInstancedARB(master+0x8 mode, count,
0x1403 GL_UNSIGNED_SHORT, 0, instanceCount)`. Direct static callers are
`CPdxMapTreeLayer::DrawTrees` (callsite `0x10d6900`, caller `0x10d630a`),
`CPdxMapTreeLayer::DrawTreesShadowPass` (`0x10d6dd7`, caller `0x10d69e6`),
`CPdxMeshObject::RenderNormals` (`0x14c8dee`, caller `0x14c8a02`) and
`CPdxParticleObject::RenderBuckets` (`0x14d4f12`, caller `0x14d475e`).
`renderer/live/eu4_metal_live.mm` has no replacement for this entry and
`renderer/engine/gfx_draw.cpp` rejects instance counts other than 1 and
divisor/integer layouts; `renderer/engine/gfx_init_metal.cpp` leaves caps[7]
zero, so EU4 avoids these callsites (`draw_trees=no`). Next work: acquire O
and G traces of a real `CPdxMapTreeLayer::DrawTrees` instanced call (O/G
origins, count, instance count, mode, index/vertex state), then extend
`GfxDrawInputs`/`Eu4DrawOperation`, the Metal draw encoder and attribute
descriptor for per-instance step/divisor, add O/G/M comparisons with a
material control, and only then set caps[7] in `gfx_init_metal.cpp`. The same
capability study is needed for caps[8] (nonzero indexed base vertex already
supported by O/G), caps[9] (instanced arrays/divisor) and caps[10]
(multisample/blit). Authentic startup/main-menu reachability check on
2026-12-22: O trace `dsh-trace-1_3b3oi1` at caller `0x10d630a`
(`CPdxMapTreeLayer::DrawTrees`, invocation 1, count 1, selectors
`handle=rdi:0:8`, `master=rdi:0:369:indirect`, registers `rdi,rsi,rdx,rax`)
and broad O trace `dsh-trace-nxz9367h` (same selectors, no caller filter) both
completed operationally (`operational.ok: true`) with `breakpoint_hit_count: 0`
and status `incomplete`: no `_GfxDrawIndexedInstanced` call occurs in the
startup/main-menu trace, so caps[7] instanced evidence also requires an in-map
session. Question `0dd9142a-786e-45d8-86e5-95eb7247f10d` was deferred without
O/G/M correspondence.

### Base-vertex reachability limit (2026-12-22)

Static search of `_GfxDrawIndexed` callers identified only
`CCountryNameCollection::RenderNames` (`caller_rva 0xe11136`, callsite
`0xe11647`, return caller `0xe1164c`) as a candidate nonzero-base-vertex
caller; other directly decompiled callers (`DrawTerrain`, `DrawBorders`,
`DrawInlandWater`, `RenderBuckets*`, `RenderNames` notes, `C2dPieChart::Render`,
`CPrimitivesContainer::Render`) pass zero in the visible call expressions.
The `RenderNames` pseudocode call is displayed as
`_GfxDrawIndexed(pGVar7, iVar14 * 6, iVar14 << 2, local_64)` while the
`_GfxDrawIndexed` body forwards its fourth parameter (`0x15eaa77`) to
`glewDrawElementsBaseVertex`; runtime register values are required to
disambiguate the third/fourth argument layout before implementing caps[8]
(`local_64` is a stack float, so the decompiler argument typing is not
authoritative).

Fresh authentic O trace `dsh-trace-ww8s7__o` (`gl`, entry `0x15eaa77`,
`caller_rva 0xe1164c`, invocation 1, count 1, selectors
`handle=rdi:0:8`, `master=rdi:0:369:indirect`, registers
`rdi,rsi,rdx,rcx,rax`) completed operationally (`operational.ok: true`) with
`breakpoint_hit_count: 0`, `caller_match_count: 0`, status `incomplete`:
the startup/main-menu trace never reaches `CCountryNameCollection::RenderNames`.
The question `2b7e921f-8ea1-424f-a421-7df944738393` was deferred without
O/G/M correspondence; `caps[8]` stays zero in M and no base-vertex M change
is claimed. Next access to this callsite requires an in-map session or
another reachable nonzero-base-vertex caller.

### caps[10] / 4× MSAA default regression re-check (2026-12-24)

Active investigation `6ff544ef-79ad-4876-997a-c8fcd2db3f14` re-observes terrain
`_GfxDrawIndexed` (`0x15eaa77`) invocation 1, caller
`CPdxMapTerrainLayer::DrawTerrain` return RVA `0x10d4e50`, with selectors
`handle=rdi:0:8`, `master=rdi:0:369:indirect`, registers `rdi,rsi,rdx,rcx,rax`.

- **Fresh observations:** O `dsh-trace-kgbqn2ve`, G `dsh-trace-yn8er53h`
  (artifact `733addd7…`, build_current true), M `dsh-trace-95olnsfe`
  (artifact `abf209a1…`, build_current true, `ops_executed=13287`,
  `present_count=70`, `boundary=null`, caps `0040000001010100000001`, zero
  traps/invariant failures/prohibited GL, presented image SHA-256
  `c668b054…`). All entry registers match (`rsi=24576, rcx=0, rdx=0, rax=8192`).
- **Reviewed comparisons (contract
  `321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`):**
  O/G `ffe93e76-7ba9-4b92-a15a-0f868c58f8cf`, G/M
  `64f4496e-77ad-4b3c-98c7-b78da943dc29`, O/M
  `bef34a9c-debe-4405-a960-dfd1d455d93d`; all **exact** for
  `indexed-draw-cpu-state`, findings `[]`, no exclusions.
- **Limits:** CPU draw state for this reachable terrain invocation is exact
  with the 4× MSAA default drawable active; GPU pixel output and later
  in-map/instanced/base-vertex invocations remain open.

### Window 19 current-artifact reviewed terrain indexed-draw refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the terrain `_GfxDrawIndexed`
  (`0x15eaa77`) invocation 1 at caller `0x10d4e50`
  (`CPdxMapTerrainLayer::DrawTerrain`) was re-established on current
  artifacts with selectors
  `registers:["rdi","rsi","rdx","rcx","rax"]`,
  `memory:["handle=rdi:0:8","master=rdi:0:369:indirect"]`: O
  `dsh-trace-kgbqn2ve` (reused authentic O), fresh G `dsh-trace-778nrzdc`
  (library `00235f76…`, entry registers `rsi=24576,rdx=0,rcx=0,rax=8192`),
  fresh M `dsh-trace-i1sk0i0n` (artifact `77362b8c…`, `ops_executed:13287`,
  `events:64`, `status:"initialized"`, `handoff_verified:true`,
  `boundary:null`).
- Reviewed exact comparisons (contract `28499874…`): O/G
  `27f84e41-c1d5-4d65-9402-3dfc75301377`, G/M
  `1be7310c-deb6-4ccb-82ce-ed971d97dede`, O/M
  `68bbd3d5-3cf7-43e1-8a18-737a2bdf5d47`, all effect
  `["indexed-draw-cpu-state"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `cd5ff227-d5c7-41b0-8713-31cd11df6785` full
  reviewed `ogm`; CPU indexed-draw state only (GPU pixels and later in-map /
  instanced / base-vertex invocations remain open).

### Window 25 pinned-save gameplay base-vertex and alpha-test support (2026-12-30)

- Translation of the retained pinned-save gameplay workload
  `evidence:dsh-capture-ge64d_ra/acquisition` into `.build/w32-translate`
  succeeded for all 27 programs. Exclusive M replay into
  `.build/w32-seq-metal` (`program:".build/w32-translate/program.json"`,
  observations `343:1,727:1,1108:1,1489:1`) initially returned
  `execution:"unsupported"`, exit 3, host `919a79e9…`, reason
  `operation 49 uses a nonzero base vertex`; `eu4_inspect` operation 49 is an
  indexed draw on the 4× MSAA drawable target-1.
- Implemented native nonzero indexed base-vertex forwarding: removed the
  M-only rejections in `renderer/engine/gfx_draw.cpp`,
  `renderer/live/eu4_metal_live.mm` and `renderer/metal/backend.mm`, and
  encoded the existing signed field through Metal's
  `drawIndexedPrimitives:...instanceCount:1 baseVertex:draw->draw.base_vertex
  baseInstance:0`. Shared effective-index range validation remains in
  `eu4_gfx_indexed_range`/workload admission. Rebuilt both Release archs: M
  library `e5da2f05…` → `edfb52b4…`. New
  `test_indexed_nonzero_base_vertex_matches_gl` passes exact GL/Metal output
  (base 3 selects a fullscreen triangle behind three degenerate vertices, so
  ignoring the base leaves black).
- Retried exclusive M replay into `.build/w32-seq-metal2`: it validated past
  operation 49 and stopped at the pre-existing alpha-test refusal. Binary
  search with `stop_after` showed `.build/w34-probe-231` completes while
  `.build/w34-probe-232` refuses: operation 232 is a translated `program-22`
  4-vertex triangle strip drawing two 48×48 textures with blend enabled,
  depth off, `alpha_test` enabled, `GL_GEQUAL` (`0x206`) reference 1.
- Added translated-fragment alpha-test support in
  `renderer/metal/backend.mm`: each translated fragment entry receives a
  per-draw `constant float4&` parameter at buffer 26 (reserved from vertex
  fetch bindings), and every entry `return` is rewritten to test clamped
  output alpha with all eight GL comparison operators and call
  `discard_fragment()` before returning. Reconstructed Sprite programs still
  refuse alpha test explicitly (`reconstructed Sprite` check), and reflection
  admits the extra read-only 16-byte buffer binding only for translated
  programs. New `test_alpha_test_discards_failed_fragments` covers all eight
  operators (`NEVER/LESS/EQUAL/LEQUAL/GREATER/NOTEQUAL/GEQUAL/ALWAYS`) exact
  GL/Metal against a two-draw green(0.75)/red(0.25) fixture.
- Rebuilt both Release archs: M library `edfb52b4…` → `acf90cfe…`, Metal host
  arm64 `4c062b4a…` → `36674173…`, x86_64 `1094addd…` → `3237f2d4…`, live
  hosts arm64 `df3f188d…` → `90fbced4…`, x86_64 `46dfaf17…` → `029843dd…`,
  direct-workload arm64 `ac09c932…` → `7a01e547…`; G `00235f76…` and GL host
  `b8d3849d…` unchanged. `tests.test_rendering` + `tests.test_trace` +
  `tests.test_live`: 241 tests OK, 12 skipped. Gating clear proof was
  refreshed after each rebuild and settled at `829596a6…` (see
  `_GfxClear.md`).
- Full exclusive M replay `.build/w37-seq-metal` now completes all 1,490
  operations in 4 submissions and produces four matched-input frame
  observations at operations 343/727/1108/1489 (SHA-256 `7a077eb3…`,
  `147c2860…`, `118bb684…`, `0ee58f1e…`). Diagnostic G↔M comparisons against
  `.build/w32-seq-gl2` (`5c0250ab…`, `19a5ad62…`, `052ec3b9…`, `6fb9b480…`;
  origins `lower_left` vs `top_left`, both `BGRA8`) are not exact: 313,188 /
  469,438 / 487,627 / 503,017 mismatched pixels, max channel error 34 / 34 /
  39 / 35, MAE 0.176371 / 0.245018 / 0.251601 / 0.260222, alpha mismatches 0.
  These are matched-input diagnostic residuals, not a settlement; G replay
  remains within 10,512–11,798 px of authentic O frames, so the next step is
  locating the earliest G/M divergence rather than attributing the final
  frames.
- Early boundary probes `.build/w38-early-{gl,metal}` (observations
  `9:1,34:1,49:1,60:1`), `.build/w39-ops-{gl,metal}` (`35,38,41,44,47,48`),
  `.build/w40-ops-{gl,metal}` (`36,37,38`) and `.build/w41-ops-{gl,metal}`
  (`39,40,42,43`, `stop_after:44`) localize the first visible G/M divergence:
  operations 9, 34, 35, 36, 37 all leave identical black target-1
  `137637b6…`; operation 38 is a translated `program-6` terrain draw
  (`count:24576`, uint16 `buffer-2`, short position/texcoord, base_vertex 0)
  and first differs: G `31cf77b8…` vs M `1a76fe33…`, 417 px, max 17,
  MAE 0.000254, alpha 0, extent x=1,y=554,w=167,h=520. Operation 41 reaches
  1,719 px, max 20, MAE 0.001109, alpha 0, extent x=1,y=554,w=989,h=551.
  Operation 43 is the translated `program-8` WATER pass (4-vertex strip,
  13 textures, 3 uniform blocks, RGB-only color mask, alpha blend
  `SRC_ALPHA/ONE_MINUS_SRC_ALPHA`, `LEQUAL` depth test/write, cull back,
  base_vertex 0) and raises the residual to G `1ceaa9f3…` vs M `a43b6f59…`,
  310,473 px, max 17, MAE 0.268438, alpha 0, extent x=0,y=550,w=994,h=555.
  Operations 43, 44, 47, 48 and 49 retain the same target-1 hashes on each
  side, so operation 49 (the translated `program-10` nonzero base-vertex
  border draw) adds no target-1 change; operation 60 changes both hashes but
  keeps the same extent and 310,335 px residual. At op42 immediately before
  the water draw, `.build/w42-tgt-{gl,metal}` observes target-3 exact 0 px and
  target-0 differing only 8,141 px max 1 (alpha 0), while target-1 is
  1,719 px max 20, so the 310,473-px jump arises inside the program-8 water
  pass rather than from a shadow-map input. M-only op43 controls replacing
  program-8 waterHeight constant division with reciprocal multiply
  (`.build/w43-water-div-metal2`), fragment `fast::` with `metal::`
  (`.build/w43-water-metalnorm-metal`), and fragment `powr(` with
  `metal::pow(` (`.build/w43-water-pow-metal`) are byte-identical to M
  `a43b6f59…`.
  The dominant frame residual therefore enters through the water pass (with
  small earlier terrain precision differences), consistent with the previously
  documented legacy-GL vs Metal water/varying-interpolation precision frontier
  rather than base-vertex or alpha-test admission. Retained wmq op272 has
  alpha_test disabled and shares the base 11-sampler water family (without
  ge64d's two extra province samplers), so Window 21's retained water negatives
  corroborate this attribution. A current-host single-sample control
  (`.build/w45-wmq-s1-{gl,metal}` on `.build/w23-wmq-s1`, target-1 samples=1)
  gives wmq water op272 929,102 px / max 101 / MAE 1.045114 vs 930,369 px /
  max 75 / MAE 1.044755 at 4× (`.build/w46-wmq-op272-{gl,metal}`), so the
  water-pass residual is independent of MSAA resolve. Attribution still needs
  matched-input water controls or an approved interpolation/rasterizer
  compatibility path before any frame-settlement claim.
