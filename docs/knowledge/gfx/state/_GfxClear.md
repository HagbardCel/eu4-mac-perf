# `_GfxClear`

entry_rva: `0x00000000015ea552`
name: `_GfxClear`
instruction_count: 96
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

Non-logging calls, in first-seen order: `_glDepthMask`, `_glStencilMask`, `_glScissor`, `_glEnable`, `_glColorMask`, `_glClearColor`, `_glClear`, `_glColorMask`, `_glDisable`, `_glDepthMask`, `_glStencilMask`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 96 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_glDepthMask` at instruction `0x00000000015ea5ad`. Non-logging calls, in first-seen order: `_glDepthMask`, `_glStencilMask`, `_glScissor`, `_glEnable`, `_glColorMask`, `_glClearColor`, `_glClear`, `_glColorMask`, `_glDisable`, `_glDepthMask`, `_glStencilMask`.
- `inferred`: Forces depth and stencil masks writable, optionally applies a scissor from the master viewport, sets a color mask and clear color from the argument, calls glClear with a mask built from the flags, then restores the color mask, depth mask, and stencil mask from the master.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Verified live contract and authentic input (2026-12-11)

Authentic original acquisition `dsh-trace-4zbqx12u` (mode `gl`, session
2026-12-11T07:36:27Z–08:06:27Z) reached `_GfxClear` at invocation 1. The
return address is `0xedfbef` in `CEU3Graphics::ShowBasicLoadText` (`0xedfaf8`).
The intervening `CGraphics::ClearScene` (`0x149daac`) tail-jumps to `_GfxClear`,
so `0xedfbef` is the `ClearScene` callsite return address in
`ShowBasicLoadText`. The earlier attribution to
`CEU3Graphics::LoadLoadingScreens` is corrected.

Observed inputs: `ESI = 7` (colour, depth and stencil) and `RDX = 0` (no colour
pointer). The entry observation establishes the selected branch; it does not
observe the effective `glClearColor` arguments. Those arguments follow from the
pinned body below rather than from the trace.

The pinned body's null-colour default is `(0,0,0,1)` — `R`, `G` and `B` are
zeroed locals and `A = 0x3f800000`; the argument pointer is used only when
non-null. This is static-verified from the retained instruction bytes.

**Correction (applied 2026-12-11).** The reconstructed translator and the
retained checkpoint witness used `(0,0,1,0)`. That was the reconstruction's
declared operation, not an original observation; it disagreed with the pinned
default and the authentic input. `renderer/engine/gfx_clear.cpp` now uses the
pinned `(0,0,0,1)` default; the supported domain still refuses a non-null
caller colour, and the original's colour-copy semantics remain documented but
not implemented. The
checkpoint admission requires the corrected operation and verifies that the
retained BGRA8 image is uniform and equals the declared colour. Historical blue
checkpoints remain admissible only through a checkpoint-only exception bound to
their exact retained witness digests; they stay valid for their own artifacts
and are not original-equivalence evidence. An after-clear continuation must
satisfy the corrected contract without that exception. Corrected checkpoint
`dsh-metal-lomln42l`
retains a uniform black image (`137637b6…`); the continuation
`dsh-metal-bk73ccxq` reaches `_GfxSetVertexBuffers` with the same image.

Verified body effects, in order: flags bit 1/2/4 map to GL `0x4000`/`0x100`/
`0x400`; the scissor is read from master `+0xbc/+0xc0/+0xb0/+0xac`; the scissor
test is enabled iff `master+0x60 == 0`; the colour mask is forced to
`(1,1,1,1)` and restored from `master+0x2c..0x2f`; the colour is the argument or
the `(0,0,0,1)` default; `glClear`; the scissor test is disabled iff
`master+0x60 == 0`; the depth mask is forced to 1 iff `master+0x31 == 0` and then
back to 0; the stencil mask is forced to `0xffffff` iff `master+0x40 == 0` and
then back to 0. The body does not call `glClearDepth`/`glClearStencil`; it
therefore uses the currently effective GL clear values. The initial values are
depth `1.0` and stencil `0`, but this body does not establish that no earlier
operation changed them. The supported `1.0 / 0` domain requires prior
initialization or effective-state evidence; the stencil write mask likewise
does not establish the attachment's actual bit width.

## Reached offscreen-clear boundary and completion (2026-12-20)

- **Initial boundary:** Clean exclusive-M capture
  `evidence:dsh-metal-uewq_2cc/metal-live` (artifact `a767b022...`, presented
  image preserved, 64 events) reached `_GfxClear` (`0x15ea552`, caller
  `CBitmapFont::RenderToTexture` return RVA `0x146e986`) after 4,680 ops.
  Immediately before it, M logged `render_target_created`
  (`w=629 h=286 fmt=11 depth=0 texture=434 target=4`) and
  `render_target_bound` (`w=629 h=286 target=5 target_index=4`); the clear
  wrapper stopped at boundary with "clear targets an unregistered render
  target".
- **Offscreen clear capability completed:** The offscreen clear path now
  resolves the registered nondefault target (629×286, depth=0) with the
  canonical backend target index and translates the supplied colour/extent
  without constructing a default-target checkpoint or an attachment-less
  depth pass. `gfx_clear_translate` rejects zero masks (`flags == 0`) and
  negative scissor origins (`x < 0 || y < 0`), and `compare_clear` refuses
  non-null colour pointers whose `color` region was not captured
  (`incomplete`). Default-target `ShowBasicLoadText` (`target=0`, 1728×1117,
  `color=NULL`) traces O `dsh-trace-a5s06crk` inv 2 ↔ G `dsh-trace-360uja0p`
  inv 2 ↔ M `dsh-trace-bw5935mz` inv 2 are `exact` (`.build/r12-clear-2-og`,
  `.build/r12-clear-2-om`, `.build/r12-clear-2-gm`). M capture
  `dsh-metal-fitmll_y/metal-live` (artifact `dacb8e3f...`) advanced from
  4,680 to 4,681 ops past the offscreen `_GfxClear` (`caller 0x146e986`) and
  stopped at `_GfxSetRasterizerState`.
- **Round-13 trace status:** M trace `dsh-trace-qakng0ng` (artifact
  `7021fa76...`, inv 71, caller `CBitmapFont::RenderToTexture` return RVA
  `0x146e986`, selectors master `rdi:0:304:indirect`, color `rdx:0:16`) captured
  the offscreen 629×286 clear with entry `rsi=1`, color bytes all zero and
  master preserved. O/G caller-filtered attempts
  (`dsh-trace-rb8lcvrn`, `dsh-trace-4m3xhbuh`, `dsh-trace-0wujwe_k`,
  `dsh-trace-dl39xxov`) stopped incomplete after 35/28 hits because the 120 s
  trace session cap expires before global hit 71; no O/G trace at this caller
  exists yet, so O/M and G/M exactness for the offscreen clear must not be
  claimed.
- **Round-16 O/G/M caller-gated completion (2026-12-21):** With the T1 direct
  `E8` callsite gate, fresh traces at caller `0x146e986`
  (`CBitmapFont::RenderToTexture`) matched on invocation 1 with
  `caller_match_count=1`: O `dsh-trace-6bgrixaf` (entry `rsi=1`, non-null zero
  colour at `rdx`), G `dsh-trace-n88wvfm7` (artifact `eeef0dd...`,
  `build_current: true`) and M `dsh-trace-_thx_rtr` (artifact `4b9119...`,
  `build_current: true`, Metal report `status: initialized`, 4,680 ops). The
  same selectors `master=rdi:0:304:indirect` and `color=rdx:0:16` are used in
  reviewed comparisons O/G `8dae4d06-d82e-4fe6-8e33-03ee79359c70`, O/M
  `c5ab1b8f-011a-499d-9a8d-b14058574bc9` and G/M
  `840d84fa-4785-4cdc-9c8a-eb6ca98ec262`: all `exact` for
  `clear-input-and-preservation`, no findings/excluded offsets, master and
  colour memory preserved. This closes the offscreen 629×286 caller O/G/M input
  and preservation gap previously blocked by the 120 s global-hit limit; actual
  target pixel content of this clear remains unobserved by the trace contract.
- **Limits:** M checkpoint readback remains default-target-only; the
  default-target O/G/M clear path remains the established `(0,0,0,1)`
  full-window contract. Offscreen scissored/partial clears, non-null colour mask
  variants and target destruction beyond the reached `depth=0` path were not
  separately observed.
- **caps[10] / 4× MSAA default regression re-check (2026-12-24, investigation
  `a93262e0-1825-40df-b363-05287412ba7f`):** fresh O `dsh-trace-02s9irjk`, G
  `dsh-trace-eznh9c_7` (artifact `733addd7…`, build_current true) and M
  `dsh-trace-ywngz8q4` (artifact `abf209a1…`, build_current true, 4,680 ops,
  `present_count=70`, caps `0040000001010100000001`, `boundary=null`, zero
  traps/invariant failures/prohibited GL, presented image SHA-256 `c668b054…`)
  at the same caller/selectors. Reviewed comparisons O/G
  `c7a594d3-ee76-469f-9008-85a8db5690db`, G/M
  `dec5d756-8330-420c-a7e8-55b12f5b18c5` and O/M
  `2f7e7068-c0d0-4ab2-937a-857692d72d74` are all exact for
  `clear-input-and-preservation` (contract
  `321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`),
  findings `[]`, no exclusions; target pixel content of this offscreen clear
  remains unobserved.

## Reviewed `clear-target-pixels` GPU settlement (2026-12-28)

Question `a5887f44-4c9e-4aaa-93ea-585c67dd6495` (`clear-target-pixels`,
`_GfxClear` entry `0x15ea552`, caller `0x146e986`, effect occurrence 1 for
`gl`, `gl-live` and `metal-live`) is settled with **reviewed** provenance.
Fresh candidate-current captures at branch `candidate` checkpoint `5b9a42b`
(comparator revision `2d68989d24efe67e5d58296b06e6e32e83cbffbf`, contract
`83ed8e6c87d6e499a080e39f773ed3230d0def12d9266fb1ec3cf139be8a662b`):

- **O:** `evidence:dsh-capture-bx1prvxh/acquisition` (`mode: gl`, original
  capture library `3936fbe0…`, `observed-0-post.bgra`, 629×286 BGRA8/lower_left,
  SHA-256 `7565a5df0e434bdd7f33fc140939d95acc08474b7e316f5d23372eb4fbaa1759`,
  observation SHA-256 `681a116b…`).
- **G:** `evidence:dsh-gl-9w8_sjal/gl-live` (`mode: gl-live`, site `clear`,
  library `733addd7…`, `observed-0-post.bgra`, 629×286 BGRA8/lower_left, same
  pixel SHA-256 `7565a5df…`, observation SHA-256 `4199c7e5…`).
- **M:** `evidence:dsh-metal-yx4bg7m7/metal-live` (`mode: metal-live`, library
  `7d9a1eb3…`, `observed-0-post.bgra`, 629×286 BGRA8/top_left, same pixel
  SHA-256 `7565a5df…`, observation SHA-256 `f361a787…`, launch SHA-256
  `8707ceda…`). Selection `{start_clear: 1, caller_rva: "0x146e986",
  submissions: 1, max_bytes: 2147483648}`; `operational.ok/settled: true`,
  `scientific.status: "workload_observed"`, `ops_executed: 13573`, retained
  workload verified. An initial M request without explicit `max_bytes`
  (`evidence:dsh-metal-b5kzrphr/metal-live`) stopped operationally settled at
  93 ops with scientific problem `Metal presentation evidence: the candidate
  workload was not retained: byte_limit` and produced no image; the fresh
  request with the 2 GiB byte bound supplied the image above.

Every frame verifies as `kind: "clear"` with identical canonical
`eu4-clear-witness/v1`: `operation: "full-color-clear"`, `mask: 16384`
(`GL_COLOR_BUFFER_BIT`), `color: [0,0,0,0]`, `color_mask: [1,1,1,1]`,
`affected_channels: ["red","green","blue","alpha"]`, scissor enabled with box
`[0,0,629,286]`, target role `render-target`, 629×286, `internal_format: 32856`
(RGBA8), `samples: 1`, color bits `[8,8,8,8]`, no depth/stencil, and anchor
`{entry: "_GfxClear", caller: "0x146e986", invocation: 1}`. All three reviewed
frame comparisons are exact with 0 mismatched pixels/channels over 179,894
pixels and 0 alpha mismatches: O/G `993fa0a4-4d73-4b8d-9666-7def090e8ee4`,
G/M `baa9fae5-ec6c-4d05-a4f5-dd67a96ed7da`, and O/M
`03f17b15-1588-42cb-9e02-8cd418920cf4`. `eu4_progress settle` accepted the
reviewed correspondence set, recording dossier
`docs/knowledge/gfx/state/_GfxClear.md`.

This establishes direct GPU target pixels for the reached offscreen
629×286 full-color clear under the one-sample render-target path. It does not
extend to partial/scissored clears, non-default color masks, depth/stencil
async clears, MSAA clear resolution, or target destruction beyond this path.

## Default-drawable 4× MSAA `clear-target-pixels` admission limit (2026-12-28)

Question `9058b8fc-01ae-4b40-996d-8efb36e8099c` (`clear-target-pixels`,
entry `0x15ea552`, caller `0xedfbef`, effect occurrence 1 for `gl`, `gl-live`
and `metal-live`) was reacquired on clean candidate `777e976` under the fixed
owner-termination attribution (reviewed comparator revision
`5768da226751c5937c01de8fee8d7d58c0c83db6`). The fresh direct clear selections
used `{start_clear: 1, caller_rva: "0xedfbef", submissions: 1,
max_bytes: 2147483648}`.

- **O:** `evidence:dsh-capture-f_14whpa/acquisition` (`mode: gl`, original
  capture library `3936fbe0…`, `observed-0-post.bgra`, observation SHA-256
  `562ad8ede6cbe8ececf7bdb35cd9b5d71a1c57c308bc32c5fdf0f0fe4bc8aa03`,
  workload SHA-256
  `d14867334fb36588142148d689dec5b7987b1c5447f95303e120ad23889eb4fa`).
  Operational `ok: true`, `status: complete`, `submission_count: 1`, and the
  loading-screen owner SIGKILL is now correctly attributed (`cleanup.sigkill:
  true`, `terminated_by_owner: true`) rather than an operational failure.
- **G:** `evidence:dsh-gl-ac1lt0yr/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…`, build current at `777e976`, observation
  SHA-256 `f595b51cfaf4e492ec707caeb765db3533640e56602149b8cfd7e1c667459bc9`,
  same workload SHA-256). Operational `ok: true`, `status: complete`.
- **M (exploratory, no reviewed credit):**
  `evidence:dsh-metal-2arpiy9t/metal-live` (`mode: metal-live`, candidate
  library `63de1e95…`, build current at `777e976`, direct observation caller
  `0xedfbef`, `clear_invocation: 1`, operational `ok: true`,
  `status: initialized`, `ops_executed: 60`, observation SHA-256
  `cb2d756edccc5a436f098c2bbd6daf0ad90caa82b8793f47244c29d07a91561e`,
  workload SHA-256
  `eb3208cfea3bcfca5899236a80fb5dfd8fe2c2981a989b9a8e6dbd32a1612cf9`).
  Acquired with an explicit exploratory question because reviewed O/G
  `clear-target-pixels` admission cannot produce a record for this target.
- **Observed pixels and canonical situation:** all three retained
  `observed-0-post.bgra` files are 1728×1117 BGRA8 with identical SHA-256
  `137637b6a69b02841cdd04a748ab6cdcb739299bd10b934b2e1bf4ea571524ba`, a
  uniform opaque black image (`00 00 00 ff`). Each canonical workload target is
  `drawable: true`, `samples: 4`, RGBA8 (32856), depth 32/stencil 8,
  `color_bits: [8,8,8,8]`; the clear operation has `mask: 17664`
  (color|depth|stencil), `color: [0,0,0,1]`, `color_mask: [1,1,1,1]`, and
  scissor `[0,0,1728,1117]` enabled.
- **Reviewed comparisons are diagnostic exact pixels but have no GPU effect
  record:** `eu4_compare` on O/G, O/M and G/M each reports `exact: true`, 0
  mismatched pixels/channels, maximum channel error 0, MAE 0, and 0 alpha
  mismatches over 1,930,176 pixels. However each returns no `gpu_effect`,
  `correspondence.execution_boundary: "unestablished"`, `boundary: null`, and
  no progression observation ID. The cause is
  `tools/capture.py::_clear_effect_witness`, which rejects the default
  drawable because its truthful `target.samples` is 4 while reviewed clear
  witness admission requires `samples == 1`. `_gpu_clear_witness_valid`
  itself admits positive sample counts and accepts the full-color
  `[8,8,8,8]` witness; a truthful `samples: 4` witness computed for each of
  O/G/M is identical and valid, but the admission never builds or retains it.
  Distinguished from the settled one-sample offscreen clear (`a5887f44`, 629×286,
  `samples: 1`).
- **Disposition:** deferred without correspondence because the current
  reviewed comparator admission cannot bind a multi-sample clear witness.
  Required next evidence is an operator-approved extension of reviewed clear
  witness admission for multi-sample drawables (or an admitted equivalent
  observation channel); the identical retained pixels and truthful witness
  fields are diagnostic only and do not substitute. Limits unchanged: no
  claim for partial/scissored clears, non-default masks, depth/stencil-only
  clears, or resolve content parity.

## Depth-attached offscreen color+depth `clear-target-pixels` settlement (2026-12-28)

Question `fd6d6fc6-716d-4f8c-bbe6-bf8688d361b0` (`clear-target-pixels`,
`_GfxClear` entry `0x15ea552`, caller `0x150d6eb`
`CWrapWorldShadowMap::BeginShadowScreenBlur`, effect occurrence 1 for `gl`,
`gl-live` and `metal-live`) is settled with **reviewed** provenance under the
reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`).
Static decompilation of `0x150d690` shows the caller binds
`*(this+0x1d0)`, substitutes `pDefaultClearColor` for a null `param_2`, calls
`_GfxClear(ctx, 3, param_2)`, and sets `*(this+0x22d)=1`. The captured
canonical operation is a direct clear with `mask: 16640` (`0x4000` color |
`0x100` depth), `color: [1,1,1,1]`, `color_mask: [1,1,1,1]`, full scissor
`[0,0,1728,1117]`, `depth: 1`, `stencil: null`, target `render-target` 1728×1117 RGBA8 (`32856`),
`samples: 1`, `depth_bits: 32`,
`stencil_bits: 0`, `color_bits: [8,8,8,8]`, `srgb: false`.

