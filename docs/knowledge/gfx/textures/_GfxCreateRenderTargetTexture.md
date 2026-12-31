# `_GfxCreateRenderTargetTexture`

entry_rva: `0x00000000015ecb7f`
name: `_GfxCreateRenderTargetTexture`
instruction_count: 39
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

Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `_GfxInitializeRenderTargetTexture`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- `retain-original` stays valid only while this function's data layout and calling contract stay valid.
- This wrapper stays `retain-original` only if its callee is replaced and the `0x44`-byte header contract stays valid.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 39 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `/usr/lib/libc++.1.dylib::operator.new` at instruction `0x00000000015ecba7`. Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `_GfxInitializeRenderTargetTexture`.
- `inferred`: Allocates the same 0x44-byte header as a texture and calls _GfxInitializeRenderTargetTexture with the caller's size and sample arguments.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M reconstruction (2026-12-20)

- **ABI and wrapper body (pinned binary `b3d38876...`, `__TEXT,__text`):**
  `_GfxCreateRenderTargetTexture` (`0x15ecb7f`, 39 instructions, 6-byte
  prologue `55 48 89 e5 41 57`) takes `(void *master, uint32_t width,
  uint32_t height, uint32_t format, uint32_t depth_flag, uint32_t samples)` in
  `rdi,rsi,rdx,rcx,r8,r9`, allocates `operator new(0x44)`, zeroes exactly the
  first `0x1c` bytes, calls `_GfxInitializeRenderTargetTexture(master, header,
  width, height, format, depth_flag, samples)` and returns the header in `rax`.
  The initializer creates the color texture (`glGenTextures`/`glBindTexture`/
  `glTexImage2D` with null pixels), optional depth renderbuffer, optional
  multisample renderbuffer/framebuffer pair, color framebuffer attaching the
  texture (aliasing `+0x0c` to `+0x08` in the single-sample path), and writes
  `+0x28=width`, `+0x2c=height`, `+0x30=format`, `+0x34=bytes_per_pixel`,
  `+0x40=0`, flags `+0x19=1`, `+0x1a=depth_flag!=0`, `+0x1b=multisample`.
  `+0x1c..+0x27` and `+0x38..+0x3f` are not written by the original and are
  allocator bytes, not effects.
- **G:** `eu4_gl_live_create_render_target_texture` (`site:
  create_render_target_texture`, prologue `55 48 89 e5 41 57`) in
  `renderer/live/eu4_gl_live.cpp` allocates the 0x44-byte header, zeroes only
  `0x1c` bytes, performs the initializer's direct GL effect sequence
  (no original RVA call), and returns the header. Format mapping is
  table-driven via `set_open_gl_texture_format` and `texture_bits_per_pixel`.
- **M:** `eu4_metal_live_create_render_target_texture` at `0x15ecb7f` replaces
  the former guard. It validates the master only for the original sample-count
  path, maps the admitted target formats, creates a sampleable target through
  new adapter entry `eu4_live_metal_create_render_target_texture`
  (`metal_incremental_create_target(..., sampleable=true)`), and records the
  target mapping in the adapter target registry. The backend now admits
  single-sample R32F (`GL_R32F`, `0x822e`, 2048×2048 observed) and RGBA8
  targets; `allocate_target` allocates `MTLPixelFormatR32Float` or
  `MTLPixelFormatBGRA8Unorm` shared render-target/shader-read color storage,
  optional `MTLPixelFormatDepth32Float` depth storage for `depth_flag != 0`,
  and marks undefined incremental attachments. The M header writes texture
  index at `+4`, target-derived nonzero framebuffer/alias identities at
  `+8`/`+0x0c`, depth identity at `+0x10`, flags `+0x18..+0x1b`, and metadata
  `+0x28..+0x34`, `+0x40`; `+0x1c..+0x27`/`+0x38..+0x3f` remain unwritten.
  Events record `render_target_created`.
- **Comparator:** `compare_create_render_target_texture` in
  `validation/function_compare.py` (`LIVE_CONTRACTS[0x15ecb7f]`) normalizes
  entry registers, returned header identity (`rax`), 0x198-byte master
  preservation, header flags/names/metadata, and input consistency. For GL/GL
  pairs it additionally compares all written header bytes exactly; across
  Metal it compares the role fields because backend identities are local.
