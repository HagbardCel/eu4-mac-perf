# `_GfxCreateVertexBuffer`

entry_rva: `0x00000000015ebcb3`
name: `_GfxCreateVertexBuffer`
instruction_count: 46
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `indirect`.
Indirect call instructions in the body: 4. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 46 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `/usr/lib/libc++.1.dylib::operator.new` at instruction `0x00000000015ebcd9`. Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `indirect`.
- `inferred`: Increments nGLVBCount, allocates a 12-byte header, stores stride and vertex count, then glGenBuffers, binds GL_ARRAY_BUFFER (0x8892), and uploads with glBufferData. The usage enum is a shifted immediate.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI and behavior (`static-verified`):** entry `0x15ebcb3`, 46
  instructions. `rdi` is the handle (unused in the body), `rsi` the payload
  pointer (null is admitted for allocation-only upload), `rdx` the vertex count
  (`size`), `rcx` the vertex stride, `r8` the usage selector, `r9` unused.
  The body increments process global `nGLVBCount` at image offset `0x223857c`,
  allocates `0xc` bytes, writes `+0x00 = stride (rcx)`, `+0x04 = count (rdx)`,
  then calls `glGenBuffers(1, +0x08)`, `glBindBuffer(0x8892, name)`,
  `glBufferData(0x8892, count*stride, data, usage*4 + 0x88e4)` and
  `glBindBuffer(0x8892, 0)`, returning the header. All 12 bytes are written.
- **G reconstruction:** registered G site `create_vertex_buffer` (`_GfxCreateVertexBuffer`,
  `eu4_gl_live_create_vertex_buffer`) performs the same counter increment,
  header layout, GL calls and usage translation directly on the original GL
  context; it guards a non-null payload's readable extent. Contract
  `vertex-create-header` checks argument fields (`rdi`/`rsi` nonzero status,
  `rdx`/`rcx`/`r8`), header stride/count match against ECX/EDX, GL identity
  presence and full 12-byte header equality (Metal projects the backend
  identity word at `+0x08` and excludes `0x08..0x0b`).
- **Observed O/G pair:** O `dsh-trace-4d33fk18` and G `dsh-trace-jy8qk1am`
  (library `9546f106…`) at caller `0x14d44e4`
  (`CPdxParticleObject::OnResetDevice`), invocation 1. Entry registers:
  `rdx=36000`, `rcx=1`, `r8=1`, `rsi=0` (null source allocation). Both return
  header `01000000a08c000001000000` (stride 1, count 36000, GL buffer name 1),
  exact with excluded `[]`.
- **Negative control and positive proof:** injected G defect swapped the stride
  and count header stores; divergent G `dsh-trace-s231oakf` (artifact
  `054e9dbf…`) produced findings `the reconstructed observation wrote a stride
  that differs from ECX` and `the reconstructed observation wrote a count that
  differs from EDX`, with `failed_effects:["vertex-create-header"]`, in
  `.build/r18-vb-neg-1` (control id
  `921732db-140d-4281-81a6-e92a7b71ee42`). Restored G produced exact positive
  `.build/r18-vb-og-1` (id `25edfb96-d9ab-4a48-9a0b-dffde9e615f5`, findings
  `[]`, excluded `[]`). Reviewed comparator returns `unsupported` because the
  integration revision lacks this candidate contract.
- **Limits / pending:** Only this allocation-only caller/invocation is
  runtime-verified; non-null payload uploads, other usage values and callers,
  and the exact counter value were not traced. Metal's pre-existing
  `wrapper_create_vertex_buffer` retains its own Metal identity and usage
  mapping; G/M and O/M correspondence is unestablished.

## Current-build full O/G/M triangle (Window 18, 2026-12-29)