- **O:** `evidence:dsh-capture-lcsneys8/acquisition` (`mode: gl`, original
  capture library `3936fbe0…`, `observed-0-post.bgra`, 1728×1117 BGRA8,
  `origin: lower_left`, SHA-256
  `577573f003fb348355d0ae287b17b2fdaac29e208dae1048e15ad94556153191`,
  observation SHA-256 `b4623e93…`, request SHA-256 `f0e798de…`,
  workload SHA-256 `d78e5331…`, prefix SHA-256 `caa9bee0…`). Selection
  `{start_clear: 1, caller_rva: 22075115, submissions: 1, duration_ms: 120000,
  max_bytes: 2147483648}`.
- **G:** `evidence:dsh-gl-ley6cqxy/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, current at
  `93422ee`, same image SHA-256 `577573f0…` and lower-left origin,
  observation SHA-256 `182db640…`, request SHA-256 `6139b22e…`, workload
  SHA-256 `d78e5331…`, prefix SHA-256 `caa9bee0…`). Operational
  `ok: true`, `status: complete`.
- **M:** fresh current-build capture
  `evidence:dsh-metal-4t8cvn94/metal-live` (`mode: metal-live`, candidate
  library `9186ec43…`, `build_current: true`, head `93422ee`, same image
  SHA-256 `577573f0…` and 1728×1117 BGRA8 top-left origin, observation
  SHA-256 `235e7fa0…`, request SHA-256 `effc8cbc…`, workload SHA-256
  `473179c1…`, prefix SHA-256 `9a21da47…`, launch SHA-256 `2732b185…`).
  Operational `ok: true`, `settled: true`, `process_outcome: terminated`;
  scientific `status: workload_observed`, `problems: []`, `ops_executed:
  13573`, direct observation `caller_rva: 0x150d6eb`,
  `clear_invocation: 1`. The earlier M acquisition `dsh-metal-ela0uz5f`
  matched the same pixels but used pre-PR-#383 library `8ac49d09…` and is
  superseded by this current-build capture for reviewed admission.
- **Canonical witness and pixels:** all three frames verify as
  `kind: "clear"` with identical `eu4-clear-witness/v1`
  (`operation: "full-color-clear"`, `mask: 16640`, `color: [1,1,1,1]`,
  `color_mask: [1,1,1,1]`, `depth: 1`, `stencil: null`, enabled scissor
  `[0,0,1728,1117]`, `target` role `render-target` 1728×1117
  `internal_format: 32856`, `samples: 1`, `depth_bits: 32`,
  `stencil_bits: 0`, `color_bits: [8,8,8,8]`, `srgb: false`,
  `framebuffer_srgb: false`, anchor `{entry: "_GfxClear", caller:
  "0x150d6eb", invocation: 1}`). Every retained image is the uniform opaque
  white image (`ff ff ff ff` bytes). O/G and G/M and O/M reviewed comparisons
  `3cbbe6d4-993f-4912-8cfe-b4e4ec076a6d`,
  `f5e1645a-d947-412c-bb71-d082285e9a2d` and
  `5a88c9d3-c383-4693-a007-741afcf38cb5` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 1,930,176
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's canonical workload
  serializes inactive state fields as zeros, so its `workload_sha256`
  differs from O/G; correspondence is established by the identical
  clear witness and effective clear inputs, not by JSON byte equality.
- **Scope limits:** this settles the reached one-sample depth-attached
  offscreen clear whose color target is fully cleared with full color mask
  and full scissor at caller `0x150d6eb`. It establishes color-target pixels
  only; depth-buffer contents are not observed by `clear-target-pixels`.
  Partial/scissored clears, non-default color masks, depth/stencil-only
  clears, MSAA clear resolution, and resolve content parity remain outside
  this claim.

## Revalidated CPU-input correspondence under current comparator contract (2026-12-28)

Question `9c790dd1-eac1-4053-b39b-478077da142b` (`clear-input-and-preservation`,
entry `0x15ea552`, caller `0x146e986`, invocation 1 for `gl`, `gl-live`, and
`metal-live`) became the active investigation when the previous settlement was
reopened after the reviewed comparator contract SHA changed
(`7c860aa5db67b78fbf191a161186df1d9cf4d766d0bed02ae13339e7826bee92`,
comparator revision `5768da226751c5937c01de8fee8d7d58c0c83db6`).

- **O:** retained authentic trace `dsh-trace-02s9irjk` (`_GfxClear` invocation
  1, caller `0x146e986`, selectors `master=rdi:0:304:indirect`,
  `color=rdx:0:16`, registers `rdi,rsi,rdx`; `rsi=1`, `rdx=0`, colour memory
  preserved, master preserved).
- **G:** retained `dsh-trace-eznh9c_7` (`gl-live`, replacement
  `eu4_gl_live_clear`, site `clear`, library
  `733addd790bc2b2ec46e9fda31ea04237522c9b8d32d99565bc61ab67693d5a7` equal to
  the current build, `build_current: true`).
- **M:** fresh `dsh-trace-y5vwzjxd` (`metal-live`, replacement
  `eu4_metal_live_clear`, library
  `63de1e951e87f913f23d7104d8367eef39051f046e7be2a3a202df3ec7770bdb` equal to
  the current build, `build_current: true`, head `777e976`,
  `ops_executed: 4680`, operational `ok: true`, returned true at return
  `0x146e986`, `caller_match_count: 1`).
- **Reviewed results:** O/G
  `a5f1c1ce-5fd5-4d41-a7c2-de6cd86c112e`, G/M
  `555e5f97-2cc1-4674-ab9c-aaea9a7c3c8e`, and O/M
  `161fb18c-400e-4d73-824b-1a5b4cd6ee16` are all **exact** for
  `clear-input-and-preservation`, findings `[]`, excluded offsets `[]`.
  The fresh M trace restores current-library applicability; later-frame and GPU
  pixel/content limits above remain open.

## Default-drawable 4× MSAA `clear-target-pixels` settlement (2026-12-28)

The earlier deferral `9058b8fc-01ae-4b40-996d-8efb36e8099c` was caused by the
old `samples == 1` clear-witness admission; merged PR #383 replaced it with
`ADMITTED_CLEAR_SAMPLES = (1, 4)` in `tools/capture.py`, so the retained O/G
frames and a fresh current-build M capture were re-evaluated under the
reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`).

