# `_GfxCreateShader`

entry_rva: `0x00000000015eae97`
name: `_GfxCreateShader`
instruction_count: 16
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

Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `indirect`.
Indirect call instructions in the body: 1. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 16 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `/usr/lib/libc++.1.dylib::operator.new` at instruction `0x00000000015eaea2`. Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `indirect`.
- `inferred`: Allocates 0x78 bytes, clears the qword at +4, and stores a glCreateProgram name in the first dword.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI and initialization (`static-verified`):** entry `0x15eae97`, 16
  instructions, prologue `55 48 89 e5 53`. The body allocates `0x78` bytes, writes
  a zero qword at `+0x04` (stage flags at `+0x04`/`+0x08`), calls
  `glCreateProgram` (`CreateProgramObjectARB`) and stores the resulting GL
  program name at `+0x00`. The remaining `+0x0c..+0x77` bytes are not touched by
  this function (uninitialized allocation payload).
- **G reconstruction:** registered G site `create_shader` (`_GfxCreateShader`,
  `eu4_gl_live_create_shader`) allocates `0x78` bytes, zeroes `+0x04..+0x0b`,
  calls `glCreateProgram()` and stores the dword at `+0x00`, leaving the rest
  uninitialized as in the original. Contract `shader-create-header` observes the
  first `0x0c` bytes and checks argument presence, GL program identity
  non-zero, stage-flag qword zero, and exact initial header equality; Metal
  projects the program identity word at `+0x00` and excludes `0x00..0x03`.
- **Observed O/G pair:** O `dsh-trace-36k9k0a9` and G `dsh-trace-b_f1mtu0`
  (library `5259fa88…`) at caller `0x1511e8d` (`CreateEffectFromFileNew`),
  invocation 1. Both return initial header
  `010000000000000000000000` (program name 1, zero stage flags), exact with
  excluded `[]`.
- **Negative control and positive proof:** injected G defect filled the
  stage-flag qword with byte `0x01` instead of zero; divergent G
  `dsh-trace-5ns0qjs9` (artifact `8b3f1d60…`) produced finding `the
  reconstructed observation did not clear the stage flags` and
  `failed_effects:["shader-create-header"]` in `.build/r18-shader-neg-1`
  (control id `257bdbd0-26f5-4baa-9f7c-e50e0087f0d7`). Restored G produced
  exact positive `.build/r18-shader-og-1` (id
  `f4cf5ba2-a675-4b0a-b9eb-da786a021532`, findings `[]`, excluded `[]`).
  Reviewed comparator returns `unsupported` because the integration revision
  lacks this candidate contract.
- **Limits / pending:** Only the initial 0x0c bytes at this caller/invocation
  are runtime-verified; the untouched `0x0c..0x77` bytes are intentionally
  outside the contract. The pre-existing Metal `wrapper_create_shader` currently
  memsets the whole `0x78` header and reserves its own shader slot identity;
  G/M and O/M correspondence is unestablished and the initialization difference
  must be reconciled before broader M claims.

## Current-build full O/G/M triangle (Window 18, 2026-12-29)

- **M dispatch:** `kSites` entry `{0x15eae97, "_GfxCreateShader", 5,
  kPrologue5, 0, "replacement", "replacement",
  FN_PTR(eu4_metal_live_create_shader)}`. The wrapper body was moved out of the
  anonymous namespace and exported as `eu4_metal_live_create_shader`; it
  reserves a Metal shader slot, allocates a zeroed 0x78 header with a nonzero
  backend-local shader id at `+0x00`, publishes the engine header, and returns
  it. Program id bytes `+0x00..+0x03` are backend-local and excluded in cross-mode
  comparisons; stage flags `+0x04..+0x0b` are zeroed exactly as in O/G.
- **Current-build triangle (contract `028527ef…`, investigation
  `c27c55e0-e226-4951-a550-2a71ad92973c`):** O `dsh-trace-36k9k0a9`, current G
  `dsh-trace-zftpdr4z` (library `c851ad34…`), current M `dsh-trace-y3mkixit`
  (artifact `7e2ff955…`, caller `0x1511e8d` `CreateEffectFromFileNew`,
  invocation 1, dispatch frame `eu4_metal_live_create_shader`, Metal report
  `status:"initialized"`, context active, init succeeded, handoff verified,
  events 6, ops 0). Non-program header bytes `+0x04..+0x0b` and stage-flag
  zeroing match in all three modes; program ids are nonzero (1).
  - O/G: negative `bedc16e8-93c3-4cc8-9ba6-5790a93c9864`
    (`.build/r18-csh-m-neg-1`, retained G defect filled stage flags ->
    `the reconstructed observation did not clear the stage flags`, failed
    `shader-create-header`); positive `db441d6f-cce1-4326-99fd-191c96b71982`
    exact in `.build/r18-csh-m-og-1`, findings `[]`, excluded `[]`.
  - G/M: negative `b1e75f9d-289c-49d0-8c8e-e913393b4cbe`
    (`.build/r18-csh-m-gm-neg-1`, M defect `dsh-trace-0gb5un7h` set stage-flag
    byte 0x04=1 -> same finding, failed `shader-create-header`); positive
    `82f9c066-d2bf-4653-bd98-d9f16b55c0b9` exact in `.build/r18-csh-m-gm-1`,
    findings `[]`, excluded `0x00..0x03`.
  - O/M: negative `2367ead6-8334-4e99-b72d-a11ec5fbb65e`
    (`.build/r18-csh-m-om-neg-1`, same M defect); positive
    `aebef40a-0165-4616-842b-ab4937c1dedf` exact in `.build/r18-csh-m-om-1`,
    findings `[]`, excluded `0x00..0x03`. Restored M rebuild SHA-256 `7e2ff955…`
    matches the correct artifact.
- **Validation level / limits:** CPU transition equality for the first 0x0c
  header bytes at this caller/invocation; Metal additionally reserves a bounded
  shader record and publishes the header (no GPU shader object yet). The
  uninitialized `0x0c..0x77` bytes remain outside the contract; program ids are
  backend-local and excluded across backends. Metal has no GL program object;
  later stage/draw behavior is not claimed here.
- **Current-contract/current-artifact revalidation:** Under contract
  `99282c52…` and M artifact `a07bfa67…` (investigation
  `ab6ca354-0faa-4350-a377-705e84a328d0`), current M `dsh-trace-nqd6pq6l`
  (dispatch `eu4_metal_live_create_shader`, events 6, ops 0, context active,
  handoff verified, initialized) reproduced exact O/G
  (`2850d2e0-0bf6-41fc-85d9-4e7f0b522561`), G/M
  (`0f4d7a62-a421-47c2-9317-689e451c3dd8`, excluded `0x0..0x3`), and O/M
  (`dcb690be-47fe-4403-8e8f-9362df16135d`, excluded `0x0..0x3`) with fresh
  in-question controls (`c65641b1…`, `9aec12e5…`, `aebf8f69…`).
