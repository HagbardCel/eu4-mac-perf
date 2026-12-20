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