Question `f30f76ad-f9ec-424c-9c32-4262469f08cb` (`clear-target-pixels`,
entry `0x15ea552`, caller `0xedfbef`, effect occurrence 1 for `gl`,
`gl-live` and `metal-live`) is settled with **reviewed** provenance:

- **O:** `evidence:dsh-capture-f_14whpa/acquisition` (`mode: gl`, original
  capture library `3936fbe0…`, `observed-0-post.bgra`, 1728×1117 BGRA8,
  `origin: lower_left`, pixel SHA-256
  `137637b6a69b02841cdd04a748ab6cdcb739299bd10b934b2e1bf4ea571524ba`,
  observation SHA-256 `562ad8ed…`, request SHA-256 `a2e68f13…`, workload
  SHA-256 `d1486733…`, prefix SHA-256 `3beed684…`, launch SHA-256
  `ee2bccb6…`).
- **G:** `evidence:dsh-gl-ac1lt0yr/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, same image
  SHA-256 `137637b6…`, observation SHA-256 `f595b51c…`, request SHA-256
  `879c5982…`, workload SHA-256 `d1486733…`, prefix SHA-256 `3beed684…`,
  launch SHA-256 `ed8760f0…`). Operational `ok: true`, `status: complete`.
- **M:** fresh current-build capture
  `evidence:dsh-metal-7xfj4cez/metal-live` (`mode: metal-live`, candidate
  library `9186ec43…`, `build_current: true`, head `93422ee`, same image
  SHA-256 `137637b6…`, 1728×1117 BGRA8 top-left origin, observation SHA-256
  `e3398db1…`, request SHA-256 `9b71960a…`, workload SHA-256 `eb3208cf…`,
  prefix SHA-256 `85a759a4…`, launch SHA-256 `700676cc…`). Operational
  `ok: true`, `settled: true`, `process_outcome: terminated`; scientific
  `status: workload_observed`, `problems: []`, `ops_executed: 60`, direct
  observation `caller_rva: 0xedfbef`, `clear_invocation: 1`. The earlier
  exploratory M acquisition `dsh-metal-2arpiy9t` matched the same pixels but
  used pre-PR-#383 library `63de1e95…` and is superseded by this current-build
  capture for reviewed admission.
- **Canonical witness and pixels:** all three frames verify as `kind:
  "clear"` with identical `eu4-clear-witness/v1` (`operation:
  "full-color-clear"`, `mask: 17664` = color `0x4000` | depth `0x100` |
  stencil `0x400`, `color: [0,0,0,1]`, `color_mask: [1,1,1,1]`, `depth: 1`,
  `stencil: 0`, enabled scissor `[0,0,1728,1117]`, `target` role `drawable`,
  1728×1117 `internal_format: 32856`, `samples: 4`, `depth_bits: 32`,
  `stencil_bits: 8`, `color_bits: [8,8,8,8]`, `srgb: false`,
  `framebuffer_srgb: false`, anchor `{entry: "_GfxClear", caller:
  "0xedfbef", invocation: 1}`). Every retained image is the uniform opaque
  black image (`00 00 00 ff` bytes). Reviewed comparisons O/G
  `148caf6a-566d-415d-b1da-5b2631f38766`, G/M
  `d1a95d5f-a8d4-4919-bc42-61fbe733efa0` and O/M
  `fab8a54a-3974-43d5-9496-0fb06634a2b9` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 1,930,176
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's workload SHA differs
  from O/G because Metal serializes inactive state as zeros; correspondence
  is established by the identical clear witness and effective clear inputs.
- **Scope limits:** this settles color-target pixels for the reached
  default-drawable 4× MSAA color+depth+stencil clear with full color mask and
  full scissor at caller `0xedfbef`. It does not observe depth/stencil buffer
  contents, does not establish MSAA resolve destination content parity, and
  does not extend to partial/scissored clears or non-default color masks.

## Depth-attached offscreen RGB8 `clear-target-pixels` settlement (2026-12-28)

Question `a8f34d79-0624-49ce-adec-2ad05e5eeffe` (`clear-target-pixels`,
entry `0x15ea552`, caller `0x10c86cf` `CPdxMap::RenderRefraction`, effect
occurrence 1 for `gl`, `gl-live` and `metal-live`) is settled with
**reviewed** provenance under the reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`). The
caller's `_GfxCreateRenderTargetTexture` invocation 37 creates the reached
1728×1117 format-9 RGB8 target (`internal_format: 32849`, `color_bits:
[8,8,8,0]`, depth 32, samples 1, `role: render-target`), then calls
`_GfxClear` with `mask: 16640` (`0x4000` color | `0x100` depth), non-null
colour `[0,0,0,0]`, full scissor `[0,0,1728,1117]`, depth `1`, stencil
`null`.

