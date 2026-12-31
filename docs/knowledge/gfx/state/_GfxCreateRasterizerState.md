# `_GfxCreateRasterizerState`

entry_rva: `0x00000000015e9db2`
name: `_GfxCreateRasterizerState`
instruction_count: 24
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

Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLRasterizerState::Init`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 24 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `/usr/lib/libc++.1.dylib::operator.new` at instruction `0x00000000015e9dc1`. Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLRasterizerState::Init`.
- `inferred`: Allocates 0x2c bytes, copies the description from +0x10, and calls SOpenGLRasterizerState::Init.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI and conversion:** The pinned body allocates `0x2c` bytes, copies
  `0x1c` bytes from the caller description (`+0x10..+0x2b`; the declared
  description is `0x1a` bytes, so the final two copied bytes have no declared
  source), then calls `SOpenGLRasterizerState::Init` (`0x15edbfe`). Init writes
  header `+0x00 = 0x405`, `+0x04 = 0x1b02 - (desc[0] == 1)`,
  `+0x08 = 0x901` iff `(desc[4] == 2) == (desc[8] != 0)` else `0x900`,
  `+0x0c = desc[0x18]`, and `+0x0d = desc[4] != 0`; bytes `+0x0e..+0x0f` are
  Init padding.
- **G:** `eu4_gl_live_create_rasterizer_state` (`site: raster_state`,
  `0x15e9db2`, prologue `55 48 89 e5 41 56`) calls the shared
  `gfx_create_rasterizer_state`/`gfx_fill_raster_state` implementation. G copies
  the declared `0x1a` description bytes and reproduces every Init field above;
  the zeroed allocation leaves excluded padding/trailing bytes deterministic.
  The live trace proved placement and dispatch (`gl_installation:
  raster_state 015e9db2 _GfxCreateRasterizerState`; patched `e9 rel32` target
  `eu4_gl_live_create_rasterizer_state`, `returned: true`).
- **Observed O/G pair:** O `dsh-trace-r3o0r2bn` (`gl`, caller_rva `0x149af9b`,
  `CGraphics::InitGfx`, invocation 1) with selectors `description=rsi:0:26` and
  `object@exit=rax:0:44` observed descriptor `0200000002000000...` and exit
  header words `0x405, 0x1b02, 0x0900, 0x0100` plus the copied descriptor.
  Negative control: a targeted G defect (`state[4] ^= 1`) was built, traced as
  `dsh-trace-mb0ixy5a` (library `cd60103a…`, `build_current: true`), and
  compared into `.build/r18-raster-neg-1`: id
  `7401abaf-0c3a-4a63-abb4-909d54fda392`, disposition `divergent`, finding
  `the consequential object byte 0x4 differs (0x02 vs 0x03)`,
  `failed_effects: ["rasterizer-state-create-abi"]`. After restoring G and
  rebuilding, G `dsh-trace-nys6mttb` (library `c2b53891…`,
  `build_current: true`) compared into `.build/r18-raster-og-1`: id
  `ecf928ed-01d0-41e4-94af-b95e4eaa3b2f`, disposition `exact`, findings `[]`,
  excluded offsets `0xe, 0xf, 0x2a, 0x2b`, effect
  `rasterizer-state-create-abi` (candidate contract `479dfb1f…`). The reviewed
  integration comparator returned `unsupported` because it does not yet carry
  this candidate contract; both candidate records bind the same contract SHA
  and negative-control artifact.
- **Limits and pending Metal:** The contract covers CPU header content and
  descriptor preservation for this observed invocation only; allocation
  address/aliasing behavior, other descriptor branches and all GPU effects are
  outside this trace. Metal `wrapper_create_raster` (now exported as
  `eu4_metal_live_create_rasterizer_state`) shares the same
  `gfx_create_rasterizer_state` implementation and is installed at `0x15e9db2`;
  its Window 19 full O/G/M observation is recorded below.

## Window 19 Metal observation and full O/G/M closure (2026-12-29)

- **Dispatch export:** `wrapper_create_raster` was replaced by the exported
  stable identity `eu4_metal_live_create_rasterizer_state` in `eu4_metal_live.mm`
  and remains wired at `0x15e9db2` (`kSites`); both Release archs rebuilt
  (M artifact `77362b8c…`; G artifact unchanged `00235f76…`).
- **Current-contract triangle (candidate contract SHA `3ad82c9e…`):** O
  `dsh-trace-r3o0r2bn` (reused authentic O), fresh G `dsh-trace-wlygmgfy`
  (library `00235f76…`), fresh M `dsh-trace-bmzo8b19` (artifact `77362b8c…`),
  caller `0x149af9b` (`CGraphics::InitGfx(SWindowHandle)`), invocation 1,
  selectors `registers:["rsi","rax"]`,
  `memory:["description=rsi:0:26","object@exit=rax:0:44"]`. M report
  `status:"initialized"`, `context_active:true`, `init_succeeded:true`,
  `handoff_verified:true`, `events:5`, `ops_executed:0`.
- **Negative control:** O vs retained G defect `dsh-trace-mb0ixy5a` under the
  current contract SHA `3ad82c9e…` — `626a0f09-731a-4ad5-b77d-0ddb1e168b08`
  (`.build/w19-raster-neg-1`), divergent, finding
  `the consequential object byte 0x4 differs (0x02 vs 0x03)`,
  `failed_effects:["rasterizer-state-create-abi"]`.
- **Positive candidate comparisons (reviewed comparator `unsupported`, contract
  not integrated):** O/G `8fb14d8c-3026-4b4a-a8be-ed46ac8464f4`
  (`.build/w19-raster-og-1`), G/M
  `a30fa596-b842-4794-b099-d62d878633bd` (`.build/w19-raster-gm-1`), O/M
  `45a87c4a-dd81-4aa8-91e5-0a839399141e` (`.build/w19-raster-om-1`), all exact,
  `effects:["rasterizer-state-create-abi"]`, findings `[]`, excluded
  `["0xe","0xf","0x2a","0x2b"]`.
- **Settlement:** investigation `bd049a5d-6c2a-42f8-b823-aa5331ea3e8f` full
  provisional `ogm` (`rasterizer-state-create-abi`). Limits remain CPU state
  header/descriptor equality at this invocation only; GPU state effect is not
  observed here.
