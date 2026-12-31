# `_GfxSetRenderTarget`

entry_rva: `0x00000000015ed004`
name: `_GfxSetRenderTarget`
instruction_count: 42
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

Non-logging calls, in first-seen order: `indirect`, `_glViewport`.
Indirect call instructions in the body: 2. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 42 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ed03b`. Non-logging calls, in first-seen order: `indirect`, `_glViewport`.
- `inferred`: Binds framebuffer 0, or the name at object+0xc when an object is passed, stores the pointer at master+0x78, and sets the viewport from that object's width and height.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M reconstruction (2026-12-20)

- **ABI and static body (pinned `b3d38876...`, `__TEXT,__text`):**
  `_GfxSetRenderTarget` (`0x15ed004`, 42 instructions, prologue
  `55 48 89 e5 41 57`) takes `(void *handle, void *target)` in `rdi,rsi`;
  `handle` points to the master self-pointer. It snapshots master `+0xb4/+0xb8`,
  binds GL framebuffer `0x8d40` to `0` (null target) or `target+0xc`, then loads
  source width/height from target `+0x28/+0x2c` (or master `+0xa0/+0xa4` when
  null), preserves `+0xb4/+0xb8`, writes master `+0xac=height`, `+0xb0=width`,
  zeroes the qword at `+0xbc`, calls `glViewport(0,0,width,height)`, and stores
  the target pointer at master `+0x78` last. It does not modify the target
  header.
- **G:** `eu4_gl_live_set_render_target` (`site: set_render_target`) in
  `renderer/live/eu4_gl_live.cpp` at `0x15ed004` performs the direct GL
  `glBindFramebufferEXT`/`glViewport` effects and the exact master stores,
  including preservation of `+0xb4/+0xb8` and the zeroed `+0xbc` qword.
- **M:** exported `eu4_metal_live_set_render_target` replaces the former
  wrapper at `0x15ed004`. For a nonnull target it requires a readable 0x44
  header, resolves it through `eu4_live_metal_render_target_index` (adapter
  render-target registry, added in `metal_live_adapter.h/mm`) and verifies
  `header+0x0c == target_index + 1`. It performs the same master transition
  and leaves the target header untouched; it records a `render_target_bound`
  event and does not submit a GPU operation itself (later clear/draw selects
  the target through master `+0x78` and the adapter registry).
- **Comparator:** `compare_set_render_target` (`LIVE_CONTRACTS[0x15ed004]`)
  validates the handle and target header preservation, master delta
  (`+0x78`, `+0xac..+0xc3`) against the original formula, viewport/old-field
  preservation, zeroed reserved qword, stored target pointer, and logical
  width/height/framebuffer presence. Backend target identities are masked
  across Metal; O/G target headers are preserved exactly.
- **Evidence (all `exact`):** invocation 1, caller
  `CBitmapFont::RenderToTexture(...)`, return RVA `0x146e94a`, nonnull target:
  O `dsh-trace-jlt899ff` ↔ G `dsh-trace-pczgpb0z` (current G artifact
  `27d96aac...`) ↔ M `dsh-trace-ixt3f6wy` (current M artifact
  `a767b022c73372fa2e821baf7c63be6cec105b8c9beeb1c628e35e7e0a17015d`);
  comparisons `.build/r11-set-rt-1-{og-v3,om,gm}`.
- **caps[10] / 4× MSAA default regression re-check (2026-12-24, investigation
  `ca52f117-c3e1-4389-a831-396a16192444`):** fresh O `dsh-trace-eqfz_be4`, G
  `dsh-trace-g7zamgqn` (artifact `733addd7…`, build_current true) and M
  `dsh-trace-ralx8oq7` (artifact `abf209a1…`, build_current true, 4,680 ops,
  `boundary=null`, zero traps/invariant failures/prohibited GL) at caller
  `0x146e94a` invocation 1 with selectors `handle=rdi:0:8`,
  `master=rdi:0:304:indirect`, `target=rsi:0:68`. Reviewed comparisons O/G
  `ad2d1f1d-8c7e-4fd8-bef8-22fba7f2d0c2`, G/M
  `cee95892-c9e2-423c-b61f-d3eec5d8d5d6` and O/M
  `e480e719-abd5-4452-9e6a-b2062ff207aa` are exact for
  `render-target-master-and-header` (contract
  `321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`),
  findings `[]`, no excluded offsets; target-header preservation and offscreen
  master/viewport transition remain exact under the enabled MSAA default
  path, while GPU pixels remain unobserved.
- **Reached continuation:** Clean exclusive-M capture
  `evidence:dsh-metal-uewq_2cc/metal-live` (artifact `a767b022...`) logged
  `render_target_created` (`w=629 h=286 fmt=11 depth=0 texture=434 target=4`)
  then `render_target_bound` (`w=629 h=286 target=5 target_index=4`) at 4,680
  operations and stopped next at `_GfxClear` (`0x15ea552`, caller `0x146e986`)
  with "clear targets an unregistered render target". The next frontier is
  offscreen `_GfxClear` (plus later offscreen draw/sampling and render-target
  destruction): `gfx_clear_translate` currently admits only a full window-sized
  default target while this offscreen target is 629×286, and the clear seam
  still resolves only the default target/checkpoint path.

## Window 19 current-artifact reviewed render-target refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), caller `0x146e94a` invocation 1 was
  re-established on current artifacts: O `dsh-trace-eqfz_be4` (reused authentic
  O), fresh G `dsh-trace-2v1lswny` (library `00235f76…`), fresh M
  `dsh-trace-mmqnvp3g` (artifact `77362b8c…`, `ops_executed:4680`,
  `events:64`, `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi"]`,
  `memory:["handle=rdi:0:8","master=rdi:0:304:indirect","target=rsi:0:68"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `4bd561a8-e458-449b-98db-2ccf22dd37ae`, G/M
  `aed9f302-09a3-4f28-957c-278835766528`, O/M
  `44f6b166-55be-46dc-bd8d-2581af4ba741`, all effect
  `["render-target-master-and-header"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `4ecdf9c3-43a6-44de-b2e8-317cec311479` full
  reviewed `ogm`; target-header preservation and offscreen master/viewport
  transition only (GPU pixels and offscreen clear translation remain open).