- **O:** `evidence:dsh-capture-9ci45r43/acquisition` (`mode: gl`, original
  capture library `31e1560e…`, `observed-0-post.bgra`, 1728×1117 BGRA8,
  `origin: lower_left`, pixel SHA-256
  `137637b6a69b02841cdd04a748ab6cdcb739299bd10b934b2e1bf4ea571524ba`,
  observation SHA-256 `dbce558b…`, request SHA-256 `e9fe9555…`, workload
  SHA-256 `a79205d6…`, prefix SHA-256 `c0b692cd…`, launch SHA-256
  `e2c7d863…`).
- **G:** `evidence:dsh-gl-0_nkp_oi/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, same image
  SHA-256 `137637b6…`, observation SHA-256 `b0f46ec0…`, request SHA-256
  `1797ba53…`, workload SHA-256 `a79205d6…`, prefix SHA-256 `c0b692cd…`,
  launch SHA-256 `c2574bff…`). Operational `ok: true`, `status: complete`.
- **M:** fresh current-build capture
  `evidence:dsh-metal-gdb_mk9v/metal-live` (`mode: metal-live`, candidate
  library `9186ec43…`, `build_current: true`, head `93422ee`, same image
  SHA-256 `137637b6…`, 1728×1117 BGRA8 top-left origin, observation SHA-256
  `89c77ec9…`, request SHA-256 `c26ad352…`, workload SHA-256 `5e68f6df…`,
  prefix SHA-256 `952d279c…`, launch SHA-256 `af6dd14e…`). Operational
  `ok: true`, `settled: true`, `process_outcome: terminated`; scientific
  `status: workload_observed`, `problems: []`, `ops_executed: 14431`, direct
  observation `caller_rva: 0x10c86cf`, `clear_invocation: 1`.
- **Canonical witness and pixels:** all three frames verify as `kind:
  "clear"` with identical `eu4-clear-witness/v1` (`operation:
  "full-color-clear"`, `mask: 16640`, `color: [0,0,0]`, `color_mask:
  [1,1,1]`, `affected_channels: ["red","green","blue"]`, `depth: 1`,
  `stencil: null`, enabled scissor `[0,0,1728,1117]`, `target` role
  `render-target` 1728×1117 `internal_format: 32849` RGB8, `color_bits:
  [8,8,8,0]`, `samples: 1`, `depth_bits: 32`, `stencil_bits: 0`, `srgb:
  false`, `framebuffer_srgb: false`, anchor `{entry: "_GfxClear", caller:
  "0x10c86cf", invocation: 1}`). Every retained image is the uniform opaque
  black image (`00 00 00 ff` bytes; absent alpha resolves to 255 on readback).
  Reviewed comparisons O/G
  `a3fd8d93-5d70-4f1f-bd39-6174ef855eec`, G/M
  `ef4649e1-ae24-4642-8e99-d0f85e77d945` and O/M
  `da8898b8-e21e-45b7-8c07-2c89657c2e69` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 1,930,176
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's workload SHA differs
  because Metal serializes inactive state as zeros; correspondence is
  established by the identical clear witness and effective clear inputs.
- **Scope limits:** this settles RGB8 color-target pixels for the reached
  one-sample depth-attached clear with full color mask and full scissor at
  caller `0x10c86cf`. Depth-buffer contents remain unobserved, and
  partial/scissored clears, non-default color masks, depth/stencil-only
  clears, R32F target clear pixels, MSAA clear resolution, and resolve content
  parity remain outside this claim.

## Depth-attached offscreen R32F `clear-target-pixels` settlement and Metal R32F readback (2026-12-28)

Question `db44679a-f9d6-4aea-af0b-38fc50970cb8` (`clear-target-pixels`,
entry `0x15ea552`, caller `0x150d624` `CWrapWorldShadowMap::BeginShadowMap`,
effect occurrence 1 for `gl`, `gl-live` and `metal-live`) is settled with
**reviewed** provenance under the reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`). The
caller's `_GfxCreateRenderTargetTexture` invocation 32 creates the reached
2048×2048 format-17 R32F target (`internal_format: 33326`, `color_bits:
[32,0,0,0]`, depth 32, samples 1, `role: render-target`), then calls
`_GfxClear` with `mask: 16640`, non-null colour `[1,1,1,1]`, full scissor
`[0,0,2048,2048]`, depth `1`, stencil `null`.

- **O:** `evidence:dsh-capture-p14k7y9p/acquisition` (`mode: gl`, original
  capture library `31e1560e…`, `observed-0-post.bgra`, 2048×2048 BGRA8,
  `origin: lower_left`, pixel SHA-256
  `a93ec54e99dd1bf369486a8b5088db320ac1f2ab1ea6391603ba3c90a374c778`,
  observation SHA-256 `1706b9d6…`, request SHA-256 `f31de2fc…`, workload
  SHA-256 `ba23d734…`, prefix SHA-256 `6128377c…`, launch SHA-256
  `73340cc7…`). Every pixel reads back `00 00 ff ff` (red 1.0, green/blue/
  alpha absent → 0,0,1).
