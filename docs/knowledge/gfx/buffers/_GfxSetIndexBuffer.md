# `_GfxSetIndexBuffer`

entry_rva: `0x00000000015ec28e`
name: `_GfxSetIndexBuffer`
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

Non-logging calls, in first-seen order: `indirect`.
Indirect call instructions in the body: 1. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 18 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ec2af`. Non-logging calls, in first-seen order: `indirect`.
- `inferred`: Binds the element-array name and stores the index count at master+0x68. A null pointer does nothing.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Round-12 O/G reconstruction (2026-12-20)

- **ABI and original body (pinned `0x15ec28e`, decompile `success`, 18
  instructions):** `rdi` is a master handle whose first qword is the engine
  master pointer, `rsi` is the nullable index-buffer header pointer. If `rsi`
  is null the body returns immediately without touching state. Otherwise it
  calls `glewBindBufferARB(0x8893, *(uint32_t *)(rsi + 4))`
  (`GL_ELEMENT_ARRAY_BUFFER`) and stores `*(uint32_t *)rsi` (index count) at
  `master + 0x68`. It writes no other captured state and does not modify the
  buffer header.
- **G:** `eu4_gl_live_set_index_buffer` is installed at `0x15ec28e` via
  `site: set_index_buffer` with 5-byte prologue `48 85 f6 74 28`. It returns
  on null `rsi`, validates the handle/master pointer, master `0x6c` range and
  8-byte buffer header, calls `glBindBuffer(0x8893, buffer+4)` directly, and
  stores `buffer+0` at `master+0x68`.
  `validation/function_compare.py` adds `compare_set_index_buffer` at
  `SET_INDEX_BUFFER_ENTRY` (`SET_INDEX_BUFFER_COMPARE`: buffer count/presence
  and preservation, master count/matches, unrelated master preservation;
  buffer identity raw for GL pairs and normalized to nonzero across Metal).
  `SetIndexBufferContractTests` covers exact and negative cases; the full
  `tests.test_trace` suite is 134 tests OK (9 skipped). Host controls pass
  arm64 301/0 and x86_64 305/0. G artifact is `527c6b96...`.
- **Original trace:** O `dsh-trace-px27plss` inv 1, caller
  `CPdxMapTerrainLayer::DrawTerrain(...)`, return RVA `0x10d4b7c`, selectors
  `master=rdi:0:408`, `buffer=rsi:0:8`; O buffer header is preserved
  (`00600000570c0000`, count `0x6000`, identity `0x0c57`) and master receives
  count `0x6000` at `+0x68`. This caller matches the next M capture boundary
  below.
- **Trace admission root cause and fix:** the earlier G traces
  `dsh-trace-mfm5gyu3` and `dsh-trace-yb8mpe_8` failed dispatch admission
  (`entry_bytes=e93dd24f0d55`, `target:null`) because `tools/trace.py`
  `resolve_dispatch` previously required trailing NOP (`0x90`) at byte 5.
  The registration was updated to a 6-byte prologue `48 85 f6 74 28 55`
  (`dsh-trace-1wm9sgac` admits cleanly with `e93dd24f0d90`), and
  `resolve_dispatch` has also been fixed to accept valid 5-byte `E9 rel32`
  patches without requiring `entry[5] == 0x90`.
- **O/G exact evidence (round 3):** G artifact SHA-256
  `5cb0731fcf09a6f5c4ae0a2f6b6d32f127325cc5d830e5bad328d530a89fa020`, clean
  observed trace `dsh-trace-1wm9sgac` inv 1 (caller
  `CPdxMapTerrainLayer::DrawTerrain(...)`, return RVA `0x10d4b7c`, admission
  `complete:true`, dispatch `entry_bytes=e93dd24f0d90`, `hops=[4317954702,
  4541289680]`, `target=4541289680`, frame
  `eu4_gl_live_set_index_buffer` at module offset `0x74d0`). `eu4_live_compare`
  O `dsh-trace-px27plss` vs G `dsh-trace-1wm9sgac` produces `disposition:
  exact`, `findings: []`, `excluded_offsets: []` (cross-Metal pairs report
  `excluded_offsets: ["0x4", "0x5", "0x6", "0x7"]` for the backend-local buffer
  identity word). Both preserve the buffer header (`count=0x6000`, identity
  `0x0c57`), write master `+0x68 = 0x6000`, and leave unrelated master bytes
  unchanged.
## Round-13 exclusive-M replacement and comparisons (2026-12-21)

- **M:** `eu4_metal_live_set_index_buffer` is installed at `0x15ec28e` as a
  replacement (removed from `EU4_GUARD_SITES`; kSites row uses 5-byte
  `kSetIB5`). It preserves the null-buffer early return (no state mutation),
  validates the master/handle and buffer header, binds the registered canonical
  Metal index buffer through `eu4_live_metal_bind_index_buffer` (including
  0-based canonical buffer index 0), reads the u32 count at `buffer+0`, and
  stores it at `master+0x68`. The adapter tracks `index_buffer` on buffer
  records, rejects null/unknown/non-index buffers, and clears the binding on
  buffer destruction.
- **M trace and exact pairs:** M `dsh-trace-4dfiqzs2` inv 1, caller
  `CPdxMapTerrainLayer::DrawTerrain(...)`, return RVA `0x10d4b7c`, artifact
  SHA-256 `7021fa76...`. O `dsh-trace-px27plss` ↔ M is `exact`
  (`.build/r13-set-ib-om`); G `dsh-trace-1wm9sgac` ↔ M is `exact`
  (`.build/r13-set-ib-gm`), both with `findings: []` and `excluded_offsets:
  ["0x4","0x5","0x6","0x7"]` (backend-local buffer identity word).
- **Controls:** `validation/live_host.mm` site counts updated to 111 total
  rows (`repl=38, dest=3, call=3, guard=23, trap=44`); arm64 307/0, x86_64
  311/0; `tests.test_trace` 139 tests OK (9 skipped). Negative controls cover
  unregistered/non-index buffer rejection and master preservation.
- **Continuation:** the replacement unblocked M draw continuation past 13,288
  operations to `_GfxDrawIndexed` (closed in
  [`_GfxDrawIndexed.md`](../draw/_GfxDrawIndexed.md)).

## Window 19 current-artifact reviewed index-bind refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), caller `0x10d4b7c` invocation 1 was
  re-established on current artifacts: O `dsh-trace-px27plss` (reused authentic
  O), fresh G `dsh-trace-ra41tep9` (library `00235f76…`), fresh M
  `dsh-trace-4avln90y` (artifact `77362b8c…`, `ops_executed:13287`,
  `events:64`, `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi"]`,
  `memory:["master=rdi:0:408","buffer=rsi:0:8"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `ee08d3e3-be18-4d53-812a-0104ca27f070`, G/M
  `7f894800-9033-4033-b49d-a0d780e3a322`, O/M
  `6a800a7b-9464-4d1c-99a0-f9faab280689`, all effect
  `["index-bind-and-count-state"]`, findings `[]`, excluded `0x4..0x7`
  (backend-local buffer identity word).
- **Settlement:** investigation `3750e162-3e40-4281-9aaa-0e03652ce45b` full
  reviewed `ogm`; address-token identity abstracted across Metal only.
