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