- **G:** `evidence:dsh-gl-m06al2kx/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, same image
  SHA-256 `a93ec54e…`, observation SHA-256 `3ccd964b…`, request SHA-256
  `015aa906…`, workload SHA-256 `ba23d734…`, prefix SHA-256 `6128377c…`,
  launch SHA-256 `1229c272…`). Operational `ok: true`, `status: complete`.
- **M:** first attempt `evidence:dsh-metal-5xxg79dj/metal-live` (library
  `9186ec43…`) was an authenticated candidate boundary refusal:
  `boundary_kind: execution_failed`, `boundary_reason: "readback needs an
  allocated single-sample 8-bit colour level; caller_rva=0x150d624"`,
  `direct_failed: true`, operational `ok: true`, `process_outcome: exited`,
  scientific `status: incomplete`. The shared Metal readback only encoded
  single-sample 8-bit BGRA8/RGBA8 levels. This was fixed in
  `renderer/adapter_metal_common.mm` by adding a compute conversion from
  single-sample R32F levels to BGRA8 bytes matching GL `glReadPixels(GL_BGRA,
  GL_UNSIGNED_BYTE)` (red clamped to [0,1], rounded/scaled to 0..255; green/
  blue 0, alpha 255) in `eu4_metal_encode_readback`, and CPU conversion of
  shared R32F targets in `eu4_metal_readback_target`. Added
  `tests/test_rendering.py::test_r32f_clear_readback_matches_gl` covering
  scissored 0.5 float-to-byte rounding, orientation, observations and final
  output readback; rebuilt both architectures and both `eu4-live-host`
  controls pass (arm64 416 checks, x86_64 420 checks, 0 failures). Fresh M
  capture `evidence:dsh-metal-4997qb9_/metal-live` (`mode: metal-live`,
  candidate library `7a925a3f…`, `build_current: true`, head `93422ee`, same
  image SHA-256 `a93ec54e…`, observation SHA-256 `34b8195a…`, request SHA-256
  `3f8c769a…`, workload SHA-256 `905b31c1…`, prefix SHA-256 `5e7428b1…`,
  launch SHA-256 `edfcb396…`): operational `ok: true`, `settled: true`,
  `process_outcome: terminated`; scientific `status: workload_observed`,
  `problems: []`, `ops_executed: 14431`, direct observation `caller_rva:
  0x150d624`, `clear_invocation: 1`, 2048×2048 BGRA8 top-left.
- **Canonical witness and pixels:** all three frames verify as `kind:
  "clear"` with identical `eu4-clear-witness/v1` (`operation:
  "full-color-clear"`, `mask: 16640`, `color: [1]`, `color_mask: [1]`,
  `affected_channels: ["red"]`, `depth: 1`, `stencil: null`, enabled scissor
  `[0,0,2048,2048]`, target role `render-target` 2048×2048
  `internal_format: 33326` R32F, `color_bits: [32,0,0,0]`, `samples: 1`,
  `depth_bits: 32`, `stencil_bits: 0`, `srgb: false`, `framebuffer_srgb:
  false`, anchor `{entry: "_GfxClear", caller: "0x150d624", invocation: 1}`).
  Every retained image is uniform `00 00 ff ff`. Reviewed comparisons O/G
  `074a72e1-d59c-4eaa-a9b5-b8ab7264d802`, G/M
  `00b78f18-155d-4e1f-a356-c4f86cd00878` and O/M
  `fb907a42-a1d9-41bb-984a-718f38db1207` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 4,194,304
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's workload SHA differs
  because Metal serializes inactive state as zeros; correspondence is
  established by the identical clear witness and effective clear inputs.
- **Scope limits:** this settles R32F color-target pixels for the reached
  one-sample depth-attached full-scissor full-color-mask clear at caller
  `0x150d624`, and establishes Metal R32F readback conversion only for
  single-sample 8-bit/R32F observations. Depth-buffer contents, sampled R32F
  shader continuation beyond clear pixels, partial/scissored clears,
  non-default color masks, depth/stencil-only clears, MSAA clear resolution,
  and resolve content parity remain outside this claim.

## Color-only offscreen RGBA8 `clear-target-pixels` settlement (2026-12-28)

Question `ecce5344-4653-4e22-a215-a3319880cec9` (`clear-target-pixels`,
entry `0x15ea552`, caller `0x150d79f` `CWrapWorldShadowMap::EndShadowScreenBlur`,
effect occurrence 1 for `gl`, `gl-live` and `metal-live`) is settled with
**reviewed** provenance under the reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`). Static
decompilation of `0x150d6fe` shows `EndShadowScreenBlur` binds `*(this+0x1d8)`
and calls `_GfxClear(ctx, 1, &local_48)` with `_DAT_101a4e120` = white. The
reached target is a 1728×1117 RGBA8 `render-target` with `depth_bits: 0`,
`stencil_bits: 0`, samples 1; the clear is color-only `mask: 16384` (`0x4000`),
non-null white colour `[1,1,1,1]`, `color_mask: [1,1,1,1]`, full scissor
`[0,0,1728,1117]`, no depth clear.

- **O:** `evidence:dsh-capture-s71v8vs1/acquisition` (`mode: gl`, original
  capture library `31e1560e…`, `observed-0-post.bgra`, 1728×1117 BGRA8,
  `origin: lower_left`, pixel SHA-256
  `577573f003fb348355d0ae287b17b2fdaac29e208dae1048e15ad94556153191`,
  observation SHA-256 `411bac5a…`, request SHA-256 `52b813cc…`, workload
  SHA-256 `7f3cfdcb…`, prefix SHA-256 `4288e541…`, launch SHA-256
  `dc9fb98a…`). Every pixel is uniform opaque white `ff ff ff ff`.
- **G:** `evidence:dsh-gl-gzvsk5ur/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, same image
  SHA-256 `577573f0…`, observation SHA-256 `83ad64bb…`, request SHA-256
  `37a3bcdf…`, workload SHA-256 `7f3cfdcb…`, prefix SHA-256 `4288e541…`,
  launch SHA-256 `5c150ef2…`). Operational `ok: true`, `status: complete`.
- **M:** `evidence:dsh-metal-wyo2n196/metal-live` (`mode: metal-live`,
  candidate library `7a925a3f…`, `build_current: true`, head `93422ee`, same
  image SHA-256 `577573f0…`, 1728×1117 BGRA8 top-left, observation SHA-256
  `8f417273…`, request SHA-256 `1c378031…`, workload SHA-256 `66f1d3a3…`,
  prefix SHA-256 `367a8976…`, launch SHA-256 `a9dfed21…`). Operational
  `ok: true`, `settled: true`, `process_outcome: terminated`; scientific
  `status: workload_observed`, `problems: []`, `ops_executed: 14431`, direct
  observation `caller_rva: 0x150d79f`, `clear_invocation: 1`.
- **Canonical witness and pixels:** all three frames verify as `kind:
  "clear"` with identical `eu4-clear-witness/v1` (`operation:
  "full-color-clear"`, `mask: 16384`, `color: [1,1,1,1]`, `color_mask:
  [1,1,1,1]`, `affected_channels: ["red","green","blue","alpha"]`, `depth:
  null`, `stencil: null`, enabled scissor `[0,0,1728,1117]`, target role
  `render-target` 1728×1117 `internal_format: 32856` RGBA8, `color_bits:
  [8,8,8,8]`, `depth_bits: 0`, `stencil_bits: 0`, `samples: 1`, `srgb:
  false`, `framebuffer_srgb: false`, anchor `{entry: "_GfxClear", caller:
  "0x150d79f", invocation: 1}`). Every retained image is uniform opaque white
  `ff ff ff ff`. Reviewed comparisons O/G
  `ceb5bf38-735e-42a7-a014-7cab75e15c85`, G/M
  `907c637f-39d1-4221-b617-f4af62c16690` and O/M
  `75c9500d-1550-4dac-b630-44d9e3666460` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 1,930,176
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's workload SHA differs
  because Metal serializes inactive state as zeros; correspondence is
  established by the identical clear witness and effective clear inputs.
- **Scope limits:** this settles color-only RGBA8 pixels for the reached
  one-sample depthless full-scissor full-color-mask clear at caller
  `0x150d79f`. Depth/stencil contents, partial/scissored clears, non-default
  color masks, depth/stencil-only clears, color-only clears on depth-attached
  targets, MSAA clear resolution, and resolve content parity remain outside
  this claim.

## Default-drawable 4× MSAA magenta color+depth `clear-target-pixels` settlement (2026-12-28)

