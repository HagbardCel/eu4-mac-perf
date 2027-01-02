# `_GfxInitializeTexture`

entry_rva: `0x00000000015ec43b`
name: `_GfxInitializeTexture`
instruction_count: 130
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

Non-logging calls, in first-seen order: `Gfx_Util::GetBitsPerPixel`, `Gfx_Util::IsBlockCompressed`, `GetOpenGLTextureFormat`, `_glGenTextures`, `_glBindTexture`, `GetOpenGLCubemapFace`, `_glPixelStorei`, `GetOpenGLCubemapFace`, `_glTexImage2D`, `_glPixelStorei`, `indirect`.
Indirect call instructions in the body: 1. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 130 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `Gfx_Util::GetBitsPerPixel` at instruction `0x00000000015ec477`. Non-logging calls, in first-seen order: `Gfx_Util::GetBitsPerPixel`, `Gfx_Util::IsBlockCompressed`, `GetOpenGLTextureFormat`, `_glGenTextures`, `_glBindTexture`, `GetOpenGLCubemapFace`, `_glPixelStorei`, `GetOpenGLCubemapFace`, `_glTexImage2D`, `_glPixelStorei`, `indirect`.
- `inferred`: Resolves a GL internal format, generates and binds a texture name on the 0x44-byte object, then uploads each image as a 2D or cubemap face. Compressed uploads are a separate call. Pixel-store alignment is set to 1 around the upload and restored to 4.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Candidate observations (2026-12-20)

Dirty Metal capture `dsh-metal-_jiil34p` reached the texture loader at caller
`0x15ec663` after 474 operations and refused a 5632×2048 format-16 image.
The next experimental build expanded format 16 as luminance into BGRA and
reported a format-1 image, 2816×1024 with 11 original mip records, in
`dsh-metal-5ubkl361`. That launch failed window isolation and its result is
diagnostic only.

For adoption, use the matching original invocation to observe the format
mapping, per-mip payloads and upload effects. Compare reconstructed GL before
reusing the Metal path, then verify level contents, sampler behavior and an
ordered consuming draw. Where the candidate projects a mip chain onto level
zero, establish why the omitted levels cannot affect the observed workload
or implement the full chain before accepting that scope.

### Reached format-5 boundary and O/G reconstruction (2026-12-20)

- **Reached boundary:** Candidate capture `dsh-metal-e8r0kt6v` stops at
  `_GfxInitializeTexture` (`0x15ec43b`, caller `0x15ec663`) invocation 124:
  `w=2460 h=308 fmt=5 cube=0 count=1 image0=(0,0,2460,308) payload=757680`
  (`ceil(2460/4) * ceil(308/4) * 16 = 757,680`, BC3/DXT5), blocking the
  translated link-8 program's consuming draw.
- **Verified original tables (pinned Mach-O `b3d38876...`, `__TEXT,__const`):**
  - `Gfx_Util::IsBlockCompressed(fmt)`: `fmt - 1u < 6` (formats 1..6).
  - `Gfx_Util::GetBitsPerPixel(fmt)` (`0x1a793e4` for 1..6): `(4, 4, 8, 8, 8, 8)`.
  - `Gfx_Util::GetBytesPerPixel(fmt)` (`0x1a793a0` for 7..23):
    `(2, 2, 3, 3, 4, 4, 4, 4, 1, 1, 2, 4, 8, 4, 8, 12, 16)`.
  - `GetOpenGLTextureFormat(fmt)`: formats 1..6 set only `*internal`
    (`0x83f1, 0x8c4d, 0x83f2, 0x8c4e, 0x83f3, 0x8c4f`) leaving `*pixel_format`
    and `*pixel_type` unchanged; format 5 maps to `0x83f3`
    (`GL_COMPRESSED_RGBA_S3TC_DXT5_EXT`) and `header+0x34 = 8 >> 3 = 1`.
  - Header writes: `+0x19..+0x1a = 0` (2 bytes; byte `+0x1b` is **not** written),
    `+0x18 = (cube == 1)`, `+0x28/+0x2c/+0x30/+0x34/+0x38/+0x3c/+0x40`,
    `+0x1c/+0x20/+0x24`, and `+0x04 = glGenTextures` name.
