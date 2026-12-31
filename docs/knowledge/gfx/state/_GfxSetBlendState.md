# `_GfxSetBlendState`

entry_rva: `0x00000000015ea0bf`
name: `_GfxSetBlendState`
instruction_count: 125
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

Non-logging calls, in first-seen order: `_glEnable`, `_glDisable`, `_glEnable`, `_glDisable`, `indirect`, `_glBlendFunc`, `indirect`, `_glAlphaFunc`, `_glColorMask`.
Indirect call instructions in the body: 3. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 125 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_glEnable` at instruction `0x00000000015ea0ee`. Non-logging calls, in first-seen order: `_glEnable`, `_glDisable`, `_glEnable`, `_glDisable`, `indirect`, `_glBlendFunc`, `indirect`, `_glAlphaFunc`, `_glColorMask`.
- `inferred`: Compares the incoming description with bytes already on the master and skips GL calls that would not change those bytes. The calls that do run are blend enable, blend func or blend-func-separate, blend equation, alpha func, and color mask.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M capability completion (2026-12-20)

- **Static/ABI:** `rdi` is the master pointer (or handle whose first word is
  master); `rsi` is the blend-state header, with null selecting `*(master+0x80)`.
  The 125-instruction body compares the state snapshot bytes with the master
  shadow at `master+0x0c..+0x30`, conditionally issues `glEnable/glDisable`
  (`0xbc0` alpha test, `0xbe2` blend), `glBlendFunc` or `glBlendFuncSeparate`,
  `glBlendEquation` or `glBlendEquationSeparate`, `glAlphaFunc(func, 1.0f)`
  (`0x3f800000` at RVA `0x1a1f090`) when the alpha function changes, and
  `glColorMask`, then copies the 0x24-byte snapshot to `master+0x0c`.
- **G:** `eu4_gl_live_set_blend_state` (`site:set_blend_state`, RVA `0x15ea0bf`,
  prologue `55 48 89 e5 41 57`) uses the direct-GL `gl_apply_blend_state`
  reconstruction (now issuing `glAlphaFunc(..., 1.0f)` instead of refusing a
  changed alpha function). `compare_set_blend_state` in
  `validation/function_compare.py` checks handle/master/state preservation,
  exact snapshot copy, and allows changes only to `master+0x0c..+0x30`;
  `SetBlendStateContractTests` covers exact and negative cases.
- **M:** `eu4_metal_live_set_blend_state` is exported and installed at
  `0x15ea0bf`. Exclusive Metal has no GL toggles; it validates master/state and
  copies the 0x24-byte snapshot into the master shadow consumed by the draw
  seam, removing the old pinned-default-only `gfx_apply_blend` restriction for
  this setter.
- **Evidence:** O broad trace `dsh-trace-_4fuzcm0` (inv 1..32; direct
  `CSpriteType::RenderInternal` caller `0x14f6bb4` starts at O inv 6), O
  targeted `dsh-trace-ar05q0zk` (O inv 6, state snapshot blend enabled,
  `src=0x302`, `dst=0x303`, `eq=0x8006`, alpha func `0x206`, mask
  `0x01010101`), G `dsh-trace-lg6oqw_p` (inv 6, artifact SHA-256
  `c70eb931...`), M `dsh-trace-wjh5e0f0` (M inv 1, caller `0x14f6bb4`,
  artifact SHA-256 `e272d279...`). Comparisons
  `.build/r10-set-blend-og6` (`exact`), `.build/r10-set-blend-om6-1` and
  `.build/r10-set-blend-gm6-1` (`explicit_shift` O/G 6 ↔ M 1, both `exact`).
- **Continuation boundary:** M capture `dsh-metal-qrk_3b7z/metal-live`
  (artifact SHA-256 `e272d279...`) advanced to 11 operations and stopped at
  `_GfxDraw` (`0x15ea789`, caller `0x14f6c1b`) with
  `expected_unsupported_engine_boundary` / "retained uniform belongs to another
  program".

## CTextSprite target-backed label direct caller (2026-12-22)

Static disassembly of `CTextSprite::RenderToContext` shows sequential direct
`E8` calls: `_GfxUpdateConstantBuffer` at `0x101504855` (caller `0x150485a`),
`_GfxSetConstantBuffer` at `0x101504870` (caller `0x1504875`),
`_GfxSetTextures` at `0x10150488c` (caller `0x1504891`), `_GfxSetBlendState`
at `0x101504898` (caller `0x150489d`), `_GfxSetShader` at `0x1015048a3`
(caller `0x15048a8`), then `CPrimitivesContainer::Render` at `0x1015048b5`
(caller `0x15048ba`, tail-jumping to `_GfxDraw` at `0x1014d2cad`). The label
blend-state invocation was traced and settled on 2026-12-22. The formerly
blocking vertex-binding dependency `f95dc243-f741-4347-b127-09f9a1d184e1` is
settled: G `eu4_gl_live_set_vertex_buffers` now preserves the current-shader
attribute-disable walk and `compare_set_vertex_buffers` admits the
shader-present domain (O/G/M `exact` at caller `0x14d2c6f`, invocation 1; see
`_GfxSetVertexBuffers.md`).

- **Acquisitions:** selectors `handle=rdi:0:8`, `state=rsi:0:76`,
  `master=rdi:0:408:indirect`, registers `rdi,rsi,rax`, caller/return
  `0x10150489d` (`CTextSprite::RenderToContext`), invocation 1, count 1,
  executable `b3d38876…141d`. O `dsh-trace-2az70s41` (`gl`, observation
  `63eedb73…b092bc`, request `668503ed…69e3`); G `dsh-trace-2j634gy0`
  (`gl-live`, site `set_blend_state`, replacement
  `eu4_gl_live_set_blend_state`, artifact `b1d86220…b6b4d58`, observation
  `4b4f1000…e4a3be`, request `f445680b…7a37`); M `dsh-trace-sisdh_cm`
  (`metal-live`, replacement `eu4_metal_live_set_blend_state`, prepared
  association `e3b-consolidated-association`, artifact `ead8d394…475d4`,
  observation `907c88cc…595a93`, request `8ce23b72…6a26`; context active,
  41,648 ops, caller match 1, no GL/interop diagnostics).
- **Comparisons:** all reviewed `exact` for `blend-snapshot` at revision
  `5ae2b3079ef4b1ceac9a951dbfe0f8dcaa753db4`, no findings, exclusions or
  input differences: O/G `b2808f94-a76d-4623-9d1b-66171150d268`
  (`.build/og-blend-150489d`), G/M
  `029be9d3-882a-4592-b1ec-3541a22f50a1` (`.build/gm-blend-150489d`), O/M
  `6bc4cdad-e154-4cab-b477-052f2002507b` (`.build/om-blend-150489d`).
- **Common normalized state:** `state_snapshot` =
  `010000000203000003030000068000000100000000000000068000000602000001010101`,
  descriptor =
  `01005c010400000005000000000000000100000000000000000000000f0000000600000000000000`;
  `snapshot_entry == snapshot_exit == state_snapshot` (this label call
  reasserts the already-current snapshot), `snapshot_matches_state` true,
  `state_preserved`, `handle_preserved`, `master_self_preserved` and
  `other_preserved` true, `unexpected_changes` empty.
- **Limits:** the CPU snapshot comparison does not observe the individual GL
  calls or draw pixels; G issues the direct-GL blend reconstruction and M
  stores the snapshot consumed by its draw seam. The unspecified return
  register is not part of the contract. GL-call/pixel output and independent
  qualification remain separate. Dependency `7bacfcfb` texture binding and
  `f95dc243` vertex binding already settled; constant-buffer callsites at
  `0x150485a`/`0x1504875` and the `_GfxDraw` caller `0x15048ba` budget block
  remain outside this investigation.

## Target-backed label producer direct caller (2026-12-22)

`CBitmapFont::RenderToTexture` directly calls `_GfxSetBlendState` at
`0x10146f6cb` (return caller `0x146f6d0`) immediately after its first
`_GfxDraw` glyph pass (`0x10146f69c`, caller `0x146f6a1`) and before its
second pass. Invocation 6 corresponds to the Credits 168x63 target sequence
matched by the producer draw traces. Selectors were `handle=rdi:0:8`,
`state=rsi:0:76`, `master=rdi:0:408:indirect`, registers `rdi,rsi,rax`,
invocation 6, count 1: O `dsh-trace-16rc54ty` (`gl`, observation
`f9eaa35c…5e3b38`, request `a75188e0…3c80a2f`), current G
`dsh-trace-oo7snmw2` (`gl-live`, site `set_blend_state`, artifact
`b1d86220…b6b4d58`, observation `df75d178…f17e5d0e`, request
`4b9edbd7…186e58be`) and M `dsh-trace-foc3kpv9` (`metal-live`, prepared
association `e3b-consolidated-association`, artifact `ead8d394…f5475d4`,
context active, 4,708 ops, observation `2a11a00d…bc791ac`, request
`3f1d8431…e7b901e`). Reviewed comparisons at revision
`5ae2b3079ef4b1ceac9a951dbfe0f8dcaa753db4`: O/G
`8883908c-485a-4025-a46f-a3dd69880958`
(`.build/og-prodblend-146f6d0-inv6`), G/M
`3c20bcc2-1b8d-4f10-b9d7-de3363a1363f`
(`.build/gm-prodblend-146f6d0-inv6`) and O/M
`05d4d8d9-fc2f-4d02-a440-112dd735e8ba`
(`.build/om-prodblend-146f6d0-inv6`) are all `exact` for `blend-snapshot`
with no findings, exclusions or `input_differences`; the CPU state snapshot
is preserved across O/G/M and GL call/pixel output remains unobserved. Next
producer state callsites to compare are `_GfxSetTextures` `0x10146f740`
(caller `0x146f745`), `_GfxSetTextures` `0x1014703c0` (caller `0x14703c5`),
`_GfxSetShader` `0x1014703d2` (caller `0x14703d7`), `_GfxSetVertexBuffers`
`0x101470452` (caller `0x1470457`), and the second-pass draw caller
`0x1470479` (already O/G/M exact in `_GfxDraw.md`).

## Target-backed label producer first-pass null blend-state limit (2026-12-22)

The earlier direct producer call `_GfxSetBlendState` at `0x10146eaa5`
(caller `0x146eaaa`) executes six times, but its invocation 6 passes
`rsi=0` (null blend-state descriptor). Fresh O `dsh-trace-axz63fuz` (`gl`,
`breakpoint_hit_count=1`, `caller_match_count=6`, selected 6) captures the
handle/master regions (entry and exit master 408 bytes compare identical in
the observed regions) but reports `scientific.problems: ["the state entry
payload was not observed"]` because the mandatory `state=rsi:0:76` selector
resolves to address 0. The reviewed blend comparator also requires a nonzero
RSI state argument and readable state region, so this null-state call shape is
outside the admitted domain; no G or M observation was acquired under it and
the invocation-6 question was deferred. First-pass blend state with a non-null
descriptor remains unverified at this callsite; the second-pass producer call
`0x146f6d0` is O/G/M exact above.

### Null-descriptor semantics, candidate extension, and progression limit

Static decompilation of `_GfxSetBlendState` (`0x15ea0bf`) shows that when RSI
is null the original loads the default blend descriptor from `master+0x80`
and copies its `0x24` bytes to the master snapshot at `master+0x0C..0x30`
(then applies the same GL state logic). Both G `eu4_gl_live_set_blend_state`
and M `eu4_metal_live_set_blend_state` implement the same fallback. Clean
traces were acquired with the `state` selector omitted so no missing-payload
problem is reported: fresh O `dsh-trace-6b3nkqck` (`gl`, observation
`6ea34aa7…4344`, request `06760020…739b`), current G `dsh-trace-x_p05gf0`
(`gl-live`, artifact `b1d86220…b6b4d58`, observation `620a7d1b…353b`, request
`ccc56e33…c0ee`) and temporary G defect `dsh-trace-75d93_h0` (`gl-live`,
artifact `dc728956…6060b`, corrupting the null-state snapshot byte after
`gl_apply_blend_state`; removed and both architectures rebuilt to restore
`b1d86220…b6b4d58`). O/G both record `rsi=0`, preserved handle/master
self-pointer, identical 408-byte master regions outside the allowed snapshot,
and identical exit snapshot `000000000100000000000000068000000100000000000000068000000602000001010101`.

The candidate comparator in `validation/function_compare.py` was extended to
admit the null-descriptor shape (state region absent or unresolved at address
0) while retaining snapshot/master/identity requirements and emitting
`failed_effects: ["blend-snapshot"]` on divergence; `tests.test_trace` gained
null exact/mutation tests (142 tests OK, 9 skipped). Material negative control
`9f30951c-05d2-4a30-bfc4-59c84387a671`
(`.build/ctrl-blendnull-146eaaa/live-differential.json`, contract SHA-256
`321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`) is
`divergent` with finding `snapshot_exit differs (... vs '01000000...')`,
`failed_effects: ["blend-snapshot"]` from O `6b3nkqck` vs defect G `75d93_h0`.
Candidate O/G comparison is `exact` for `blend-snapshot` at
`.build/og-prodblendnull-146eaaa-inv6-ctl/live-differential.json`
(O `6b3nkqck` vs G `x_p05gf0`, no findings/exclusions).

Despite this candidate exact result, `eu4_live_compare` returned
`progression: "Held by the reviewed comparison"` because the pinned reviewed
comparator (revision `5ae2b307…`, contract `2341a63b…`) rejects null RSI as
`incomplete` (`the RSI blend-state pointer was not observed`) rather than
`exact` or `unsupported`; the progress tool only stores/advances a candidate
exact when the reviewed comparator returns `exact` or `unsupported`. No O/G
progress record could therefore be committed and the question remained at
stage `og` (`O/G needs blend-snapshot`), blocking the M trace. Question
`724f3ba3-d3c1-43ca-9d4d-96fd4112890a` is deferred at this reviewed-contract
limit; no M trace or correspondence is claimed for the null-descriptor shape.
All trace/comparison tools were operational; the limit is scientific/contract
coverage in the reviewed comparator.

## Null-RSI blend-state completion (2026-12-22)

The reviewed comparator (revision `43f3687a7e3fb43ca8029f5607503a75c2747500`)
now admits the null-descriptor shape while retaining snapshot/master/identity
requirements, so the deferred shape was reopened as question
`5f9b89b2-6a3d-4a33-9f46-a4fa8a2c8b25` (scope entry `0x15ea0bf`, caller
`0x146eaaa`, invocations gl/gl-live 6; effect `blend-snapshot`).
- **O/G:** `dsh-trace-6b3nkqck` vs `dsh-trace-x_p05gf0` reviewed `exact`
  (`55f6f9eb-611a-4443-903a-a8ea58d7d14a`, contract
  `321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`, no
  findings/exclusions); progress advanced to metal.
- **M:** `dsh-trace-gnbj9vr4` (`metal-live`, replacement
  `eu4_metal_live_set_blend_state`, prepared association
  `e3b-consolidated-association`, caller match 6/selected 6, context active,
  4,708 ops, artifact `ead8d394…5475d4`, observation
  `14c0260d…4ae88fde`, request `3b06f58f…16d4665`) records entry/exit
  `rsi=0`, preserved handle/master self-pointer, and exit snapshot
  `000000000100000000000000068000000100000000000000068000000602000001010101`
  identical to O. Exit `rax` differs (O `0x100000000`, G/M `0x01010101`) but
  the return register is unspecified and outside the contract.
- **G/M and O/M:** reviewed `exact` for `blend-snapshot`, no
  findings/exclusions/input differences: G/M
  `0a09dd5a-bd2a-49b9-96b3-86b547c0873e`, O/M
  `0a422434-18fc-42fc-a728-95b375b2b571`, comparator revision `43f3687a…` (and
  replayed/settled at `9406c0f3…` in Window 9).
- **Limits:** CPU snapshot/shadow comparison only; G issues direct-GL calls
  and M stores the snapshot consumed by its draw seam. GL call/pixel output,
  return register, and independent qualification remain separate.

### Non-separate blend alpha-factor semantics (2026-12-23)

The Window 9 producer target diagnostic in
[`_GfxDraw.md`](../draw/_GfxDraw.md#window-9-target-backed-producer-content-diagnostic-2026-12-23)
found that the G and O producer glyph pass stores snapshot `blend[2]=0` with
RGB factors `GL_SRC_ALPHA/GL_ONE_MINUS_SRC_ALPHA` and placeholder alpha slots
`GL_ONE/GL_ZERO`. `gl_apply_blend_state` correctly issues `glBlendFunc` for
`blend[2]==0`, applying the RGB factors to alpha as well; the M live draw
loader was reading the unused alpha slots directly, producing wrong target
alpha in the second glyph pass. The O/G/M `blend-snapshot` comparison remains
exact for the CPU snapshot and did not detect this GL-call/pixel semantic; the
concrete M implementation fix, native host control, and exploratory frame
measurements are recorded in `_GfxDraw.md`. Existing M trace records built
before that fix are stale for the current M artifact.

### Null-RSI blend-state reacquisition on rebuilt artifacts (2026-12-24)

Reacquired the null-RSI caller `0x146eaaa` invocation 6 `blend-snapshot`
triangle on rebuilt candidate `21679cb` (worktree clean at acquisition):
O `dsh-trace-6b3nkqck`, G `dsh-trace-2js5jz_4` (library `733addd7…`), M
`dsh-trace-8x8kyh04` (library `ee734c4c…`, observation
`dc857037a65388a5d63c4b3782a899626fc0f0793f226e1c0eda6288c339e04b`). Reviewed
comparisons are all `exact` for `blend-snapshot` with no findings, exclusions
or input differences: O/G `f6182c35-839c-4e95-968b-cea17ae3dd3c`, G/M
`19874a04-0c3a-4a94-a6d4-d36f61fe6116`, O/M
`5b2f1fdc-bd66-42ef-a351-fd9479261b95` (comparator revision `9713d381…`,
contract `321231bb…`). Question `5f9b89b2-6a3d-4a33-9f46-a4fa8a2c8b25` was
settled with this dossier. The subsequent shader-translator boundary fix
changes the current M artifact to `1a8e4551…`; on that final worktree-dirty
artifact (`21679cb` + shared translator/test edits) the M trace
`dsh-trace-98j6543s` (observation `927f6d8f…`, 4,708 ops, returned true)
reacquired the same null-RSI caller `0x146eaaa` invocation 6 snapshot, and
reviewed G/M `efb07653-e3cf-442b-965b-40b524fc6e2b` and O/M
`504695b1-f2e9-4dcc-85a0-a09fa193a338` are again `exact` with no findings,
exclusions or input differences; the question is settled on the final
artifact. The blend snapshot is source-independent of the shader helper.

On the subsequent MSAA/BC/RGB8/L8 backend rebuild (`libeu4-metal-live.dylib`
`4ca59a9d97249afd20fb6f0531e8faa7a9b1694414c5715bd960ceb94560086f`) the
settlement was reopened by progress proof because the old M record bound
`1a8e4551…`; it was re-driven through O/G `advance` and a fresh matched
`metal-live` trace. An initial unfiltered trace `dsh-trace-rkaawxuw` hit a
different caller (`0x1470d23`, `CBitmapFont::RenderToScreen`) at invocation 6
and was not used. With `caller_rva=0x146eaaa`, `dsh-trace-y3r6w3n_` captured
the same null-RSI invocation 6 on the new artifact (`4ca59a9d…`, observation
`39f7e13a3bffc51c381abc5234976b0afac37c5e2de2f8ac89da7f501e9f9b73`,
request `6e61f16c…`, `rsi=0`, 4,707 ops, returned true, exit snapshot
`000000000100000000000000068000000100000000000000068000000602000001010101`).
Reviewed comparisons remain `exact` with no findings/exclusions or input
differences: O/G `f6182c35-839c-4e95-968b-cea17ae3dd3c`, G/M
`293c14d6-607b-49df-8c48-84362e1b1376`, O/M
`264dddf5-d776-44ca-8bca-33f53ee2b43d` (comparator `9713d381…`, contract
`321231bb…`). Question `5f9b89b2-6a3d-4a33-9f46-a4fa8a2c8b25` is settled on
the current artifact with this dossier; no `_GfxSetBlendState` code changed.

### caps[10] / 4× MSAA default null-RSI re-check (2026-12-24)

Active investigation `bbb419c0-15a5-4024-9dec-d75650f34cca` reacquired the
null-RSI caller `0x146eaaa` invocation 6 on the current MSAA/BC backend at
checkpoint `1f8d80a` (clean worktree), using `handle=rdi:0:8` and
`master=rdi:0:408:indirect` (the mandatory `state=rsi:0:76` selector fails
when `rsi=0` and was omitted, matching the retained null-RSI protocol).
Fresh O `dsh-trace-82twq420`, G `dsh-trace-7ehk2ubr` (artifact `733addd7…`) and
M `dsh-trace-ylzev2cu` (artifact `abf209a1…`, 4,709 ops, 64 events,
`boundary=null`, caps `0040000001010100000001`, zero traps/invariant
failures/prohibited GL). Reviewed O/G
`6dc2fc3e-b2df-4175-97ff-04291bbd8c11`, G/M
`867c27f2-29dc-4eb7-9711-7fb9695bc76d` and O/M
`e244f037-47a8-471e-8993-117d7335a8f4` are all **exact** for
`blend-snapshot` (contract
`321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`) with
findings `[]`, no exclusions and no input differences. The null-descriptor
default-blend/master-snapshot path corresponds under the 4× MSAA default
drawable; GPU pixel consequences remain outside the CPU trace.

### PR #378 harness reacquisition of the null-RSI blend triangle (2026-12-28)

The PR #378 harness reconciliation changed the reviewed comparator contract to
`82c1081afbeaf1311ad7ada9e10026465e289b455ecfe80a8810663cfe69b7d0` (integration
`ae386616…`), which made the earlier progress records inapplicable. The O trace
`dsh-trace-82twq420` and G trace `dsh-trace-7ehk2ubr` (G library unchanged at
`733addd7…`) remain admitted and their fresh reviewed O/G comparison
`6dc2fc3e-b2df-4175-97ff-04291bbd8c11` is exact for `blend-snapshot`.

Fresh exclusive-Metal trace `dsh-trace-idgiis9p` (`metal-live`,
`_GfxSetBlendState` `0x15ea0bf`, caller_rva `0x146eaaa`, invocation 6, selectors
`handle=rdi:0:8`, `master=rdi:0:408:indirect`, registers `rdi/rsi/rax`,
replacement `eu4_metal_live_set_blend_state`, prepared association
`e3b-consolidated-association`, build_current true, clean worktree at `5414b06`,
library `19e83a9b…`) captured the same null-RSI caller `0x146eaaa`
(`rsi=0` entry/exit, returned true, `caller_match_count=6`,
`breakpoint_hit_count=1`, 4,708 ops, metal status initialized, `boundary=null`).
Fresh reviewed comparisons are exact with findings `[]`, no exclusions and no
input differences: G/M `3e027447-15e1-41ba-99b5-23b16fdf5433` and O/M
`34bcf56b-e948-4bcd-8527-d75b538cd81c`. Question
`bbb419c0-15a5-4024-9dec-d75650f34cca` is settled with this dossier on the
current artifact; no `_GfxSetBlendState` source changed.

### Window 19 current-artifact reviewed blend refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the null-RSI caller `0x146eaaa`
  invocation 6 `blend-snapshot` triangle was re-established on current
  artifacts: O `dsh-trace-82twq420` (reused authentic O), fresh G
  `dsh-trace-hh7gtic5` (library `00235f76…`), fresh M `dsh-trace-vq0ia_l0`
  (artifact `77362b8c…`, `ops_executed:4708`, `events:64`,
  `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi","rax"]`,
  `memory:["handle=rdi:0:8","master=rdi:0:408:indirect"]` (null-RSI protocol
  omits `state=rsi:0:76`).
- Reviewed exact comparisons (contract `28499874…`): O/G
  `0fd667bb-9c1a-46ff-96c5-d197e2ffd49e`, G/M
  `4e39f99d-9ea3-4380-b810-9d90032eefe6`, O/M
  `76fe48b6-ceac-4937-a551-9018edef2f7e`, all effect `["blend-snapshot"]`,
  findings `[]`, excluded `[]`.
- **Settlement:** investigation `3586fcbd-51b6-4085-a6bd-f72a72fb3b38` full
  reviewed `ogm`; CPU snapshot/default-blend correspondence only (no GPU pixel
  claim).