Question `0fc168b2-df18-476d-985c-1e91dd61acc8` (`clear-target-pixels`,
entry `0x15ea552`, caller `0xed7caf` `CEU3GraphicalMap::RenderPostEffects`,
effect occurrence 1 for `gl`, `gl-live` and `metal-live`) is settled with
**reviewed** provenance under the reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`). Static
decompilation of `0xed77f6` shows the post-effect branch calls
`_GfxClear(pGVar5, 3)` after binding `_DAT_101a4e560`; the reached operation
is on the default drawable `target-0` (1728×1117 RGBA8 `role: drawable`,
samples 4, depth 32, stencil 8), with `mask: 16640` (color | depth; stencil
not cleared), non-null magenta colour `[1,0,1,1]`, `color_mask: [1,1,1,1]`,
full scissor `[0,0,1728,1117]`, depth `1`, stencil `null`.

- **O:** `evidence:dsh-capture-strz_e7k/acquisition` (`mode: gl`, original
  capture library `31e1560e…`, `observed-0-post.bgra`, 1728×1117 BGRA8,
  `origin: lower_left`, pixel SHA-256
  `8490a22484b8a2bad574c9d7386b037eeae6c740e90339ca9f6570379c26dd35`,
  observation SHA-256 `17a86244…`, request SHA-256 `a0bc683a…`, workload
  SHA-256 `1131db4f…`, prefix SHA-256 `5615347f…`, launch SHA-256
  `53e94151…`). Every pixel is uniform `ff 00 ff ff` (BGRA magenta).
- **G:** `evidence:dsh-gl-r5m578u7/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, same image
  SHA-256 `8490a224…`, observation SHA-256 `c106eff2…`, request SHA-256
  `37eea71d…`, workload SHA-256 `1131db4f…`, prefix SHA-256 `5615347f…`,
  launch SHA-256 `69cf92b1…`). Operational `ok: true`, `status: complete`.
- **M:** `evidence:dsh-metal-w0wn6zqb/metal-live` (`mode: metal-live`,
  candidate library `7a925a3f…`, `build_current: true`, head `93422ee`, same
  image SHA-256 `8490a224…`, 1728×1117 BGRA8 top-left, observation SHA-256
  `f6b53dda…`, request SHA-256 `d7144d05…`, workload SHA-256 `566a2f24…`,
  prefix SHA-256 `6f320bfc…`, launch SHA-256 `e678aeaa…`). Operational
  `ok: true`, `settled: true`, `process_outcome: terminated`; scientific
  `status: workload_observed`, `problems: []`, `ops_executed: 17005`, direct
  observation `caller_rva: 0xed7caf`, `clear_invocation: 1`.
- **Canonical witness and pixels:** all three frames verify as `kind:
  "clear"` with identical `eu4-clear-witness/v1` (`operation:
  "full-color-clear"`, `mask: 16640`, `color: [1,0,1,1]`, `color_mask:
  [1,1,1,1]`, `affected_channels: ["red","green","blue","alpha"]`, `depth:
  1`, `stencil: null`, enabled scissor `[0,0,1728,1117]`, target role
  `drawable` 1728×1117 `internal_format: 32856` RGBA8, `color_bits:
  [8,8,8,8]`, `depth_bits: 32`, `stencil_bits: 8`, `samples: 4`, `srgb:
  false`, `framebuffer_srgb: false`, anchor `{entry: "_GfxClear", caller:
  "0xed7caf", invocation: 1}`). Every retained image is uniform BGRA magenta
  `ff 00 ff ff`. Reviewed comparisons O/G
  `a6ddbe7e-3fe5-4ac5-90b3-47005be4f58c`, G/M
  `13759992-7142-4e0b-b708-0f0937c462c4` and O/M
  `46b80ae4-3fad-4330-b7aa-9ede32c3d89f` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 1,930,176
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's workload SHA differs
  because Metal serializes inactive state as zeros; correspondence is
  established by the identical clear witness and effective clear inputs.
- **Scope limits:** this settles resolved default-drawable 4× MSAA color
  pixels for the reached full-scissor full-color-mask magenta color+depth
  clear with stencil preserved at caller `0xed7caf`. Per-sample contents,
  depth/stencil contents, partial/scissored clears, non-default color masks,
  depth/stencil-only clears, and resolve content parity remain outside this
  claim.

## Depth-attached color-only offscreen RGBA8 `clear-target-pixels` settlement (2026-12-28)

Question `b6d4795b-53a2-4cf4-9a98-96f39639f9d9` (`clear-target-pixels`,
entry `0x15ea552`, caller `0x150d8e4` `CWrapWorldShadowMap::EndShadowScreenBlur`,
effect occurrence 1 for `gl`, `gl-live` and `metal-live`) is settled with
**reviewed** provenance under the reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`). Static
decompilation of `0x150d6fe` shows the second `EndShadowScreenBlur` clear
calls `_GfxClear(uVar4, 1, &local_48)` with `_DAT_101a4e120` = white on
`*(this+0x1d0)`; the reached target is a 1728×1117 RGBA8 `render-target`
with `depth_bits: 32`, `stencil_bits: 0`, samples 1. The clear is color-only
`mask: 16384`, non-null white colour `[1,1,1,1]`, `color_mask: [1,1,1,1]`,
full scissor `[0,0,1728,1117]`, depth attachment present and not cleared
(`depth: null` in the witness).

- **O:** `evidence:dsh-capture-08um_pab/acquisition` (`mode: gl`, original
  capture library `31e1560e…`, `observed-0-post.bgra`, 1728×1117 BGRA8,
  `origin: lower_left`, pixel SHA-256
  `577573f003fb348355d0ae287b17b2fdaac29e208dae1048e15ad94556153191`,
  observation SHA-256 `4e9e4450…`, request SHA-256 `fa862a7f…`, workload
  SHA-256 `e038aea4…`, prefix SHA-256 `4288e541…`, launch SHA-256
  `f39c3257…`). Every pixel is uniform opaque white `ff ff ff ff`.
- **G:** `evidence:dsh-gl-2cd1ve75/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, same image
  SHA-256 `577573f0…`, observation SHA-256 `88434039…`, request SHA-256
  `7bab583d…`, workload SHA-256 `e038aea4…`, prefix SHA-256 `4288e541…`,
  launch SHA-256 `21f42026…`). Operational `ok: true`, `status: complete`.
- **M:** `evidence:dsh-metal-5ksfb8ph/metal-live` (`mode: metal-live`,
  candidate library `7a925a3f…`, `build_current: true`, head `93422ee`, same
  image SHA-256 `577573f0…`, 1728×1117 BGRA8 top-left, observation SHA-256
  `aa7949fb…`, request SHA-256 `bcac7d91…`, workload SHA-256 `494ff269…`,
  prefix SHA-256 `367a8976…`, launch SHA-256 `911e4bde…`). Operational
  `ok: true`, `settled: true`, `process_outcome: terminated`; scientific
  `status: workload_observed`, `problems: []`, `ops_executed: 15289`, direct
  observation `caller_rva: 0x150d8e4`, `clear_invocation: 1`.
- **Canonical witness and pixels:** all three frames verify as `kind:
  "clear"` with identical `eu4-clear-witness/v1` (`operation:
  "full-color-clear"`, `mask: 16384`, `color: [1,1,1,1]`, `color_mask:
  [1,1,1,1]`, `affected_channels: ["red","green","blue","alpha"]`, `depth:
  null`, `stencil: null`, enabled scissor `[0,0,1728,1117]`, target role
  `render-target` 1728×1117 `internal_format: 32856` RGBA8, `color_bits:
  [8,8,8,8]`, `depth_bits: 32`, `stencil_bits: 0`, `samples: 1`, `srgb:
  false`, `framebuffer_srgb: false`, anchor `{entry: "_GfxClear", caller:
  "0x150d8e4", invocation: 1}`). Every retained image is uniform opaque white
  `ff ff ff ff`. Reviewed comparisons O/G
  `6ad00920-4218-47b1-a624-8196338817e0`, G/M
  `6d8bcb23-9f3d-4046-b1d3-9d54970278e7` and O/M
  `6a1b9fce-d50f-44fe-8fdf-7c1aab16467f` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 1,930,176
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's workload SHA differs
  because Metal serializes inactive state as zeros; correspondence is
  established by the identical clear witness and effective clear inputs.
- **Scope limits:** this settles color-only RGBA8 pixels for the reached
  one-sample depth-attached full-scissor full-color-mask clear at caller
  `0x150d8e4`. Depth contents (uncleared), partial/scissored clears,
  non-default color masks, depth/stencil-only clears, MSAA clear resolution,
  and resolve content parity remain outside this claim.

## RenderPostEffects 864×558 transparent-black `clear-target-pixels` settlement (2026-12-28)

