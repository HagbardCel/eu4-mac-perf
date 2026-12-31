# `_GfxOnResetMasterContext`

entry_rva: `0x00000000015ea49b`
name: `_GfxOnResetMasterContext`
instruction_count: 23
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `GetOpenGLContextRasterizerState`, `GetOpenGLContextDepthStencilState`, `GetOpenGLContextBlendState`, `_GfxSetBlendState`, `_GfxSetDepthStencilState`, `_GfxSetRasterizerState`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 23 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `GetOpenGLContextRasterizerState` at instruction `0x00000000015ea4a8`. Non-logging calls, in first-seen order: `GetOpenGLContextRasterizerState`, `GetOpenGLContextDepthStencilState`, `GetOpenGLContextBlendState`, `_GfxSetBlendState`, `_GfxSetDepthStencilState`, `_GfxSetRasterizerState`.
- `inferred`: Reads those same three embedded GL snapshots, then re-applies the objects stored at master+0x80, +0x88, and +0x90 through the three setters.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI and sequence (`static-verified`):** entry `0x15ea49b`, prologue
  `55 48 89 e5 53`, 23 instructions. RDI is the master/self-pointer context.
  The body calls `GetOpenGLContextRasterizerState(master+0x54)`,
  `GetOpenGLContextDepthStencilState(master+0x30)`, and
  `GetOpenGLContextBlendState(master+0x0c)`, then applies
  `_GfxSetBlendState(master, *(master+0x80))`,
  `_GfxSetDepthStencilState(master, *(master+0x88))`, and tail-calls
  `_GfxSetRasterizerState(master, *(master+0x90))`.
- **Getter layout (`static-verified` from disassembly):**
  - Rasterizer writes `0xb40->+4`, `0xb45->+0`, `0xb46->+8`, and byte
    `+0xc = (0xc11 == 1)`, `+0xd = (0xb44 == 1)` relative to `master+0x54`.
  - Depth/stencil writes bytes `+0/+1` directly from `0xb71/0xb72`, `0xb74->+4`,
    byte `+8` from `0xb90`, and dwords `0xb98->+0x10`, `0xb92->+0x14`,
    `0xb93->+0xc`, `0xb94->+0x18`, `0xb95->+0x1c`, `0xb96->+0x20` relative to
    `master+0x30`.
  - Blend writes bytes `+0/+1 = (0xbe2==1)/(0xbc0==1)`, dwords
    `0x80c9->+4`, `0x80c8->+8`, `0x80cb->+0x10`, `0x80ca->+0x14`, `0x8009->+0xc`,
    `0x883d->+0x18`, `0xbc1->+0x1c`, raw 4-byte boolean mask `0xc23->+0x20..+0x23`,
    and computed byte `+2` (0 when `+0x18==0x8006 && +0x14==0 && +0x10==1`; else 1
    unless `+0x10==+4 && +0x14==+8`, then `+0x18 != +0xc`) relative to `master+0x0c`.
- **G reconstruction:** registered site `on_reset_master_context`
  (`_GfxOnResetMasterContext`, `eu4_gl_live_on_reset_master_context`) mirrors the
  three query groups and their offsets, then invokes the existing G blend,
  depth, and rasterizer setters with the master/self handle and the pointers
  stored at `+0x80/+0x88/+0x90`.
- **Observed O/G pair:** O `dsh-trace-hqvi85oa` ↔ G `dsh-trace-uk10h38o`
  (library `cd1ed7b7…`) at caller `0x149b444` (`CGraphics::OnResetDevice()`),
  invocation 1. Master entry and exit snapshots are byte-identical in this
  invocation (`blend_snapshot`, `depth_snapshot`, `raster_snapshot` exact,
  excluded `[]`, findings `[]`); default state pointers and unrelated master
  bytes are preserved.
- **Negative control & positive proof:** injected G defect passed the blend
  state slot as the rasterizer state; G `dsh-trace-xwt_ezab` (library
  `bad9e406…`) produced finding `raster_snapshot differs
  ('05040000021b00000009000000010000' vs '00000000010000000000000006800000')`
  and `failed_effects:["master-context-reset"]` in `.build/r18-ormc-neg-1`
  (id `6e5b50f9-1818-4c13-8a10-a1d91b342cc5`). Restored G produced exact
  positive `.build/r18-ormc-og-1` (id
  `68e01e49-f79b-41d3-9c91-a46727500168`, findings `[]`, excluded `[]`,
  reviewed `unsupported` as expected). Contract SHA `41e6699b…`.
- **Validation level / limits:** at this invocation the master entry and exit
  bytes are already equal (the startup context matches the default states), so
  the trace contract verifies final default snapshot values and preservation
  but cannot distinguish an intermediate GL query sequence or a memory no-op
  from O; getter queries/order and setter GL effects are static-verified only.
  Only invocation 1 at this caller is observed; G/M and O/M correspondence
  remain pending.