- **Reconstructed GL & live contract integrated (`257427b9`):**
  `eu4_gl_live_initialize_texture` (`site: initialize_texture`) in
  `renderer/live/eu4_gl_live.cpp` and `compare_initialize_texture` in
  `validation/function_compare.py` (`LIVE_CONTRACTS[0x15ec43b]`).
- **Invocation 1 O/G `exact`:** Authentic O (`dsh-trace-pypix4rf`) vs G
  (`dsh-trace-swp2afmt`, and clean-build confirmation `dsh-trace-s1a3zbuw` on
  `5bc0a187`, `worktree_dirty: false`, caller `0x15ec663`, `w=4 h=4 fmt=11
  count=1`, selectors `rdi,rsi,rdx,rcx,r8` and `header=rsi:0:68`,
  `description=rdx:0:20`, `image0=rcx:0:32`) compared **`exact`** with zero
  findings.
- **Invocation correspondence (`+1` init shift) & format-5 BC3 frontier:**
  - Authentic O trace `dsh-trace-itxzgdip` (`--live-timeout 120`, 48s,
    `caller: 0x15ec663`) captured `_GfxInitializeTexture` O invocation 124 as
    `w=184 h=184 fmt=11 count=1` (`header+0x04 = 124`), matching M invocation
    123 (`inv=123 w=184 h=184 fmt=11`) in clean capture `dsh-metal-gysakbvo`.
    Original `_GfxInit` performs one extra `_GfxInitializeTexture` call (the
    4×4 fallback texture that `eu4_metal_live` creates natively in
    `eu4_live_metal_init`). Therefore the format-5 BC3/DXT5 texture
    (`w=2460 h=308 fmt=5`, payload `757680`) reached at **M invocation 124**
    corresponds to **O/G invocation 125** (`+1` init shift).
  - Earlier `dsh-trace-eig3qxaq` (O, inv 124) timed out at 50.5s under
    `--live-timeout 60` because LLDB+Rosetta startup consumes ~45s; use
    `--live-timeout 120` (and the fixed `SBDebugger`/`SBListener` trace runner).
  - Note for upcoming Metal verification: existing `wrapper_initialize_texture`
    in `renderer/live/eu4_metal_live.mm` uses `store_u32_at(header, 0x18, 0)`
    (which overwrites byte `+0x1b` instead of writing only `+0x18..+0x1a`) and
    writes `0x1401` to `+0x24` unconditionally; fix when implementing format-5 M.

### Compressed mip-chain completion (2026-12-20)

- **Compressed format constraint:** Original GL block-compressed payload extent
  is `ceil(width/4) * ceil(height/4) * 16`. BC3/DXT5 mip chains contain lower
  levels (for example 2×2 and 1×1) that are smaller than one block but still
  carry a 16-byte payload. G and the comparator accept these levels; M's
  compressed-level validation now uses the same ceiling formula and admits
  them while still projecting chains to the base level (`texture_mips_projected`).
- **O/G/M mip-chain evidence:** O `dsh-trace-wfolj3hl` (inv 342,
  `w=128 h=128 fmt=5 count=8`, eight 0x20 image records, caller `0x15ec663`),
  G `dsh-trace-9q8qiz_b` (inv 342, artifact SHA-256 `dbe0609f...`), and M
  `dsh-trace-oh0vnwe4` (inv 341, artifact SHA-256 `f683de58...`) match.
  O/G GL header name `0x156` agrees; M uses backend index `0x155` at `+4`.
  Comparisons `.build/r9-init-tex-342-og` (equal inv), and
  `.build/r9-init-tex-342-om` / `.build/r9-init-tex-342-gm` (explicit shift
  O/G 342 ↔ M 341) are all `exact`. Comparator multi-image support compares
  `count * 0x20` bytes via `images`, records `image_records`,
  `image_data_nonzero_each`, and `images_complete`.
- **Continuation:** M capture `dsh-metal-7xx0jssm/metal-live` passed mip chain
  invocation 351 (`256×256 fmt=5 count=9`) and advanced past texture
  initialization to `_GfxBeginScene`; later capture `dsh-metal-xhkll0ja/metal-live`
  (artifact SHA-256 `6e786f1b...`) passed `_GfxBeginScene` and reached
  `_GfxClearTexture` caller `0x15ec827` after 7 operations with presentation
  reached.

### Format-family and cube completion (2026-12-20)