Question `aeaab461-54eb-46c9-adc3-36674804c23e` (`clear-target-pixels`,
entry `0x15ea552`, caller `0xed7b40` `CEU3GraphicalMap::RenderPostEffects`,
effect occurrence 1 for `gl`, `gl-live` and `metal-live`) is settled with
**reviewed** provenance under the reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`). Static
decompilation of `0xed77f6` shows the post-effect downsample path clears the
864×558 depthless offscreen target via `_GfxClear(uVar6, 1, 0)` with black
`[0,0,0,0]` before rendering the downsample pass. The reached target is a
1728×1117-derived 864×558 RGBA8 `render-target` (`depth_bits: 0`,
`stencil_bits: 0`, samples 1); the clear is color-only `mask: 16384`,
non-null zero colour `[0,0,0,0]`, `color_mask: [1,1,1,1]`, full scissor
`[0,0,864,558]`, `depth: null`, `stencil: null`.

- **O:** `evidence:dsh-capture-kpkz7i2e/acquisition` (`mode: gl`, original
  capture library `31e1560e…`, `observed-0-post.bgra`, 864×558 BGRA8,
  `origin: lower_left`, pixel SHA-256
  `e139eeac793146caccdfa4f6735bc1d16e81a96c57916084e501ffec5acd1c2a`,
  observation SHA-256 `217cd499…`, request SHA-256 `71043ef0…`, workload
  SHA-256 `16531925…`, prefix SHA-256 `6f695894…`, launch SHA-256
  `811d7ff7…`). Every byte is zero (`set(b) == {0}`), i.e. transparent black.
- **G:** `evidence:dsh-gl-xnefw7yg/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, same image
  SHA-256 `e139eeac…`, observation SHA-256 `8e90af4d…`, request SHA-256
  `857fafaa…`, workload SHA-256 `16531925…`, prefix SHA-256 `6f695894…`,
  launch SHA-256 `a550ef1a…`). Operational `ok: true`, `status: complete`.
- **M:** `evidence:dsh-metal-91w0av52/metal-live` (`mode: metal-live`,
  candidate library `7a925a3f…`, `build_current: true`, head `93422ee`, same
  image SHA-256 `e139eeac…`, 864×558 BGRA8 top-left, observation SHA-256
  `99b7174f…`, request SHA-256 `3f0f74df…`, workload SHA-256 `054f0ecd…`,
  prefix SHA-256 `40a19162…`, launch SHA-256 `52c84687…`). Operational
  `ok: true`, `settled: true`, `process_outcome: terminated`; scientific
  `status: workload_observed`, `problems: []`, `ops_executed: 16433`, direct
  observation `caller_rva: 0xed7b40`, `clear_invocation: 1`.
- **Canonical witness and pixels:** all three frames verify as `kind:
  "clear"` with identical `eu4-clear-witness/v1` (`operation:
  "full-color-clear"`, `mask: 16384`, `color: [0,0,0,0]`, `color_mask:
  [1,1,1,1]`, `affected_channels: ["red","green","blue","alpha"]`, `depth:
  null`, `stencil: null`, enabled scissor `[0,0,864,558]`, target role
  `render-target` 864×558 `internal_format: 32856` RGBA8, `color_bits:
  [8,8,8,8]`, `depth_bits: 0`, `stencil_bits: 0`, `samples: 1`, `srgb:
  false`, `framebuffer_srgb: false`, anchor `{entry: "_GfxClear", caller:
  "0xed7b40", invocation: 1}`). Every retained image is uniformly zeroed
  transparent black. Reviewed comparisons O/G
  `81bc2fab-4a58-4da0-87f3-386af0076187`, G/M
  `83f5eb00-59ed-45e5-9d34-1d80942b721c` and O/M
  `6922868b-bb50-403b-ad94-eb267971910d` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 482,112
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's workload SHA differs
  because Metal serializes inactive state as zeros; correspondence is
  established by the identical clear witness and effective clear inputs.
- **Scope limits:** this settles resolved color pixels for the reached
  864×558 color-only depthless full-scissor full-color-mask transparent-black
  clear at caller `0xed7b40`. The second RenderPostEffects downsample clear
  caller `0xed7c11`, partial/scissored clears, non-default color masks,
  depth/stencil clears, MSAA clear resolution, and resolve content parity
  remain outside this claim.

## Second RenderPostEffects 864×558 transparent-black `clear-target-pixels` settlement (2026-12-28)

Question `7404785d-88f7-4c9d-bdf8-8f59905ddee9` (`clear-target-pixels`,
entry `0x15ea552`, caller `0xed7c11` `CEU3GraphicalMap::RenderPostEffects`,
effect occurrence 1 for `gl`, `gl-live` and `metal-live`) is settled with
**reviewed** provenance under the reconciled comparator (`comparator_source.head`
`7f0cbb802e5ba599f4bfca3a68e17602da3ad6cd`, contract SHA-256
`5203c93cc22189dd629efaca985456ff7f2110d411d1661b31c903bf10319109`). This is
the second back-to-back downsample-target clear in the post-effect path (the
first is settled above as `aeaab461…`). The reached target is a second
864×558 RGBA8 depthless `render-target` (`depth_bits: 0`, `stencil_bits: 0`,
samples 1); the clear is color-only `mask: 16384`, non-null zero colour
`[0,0,0,0]`, `color_mask: [1,1,1,1]`, full scissor `[0,0,864,558]`, `depth:
null`, `stencil: null`.

- **O:** `evidence:dsh-capture-8zqnnkp1/acquisition` (`mode: gl`, original
  capture library `31e1560e…`, `observed-0-post.bgra`, 864×558 BGRA8,
  `origin: lower_left`, pixel SHA-256
  `e139eeac793146caccdfa4f6735bc1d16e81a96c57916084e501ffec5acd1c2a`,
  observation SHA-256 `3a62ffcf…`, request SHA-256 `790dd9ee…`, workload
  SHA-256 `16531925…`, prefix SHA-256 `6f695894…`, launch SHA-256
  `59cee989…`). Every byte is zero (`set(b) == {0}`), i.e. transparent black.
- **G:** `evidence:dsh-gl-_3eiz0wz/gl-live` (`mode: gl-live`, site `clear`,
  candidate library `733addd7…` equal to the current build, same image
  SHA-256 `e139eeac…`, observation SHA-256 `c5e3aac7…`, request SHA-256
  `6130360a…`, workload SHA-256 `16531925…`, prefix SHA-256 `6f695894…`,
  launch SHA-256 `1cad5810…`). Operational `ok: true`, `status: complete`.
- **M:** `evidence:dsh-metal-xo2oapxr/metal-live` (`mode: metal-live`,
  candidate library `7a925a3f…`, `build_current: true`, head `93422ee`, same
  image SHA-256 `e139eeac…`, 864×558 BGRA8 top-left, observation SHA-256
  `332e741f…`, request SHA-256 `8440cd44…`, workload SHA-256 `054f0ecd…`,
  prefix SHA-256 `40a19162…`, launch SHA-256 `30db0ccf…`). Operational
  `ok: true`, `settled: true`, `process_outcome: terminated`; scientific
  `status: workload_observed`, `problems: []`, `ops_executed: 16147`, direct
  observation `caller_rva: 0xed7c11`, `clear_invocation: 1`.
- **Canonical witness and pixels:** all three frames verify as `kind:
  "clear"` with identical `eu4-clear-witness/v1` (`operation:
  "full-color-clear"`, `mask: 16384`, `color: [0,0,0,0]`, `color_mask:
  [1,1,1,1]`, `affected_channels: ["red","green","blue","alpha"]`, `depth:
  null`, `stencil: null`, enabled scissor `[0,0,864,558]`, target role
  `render-target` 864×558 `internal_format: 32856` RGBA8, `color_bits:
  [8,8,8,8]`, `depth_bits: 0`, `stencil_bits: 0`, `samples: 1`, `srgb:
  false`, `framebuffer_srgb: false`, anchor `{entry: "_GfxClear", caller:
  "0xed7c11", invocation: 1}`). Every retained image is uniformly zeroed
  transparent black. Reviewed comparisons O/G
  `9c02f40f-4552-40e1-bfde-479c915be5fa`, G/M
  `4c1c5fcd-a625-45cf-a94e-77bba4cd90b4` and O/M
  `c0139f72-0d3a-4f78-a1b3-638b3347a468` are all `exact`, 0 mismatched
  pixels/channels, max error 0, MAE 0, 0 alpha mismatches over 482,112
  pixels; each returns `gpu_effect` disposition `exact`, `effects:
  ["clear-target-pixels"]`, `input_correspondence: "matched"`, `findings:
  []`, distinct acquisitions/launch receipts. M's workload SHA differs
  because Metal serializes inactive state as zeros; correspondence is
  established by the identical clear witness and effective clear inputs.
- **Scope limits:** this settles resolved color pixels for the reached second
  864×558 color-only depthless full-scissor full-color-mask transparent-black
  clear at caller `0xed7c11`. Partial/scissored clears, non-default color
  masks, depth/stencil clears, MSAA clear resolution, and resolve content
  parity remain outside this claim. With this settlement every clear
  operation in the retained authentic two-frame menu workload
  (`dsh-capture-wmqm7sic`, 19 clears / 8 distinct caller sites across two
  frames) has reviewed O/G/M `clear-target-pixels` correspondence.