- **Post-refactor revalidation (`current build`):** after factoring the three
  GL state-query helpers into shared G helpers and adding the `_GfxReset` and
  `_GfxShutdown` G sites, current G library `c851ad34…` was rechecked in a
  fresh investigation: negative control G `dsh-trace-rryg0pte` (library
  `eee6849a…`, wrong rasterizer slot) diverged in `.build/r18-ormc-neg-2`
  (id `a2c93c41-92f3-4d0b-81ba-26ae44582514`, finding `raster_snapshot differs
  ('05040000021b00000009000000010000' vs '00000000010000000000000006800000')`,
  failed `master-context-reset`); restored current G `dsh-trace-6rxn9n7y`
  (library `c851ad34…`) compared exact in `.build/r18-ormc-recheck-2` (id
  `a81d91eb-6cff-4778-8313-98cde2e20c68`, findings `[]`, excluded `[]`,
  controls accepted, reviewed `unsupported` as expected).

## O/G/M closure and exclusive-Metal observation (2026-12-29)

- **M dispatch (`live-seams` verified):** `kSites` entry
  `{0x15ea49b, "_GfxOnResetMasterContext", 5, kPrologue5, 0, "replacement",
  "replacement", FN_PTR(eu4_metal_live_on_reset_master_context)}`. The wrapper
  body was moved out of the anonymous namespace and exported under the stable
  visibility identity `eu4_metal_live_on_reset_master_context` so the debugger
  observer resolves the installed entry directly and caller RA capture remains
  in the one wrapper body (`require_active_master`, then
  `gfx_apply_blend/depth/raster(..., 1)` on the master default slots; failure
  stops with an invariant boundary).
- **Exclusive-Metal observation:** M `dsh-trace-g2dasriu` (`metal-live`,
  artifact `d19571c3…f546f1`, replacement
  `eu4_metal_live_on_reset_master_context`, caller `0x149b444`
  `CGraphics::OnResetDevice()`, invocation 1, captured 1/1). Dispatch frame
  `eu4_metal_live_on_reset_master_context` at entry `0x15ea49b`; Metal report
  `status:"initialized"`, `context_active:true`, `init_succeeded:true`,
  `handoff_verified:true`, events 5 (shim installed, window created with the
  OpenGL flag cleared, splash renderer skipped, CAMetalLayer handoff, init
  success), `ops_executed:0`, no GL/interop diagnostics.
- **Current-build full triangle (contract `41e6699b…`, investigation
  `798e7eeb-f376-4eba-ba87-4bf2b7c61feb`):**
  - O/G: negative control `f0405973-55de-4256-a0e0-ef8fcac7632c`
    (`.build/r18-ormc-m-neg-1`, wrong rasterizer slot fails
    `master-context-reset`); positive
    `dfc574e3-6599-4e14-877a-6c7ea4acbf26` exact, findings `[]`, excluded `[]`.
  - G/M: negative control `1ff674c6-f31c-458e-a58a-cc729526fe2d`
    (`.build/r18-ormc-gm-neg-1`, retained wrong-rasterizer G trace
    `dsh-trace-rryg0pte` vs M, finding `raster_snapshot differs
    ('00000000010000000000000006800000' vs
    '05040000021b00000009000000010000')`, failed `master-context-reset`);
    positive exact in `.build/r18-ormc-gm-3` (id
    `14a20e6d-e285-4d87-8dfc-012362876e49`, findings `[]`, excluded `[]`,
    reviewed `unsupported` as expected).
  - O/M: negative control `1927144d-98d9-46a2-b435-b0b409749585`
    (`.build/r18-ormc-om-neg-1`, M defect `dsh-trace-wu7mm0f2` overwrote the
    rasterizer snapshot after apply, finding `raster_snapshot differs
    ('05040000021b00000009000000010000' vs
    '00000000021b00000009000000010000')`, failed `master-context-reset`);
    restored M library SHA `d19571c3…` matches the original correct artifact,
    positive exact in `.build/r18-ormc-om-2` (id
    `7662e41d-998b-4fba-a085-25039b686a39`, findings `[]`, excluded `[]`,
    reviewed `unsupported` as expected).
- **Validation level / remaining limits:** this establishes **CPU transition
  equality** for the observed master snapshots/pointers at this one
  invocation across O, G, and M. The master entry/exit bytes are identical
  here, so intermediate GL queries/setter effects, actual Metal GPU state
  application (no draw or present was executed; `ops_executed:0`), and
  non-default input states are not exercised by this contract and remain
  static/implementation-level claims. Failure paths and repeated/idempotent
  invocations are not runtime-observed.
