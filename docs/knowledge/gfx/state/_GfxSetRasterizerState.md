# `_GfxSetRasterizerState`

entry_rva: `0x00000000015ea35a`
name: `_GfxSetRasterizerState`
instruction_count: 65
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

Non-logging calls, in first-seen order: `_glEnable`, `_glDisable`, `_glPolygonMode`, `_glEnable`, `_glDisable`, `_glCullFace`, `_glFrontFace`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 65 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_glEnable` at instruction `0x00000000015ea388`. Non-logging calls, in first-seen order: `_glEnable`, `_glDisable`, `_glPolygonMode`, `_glEnable`, `_glDisable`, `_glCullFace`, `_glFrontFace`.
- `inferred`: Enables or disables scissor, sets polygon mode, cull face, and front face. Byte +0x194 on the dereferenced handle forces the line polygon mode. _GfxInit clears that byte on the master allocation. _GfxForceWireframe writes the same displacement on the pointer it receives. Those two pointers are not proved to be the same object.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M capability completion (round 12, 2026-12-20)

- **Original contract:** `rdi` is the master handle and `rsi` the state
  pointer. The body validates both, updates scissor enable (`+0x0c` state vs
  `+0x60` master), polygon mode (`+0x194` master wireframe forces line mode),
  cull enable (`+0x0d` state vs `+0x61` master), `glCullFace(state+0)` and
  `glFrontFace(state+8)`, and snapshots the first 16 state bytes (the
  transformed raster snapshot) into master `+0x54..+0x63`; wireframe writes
  line mode at master `+0x58`.
- **G:** `eu4_gl_live_set_rasterizer_state` (`site: set_rasterizer_state`,
  6-byte prologue `55 48 89 e5 41 57`) reproduces those checks and direct GL
  calls. `compare_set_rasterizer_state` in `validation/function_compare.py`
  compares the raster snapshot, wireframe, pointer/header identity, state and
  master preservation, the 16-byte header (`0x00..0x0f`), and all 21 defined
  `SRasterizerDescription` bytes (`0x10..0x18`, `0x1c..0x29`), explicitly
  declaring the five struct/allocation padding offsets
  `0x19..0x1b, 0x2a..0x2b` in `excluded_offsets`; the comparator rejects
  unexpected master edits. `SetRasterizerStateContractTests` covers positive
  and negative cases.
- **M:** `eu4_metal_live_set_rasterizer_state` is installed at `0x15ea35a`.
  `gfx_apply_raster` reconstructs the expected `0x2c` descriptor header via
  `gfx_fill_raster_state`, compares state bytes `0..0x0d`, copies the
  16-byte snapshot to master `+0x54..0x63`, and rejects wireframe-active or
  tampered headers instead of accepting only the default state. The live-host
  control creates a non-default CCW state (header front `0x901`), checks the
  master snapshot changes and restores to `0x900`.
- **Evidence:** All five retained traces observed the default CW (`0x0900`)
  state: O `dsh-trace-_w_5fech` inv 2 (caller `CGraphics::OnResetDevice`) ↔
  G `dsh-trace-myhssig5` inv 2 exact (`.build/r12-raster-2-og-v2`); O
  `dsh-trace-4y1x8637` inv 4 (caller `0x149d1d7`) ↔ G `dsh-trace-sgru9syj`
  inv 4 exact (`.build/r12-raster-4-4-og`); O/G inv 4 ↔ M `dsh-trace-7qq7q_x1`
  inv 2 (explicit shift; M replaces `_GfxInit`, so invocations after init are
  shifted by two) exact (`.build/r12-raster-4-2-om`,
  `.build/r12-raster-4-2-gm`). M trace artifact `5610191c...`, G artifact
  `dd1874e5...`. M capture `dsh-metal-tkvm8t9p/metal-live` passed the
  non-default CCW state boundary (`caller 0x146ea48`) and stopped at `_GfxDraw`.
- **Round-13 non-default CCW trace:** M `dsh-trace-c58ynfzu` (artifact
  `d1aef159...`, `caller_rva: "0x146ea48"`, caller
  `CBitmapFont::RenderToTexture`, selected global hit/invocation 141) captured
  entry state `front_face=0x901` (`state` bytes
  `05040000021b00000109000000010000...`), master entry snapshot, and the
  post-call master snapshot update with `returned: true`, `ops_executed=4680`
  and presented image `c668b054...`. O attempt `dsh-trace-edfnglm1`
  (`caller_rva 0x146ea48`, same selectors) stopped incomplete with
  `breakpoint_hit_count=43`, `caller_match_count=0` because the 120 s session
  cap expires before hit 141; G was not retried after that operational limit.
  Direct O/G traces at this caller remain open (M-only witness).
- **Indirect CCW corroboration:** the terrain `_GfxDrawIndexed` O/G/M exact
  traces `dsh-trace-col1q1fw` / `dsh-trace-ny62_lca` / `dsh-trace-bp0ffhmv`
  all observe the master raster snapshot with front face `0x901` and compare
  `exact`.
- **Round-16 O/G/M caller-gated completion (2026-12-21):** Using the T1 direct
  `E8` callsite gate with `caller_rva: "0x146ea48"`, O
  `dsh-trace-b3aqflg8`, G `dsh-trace-66kjzghb` (artifact `eeef0dd...`,
  `build_current: true`) and M `dsh-trace-fwv3xuap` (artifact `4b9119...`,
  `build_current: true`, Metal report `status: initialized`, 4,680 ops) each
  matched invocation 1 with `caller_match_count=1` and the same selectors
  `master=rdi:0:408:indirect`, `state=rsi:0:44`. Reviewed comparisons O/G
  `68be89a7-69d1-4ce5-9043-2f4ec64130c4`, O/M
  `bc4dc4ac-5dc9-4826-8afd-fd4153cac290` and G/M
  `62ab9f12-7e91-42d3-b32d-c26f0c2a8be3` are all `exact` for
  `rasterizer-snapshot` (excluded padding offsets `0x19,0x1a,0x1b,0x2a,0x2b`),
  with non-default CCW `front_face=0x901` observed consistently across O/G/M and
  the master raster snapshot preserved/updated as expected.
- **Limits:** Non-default CCW (`0x0901`, `caller 0x146ea48`) now has `live_host`
  control plus O/G/M trace exactness; indirect CCW corroboration remains the
  terrain `_GfxDrawIndexed` exact traces. Wireframe remains explicitly refused
  in M `gfx_apply_raster` and is covered by host negative controls.

### Window 19 current-artifact reviewed rasterizer refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the non-default CCW caller
  `0x146ea48` invocation 1 `rasterizer-snapshot` triangle was re-established on
  current artifacts: O `dsh-trace-b3aqflg8` (reused authentic O), fresh G
  `dsh-trace-djp2fwxx` (library `00235f76…`), fresh M `dsh-trace-6t8qfe5v`
  (artifact `77362b8c…`, `ops_executed:4680`, `events:64`,
  `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi","rax"]`,
  `memory:["master=rdi:0:408:indirect","state=rsi:0:44"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `6095f173-6098-49ba-994c-eaa7498735cc`, G/M
  `743acf91-f9a7-4fa8-8b37-b293b7635610`, O/M
  `55b26a7d-abc4-459f-bcda-67065b08e36a`, all effect
  `["rasterizer-snapshot"]`, findings `[]`, excluded
  `["0x19","0x1a","0x1b","0x2a","0x2b"]`.
- **Settlement:** investigation `51f5a3c8-9756-4e7f-8065-2d64f903b7ed` full
  reviewed `ogm`; CPU snapshot/master-consistency correspondence with
  `front_face=0x901` (no GPU effect claim).