- **M dispatch:** `kSites` entry `{0x15ebcb3, "_GfxCreateVertexBuffer", 6,
  kPrologue6, 0, "replacement", "replacement",
  FN_PTR(eu4_metal_live_create_vertex_buffer)}`. The wrapper body was moved out
  of the anonymous namespace and exported as
  `eu4_metal_live_create_vertex_buffer`; it guards the active master/adapter,
  allocates and fills the 12-byte header (stride at +0, count at +4), creates
  the Metal buffer with a zero-filled staging backing for the null source,
  stores the 0-based Metal buffer index at +8, increments `nGLVBCount`, and
  returns the header. In the Metal header the buffer identity at +8 is
  backend-local (index 0 observed) and excluded cross-mode; Metal reporting
  `events:5, ops_executed:0, status:"initialized"`, context active, init
  succeeded, handoff verified.
- **Current-build triangle (contract `028527ef…`, investigation
  `c2ae0227-6ce6-436f-8b0d-6010262d8692`):** O `dsh-trace-4d33fk18`, current G
  `dsh-trace-hakx_z4j` (library `c851ad34…`), current M `dsh-trace-wxr_ck74`
  (artifact `a2822f96…`, caller `0x14d44e4` `CPdxParticleObject::OnResetDevice`,
  invocation 1, dispatch frame `eu4_metal_live_create_vertex_buffer`). Arguments
  rdi nonzero, rsi=0, rdx=36000, rcx=1, r8=1; header stride 1 at +0 and count
  36000 at +4 match across O/G/M.
  - O/G: negative `ca5d8919-565d-48f6-811d-baab2d4c4e19`
    (`.build/r18-cvb-m-neg-1`, retained G defect swapped stride/count stores ->
    stride/count differs findings, failed `vertex-create-header`); positive
    `8f66a9b1-acb3-4cf2-ba01-b0907f797064` exact in `.build/r18-cvb-m-og-1`,
    findings `[]`, excluded `[]`.
  - G/M: negative `ff5b79aa-d5c4-4ac4-9262-16200458f3ca`
    (`.build/r18-cvb-m-gm-neg-1`, M defect `dsh-trace-r8nfvgnx` swapped
    stride/count stores -> same findings, failed `vertex-create-header`);
    positive `5361198f-e45a-400a-a330-f84ff17ddd88` exact in
    `.build/r18-cvb-m-gm-1`, findings `[]`, excluded `0x8..0xb`.
  - O/M: negative `ee309252-dc55-48f6-a608-b76c7d602b09`
    (`.build/r18-cvb-m-om-neg-1`, same M defect); positive
    `d5730dea-42a1-4142-ace5-6285e965f608` exact in `.build/r18-cvb-m-om-1`,
    findings `[]`, excluded `0x8..0xb`. Restored M rebuild SHA-256 `a2822f96…`
    matches the correct artifact.
- **Validation level / limits:** CPU transition equality for header bytes +0..+7
  and argument correspondence at this allocation-only caller/invocation. The
  Metal buffer identity bytes +8..+11 are backend-local and excluded; buffer
  contents/upload correctness (null-source staging is zero-filled live storage,
  not original content), non-null uploads, other usages/callers, counter value,
  and GPU draw consumption remain unverified.
- **Current-contract/current-artifact revalidation:** Under contract
  `99282c52…` and M artifact `a07bfa67…` (investigation
  `b7740cc9-4194-4953-8f04-7bc6fe150baf`), current M `dsh-trace-gsgpvyrl`
  (dispatch `eu4_metal_live_create_vertex_buffer`, events 5, ops 0,
  context active, handoff verified, initialized) reproduced exact O/G
  (`13d13aee-e5cb-4c92-aa38-0b06debbafa6`), G/M
  (`5e3698ea-a140-4030-a4cc-52da28966a71`, excluded `0x8..0xb`), and O/M
  (`43d81ce4-611c-455c-a0dd-adee5ccb1735`, excluded `0x8..0xb`) with fresh
  in-question controls (`73d98913…`, `faa4a7ab…`, `91cb25b6…`).
