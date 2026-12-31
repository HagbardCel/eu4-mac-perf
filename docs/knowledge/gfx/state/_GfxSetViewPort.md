# `_GfxSetViewPort`

entry_rva: `0x00000000015ea4f8`
name: `_GfxSetViewPort`
instruction_count: 13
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

Non-logging calls, in first-seen order: `_glViewport`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 13 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_glViewport` at instruction `0x00000000015ea527`. Non-logging calls, in first-seen order: `_glViewport`.
- `inferred`: Copies the caller rectangle onto master+0xac through +0xc0 and calls glViewport. Which of those dwords are x, y, width, and height is fixed by the glViewport argument order in the decompilation: the second vector's two dwords, then the first vector's y and x. Treat that component order as inferred until an instruction-level read confirms it.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI and glViewport mapping:** The pinned body takes the master in
  `rdi` and the 0x18-byte rectangle pointer in `rsi`, copies 0x18 bytes to
  master `+0xac..+0xc3`, and calls `glViewport` with
  `(u32 @ rect+0x10, u32 @ rect+0x14, u32 @ rect+0x04, u32 @ rect+0x00)`.
  Instruction-level decompilation (`0x15ea4f8`, 13 instructions) confirms the
  second vector's x/y followed by the first vector's width/height.
- **G:** `eu4_gl_live_set_viewport` (`site: set_viewport`, `0x15ea4f8`,
  prologue `55 48 89 e5 f3 0f 6f 06`) guards the master (`0xc4` readable) and
  rectangle (`0x18` readable), copies the exact 0x18 bytes to master
  `+0xac..+0xc3`, and issues the direct `glViewport(rect+0x10, rect+0x14,
  rect+0x04, rect+0x00)` call. Live trace proved placement and dispatch
  (`gl_installation: set_viewport 015ea4f8 _GfxSetViewPort`; patched `e9 rel32`
  target `eu4_gl_live_set_viewport`, `returned: true`).
- **Observed O/G pair:** O `dsh-trace-7b_hxbp4` (`gl`, caller_rva `0x149b21f`,
  `CGraphics::InitGfx`, invocation 1) with selectors `master=rdi:0:408` and
  `viewport=rsi:0:24` observed input rectangle
  `5d040000c00600000000803f000000000000000000000000` (height 1117, width
  1728, scalar `0x3f800000`, zero x/y); the master entry rectangle was zero and
  exit stored the same 24 bytes at `+0xac..+0xc3` with all other master bytes
  preserved. Negative control: a targeted G defect (`master_bytes[0xac] ^= 1`
  after the copy) was built, traced as `dsh-trace-16fc_wby` (library
  `8bf302aa…`, `build_current: true`), and compared into
  `.build/r18-viewport-neg-1`: id `40e8b848-3b0b-4b4a-95a9-d16646c71d17`,
  disposition `divergent`, findings including `master_exit_rectangle differs`,
  `master_store_exact differs (True vs False)`, `height differs (1117 vs
  1116)`, `failed_effects: ["viewport-state"]`. After restoring G and
  rebuilding, G `dsh-trace-axpq6u38` (library `c2b53891…`,
  `build_current: true`) compared into `.build/r18-viewport-og-1`: id
  `3d8cd79b-9033-43d8-b52b-58116548a6c7`, disposition `exact`, findings `[]`,
  no excluded offsets, effect `viewport-state` (candidate contract
  `479dfb1f…`). The reviewed integration comparator returned `unsupported`
  because it does not yet carry this candidate contract.
- **Limits and pending Metal:** The trace contract covers the CPU master
  rectangle transition and input/other-master preservation at this observed
  invocation. The direct `glViewport()` call is verified by matching the
  decompiled argument mapping in G's source, not by the register/memory trace;
  GL-call/pixel output remains separate. Metal `wrapper_set_viewport` (now
  exported as `eu4_metal_live_set_viewport`) stores the same rectangle in the
  master for later backend viewport selection; its Window 19 full O/G/M
  observation is recorded below.

## Window 19 Metal observation and full O/G/M closure (2026-12-29)

- **Dispatch export:** `wrapper_set_viewport` was replaced by the exported stable
  identity `eu4_metal_live_set_viewport` in `eu4_metal_live.mm` and remains
  wired at `0x15ea4f8` (`kSites`); both Release archs rebuilt (M artifact
  `77362b8c…`; G artifact unchanged `00235f76…`).
- **Current-contract triangle (candidate contract SHA `3ad82c9e…`):** O
  `dsh-trace-7b_hxbp4` (reused authentic O), fresh G `dsh-trace-le8trt4k`
  (library `00235f76…`), fresh M `dsh-trace-82c8v79c` (artifact `77362b8c…`),
  caller `0x149b21f` (`CGraphics::InitGfx(SWindowHandle)`), invocation 1,
  selectors `registers:["rdi","rsi"]`,
  `memory:["master=rdi:0:408","viewport=rsi:0:24"]`. M report
  `status:"initialized"`, `context_active:true`, `init_succeeded:true`,
  `handoff_verified:true`, `events:5`, `ops_executed:0`.
- **Negative control:** O vs retained G defect `dsh-trace-16fc_wby` under the
  current contract SHA — `4aec3634-0957-4a30-a6d7-c3f2c179bdd8`
  (`.build/w19-viewport-neg-1`), divergent, findings include
  `master_exit_rectangle differs`, `master_store_exact differs`, `height differs
  (1117 vs 1116)`, `failed_effects:["viewport-state"]`.
- **Positive candidate comparisons (reviewed comparator `unsupported`, contract
  not integrated):** O/G `871d2ee9-1eed-490c-bbf2-1a66a408eac3`
  (`.build/w19-viewport-og-1`), G/M
  `5f7fd96a-d556-4591-ac0b-dc36b7663077` (`.build/w19-viewport-gm-1`), O/M
  `76ed590b-ef2b-4812-a8b6-6d329eba57fd` (`.build/w19-viewport-om-1`), all
  exact, `effects:["viewport-state"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `52c539cd-3540-40d3-bcfc-b92ec2282605` full
  provisional `ogm` (`viewport-state`). Limits remain CPU master-transition
  equality at this invocation only; direct GL `glViewport`/backend pixel effect
  and non-default caller states are not observed by this contract.