- **Evidence (all `exact`):**
  - Invocation 1, caller `CWrapWorldShadowMap::OnResetDevice` return RVA
    `0x150bf95`, `2048×2048 format=20 depth_flag=2 samples=0`:
    O `dsh-trace-e_6qtzyj` ↔ G `dsh-trace-la90nfy9` (G artifact `d7f4e1d9...`)
    ↔ M `dsh-trace-lyb6p6sw` (M artifact `4fa6e317...`); comparisons
    `.build/r11-create-rt-1-{og,om-final,gm-final}`.
  - Invocation 2, caller return RVA `0x150bfda`, `1728×1117 format=11
    depth_flag=2 samples=0`: O `dsh-trace-8vjqti90` ↔ G `dsh-trace-m1l80xg2` ↔
    M `dsh-trace-fdtixt_6` (M artifact `4fa6e317...`); comparisons
    `.build/r11-create-rt-2-{og,om,gm}`. Later M SetRenderTarget changes moved
    the current artifact to `a767b022...`; clean capture
    `dsh-metal-uewq_2cc/metal-live` with that artifact passed both render-target
    creations before binding and clearing.
  - `tests.test_trace` now includes exact/negative synthetic tests for both
    render-target contracts (125 tests total, 9 skipped).
- **Reached continuation and limits:** Clean exclusive-M capture
  `evidence:dsh-metal-uewq_2cc/metal-live` (artifact `a767b022...`, 64 events,
  presented image preserved) passed the two original observations plus a later
  `render_target_created` (`w=629 h=286 fmt=11 depth=0 texture=434 target=4`),
  then `_GfxSetRenderTarget` bound it and the capture advanced to **4,680
  operations**, stopping at `_GfxClear` (`0x15ea552`, caller `0x146e986`) with
  "clear targets an unregistered render target". MSAA render targets, formats
  beyond 11/20, and direct calls to the guarded `_GfxInitializeRenderTargetTexture`
  remain unadmitted; offscreen clear/draw/sampling and target destruction are
  not yet verified. `_GfxInitializeRenderTargetTexture` remains guarded in M as
  the direct-call boundary.

## Round-12 continuation boundary (2026-12-20)

Exclusive-M capture `evidence:dsh-metal-ojfgqkkr/metal-live` (artifact
`6736fded...`, zero GL traps/prohibited GL, checkpoint image `137637b6...`,
presented image `c668b054...`) advanced from 4,684 through 12,878 operations
past offscreen clear, draw, texture destruction, and `_GfxUpdateTexture`
(12,878→13,287 ops), then stopped at `_GfxCreateRenderTargetTexture`
(`0x15ecb7f`, caller RVA `0x10c8607`) with
`expected_unsupported_engine_boundary` / "the render target format is outside
the admitted Metal targets". The wrapper admits formats 20 (R32F) and 11
(RGBA8) only, so this fresh caller requests another format/depth/sample
combination not yet observed at the original wrapper. The matching original
invocation is now identified: O `dsh-trace-lva3t90e` invocation 37, caller
`CPdxMap::RenderRefraction(CEU3Camera const*, CWrapWorldShadowMap*)`, return
RVA `0x10c8607`, request `width=1728 height=1117 format=9 depth_flag=1
samples=0`. G `dsh-trace-265sn2yk` invocation 37 (artifact
`d9595910...`, site `create_render_target_texture`) matches O `exact`
(`.build/r12-create-rt-37-og-v2`), confirming the existing G table-driven
format mapping already reconstructs this target. O probes at invocations
38 (caller `GetMainRenderTargetTexture`, return RVA `0xed7fa0`,
`1728×1117 fmt=11 depth=0 samples=0`), 39 (caller `RenderPostEffects`,
`864×558 fmt=11 depth=0 samples=0`) and 40 are separate format-11 calls.
- **M format-9 admission (artifact `e11971e3...`):**
  `eu4_metal_live_create_render_target_texture` now maps `format=9` to
  `internal_format=0x8051` (RGB8) with `header_bpp=3`; the adapter marks
  `color_bits[3]=0` and the existing backend RGB8-absent-alpha path allocates
  shared BGRA8 color storage with depth storage for `depth_flag=1`. Controls
  after this change: 131 trace tests OK (9 skipped), arm64 host 301/0, x86_64
  host 305/0.
- **Capture reach and open comparison:** M capture
  `evidence:dsh-metal-xghd5g4u/metal-live` (artifact `e11971e3...`, presented
  image preserved, zero GL traps/prohibited GL) logged `render_target_created`
  (`w=1728 h=1117 fmt=9 depth=1 texture=614 target=37`), then
  `render_target_bound` (`w=1728 h=1117 target=38 target_index=37`) and
  advanced 13,287→13,288 ops before stopping at `_GfxSetIndexBuffer`
  (`0x15ec28e`, caller RVA `0x10d4b7c`, guarded engine/GL entry boundary).
  The M invocation-37 trace attempt `dsh-trace-gkdokmly` (`timed_out`,
  `ok: true`, `ops_executed=93`, observation missing) did not capture the
  frame. Later M invocation-37 trace `dsh-trace-l8k80fcd` (artifact
  `7021fa76...`, observation `380faec5...`) captured the same caller
  `CPdxMap::RenderRefraction`, return RVA `0x10c8607`, request `1728×1117
  format=9 depth_flag=1 samples=0`. O `dsh-trace-lva3t90e` ↔ M is `exact`
  (`.build/r13-create-rt-37-om2`); G `dsh-trace-265sn2yk` ↔ M is `exact`
  (`.build/r13-create-rt-37-gm2`), both with `findings: []` and
  `excluded_offsets: ["0x4".."0x17"]` (backend-local texture/count/target/
  framebuffer identity words). Current G artifact is `624ffe51...`; M
  artifact after round-13 draw seams is `d1aef159...`; DSH HEAD `7e828c1`,
  round-13 edits uncommitted, source association unverified.