Superseded 2027-01-02: Metal now uploads every 2-D and cube mip level. The
base-level projection described below, its flag and the
`texture_mips_projected` event are gone, and texture admission requires one
halving chain from level zero.

- **Admitted format table and GL/Metal mappings:** Incremental G/M texture
  initialization now covers formats 1..6 (BC1/DXT1 linear/sRGB, BC2/DXT3
  linear/sRGB, BC3/DXT5 linear/sRGB) using the verified original internal
  format table `{0x83f1, 0x8c4d, 0x83f2, 0x8c4e, 0x83f3, 0x8c4f}` with no
  pixel-format/type writes, header BPP `format<=2 ? 0 : 1`, and block payload
  `format<=2 ? 8 : 16` bytes per 4×4 block. Metal maps these to
  `MTLPixelFormatBC1_RGBA[_sRGB]`, `BC2_RGBA[_sRGB]`, `BC3_RGBA[_sRGB]` and
  checks `supportsBCTextureCompression`. Formats 9/11/16 continue to map to
  BGRA8; `renderer/draw_semantics.h` extent handling and `workload.mm`
  admission accept compressed 2-D and cube storage. `live_host` adds BC1 mip
  and projected cube checks plus formats 2..6 and cube format-11 coverage.
- **Cube support:** Cube descriptor `{width,height,third=levels,format,cube=1}`
  has `count = 6 * levels` face-major image records (`level`/`face`/size/data);
  G uploads every level via `GetOpenGLCubemapFace` (`0x8515 + face`), and M
  creates `MTLTextureTypeCube` from the six level-zero face payloads. Cube
  header writes `+0x18=1`, `+0x19=0`, `+0x1a=0`; the `+0x1b` byte is not
  written by the original (M preserves this). M's backend cube texture
  allocation now uses the compressed-aware extent for
  `bytesPerImage`/`height`, fixing compressed cube faces.
- **Projection:** Both 2-D and cube mip chains may still project to the base
  level for the bounded path, preserving header third/mip count (`+0x40`) so
  sampler selection remains correct, emitting `texture_mips_projected`
  (`levels=%u [faces=%u] projected_to_base_level`), and keeping the base level
  sampleable.
- **O/G/M evidence (all comparator `exact`):**
  - Format 16: O `dsh-trace-8sjvyfgw` ↔ G `dsh-trace-64byqyql` ↔ M
    `dsh-trace-4vg9h173`, O/G inv 369 ↔ M inv 368; comparisons
    `.build/r11-init-tex-369-{og,om,gm}`.
  - Format 1: O `dsh-trace-jff_6sey` (inv 371, 11 images, 2816×1024 payload
    1441792) ↔ G `dsh-trace-6pcktkk0` (artifact `0a5c295c...` prior to the
    render-target addition) ↔ M `dsh-trace-onm5esdc`, O/G inv 371 ↔ M inv 370;
    `.build/r11-init-tex-371-{og,om,gm}`.
  - Format 3: O `dsh-trace-p698dfgg` ↔ G `dsh-trace-3le6x6l4` ↔ M
    `dsh-trace-f2zv0zux` (inv 394, 1876×2048 fmt 3, payload 3,842,048), O/G
    inv 395 ↔ M inv 394; `.build/r11-init-tex-395-{og,om,gm}`.
  - Cube: O `dsh-trace-0_j9s0rp` (inv 429, 1024×1024 fmt 1 cube, third=11,
    count=66, 524288 bytes/face) ↔ G `dsh-trace-yrt0ztm5` inv 429 ↔ M
    `dsh-trace-c4ckqjz1` inv 428; `.build/r11-init-tex-429-{og,om,gm}`.
  - Clean exclusive-M capture `evidence:dsh-metal-6q366792/metal-live`
    (artifact `bdb45f40...`) passed cube invocation 429 and reached
    `_GfxCreateRenderTargetTexture` after 755 ops with zero GL traps and the
    same presented image `c668b054...`.
- **Remaining limits:** M still projects mip/cube chains to base level rather
  than populating all levels; cube sampling/filtering and all BC sRGB variants
  are statically mapped and host-tested but only linear formats 1/3 and cube
  format 1/3 paths were runtime-traced; non-default cube face render targets
  and high-level streaming remain outside the admitted scope.
