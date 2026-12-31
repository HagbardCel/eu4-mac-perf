# `_GfxAddVertexShader`

entry_rva: `0x00000000015eafae`
name: `_GfxAddVertexShader`
instruction_count: 135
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

Non-logging calls, in first-seen order: `indirect`, `_glGetError`, `indirect`, `LogShaderError`, `indirect`.
Indirect call instructions in the body: 9. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 135 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `indirect` at instruction `0x00000000015eafe7`. Non-logging calls, in first-seen order: `indirect`, `_glGetError`, `indirect`, `LogShaderError`, `indirect`.
- `inferred`: Detaches any previous object, creates a GL vertex shader (0x8b31), compiles the supplied source, and reads the compile status and info log. Failure deletes the shader object. The attach-on-success path is in this body but its stored side table is only partly mapped.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI (`static-verified`):** entry `0x15eafae`, prologue
  `55 48 89 e5 41 57`; `rdi` unused, `rsi` shader header, `rdx` source string.
  Disassembly confirms old-stage path calls `glDetachShader(program, old_stage)`
  then `glGetError()`; success calls `glDeleteShader(old_stage)` (if old stage
  nonzero), stores the new `glCreateShader(0x8b31)` name at header `+0x04`, and
  returns low byte `1`. Failure takes the info-log/CLogger path and returns 0
  without storing or deleting the created shader.
- **G reconstruction:** registered site `add_vertex_shader` (`_GfxAddVertexShader`,
  `eu4_gl_live_add_vertex_shader`) validates header/source, performs the GL
  detach/get-error/create/shader-source/compile/status/info-log calls, stores the
  created stage at `+0x04` on success and returns 0/1. Failure-path CLogger text
  output is not reconstructed (GL status/info-log calls and return 0 are).
- **Observed O/G pair:** O `dsh-trace-x73_ccxe` ↔ G `dsh-trace-0l9p3c8k`
  (library `2b84fdc9…`) at caller `0x15eb3e5` (`GfxBuildAndAddVertexShader`),
  invocation 1; initial header `010000000000000000000000`, exit header stores
  stage identity at `+0x04` with return low byte `1`, exclusion `[]`.
- **Negative control & positive proof:** injected G defect stored the stage at
  fragment slot `+0x08`; G `dsh-trace-juym021_` produced finding `the
  reconstructed observation changed the other stage slot` and
  `failed_effects:["vertex-shader-stage"]` in `.build/r18-avs-neg-1` (id
  `33af1e89-6177-41c5-839d-4156bc2a3238`). Restored G produced exact positive
  `.build/r18-avs-og-2` (id `584be4c4-3e68-4db4-a582-74e6cc960fe4`, findings
  `[]`, excluded `[]`, reviewed `unsupported` as expected). Contract SHA
  `63d0443a…`, G library `2b84fdc9…`.
- **Limits / pending:** only success-path invocation 1 at this caller is
  runtime-verified; failure logging is not reconstructed, old-stage replacement
  branches are static-only, and G/M and O/M correspondence remains pending.

## Current-build full O/G/M triangle (Window 18, 2026-12-29)

- **M dispatch:** `kSites` entry `{0x15eafae, "_GfxAddVertexShader", 6,
  kPrologue6, 0, "replacement", "replacement",
  FN_PTR(eu4_metal_live_add_vertex_shader)}`. The wrapper body was moved out of
  the anonymous namespace and exported as `eu4_metal_live_add_vertex_shader`;
  it calls `capture_stage(true, shader, source, rva, caller_ra)` to retain the
  source in the Metal shader record and returns 1. The Metal shader header
  keeps program identity and leaves the GL-style stage-name slot unchanged;
  bytes `+0x04..+0x07` are backend-local stage identity and excluded.