### caps[10] / 4× MSAA default regression re-check (2026-12-24)

Active investigation `a926cc17-3575-452f-871f-36d0be6616f6` re-observes the
reachable `_GfxCreateRenderTargetTexture` (`0x15ecb7f`) at invocation 1,
caller `CWrapWorldShadowMap::OnResetDevice()` return RVA `0x150bf95`
(`2048×2048`, format 20, depth flag 2, `samples=0`).

- **Fresh observations:** O `dsh-trace-aluxck4m`, G `dsh-trace-36w127pq`
  (`gl-live`, artifact `733addd7…`, build_current true), M
  `dsh-trace-fws_qw00` (`metal-live`, replacement
  `eu4_metal_live_create_render_target_texture`, artifact `abf209a1…`,
  build_current true, `ops_executed=755`, 64 events, `boundary=null`, caps
  `0040000001010100000001`, zero traps/invariant failures/prohibited GL,
  `present_count=70`, image SHA-256 `c668b054…`). Selectors:
  registers `rdi,rsi,rdx,rcx,r8,r9,rax`; memory `master=rdi:0:408`,
  `header@exit=rax:0:68`.
- **Reviewed comparisons (contract
  `321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`):**
  O/G `7a3ab3f0-a4cd-410a-9565-7a54a23ae7ec`, G/M
  `968a9230-3429-40bf-9062-1d64b6511175`, O/M
  `661a08f5-92de-4630-8fc2-e74beb2b8ad2`; all **exact** for
  `render-target-create-header`, findings `[]`, excluded offsets
  `0x4..0x17` (backend-local texture/count/target/framebuffer identities).
  Inputs, header identity/format/dimensions, framebuffer/alias relation and
  master preservation correspond.
- **Limits:** still no authentic `samples >= 2` target creation; the
  `samples >= 2` guard in `eu4_metal_live_create_render_target_texture`
  remains documented and outside this observation.

### Window 19 current-artifact reviewed shadow-map target refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), caller `0x150bf95` invocation 1 was
  re-established on current artifacts: O `dsh-trace-e_6qtzyj` (reused authentic
  O), fresh G `dsh-trace-1a46iz41` (library `00235f76…`), fresh M
  `dsh-trace-w5lx0g_1` (artifact `77362b8c…`, `ops_executed:755`,
  `events:64`, `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi","rdx","rcx","r8","r9","rax"]`,
  `memory:["master=rdi:0:408","header@exit=rax:0:68"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `dbbd1944-87f7-4dec-99f8-91e794757c77`, G/M
  `db86d5ef-b896-42ec-a311-0fb9d835716c`, O/M
  `2feffea5-a597-4fb9-be03-64e174159e7e`, all effect
  `["render-target-create-header"]`, findings `[]`, excluded
  `0x4..0x17` (backend-local texture/count/target/framebuffer identities).
- **Settlement:** investigation `a13943c1-1c62-4c04-a13f-3bcc5497d25d` full
  reviewed `ogm`; header creation identity/format/depth/dimensions only
  (`samples >= 2` guard remains outside this observation).

### Window 19 invocation 37 reach limit (2026-12-29)

- Attempted current-artifact refresh at caller `0x10c8607` invocation 37
  (`CPdxMap::RenderRefraction`, format 9, 1728×1117): G trace
  `dsh-trace-pdnd30_2` completed operationally (`ok:true`, restoration
  settled) but scientifically incomplete (`breakpoint_hit_count:0`,
  `caller_match_count:0`, finding `the retained invocation sequence is
  incomplete`). Invocation 37 is not reached in the current no-input trace
  window, so question `d748ac9f-ea5b-41fb-b768-ff06d4e1a931` was deferred
  without correspondence. Historical O/G inv37 exact record
  (`dsh-trace-lva3t90e` ↔ `dsh-trace-265sn2yk`) predates the current build and
  is retained without retry; current-artifact invocation 1 remains settled
  (`a13943c1-1c62-4c04-a13f-3bcc5497d25d`).
