# `_GfxSetDepthStencilState`

entry_rva: `0x00000000015ea261`
name: `_GfxSetDepthStencilState`
instruction_count: 80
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

Non-logging calls, in first-seen order: `_glDepthMask`, `_glEnable`, `_glDisable`, `_glDepthFunc`, `_glEnable`, `_glDisable`, `_glStencilMask`, `_glStencilFunc`, `_glStencilOp`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 80 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_glDepthMask` at instruction `0x00000000015ea28e`. Non-logging calls, in first-seen order: `_glDepthMask`, `_glEnable`, `_glDisable`, `_glDepthFunc`, `_glEnable`, `_glDisable`, `_glStencilMask`, `_glStencilFunc`, `_glStencilOp`.
- `inferred`: Writes depth mask, enables or disables the depth test, sets the depth func, and does the same for stencil mask, func, and op. Unchanged fields are skipped. The GL enum translation lives in the state object, not in this function's immediates alone.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Phase 7 candidate evidence (2026-12-19)

The following observations apply to the unmerged Phase 7 candidate retained at
`5ef6735d`. The admitted acquisitions identify the observed artifacts.
Source-to-binary associations were unverified and several acquisitions used a
dirty worktree. The current integrated frontier is recorded in
[status](../../../status.md#migration-orientation).

The earlier unmerged candidate (not present in this worktree) added the G replacement `eu4_gl_live_set_depth_state`
(`gl-live`, site `set_depth_state`) and extends the M replacement
`eu4_metal_live_set_depth_state` (`metal-live`, prepared association
`e3b-consolidated-association`) to copy any readable `0x24`-byte converted
depth-stencil snapshot into `master+0x30`, preserving the original header
fields and leaving all other master bytes untouched.

Invocation 2 (`GfxOnResetMasterContext`, return RVA `0x15ea4dd`) now has exact
O/G evidence under `eu4_live_compare`:
O `dsh-trace-ir9s1pfj` (`gl`, observation SHA-256
`3eb5bf2e93aa1de90f55f88c4c3e1a3afc55bbac58d1fe30e14ce3f7ded96710`) and G
`dsh-trace-mitliyms` (`gl-live`, artifact SHA-256
`37dbea3068f7cd810dd1389a13830a04b60e738095e19004e05eb77bfdae5bee`,
observation SHA-256
`28eacd75c3b1d87be665d2d44301da37fae6b451b8f6d7be77d96ab9f4bb3e9b`),
`.build/live-depth-og1/live-differential.json`. The comparator admits the
state header, handle/master identity, preservation, and snapshot copy while
excluding the five indeterminate constructor padding bytes.

M post-init traces `dsh-trace-1qtb_29x` (`CGraphics::Setup2dGraphics`) and
`dsh-trace-uwgtyfnw` (`CGraphics::Render2dObjectsToScreen`, artifact SHA-256
`165311d3e7b21894b159ebc4f894382ceabd4a8f004544205b9a874604709d5c`)
return successfully. Exclusive Metal capture `dsh-metal-xjpcivsp` (artifact
SHA-256 `165311d3e7b21894b159ebc4f894382ceabd4a8f004544205b9a874604709d5c`,
prepared association SHA-256
`d3e347143812540e4436569faecc25859d86dbd443c34d6199d9ad5a8e4bef34`)
continued past the depth-stencil setter and render2d calls and stopped at the
next boundary `_GfxPresent` (`0x15ea6cb`, expected unsupported boundary) with
an active Metal context. Same-invocation G/M and O/M comparison for these post-init
calls remains open: O/G `gl` tracing starts at process launch and a `count:3`
request for the later `Setup2dGraphics` call exceeded the bounded trace budget,
while `metal-live` tracing begins after initialization. Old/new state
transitions, wireframe interaction and independent qualification remain open.

## Current worktree round-5 evidence (2026-12-19)

The current worktree (HEAD `99ffd14` plus round-5 edits) implements the
reconstructed CPU transition once in
`renderer/engine/gfx_set_depth_state.{hpp,cpp}` and shares it between G and M:

- **Original behavior.** `_GfxSetDepthStencilState` compares the supplied
  `0x24`-byte state header with the master snapshot at `+0x30` (null selects
  the current state pointer at master `+0x88`). It issues each corresponding
  GL depth/stencil setter only when that field changed, then copies all
  `0x24` bytes (including the five constructor padding bytes) to master
  `+0x30`, preserving all other master bytes and the supplied state object.
- **G.** `eu4_gl_live_set_depth_state` performs direct OpenGL setter calls in
  the original order and conditionally skips unchanged fields; selector
  `set_depth_state` is registered at `0x15ea261` (six-byte prologue
  `55 48 89 e5 41 57`).
- **M.** `eu4_metal_live_set_depth_state` (exported replacement at
  `0x15ea261`) uses the same shared transition with no-op effect callbacks;
  the master snapshot is consumed by the Metal draw backend when it prepares
  the depth/stencil descriptor. The earlier default-only depth check is no
  longer an admission restriction for this setter.
- **Comparator.** `compare_set_depth_state` in
  `validation/function_compare.py` verifies handle/master/state identities,
  preservation, snapshot copy, and consequential bytes at entry/exit while
  excluding only the five indeterminate copied padding bytes
  (master offsets `0x32`, `0x33`, `0x39`, `0x3a`, `0x3b`).

Authentic O trace `dsh-trace-xa1wjj7f` (`gl`, invocation 3,
`CGraphics::Setup2dGraphics`, caller RVA `0x149d061`) is matched by G trace
`dsh-trace-vdw1ygc3` (`gl-live`, site `set_depth_state`, artifact SHA-256
`f20cae9b7c1c1a70c581cd79b85c3d12dbb28cbe95400b4bab557a8501bd3a2c`, dirty
round-5 candidate) and M trace `dsh-trace-e2jwyjih` (`metal-live`, replacement
`eu4_metal_live_set_depth_state`, artifact SHA-256
`44d86e700929643ad13c20d439342fa3cb44a66c4d650ec9f588f414627c21f3`, prepared
association `e3b-consolidated-association`, dirty round-5 candidate). O/G
(`reference_invocation=3`, `candidate_invocation=3`), O/M and G/M (explicit
post-init shift to M invocation 1) are all `exact` with `excluded_offsets
["0x32","0x33","0x39","0x3a","0x3b"]` in
`.build/compare-set-depth-{og,om,gm}/live-differential.json`.

Exclusive Metal capture `dsh-metal-vn_2d3gg/metal-live` continued past the
depth setter with active context (`ops_executed: 2`) and stopped at the next
guarded boundary `_GfxPresent` (`0x15ea6cb`, caller RVA `0x149db0e`, expected
unsupported engine boundary). This is a reach record, not qualification. Both
architectures build; `eu4-live-host` passes (253 arm64 / 257 x86_64 checks),
direct engine-draw controls pass, focused contract tests including
`SetDepthStateContractTests` pass 16 tests; full `tests.test_trace` retains
only its pre-existing environmental failures (92 tests: 27 failures, 52
errors, 9 skipped, all `the retained research destination is temporary
storage`). Limits: O invocations 1 and 2 (`GfxInit` /
`GfxOnResetMasterContext`) are pre-M-init only and are not paired with M;
G direct GL setter effects are established by static reconstruction and
execution, not rendered pixel comparison; old-state non-default transitions,
wireframe interaction and qualification remain open.

## Window 19 current-artifact pre-M-init M reach limit (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `77362b8c…`, G
  `00235f76…`), the `_GfxSetDepthStencilState` startup caller `0x15e9a48`
  invocation 1 was re-observed: fresh G `dsh-trace-6nxezkq3`
  (`build_current:true`, library `00235f76…`, selectors `handle=rdi:0:8`,
  `master=rdi:0:140:indirect`, `state=rsi:0:36`) is reviewed exact against
  authentic O `dsh-trace-xa1wjj7f` (record `ccbdd6bb-81f2-4601-9367-94d4025f1e09`,
  effect `depth-state-transition`, excluded `0x32,0x33,0x39,0x3a,0x3b`).
- A fresh current-artifact M trace at the same caller/selectors
  (`dsh-trace-r6qu_mpg`) was operational (`operational.ok:true`, restoration
  settled, `status:"initialized"`, `events:64`) but scientifically incomplete:
  `breakpoint_hit_count:0`, `caller_match_count:0`, `ops_executed:343775`,
  `status:"incomplete"`, finding `the retained invocation sequence is
  incomplete`. The original O/G invocation at caller `0x15e9a48` is part of
  pre-`_GfxInit` startup; exclusive-Metal tracing begins after `_GfxInit` and
  the replacement init path does not re-execute that callsite.
- Investigation `570080e9-1de4-4bac-b7dd-162b920ce256` is deferred on this
  pre-M-init pairing boundary. Historical post-init caller `0x149d061`
  correspondence remains retained; no current-artifact G/M or O/M claim is
  added for the pre-init invocation.
