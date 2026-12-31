# `_GfxDestroyVertexBuffer`

entry_rva: `0x00000000015ebd4c`
name: `_GfxDestroyVertexBuffer`
instruction_count: 18
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `indirect`, `/usr/lib/libc++.1.dylib::operator.delete`.
Indirect call instructions in the body: 1. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 18 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ebd6a`. Non-logging calls, in first-seen order: `indirect`, `/usr/lib/libc++.1.dylib::operator.delete`.
- `inferred`: glDeleteBuffers on the name at header+8, deletes the header, and decrements nGLVBCount.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI (`static-verified`):** entry `0x15ebd4c`, prologue
  `48 85 ff 74 2f 55` (`test rdi,rdi; je`), 18 instructions. If `rdi` (header)
  is null it returns immediately. Otherwise it calls
  `glDeleteBuffers(1, &header->name)` with the dword at header `+0x08`,
  `operator delete(header)`, and decrements the dword `nGLVBCount` at
  image-relative RVA `0x223857c`. Return value is void/undefined.
- **G reconstruction:** registered site `destroy_vertex_buffer`
  (`_GfxDestroyVertexBuffer`, `eu4_gl_live_destroy_vertex_buffer`) returns on
  null, guards header/image-base readability, calls `glDeleteBuffers(1, &name)`
  using the dword at `+0x08`, invokes `::operator delete(header)`, and
  decrements `g_live_image_base + 0x223857c`.
- **Observed O/G pair:** O `dsh-trace-lo4c_kg9` ↔ G `dsh-trace-p9snn6xf`
  (library `119c462b…`) at caller `0x14d443b`
  (`CPdxParticleObject::OnLostDevice()`), invocation 1. Entry header is
  `01000000a08c000001000000` (stride 1, count 36000, GL name 1) in both; the
  exit payload is heap allocator metadata and is intentionally not compared,
  while `header_released` is true in both. Excluded offsets `[]`, findings `[]`.
- **Negative control & positive proof:** injected G defect replaced
  `::operator delete(header)` with a no-op; G `dsh-trace-87_dgt6_` (library
  `2ee1aed4…`) left the exit header equal to the entry header, producing
  finding `the reconstructed observation did not release the header` and
  `failed_effects:["vertex-buffer-release"]` in `.build/r18-dvb-neg-1`
  (id `7b6a9a3d-9e70-4d4d-95e8-cf3d91ebb84b`). Restored G produced exact
  positive `.build/r18-dvb-og-1` (id `09b05e8c-c6d6-40f1-bc87-aab5b9b5c0ad`,
  findings `[]`, excluded `[]`, reviewed `unsupported` as expected). Contract
  SHA `6609dcc3…`.
- **Validation level / limits:** the live O/G contract observes the CPU/header
  release transition and entry header; the `glDeleteBuffers` call and
  `nGLVBCount` decrement are static-verified and not directly observed by the
  trace contract; the null branch is static-only; G/M and O/M correspondence
  remain pending.

## O/G/M closure and Metal identity contract correction (Window 18, 2026-12-29)

- **M dispatch:** `kSites` entry `{0x15ebd4c, "_GfxDestroyVertexBuffer", 5,
  kDestroyVB5, 0, "replacement", "replacement",
  FN_PTR(eu4_metal_live_destroy_vertex_buffer)}`. The wrapper body was moved
  out of the anonymous namespace and exported as
  `eu4_metal_live_destroy_vertex_buffer` for direct observation; it requires
  an active Metal adapter, calls `eu4_live_metal_destroy_buffer`, decrements
  `nGLVBCount` at image RVA `0x223857c`, and deletes the header (null returns
  without effect).
- **Contract correction (`028527ef…`):** authentic Metal observation showed
  the header at `+0x08` holds the 0-based Metal buffer index, which is `0` for
  this invocation (`01000000a08c000000000000`), whereas GL modes hold the
  nonzero GL name (`01000000a08c000001000000`). The contract now requires a
  nonzero `header_identity` only for GL modes and excludes bytes `0x08..0x0b`
  in comparisons involving `metal-live`, while still comparing stride, count,
  and `header_released`; added a metal zero-identity exact fixture.
- **Current-build triangle (contract `028527ef…`, investigation
  `934ed8f8-3492-4c43-ba64-5286c94166fd`):** O `dsh-trace-lo4c_kg9`, current G
  `dsh-trace-ksve3t7g` (library `c851ad34…`), current M `dsh-trace-9kxw6jsv`
  (artifact `4eb27f2c…`, context active, init succeeded, handoff verified,
  events 64, `ops_executed:3`, status `initialized`, dispatch frame
  `eu4_metal_live_destroy_vertex_buffer`, caller `0x14d443b`, invocation 1).
  - O/G: negative `7664865e-ea10-48f4-a8c9-11b53c45b60b`
    (`.build/r18-dvb-c-neg-1`, G defect skipped delete -> `the reconstructed
    observation did not release the header`, failed `vertex-buffer-release`);
    positive `3b82aca8-09c6-48bc-8696-36d90257804a` exact, findings `[]`,
    excluded `[]`.
  - G/M: negative `52f258b2-af78-4b8c-8ad5-4ef2fe6bc4f8`
    (`.build/r18-dvb-c-gm-neg-1`, M defect `dsh-trace-azijnxq7` skipped
    `operator delete` -> header remained equal, failed `vertex-buffer-release`);
    positive `6877f536-193e-40d4-aa7c-988f6580e43a` exact in
    `.build/r18-dvb-c-gm-1`, findings `[]`, excluded `["0x8","0x9","0xa","0xb"]`.
  - O/M: negative `5d5a2226-b639-4b6f-a4c5-b3a0228eda66`
    (`.build/r18-dvb-c-om-neg-1`, same M defect), positive
    `a39ad1e8-610a-40d0-b1e5-7ec3477cddc5` exact in `.build/r18-dvb-c-om-1`,
    findings `[]`, excluded `["0x8","0x9","0xa","0xb"]`. Restored M rebuild
    SHA-256 `4eb27f2c…` matches the original correct artifact.
- **Validation level / remaining limits:** CPU/header transition equality across
  O/G/M (entry stride/count, release transition, `excluded` backend-local
  identity bytes for Metal). Backend buffer retirement and `nGLVBCount`
  decrement are still not directly observed by this trace contract; the M
  defect was observed through the missing header release, and GL deletion is
  static-verified only. No GPU resource content or draw-time binding is
  claimed here.
- **Current-contract/current-artifact revalidation:** Under contract
  `99282c52…` and M artifact `a07bfa67…` (investigation
  `b06b209d-c6d9-4dc2-a7cd-7eb3fec830dc`), current M `dsh-trace-essx43tt`
  (dispatch `eu4_metal_live_destroy_vertex_buffer`, events 64, ops 3, context
  active, handoff verified, initialized, one presented frame) reproduced exact
  O/G (`b4d79f9a-985d-4882-8d20-be5327aa39d0`), G/M
  (`c1be7717-0e72-4df0-a319-9d4f509a5719`, excluded `0x8..0xb`), and O/M
  (`be1b27da-c1bd-4255-a246-9edde417775a`, excluded `0x8..0xb`) with fresh
  in-question controls (`17338f90…`, `5a2a757a…`, `3ab2c23b…`).

## Live lifetime comparison

The `vertex-buffer-release` effect requires two observations from the same
non-null invocation (PR #387 / #388 supersede the earlier header-byte heuristic):

- The system allocator returns from exactly one `free` of the entry header
  pointer, on the traced thread. The observer matches the allocator return
  address and stack pointer within the enclosing function invocation.
- The buffer identity in the entry header is live before the call and retired
  after it in the same backend owner. O and G sample `glIsBuffer` for each
  run's own header name in the same current GL context. M checks the adapter
  registration and the actual Metal resource slot, including its liveness
  flag. Metal slot zero is a valid identity. The comparison preserves
  stride/count and excludes the backend-local identity word (`+8..+11`) for
  every pair, including O/G.

`eu4_trace` takes these samples automatically at this entry. Trace the
reconstructed site `destroy_vertex_buffer` in G and the exported
`eu4_metal_live_destroy_vertex_buffer` in M with `"registers": ["rdi"],
"memory": []` (omitting exit reads of the freed header, since the automatic
lifetime witness captures the 12-byte entry header directly). Fresh authentic
O/G/M acquisitions are required before re-crediting `vertex-buffer-release`.
Earlier header-only observations remain useful for dispatch and entry ABI
research. Missing exit memory or a change in header bytes cannot establish a
free. Backend retirement means the buffer leaves the backend's live resource
table or GL namespace; it makes no claim about when in-flight GPU work releases
its references.

## Window 19 direct-lifetime re-settlement (2026-12-29)

- **Current-artifact triangle:** O `dsh-trace-66qdglsc`, G
  `dsh-trace-3myo8ucf` (library `00235f76…`), M `dsh-trace-f5yjxujb`
  (artifact `4edfd969…`), all at caller `0x14d443b`
  (`CPdxParticleObject::OnLostDevice()`), invocation 1, current build
  `ab53dd0`. Selectors `registers:["rdi"], memory:["anchor=rsp:0:8"]` (the trace
  CLI requires a memory selector; the stack anchor avoids any exit read of the
  freed header while the automatic entry-header/free/liveness witness still
  captures the 12-byte header and call-scoped allocator free).
- **Observed lifetime:** each run reports `backend_live_at_entry: true`,
  `backend_live_at_exit: false`, `completed_frees: 1`,
  `same_backend_owner: true`.
- **Reviewed comparison (contract SHA `28499874…`, integration `ac99d6f8`):**
  O/G `381b57c0-12bb-40ba-a6ee-633473419252` exact, G/M
  `2c5bada7-db0e-4af3-92e1-6f7b65bed6da` exact, O/M
  `d39689bd-bfc0-4267-a4b0-4e8e9dfe0ce1` exact; findings `[]`, excluded
  backend-local identity bytes `0x08..0x0b`. Investigation `129bbdfe-f285-4e18-8e5a-0e8eadbfe41c`
  settled full `ogm` (`vertex-buffer-release`). This supersedes the old
  header-byte heuristic settlement and its stale artifacts; static GL deletion
  and `nGLVBCount` remain static-verified, not observed by the trace contract.

## Window 19 Metal artifact refresh (2026-12-29)

- After exporting the `_GfxCreateRasterizerState`/`_GfxSetViewPort` Metal
  wrappers and rebuilding both Release archs (M artifact `4edfd969…` →
  `77362b8c…`; G unchanged `00235f76…`), the reviewed triangle was reacquired
  against the current artifact: O `dsh-trace-66qdglsc` (reused authentic O), G
  `dsh-trace-3myo8ucf` (library `00235f76…`), fresh M `dsh-trace-knaxwbka`
  (artifact `77362b8c…`), caller `0x14d443b` inv 1, selectors
  `registers:["rdi"], memory:["anchor=rsp:0:8"]`. M witness
  `{backend_live_at_entry:true, backend_live_at_exit:false,
  completed_frees:1, same_backend_owner:true}`; M report
  `status:"initialized"`, `ops_executed:3`, `events:64`,
  `context_active:true`, `handoff_verified:true`.
- Reviewed exact comparisons: O/G
  `a15319f4-b3c9-48e0-9112-a2e164cb9a2d`, G/M
  `c02507fb-28f7-40b2-8054-77da98d55019`, O/M
  `f9171d9e-fec8-4de4-82a9-911fff90f25f`, all effects
  `["vertex-buffer-release"]`, excluded `["0x8","0x9","0xa","0xb"]`,
  findings `[]`.
- **Settlement:** investigation `bf8bacd1-2919-479b-81b6-eade6077cd0a` full
  reviewed `ogm`; `129bbdfe` remains retained historical reviewed settlement.