### Window 17 confirmation (2026-12-29)

Window 17 at candidate `00ade8a` reused O `dsh-capture-8zqnnkp1` and
captured G `dsh-gl-cmr5hanu` and M `dsh-metal-nxjg60hr`. The reviewed
comparator at `53adc9ba` (contract `742ee40a…`) reported exact O/G
`99a9af45-5d3f-428b-9d3f-0b34daeb0c58`, G/M
`9479ed50-ae1b-4515-8e1c-c035c9fbaef3` and O/M
`9f1095d8-ef73-4ebf-ad1f-edab6f0e946f`, each with 0 mismatches across
482,112 pixels. Both fresh captures settled with verified restoration.
The result covers the selected clear on the observed binaries. Source/build
association remained unverified, and this result carries the original
comparator revision.

### Window 19 current-artifact reviewed clear CPU-state refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the offscreen caller `0x146e986`
  invocation 1 was re-established on current artifacts: O `dsh-trace-6bgrixaf`
  (reused authentic O), fresh G `dsh-trace-qj0rpspv` (library `00235f76…`),
  fresh M `dsh-trace-dr71dfe9` (artifact `77362b8c…`, `ops_executed:4680`,
  `events:64`, `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi","rdx"]`,
  `memory:["master=rdi:0:304:indirect","color=rdx:0:16"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `cf0f65e2-60fc-4f01-a67e-afd6d32d6a08`, G/M
  `86415dc0-c6ef-4ba5-8560-737166d2071d`, and O/M (retained in settlement
  `f0b1dad3…`) — all `exact` for `clear-input-and-preservation` with findings
  `[]` and no exclusions.
- **Settlement:** investigation `f0b1dad3-ac82-4331-b5da-36e0ae1cadd1` full
  reviewed `ogm` for the CPU clear-input/master-preservation effect.
  `clear-target-pixels` GPU content correspondence remains separately tracked
  at the earlier retained capture evidence; no GPU pixel claim is refreshed by
  this trace.

### Window 25 current-artifact reviewed `clear-target-pixels` refresh (2026-12-30)

- Current canonical artifacts (`G 00235f76…`, `M e5da2f05…`), current original
  observer (`7dd2573a…`), pinned-save scenario, and reviewed comparator
  `f8a2dc54` (`contract 28499874…`) were used to refresh the reached gating
  `_GfxClear` effect at caller `0x10c86cf`, invocation 1, effect occurrence 1.
- Fresh direct captures: O `evidence:dsh-capture-7p8_4_1x/acquisition`
  (pid 77882, `mode:"gl"`), G `evidence:dsh-gl-hg2pz22v/gl-live`
  (pid 78023, `site:"clear"`, library `00235f76…`), M
  `evidence:dsh-metal-5do8i95k/metal-live` (pid 78344, library `e5da2f05…`,
  `ops_executed:14739`, `present_count:70`, `gl_trap_count:0`,
  `invariant_failure_count:0`, `init_succeeded:true`). All three used
  selection `{start_clear:1, caller_rva:"0x10c86cf", submissions:1,
  duration_ms:120000, max_bytes:2147483648}`, terminated with
  `operational.ok:true`, `settled:true`, `stopping_reason:"complete"`, and
  retained `observed-0-post.bgra` SHA-256 `137637b6…` (uniform black,
  1728×1117 BGRA8, 1,930,176 pixels). Workload SHA was `a79205d6…` for O/G
  and `5e68f6df…` for M (known inactive-state serialization difference).
  Each witness is the same canonical `eu4-clear-witness/v1`: full-color
  clear, RGB8 depth-attached 1× 1728×1117 target, scissor enabled
  `[0,0,1728,1117]`, mask 16640, color `[0,0,0]`, depth 1, stencil null,
  affected channels red/green/blue.
- Reviewed comparisons all exact (0 mismatched pixels/channels, max error 0,
  MAE 0, 0 alpha mismatches, `gpu_effect.disposition:"exact"`,
  `effects:["clear-target-pixels"]`, `input_correspondence:"matched"`,
  `findings:[]`): O/G `1724cc8b-bb74-4347-a9ec-0564ffb606d9`, G/M
  `bcad1666-970f-481d-a764-bbe98e8d0917`, O/M
  `5f10943f-6433-4201-8757-0051aa4f0dc8`.
- **Settlement:** investigation `47be3983-6572-4fa2-abf7-386d6d9d084c` full
  reviewed `ogm` for the gating `clear-target-pixels` effect. Scope remains
  resolved color pixels for this reached full-scissor RGB8 depth-attached
  clear; depth/stencil contents, per-sample values, partial/non-default-mask
  clears, and the separate gameplay op0 caller identity remain unverified.
  Source/build association remained unverified and the worktree carried only
  docs edits.

### Post-base-vertex M rebuild gating refresh (2026-12-30)

- After implementing native Metal nonzero indexed base-vertex forwarding and
  rebuilding both Release architectures, M library changed `e5da2f05…` →
  `edfb52b4…` (Metal host arm64 `919a79e9…` → `4c062b4a…`, x86_64 live host
  `f439c4ec…` → `46dfaf17…`; G remained `00235f76…`, GL host `b8d3849d…`).
  The previous W25 settlement `47be3983…` was invalidated solely because the
  M library SHA changed.
- Re-established the same gating `_GfxClear` caller `0x10c86cf` invocation 1
  direct clear under investigation `95b13179-8663-499f-9ced-4f2f8990c662`:
  reused O `evidence:dsh-capture-7p8_4_1x/acquisition` and G
  `evidence:dsh-gl-hg2pz22v/gl-live` (`00235f76…`), fresh M
  `evidence:dsh-metal-8ieg9p_k/metal-live` (pid 86032, library
  `edfb52b4…`, 14,739 ops executed, `operational.ok:true`,
  `settled:true`, `stopping_reason:"complete"`), same selection/witness,
  retained `observed-0-post.bgra` SHA-256 `137637b6…` uniform black
  (1,930,176 px). Reviewed exact comparisons (0 mismatches, max 0, MAE 0,
  `gpu_effect.disposition:"exact"`, `effects:["clear-target-pixels"]`,
  `input_correspondence:"matched"`): O/G `116f16f6-8123-4adf-86e7-e6153919e5d8`,
  G/M `f01b923f-fc3a-49e7-b5fe-b895d1b355f1`, O/M
  `765eb179-bf00-4bf7-9c84-4ebd7992410d`.
- **Settlement:** investigation `95b13179-8663-499f-9ced-4f2f8990c662` full
  reviewed `ogm` for the gating `clear-target-pixels` effect on current
  artifacts. Scope limits are unchanged; the base-vertex change is separately
  covered by the new exact GL/Metal rendering regression and the retained
  gameplay replay result recorded in `_GfxDrawIndexed.md`.

### Post-alpha-test M rebuild gating refresh (2026-12-30)

- Adding translated-fragment alpha-test support changed M again: M library
  `edfb52b4…` → `acf90cfe…` (both archs), Metal host arm64 `4c062b4a…` →
  `36674173…`, x86_64 `1094addd…` → `3237f2d4…`, live hosts arm64
  `df3f188d…` → `90fbced4…`, x86_64 `46dfaf17…` → `029843dd…`; G
  `00235f76…` and GL host `b8d3849d…` unchanged. Settlement `95b13179…` was
  invalidated solely by the M library SHA change.
- Re-established the same gating `_GfxClear` caller `0x10c86cf` invocation 1
  direct clear under investigation `829596a6-8f4c-46f9-921a-934ae0b575d1`:
  reused O `evidence:dsh-capture-7p8_4_1x/acquisition` and G
  `evidence:dsh-gl-hg2pz22v/gl-live`, fresh M
  `evidence:dsh-metal-_uwdcm00/metal-live` (pid 93019, library `acf90cfe…`,
  18,757 ops executed, `operational.ok:true`, `settled:true`, same
  selection/witness, `observed-0-post.bgra` SHA-256 `137637b6…` uniform black
  1,930,176 px). Reviewed exact comparisons (0 mismatches, max 0, MAE 0,
  `gpu_effect.disposition:"exact"`, `effects:["clear-target-pixels"]`,
  `input_correspondence:"matched"`): O/G
  `0878bef4-db38-4fbf-86a3-c43bc505641b`, G/M
  `6dbbd9e8-aa0f-44c3-bd5a-1d8549119e62`, O/M
  `58e4c24a-8304-412b-9a98-3a246797ca89`.
- **Settlement:** investigation `829596a6-8f4c-46f9-921a-934ae0b575d1` full
  reviewed `ogm` for the gating `clear-target-pixels` effect on current
  artifacts. Scope limits remain unchanged.