- **Current-build comparison (contract `028527ef…`, investigation
  `f344e136-bb41-4e9a-bb8f-fd566097b1d3`):** O `dsh-trace-x73_ccxe`,
  current G `dsh-trace-bgsq57dh` (library `c851ad34…`), current M
  `dsh-trace-nx9d4it1` (artifact `3e5ebf89…`, caller `0x15eb3e5`
  `GfxBuildAndAddVertexShader`, invocation 1, dispatch frame
  `eu4_metal_live_add_vertex_shader`, Metal report `status:"initialized"`,
  context active, init succeeded, handoff verified, events 8, ops 0).
  - O/G: negative `a41d599d-37e8-47ea-a583-0fbf55d201d8`
    (`.build/r18-avs-m-neg-1`, retained G defect stored stage at +0x08 ->
    `the reconstructed observation changed the other stage slot`, failed
    `vertex-shader-stage`); positive `993a78e7-3fa6-4fa2-8a5c-c69004a9b653`
    exact in `.build/r18-avs-m-og-1`, findings `[]`, excluded `[]`.
  - G/M: negative `65d2217e-ae34-4512-b10e-76bbe9399303`
    (`.build/r18-avs-m-gm-neg-1`, M defect `dsh-trace-0w3op03_` returned 0
    without staging -> `returned_true differs (True vs False)`, failed
    `vertex-shader-stage`); positive `633e31ea-89d2-4c89-8024-8d69763ca89a`
    exact in `.build/r18-avs-m-gm-1`, findings `[]`, excluded `0x4..0x7`.
  - O/M: negative `f16b44ea-f778-4b16-9a48-c72bc922bdc0`
    (`.build/r18-avs-m-om-neg-1`, same M defect); positive
    `b867635a-db49-45b3-8146-8de82ea59eae` exact in
    `.build/r18-avs-m-om-1`, findings `[]`, excluded `0x4..0x7`. Restored M
    rebuild SHA-256 `3e5ebf89…` matches the correct artifact.
- **Validation level / limits:** CPU transition/header and return equality for
  this one success invocation; Metal stage retention is recorded by the
  adapter event and header preservation is compared, while bytes `0x4..0x7`
  remain backend-local and excluded. Failure logging, old-stage replacement
  branches, actual Metal MSL compilation/linking, and GPU draw use are not
  established by this trace contract.

## Current-contract/current-artifact revalidation (Window 18, 2026-12-29)

- After the `_GfxAddPixelShader` cross-metal contract correction (contract
  `99282c52…`) and export of `eu4_metal_live_add_pixel_shader` (M artifact
  `a07bfa67…`), `_GfxAddVertexShader` was revalidated at the same contract and
  M build in investigation `90dcada8-5a28-4cbd-8c70-c4be18377b7e` without code
  changes: current M trace `dsh-trace-jvndm61a` (artifact `a07bfa67…`, caller
  `0x15eb3e5`, invocation 1, dispatch frame
  `eu4_metal_live_add_vertex_shader`, Metal report `status:"initialized"`,
  context active, init succeeded, handoff verified, events 8, ops 0).
- O/G negative `75e70bbe-2328-45d6-a67b-8e8403f629b3` (`.build/r18-avs-re-neg-1`),
  positive `c6e2bda7-d349-4c22-b42b-ddf67621f46c` exact
  (`.build/r18-avs-re-og-1`); G/M negative
  `702cfeea-f643-4646-bec5-0aeef394446f` (`.build/r18-avs-re-gm-neg-1`),
  positive `d25f0cf9-b903-4147-98e9-36afa4fc3f41` exact
  (`.build/r18-avs-re-gm-1`, excluded `0x4..0x7`); O/M negative
  `e6616ddb-59b9-401c-b624-45c170943e66` (`.build/r18-avs-re-om-neg-1`),
  positive `c84cbb12-349f-4d2c-86d3-0ae38df1f94c` exact
  (`.build/r18-avs-re-om-1`, excluded `0x4..0x7`). Settled full `ogm` as
  settlement `90dcada8-5a28-4cbd-8c70-c4be18377b7e`; the preceding first
  current-contract full settlement of `_GfxAddPixelShader`
  (`94dfee75-c0b2-43d6-87d2-9db6891b266e`, contract `99282c52…`, M
  `a07bfa67…`) was at the same code/contract and is retained in its dossier.