- **Current-contract/current-artifact revalidation:** Under contract
  `99282c52…` and M artifact `a07bfa67…` (investigation
  `7568377d-6050-4dbb-9e28-2438d6bbb7e6`), current M `dsh-trace-q4vmshig`
  (dispatch `eu4_metal_live_on_reset_master_context`, events 5, ops 0,
  context active, handoff verified, initialized) reproduced exact O/G
  (`6e8cca5c-3165-46a2-928d-3953f9492cdc`), G/M
  (`84af3d3b-85ad-45aa-b0a2-41450ffe1051`), and O/M
  (`ec7e6dea-8052-4dd6-b638-94c5fdf7ba3d`) with fresh in-question controls
  (`064d2076…`, `f678a70a…`, `73e6779a…`), findings/excluded `[]`.

## Window 19 contract-SHA revalidation (2026-12-29)

- **Current-artifact triangle (candidate contract SHA `3ad82c9e…`):** O
  `dsh-trace-hqvi85oa` (reused authentic O), fresh current-build G
  `dsh-trace-qd7yhr2e` (library `00235f76…`), fresh current-build M
  `dsh-trace-m0orw_2o` (artifact `4edfd969…`), caller `0x149b444`
  (`CGraphics::OnResetDevice()`), invocation 1, selectors `registers:["rdi"],
  memory:["master=rdi:0:408"]`. M report `status:"initialized"`,
  `context_active:true`, `init_succeeded:true`, `handoff_verified:true`,
  `events:5`, `ops_executed:0`.
- **Negative controls under current contract SHA:**
  - O/G `a210bacc-aa5b-4294-a95a-eedc28f78827` (`.build/w19-ormc-neg-og-1`,
    retained wrong-rasterizer G `dsh-trace-rryg0pte` vs O): divergent,
    `failed_effects:["master-context-reset"]`.
  - G/M `f47bfd1e-7fb2-41f8-8645-35f4e300f74c`
    (`.build/w19-ormc-gm-neg-1`, wrong-rasterizer G vs current M): divergent,
    `failed_effects:["master-context-reset"]`.
  - O/M `2096393b-0fce-4888-9bbd-dee0f6a9eb25`
    (`.build/w19-ormc-om-neg-1`, retained Metal snapshot-overwrite defect
    `dsh-trace-wu7mm0f2` vs O): divergent,
    `failed_effects:["master-context-reset"]`.
- **Positive candidate comparisons (reviewed comparator returned
  `unsupported`, as this candidate contract is not yet integrated):** O/G
  `d3eaad43-9927-473a-9efa-1a80d34fb023` (`.build/w19-ormc-og-1`), G/M
  `6f00a350-db8d-4c19-a540-acfc1ccde1a1` (`.build/w19-ormc-gm-1`), O/M
  `ee9468bf-8849-4e14-923d-d1d42a1189cf` (`.build/w19-ormc-om-1`), all exact,
  `effects:["master-context-reset"]`, findings/excluded `[]`.
- **Settlement:** investigation `4d32ccde-8203-41ad-8c24-079d050faaef` full
  `ogm` (provisional candidate contract), replacing the invalidated
  `7568377d`. Limits from previous sections remain (CPU snapshot/pointer
  equality at this invocation only; no GPU draw/present effect).

## Window 19 Metal artifact refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`), the current triangle was reacquired: O
  `dsh-trace-hqvi85oa` (reused authentic O), G `dsh-trace-qd7yhr2e` (unchanged
  library `00235f76…`), fresh M `dsh-trace-hsshtsal` (artifact `77362b8c…`),
  caller `0x149b444` inv 1, selectors `registers:["rdi"]`,
  `memory:["master=rdi:0:408"]`; M report `status:"initialized"`,
  `context_active:true`, `init_succeeded:true`, `handoff_verified:true`,
  `events:5`, `ops_executed:0`.
- Fresh in-question negative controls under contract `3ad82c9e…`: wrong-raster
  G vs refreshed M `c9fc32e8-41db-45fc-8453-fd20b24e8ff9` and O vs retained M
  snapshot defect `a63c94aa-8339-4bdc-b361-ad3b05aa2ed0`, both divergent with
  `failed_effects:["master-context-reset"]`.
- Exact positive comparisons: O/G
  `8fc647ba-d540-4544-a468-c8e098980a47`, G/M
  `5d2a0554-1ef7-4eb8-933b-8d68734c665f`, O/M
  `f4009c7e-c2d7-4ef8-924e-560334b744c2`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `53fab9a0-9a77-4087-8b09-84b47412be9d` full
  provisional `ogm`; `4d32ccde` remains retained historical settlement.
