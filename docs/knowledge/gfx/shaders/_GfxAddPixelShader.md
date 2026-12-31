# `_GfxAddPixelShader`

entry_rva: `0x00000000015eb425`
name: `_GfxAddPixelShader`
instruction_count: 197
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
Indirect call instructions in the body: 11. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 197 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `indirect` at instruction `0x00000000015eb45e`. Non-logging calls, in first-seen order: `indirect`, `_glGetError`, `indirect`, `LogShaderError`, `indirect`.
- `inferred`: Same compile sequence as the vertex add, with shader type 0x8b30 and a longer info-log buffer. Success-side storage is only partly mapped.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI (`static-verified`):** entry `0x15eb425`, prologue
  `55 48 89 e5 41 57`; `rdi` unused, `rsi` shader header, `rdx` source string.
  Disassembly confirms old-stage path calls `glDetachShader(program, old_stage)`
  for header `+0x08`, then `glGetError()`; success calls
  `glDeleteShader(old_stage)` (if nonzero), stores the new
  `glCreateShader(0x8b30)` name at header `+0x08`, and returns low byte `1`.
  Failure collects an info log (capacity 3000 into 3008 bytes) and takes the
  CLogger path before returning 0 without storing or deleting the new shader.
- **G reconstruction:** registered site `add_pixel_shader` (`_GfxAddPixelShader`,
  `eu4_gl_live_add_pixel_shader`) validates header/source, performs the GL
  detach/get-error/create/shader-source/compile/status/info-log calls, stores the
  created stage at `+0x08` on success and returns 0/1. Failure-path CLogger text
  output is not reconstructed (GL status/info-log calls and return 0 are).
- **Observed O/G pair:** O `dsh-trace-t6no0ry_` ↔ G `dsh-trace-9ha1e3c0`
  (library `6bc8dc2f…`) at caller `0x15eb844` (`GfxBuildAndAddPixelShader`),
  invocation 1; initial header `010000000200000000000000` (program 1, vertex
  GL shader name 2 at `+0x04`, pixel slot 0), exit header
  `010000000200000003000000` stores the pixel stage GL shader name 3 at `+0x08`
  with return low byte `1`, exclusion `[]`.
- **Negative control & positive proof:** injected G defect stored the stage at
  vertex slot `+0x04`; G `dsh-trace-r_k33hoi` produced finding `the
  reconstructed observation changed the other stage slot` and
  `failed_effects:["pixel-shader-stage"]` in `.build/r18-aps-neg-1` (id
  `55a3a658-6bba-45ba-8926-14dd822d2166`). Restored G produced exact positive
  `.build/r18-aps-og-1` (id `6e84d617-61ff-4225-b4ed-0032ea80ed8a`, findings
  `[]`, excluded `[]`, reviewed `unsupported` as expected). Contract SHA
  `060777cf…`.
- **Limits / pending:** only success-path invocation 1 at this caller is
  runtime-verified; failure logging is not reconstructed, old-stage replacement
  branches are static-only, and G/M and O/M correspondence remains pending.

## Current-build full O/G/M closure and contract correction (Window 18, 2026-12-29)

- **M dispatch and observed header semantics:** `kSites` entry `{0x15eb425,
  "_GfxAddPixelShader", 6, kPrologue6, 0, "replacement", "replacement",
  FN_PTR(eu4_metal_live_add_pixel_shader)}`. The wrapper body was moved out of
  the anonymous namespace and exported as `eu4_metal_live_add_pixel_shader`; it
  calls `capture_stage(false, shader, source, rva, caller_ra)`, which retains
  the stage and source in the Metal backend shader record, and returns 1.
  Metal does not write GL shader names into the header stage words before link;
  in the real startup sequence original/G headers enter with vertex GL name 2 at
  `+0x04`, while the Metal header still has 0 there, and Metal leaves the pixel
  word `+0x08` as 0 until link.
- **Contract correction (`99282c52…`):** initial cross-mode header identity
  equality (`program_entry`, `stage_entry`, `other_slot_entry`) remains enforced
  for GL/GL pairs. For a Metal pair, all 12 header bytes are backend-local
  (program and stage identity words) and excluded cross-mode, while each
  observation's within-call invariants (`program_preserved`,
  `other_slot_preserved`, `outside_slot_preserved`, `source_pointer_nonzero`)
  and `returned_true` remain required. `tests/test_trace.py` adds the real
  startup header fixture (O vertex slot 2 vs Metal 0) and Metal failure case;
  154 tests pass.
- **Current-build triangle (contract `99282c52…`, investigation
  `94dfee75-c0b2-43d6-87d2-9db6891b266e`):** O `dsh-trace-t6no0ry_`, current G
  `dsh-trace-psuowx94` (library `c851ad34…`), current M `dsh-trace-_01kpf73`
  (artifact `a07bfa67…`, caller `0x15eb844` `GfxBuildAndAddPixelShader`,
  invocation 1, dispatch frame `eu4_metal_live_add_pixel_shader`, Metal report
  `status:"initialized"`, context active, init succeeded, handoff verified,
  events 10, ops 0).
  - O/G: negative `3827e5bd-baea-42ac-b2ef-d7e274d2d562`
    (`.build/r18-aps-m-neg-1`, retained G defect stored stage at +0x04 ->
    `the reconstructed observation changed the other stage slot`, failed
    `pixel-shader-stage`); positive `8d1bc09f-1b37-4fd1-89df-486ef7e5f3e1`
    exact in `.build/r18-aps-m-og-1`, findings `[]`, excluded `[]`.
  - G/M: negative `69c49b8c-ae52-4352-8fab-04e08f263e0f`
    (`.build/r18-aps-m-gm-neg-1`, M defect `dsh-trace-hbxy5a58` returned 0
    without staging -> `returned_true differs (True vs False)`, failed
    `pixel-shader-stage`); positive `a94984dc-09b2-45ff-b4f3-0273f27c8962`
    exact in `.build/r18-aps-m-gm-1`, findings `[]`, excluded `0x0..0xb`.
  - O/M: negative `2e7d59bd-314b-4a73-8797-c5053e04ba26`
    (`.build/r18-aps-m-om-neg-1`, same M defect); positive
    `abd509ac-7078-4f58-9af2-a81f0d273960` exact in `.build/r18-aps-m-om-1`,
    findings `[]`, excluded `0x0..0xb`. Restored M rebuild SHA-256
    `a07bfa67…` matches the correct artifact.
- **Validation level / limits:** CPU success return and within-observation
  header preservation at this one success-path invocation; GL O/G additionally
  proves the pixel slot and preserved vertex slot bytes. Metal stage/source
  retention is recorded by the adapter and backend record, not observable as a
  header slot; bytes `+0x0..+0xb` are excluded cross-mode for Metal. Failure
  CLogger path, old-stage replacement branches, MSL compile/link, and GPU draw
  use remain unestablished.
