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

### Full 2-D/cube mip-chain upload (2026-12-28)

- **Question `35769f34-d51e-4030-9cad-d4220725e59a`:** Can exclusive-M
  `_GfxInitializeTexture` upload complete 2-D/cube mip chains instead of
  projecting them to base level while preserving exact authentic O/G CPU header
  and image-descriptor semantics on the reached mip-chain case, with native
  GPU-level upload verified separately?
- **Implementation (candidate, uncommitted):**
  - `renderer/live/eu4_metal_live.mm` validates every record of the halving
    2-D or face-major cube chain, stages every level/face into a contiguous
    `Eu4TextureLevel` chain (formats 9/16 expanded to BGRA8 per level/face;
    formats 1..6 and 11 uploaded with native layout), sets
    `base_level=0/max_level=levels-1/level_count=levels`, passes
    `projected=false`, and no longer emits `texture_mips_projected`.
  - `renderer/workload.mm` incremental `eu4_workload_admit_texture` accepts a
    contiguous base-zero 2-D/cube chain (≤256 levels), validates every level's
    payload/faces and requires matching format, compression, layout and halving
    extents; previously it refused anything except single-level storage.
  - `renderer/metal/backend.mm` `metal_incremental_create_texture` derives
    `texture_depths` from `max_level - base_level`, uploads every level/face in
    `prepare_texture_resource` (constant `mipmapLevelCount=depth+1`), and
    retains nulled payload pointers for all levels/faces in the copied
    descriptor.
  - `validation/live_host.mm` replaces projected-texture expectations with
    actual Metal storage checks: 2×2/1×1 format-11 mip level-1 bytes read back
    equal `mip_payload1`, a 2×2/1×1 format-16 chain readback expands the lower
    level to `{77,77,77,0xff}`, BC1 chain reports `mipmapLevelCount=3`, BC1 cube
    chain reports `mipmapLevelCount=2`; `!is_projected` and sampleability hold.
- **Native controls:** `.build/arm64/eu4-live-host` 416 checks, 0 failures;
  `.build/x86_64/eu4-live-host` 420 checks, 0 failures (both build-current,
  worktree dirty). Both builds rebuilt cleanly after edits.
- **Authentic O/G/M CPU trace comparison (all comparator `exact`):**
  - O `dsh-trace-wfolj3hl` (gl, inv 342, 128×128 format-5 8-level chain) ↔
    fresh G `dsh-trace-0c7uqt59` (gl-live, inv 342, artifact SHA-256
    `733addd790bc2b2ec46e9fda31ea04237522c9b8d32d99565bc61ab67693d5a7`,
    build_current true); `.build/35769f34-init-342-og-current`, effect
    `texture-init-header` + `texture-init-image-descriptors`, reviewed record
    `28f1cd43-a047-43ae-8fa1-430fe2d349a8`.
  - O `dsh-trace-wfolj3hl` inv 342 ↔ fresh M `dsh-trace-38yhofm1` inv 341
    (explicit +1 init shift, artifact SHA-256
    `7d9a1eb368afdcc91fea0a990963e6df44a2c16588863efe5e79f6599a3c99aa`,
    build_current true); `.build/35769f34-init-342-om`, excluded offsets
    `0x04..0x07` (backend texture identity), reviewed record
    `a6238d27-fe91-4e7c-93e5-5995bfe64273`.
  - Fresh G `dsh-trace-0c7uqt59` inv 342 ↔ fresh M `dsh-trace-38yhofm1`
    inv 341; `.build/35769f34-init-342-gm`, excluded offsets `0x04..0x07`,
    reviewed record `6bdfa236-17d9-4ba9-842a-1cd265d23021`.
  - Fresh M trace report: one captured invocation 341, phase `after_init`,
    status `initialized`, 3 executed ops, 64 events, no boundary/stop.
- **Supplemental GPU-content scope:** Question
  `f3e5b81a-aa74-454c-b532-352b0470de19` (same scope plus
  `texture-init-gpu-level-content`) was deferred after opening because
  authentic original `_GfxInitializeTexture` traces retain only image-record
  descriptors and the trace memory selector cannot follow the payload pointer
  stored at `images+record*0x20+0x18` (one indirection from a register has no
  pre-dereference offset), while the reviewed GPU effect recorder covers live
  frame/resolve/clear contracts, not replay texture levels. Native M readback
  above verifies the GPU upload mechanics, but authentic O/G payload-level GPU
  parity remains unclaimed.
- **Next comparison:** Acquire a fresh M live capture after this edit so
  `capture_texture` serializes all mip levels, then replay/observe GPU level
  contents and sampling against the authentic O/G capture workloads; until
  then the GPU level-content effect stays open and `is_projected` remains only
  a legacy compatibility flag for earlier projected captures.

### Complete cube-chain CPU parity after projection removal (2026-12-28)

- **Question `d5fdd146-8243-4afd-8226-df1915ecc103`:** Does complete cube
  mip-chain upload in exclusive-M `_GfxInitializeTexture` preserve exact
  authentic O/G header and image-descriptor semantics on the reached
  1024×1024 format-1 cube chain (third=11, count=66) after removing base-level
  projection?
- **Fresh observations (build-current; candidate artifacts unchanged by the
  preceding mip-chain edit):**
  - O `dsh-trace-0_j9s0rp` (gl, inv 429, 66 face-major image records, 2112-byte
    image table) ↔ fresh G `dsh-trace-r113mg5h` (gl-live, inv 429, artifact
    `733addd7...`, build_current true); `.build/d5fdd146-init-429-og`,
    reviewed exact record `c4c6be56-ff95-4e85-92cd-2e55e604b13d`.
  - O `dsh-trace-0_j9s0rp` inv 429 ↔ fresh M `dsh-trace-302ac7q0` inv 428
    (explicit +1 init shift, artifact `7d9a1eb3...`, build_current true);
    `.build/d5fdd146-init-429-om`, excluded offsets `0x04..0x07`, reviewed
    exact record `1d46e26e-1acf-444b-bb09-7191961c3153`.
  - Fresh G `dsh-trace-r113mg5h` inv 429 ↔ fresh M `dsh-trace-302ac7q0`
    inv 428; `.build/d5fdd146-init-429-gm`, excluded offsets `0x04..0x07`,
    reviewed exact record `41d6fdb9-9590-4fc1-ad12-b624bcfc7772`.
  - Fresh M trace report: one captured invocation 428 (r8=66), phase
    `after_init`, status `initialized`, 744 executed ops, 64 events, no
    boundary/stop; the complete cube chain uploads without refusing startup.
- **Native controls after adding format-16 multi-level staging readback:**
  arm64 416 checks / x86_64 420 checks, zero failures.
- **Remaining limit unchanged:** authentic GPU level-content parity over
  original payload bytes still lacks an observation channel; the deferred
  `f3e5b81a-aa74-454c-b532-352b0470de19` scope and the next-comparison item
  above remain open.

### Complete 2-D format-1 11-level chain CPU parity (2026-12-28)

- **Question `380ca012-51d5-4c48-8497-ec0aafaeb1e5`:** Does complete 2-D
  format-1 mip-chain upload in exclusive-M `_GfxInitializeTexture` preserve
  exact authentic O/G header and 11-record image-descriptor semantics on the
  reached 2816×1024 format-1 chain after removing base-level projection?
- **Fresh observations (build-current):**
  - O `dsh-trace-jff_6sey` (gl, inv 371, 2816×1024 format-1, third=11, 11
    records, 352-byte image table) ↔ fresh G `dsh-trace-qflvnyo4` (gl-live,
    inv 371, artifact `733addd7...`); `.build/380ca012-init-371-og`,
    reviewed exact record `5424813c-5a18-4f45-9340-707077ab299a`.
  - O `dsh-trace-jff_6sey` inv 371 ↔ fresh M `dsh-trace-e4s1nrf0` inv 370
    (explicit +1 init shift, artifact `7d9a1eb3...`); `.build/380ca012-init-371-om`,
    excluded offsets `0x04..0x07`, reviewed exact record
    `c238ab99-82e6-4bdb-aa9b-f1fdea7a2172`.
  - Fresh G `dsh-trace-qflvnyo4` inv 371 ↔ fresh M `dsh-trace-e4s1nrf0`
    inv 370; `.build/380ca012-init-371-gm`, excluded offsets `0x04..0x07`,
    reviewed exact record `c10c0108-22d6-4cfb-bc50-bc9db148edf1`.
  - Fresh M trace report: one captured invocation 370 (r8=11), phase
    `after_init`, status `initialized`, 744 executed ops, 64 events, no
    boundary/stop.
- **Coverage now refreshed on the full-chain edit:** 128×128 format-5 8-level
  2-D chain, 1024×1024 format-1 66-record cube chain, and 2816×1024 format-1
  11-level 2-D chain; native controls include format-11/format-16 multi-level
  GPU readback and BC1 2-D/cube mipmap-level count checks.

### Format-16 staging regression check (2026-12-28)

- **Question `e85b42fa-bff1-4e07-8b3b-998cd7d0ba9c`:** After the full-chain
  staging refactor, does exclusive-M `_GfxInitializeTexture` still preserve
  exact authentic O/G header and image-descriptor semantics on the reached
  5632×2048 format-16 invocation 369 (M 368)?
- **Fresh observations (build-current):** O `dsh-trace-8sjvyfgw` inv 369
  (single record, 5632×2048 format 16) ↔ fresh G `dsh-trace-7lunrd1q` inv 369
  (`733addd7...`) `.build/e85b42fa-init-369-og`; O ↔ fresh M
  `dsh-trace-sqn6qkzn` inv 368 (`7d9a1eb3...`) `.build/e85b42fa-init-369-om`;
  G ↔ M `.build/e85b42fa-init-369-gm`. All reviewed `exact` (excluded offsets
  `0x04..0x07` for GL/M). Fresh M trace report: invocation 368 captured, phase
  `after_init`, status `initialized`, 744 ops, 64 events, no boundary/stop.
- **Meaning:** the format-16 BGRA8 expansion path remains CPU-exact on the
  authentic 5632×2048 call after the staging change, complementing the
  synthetic multi-level format-16 GPU readback control.

### Format-3 staging regression check (2026-12-28)

- **Question `88151056-e39f-4234-b62c-f62d1f4db5c1`:** After the full-chain
  staging refactor, does exclusive-M `_GfxInitializeTexture` preserve exact
  authentic O/G header and image-descriptor semantics on the reached 1876×2048
  format-3 invocation 395 (M 394)?
- **Fresh observations (build-current):** O `dsh-trace-p698dfgg` inv 395
  (single compressed format-3 record, 1876×2048) ↔ fresh G
  `dsh-trace-km42ib04` inv 395 (`733addd7...`)
  `.build/88151056-init-395-og`; O ↔ fresh M `dsh-trace-wbl340i0` inv 394
  (`7d9a1eb3...`) `.build/88151056-init-395-om`; G ↔ M
  `.build/88151056-init-395-gm`. All reviewed `exact` (excluded offsets
  `0x04..0x07` for GL/M). Fresh M trace report: invocation 394 captured, phase
  `after_init`, status `initialized`, 744 ops, 64 events, no boundary/stop.
- **Meaning:** the compressed format-3 upload path remains CPU-exact after the
  staging change; all five reached `_GfxInitializeTexture` cases refreshed on
  the current candidate build remain CPU-exact (format-5 8-level 2-D, format-1
  66-record cube, format-1 11-level 2-D, format-16 single-level, format-3
  single-level).

### Complete 256×256 format-5 9-level chain and fresh capture serialization (2026-12-28)

- **Question `2fdf2b0c-ee4c-4e35-b64c-117fa3443fa7`:** After the full-chain
  staging refactor, does exclusive-M `_GfxInitializeTexture` preserve exact
  authentic O/G header and 9-record image-descriptor semantics on the reached
  256×256 format-5 chain? Initial invocation-351 probes were actually 189×189
  format-11 single-level (M omits one startup init call); scope was corrected
  with reason to O/G invocation 352 ↔ M 351, and the malformed selector
  diagnostic `eedbdb8d-624b-4a3a-bf06-3d7f07ce1d4f` was explicitly superseded.
- **Fresh observations (build-current):** O `dsh-trace-fgny9bw_` inv 352
  (256×256 format-5, r8=9, 9 records, 288-byte image table) ↔ fresh G
  `dsh-trace-hl95zsm_` inv 352 (`733addd7...`)
  `.build/2fdf2b0c-init-352-og` (reviewed exact `000c3b73-...`); O ↔ fresh M
  `dsh-trace-vq3dkm5r` inv 351 (`7d9a1eb3...`, r8=9)
  `.build/2fdf2b0c-init-352-om`; G ↔ M `.build/2fdf2b0c-init-352-gm`; both
  reviewed exact with excluded offsets `0x04..0x07`.
- **Fresh M capture diagnostic `dsh-metal-lfb44dpt/metal-live`:** started
  after the edit through the normal M capture path and reached operation 13636
  (`caller_rva=0x1486ad9`) with `ops_executed=17291`, `present_count=84`,
  zero GL traps, zero invariant failures, status `initialized`. `workload.json`
  retains 625 textures; **51 now contain multi-level lists** (11-, 12-, 10-,
  9-, 8-, 7-, 6-, 3-level chains) while the pre-edit `dsh-metal-bva740js`
  capture had all 585 non-target textures at one level. This directly verifies
  complete-mip serialization on authentic startup. The capture tool reported a
  presentation-evidence warning (`replay host produced no execution report`),
  with `operational.ok=true` and `settled=true`; frame equality was not
  claimed and the observed menu frame hash differs from the earlier animated
  menu frame (`a960ee36...` vs `7bbdcff1...`).

### Format-11 single-level regression check and exact fresh-capture replay (2026-12-28)

- **Question `db506f9b-34a5-4261-87e2-c09193a6c954`:** After the full-chain
  staging refactor, does exclusive-M `_GfxInitializeTexture` preserve exact
  authentic O/G header and image-descriptor semantics on the reached 189×189
  format-11 invocation 351 (M 350)?
- **Fresh observations (build-current):** O `dsh-trace-y9kqoq7u` inv 351
  (189×189 format-11, r8=1, 32-byte image record) ↔ fresh G
  `dsh-trace-lo2d39tl` inv 351 (`733addd7...`)
  `.build/db506f9b-init-351-og` reviewed exact; O ↔ fresh M
  `dsh-trace-u42c35dp` inv 350 (`7d9a1eb3...`)
  `.build/db506f9b-init-351-om`; G ↔ M `.build/db506f9b-init-351-gm`; both
  reviewed exact with excluded offsets `0x04..0x07`.
- **Fresh full-mip capture replay validation:** `eu4_translate` on
  `evidence:dsh-metal-lfb44dpt/metal-live` succeeded (16 used programs), and
  `eu4_replay` backend `metal` with `.build/lfb44dpt-translated/program.json`
  completed with 71 submissions. Comparing `.build/lfb44dpt-replay-m3/result.bgra`
  against `observed-13635-post.bgra` with matching BGRA8/`top_left` layout and
  origins is **exact: 0 differing pixels / 1,930,176**. This demonstrates the
  fresh full-mip canonical workload replays identically through the current
  Metal backend; it remains development diagnostic evidence, not a reviewed
  GPU-effect record, and does not establish authentic GPU mip-level content
  parity (`f3e5b81a...` stays deferred).

### GPU level-content diagnostics and reviewed-contract refresh (2026-12-28)

- **Reviewed comparison refresh for active investigation `db506f9b`:** After
  the reconciled harness changed the reviewed comparator contract, the three
  retained authentic acquisitions for the 189×189 format-11 invocation 351
  (M 350) were re-evaluated JSON-only with `reviewed: true` under reviewed
  comparator revision `2d68989d24efe67e5d58296b06e6e32e83cbffbf` (contract
  `83ed8e6c87d6e499a080e39f773ed3230d0def12d9266fb1ec3cf139be8a662b`):
  O `dsh-trace-y9kqoq7u` inv 351 ↔ G `dsh-trace-lo2d39tl` inv 351
  (artifact `733addd7...`, build_current true) reviewed exact record
  `943b3e73-a31a-4989-bd7d-249d7203ad4a`; O ↔ M `dsh-trace-u42c35dp` inv 350
  (artifact `7d9a1eb3...`, build_current true) reviewed exact record
  `9be27920-58eb-49ee-9ac1-7a574a15faf3`; G ↔ M reviewed exact record
  `2ae604f1-ab7d-4c2f-9938-1a5d89bdf33d`. All three retain effects
  `texture-init-header`, `texture-init-image-descriptors`; GL/M identity
  offsets `0x04..0x07` are excluded for the two M pairs. Investigation
  `db506f9b-34a5-4261-87e2-c09193a6c954` was then settled with reviewed
  provenance (`buildAssociation: unverified`); the earlier
  `.build/db506f9b-init-351-*` candidate artifacts predate the contract refresh
  and remain historical diagnostics only.
- **Question `11d1b986-ab72-44bd-a1c1-ffd769834b3c`** (`_GfxInitializeTexture`
  entry `0x15ec43b`, caller `0x15ec663`, invocations gl/gl-live 351 and
  metal-live 350, effect `texture-init-gpu-level-content`) opens the remaining
  GPU-content gap. The shared replay observation channel was exercised on the
  authentic two-frame workload `evidence:dsh-capture-wmqm7sic/acquisition`
  (655 ops, head `afc7283`, clean worktree) using current hosts G
  `77ad3c9e...` (`eu4-gl-host`) and M `109f1ecc...` (`eu4-metal-host`):
  - **18 multi-level RGBA8 levels exact G↔M:** observations at operation 0 of
    textures 60, 62 and 63 levels 0..5 (three 36×36 RGBA8 6-level chains;
    `.build/mip-obs-g1/observations.json` vs `.build/mip-obs-m1/observations.json`)
    compared `exact` at 18/18 levels, 5,166 pixels, 0 mismatched pixels and 0
    max channel error (G layout BGRA8/`lower_left`, M RGBA8/`lower_left`;
    comparator normalizes channel order). All 18 levels are nonzero and have
    distinct G/M hashes.
  - **2 RGB8 single-level levels exact G↔M:** textures 22 (1024×128) and 47
    (2048×2048) at operation 0
    (`.build/rgb-g1/observations.json` vs `.build/rgb-m1/observations.json`)
    compared `exact` at 2/2 levels, 4,325,376 pixels, 0 mismatch.
  - **O upload-payload correspondence:** for all 20/20 observed levels, the
    raw M observation bytes equal the authentic O workload payload blob
    (`blobs/texture-<id>-level-<level>.bin`, layout RGBA8), and the raw G
    bytes equal the O blob after the RGBA8↔BGRA8 channel swap. This ties the
    observed G/M GPU level contents to the authentic O captured upload data,
    but it is not direct O GPU readback.
  - **Observation-channel and provenance limits:** `eu4_observation_resource`
    admits only 2D non-compressed RGBA8/RGB8/SRGB8_ALPHA8 texture levels;
    compressed DXT chains (including cube `texture-28`), L8 levels and O direct
    GPU readback remain unobservable. Manifest comparisons through
    `eu4_compare` are diagnostic and do not satisfy the reviewed
    `texture-init-gpu-level-content` effect (which has no comparator/GPU-effect
    contract). The new question therefore remains without O/G reviewed credit
    and is deferred below on that documented channel limit.
- **Full-mip regression check on the authentic two-frame workload:** fresh M
  replay with `.build/mip-obs-translate/program.json` into
  `.build/fullmip-auth-2frame-m` produced observations at operation 325 hash
  `c29d26fd...` and operation 653 hash `3da63993...` (2 submissions,
  `ok:true`). Against the pre-full-mip M replay `.build/metal-auth-2frame-v5`
  (`9052e441...`, `77626e1c...`) this changes only 1,457 px at op325 and
  1,437 px at op653 (both max channel error 1, alpha mismatches 0; MAE
  0.0002054 / 0.0002049). Against authentic O frames
  `.build/oauth-2frame/frame-{0,1}-pre.bgra` (`31c24911...`, `64003b88...`)
  the fresh M frames differ at 841,802 / 842,183 pixels (MAE 0.744099 /
  0.739782, max 47 / 63, alpha 516 each), essentially unchanged from the
  pre-edit 841,798 / 842,181 residual. Fresh G replay with the interleaved
  observation schedule (`.build/mip-obs-g1/result.bgra`) is byte-identical to
  the authentic O frame-1 hash `64003b88...` and both G observations remain
  exact 0/1,930,176 px against O. The full-mip edit is neutral to the known
  general precision residual and adds only sub-1-level sampling differences.
- **Fresh capture re-verification:** `python3.14 -m tools.capture verify --out
  /Users/fabian/eu4-science/research/dsh-metal-lfb44dpt/metal-live` now returns
  `ok: true`, `status: "initialized"`, `operational.ok: true`,
  `operational.settled: true`, `scientific.status: "workload_observed"`,
  `scientific.problems: []`, observed boundary `null`, `ops_executed: 17291`,
  with the retained workload carrying 13,636 operations, 625 textures and 51
  multi-level chains. The earlier `replay host produced no execution report`
  presentation warning does not reproduce under current head `afc7283`; the
  verification retains no presented frames (`frames: []`, `prefix_admitted:
  false`), so this is verified workload evidence only, not a frame claim.
- **Resolve destination observation check:** replaying the same O workload
  with `["285:destination", "613:destination"]` into
  `.build/resolve-g1` and `.build/resolve-m1` reads destination texture-37
  level 0 (1728×1117) at both `glCopyTexSubImage2D` transfers. G↔M manifest
  comparison is divergent at 938,971 px max 74 (op 285) and 938,635 px max 68
  (op 613), matching the known general single-sample legacy-GL vs Metal
  precision residual rather than a resolve-copy defect; it creates no new
  exact GPU claim.
- **Controls and tests:** `.build/arm64/eu4-live-host` 416 checks / 0 failures
  and `.build/x86_64/eu4-live-host` 420 / 0. Focused Python suites
  (`tests.test_trace tests.test_rendering tests.test_capture
  tests.test_launcher`) ran 246 tests with 12 skipped and only three
  environment-sandbox failures (two launcher tests blocked on `/var/folders`
  xcrun/git temp access; one capture progression fixture blocked when node
  failed to open `/opt/homebrew/etc/openssl@4/openssl.cnf`); `tests.test_trace`
  and `tests.test_rendering` had no failures.
- **Next comparison:** To settle `texture-init-gpu-level-content`, obtain a
  reviewed observation of authentic O GPU level contents (or an
  operator-approved comparator/channel for capture payload correspondence),
  extend the observation admission beyond non-compressed RGBA8/RGB8/SRGB8_ALPHA8
  to compressed/cube/L8 levels, and exercise a deterministic multi-level
  consuming draw/frame comparison.

### Window 19 current-artifact equal-invocation comparator limit (2026-12-29)

- Under current artifacts (G `00235f76…`, M `77362b8c…`), fresh G inv 351
  `dsh-trace-pwh26emd` (189×189 fmt11) reviewed-exact with O
  `dsh-trace-y9kqoq7u` (`c473fa96-e477-44a0-9f64-b05ad93e8113`), and fresh G
  inv 352 `dsh-trace-onntmshr` (256×256 fmt5, 288-byte image table)
  reviewed-exact with O `dsh-trace-fgny9bw_`
  (`98a9f34d-f305-44b5-a2e3-4f9b04da4a9f`).
- Fresh M inv 351 `dsh-trace-tflz03ja` with full 288-byte `images=rcx:0:288`
  selector captured the 256×256 fmt5 nine-level descriptor (`r8=9`,
  `ops_executed:3`, `events:64`, `status:"initialized"`). Although it is the
  documented descriptor counterpart of O/G inv 352, current reviewed
  comparator revision `ac99d6f8` (contract `28499874…`) enforces equal
  invocation numbers: G/M inv352↔351 and O/M inv352↔351 both returned
  `incomparable` with finding `the invocation differs (352 vs 351)`. Pairing
  equal inv 351 across all modes instead mismatches descriptors (M351
  256×256 vs O/G351 189×189), and M inv 350 would be required to pair with
  O/G inv 351 but also differs numerically.
- **Deferred:** question `014f1f02-f79e-439b-98d3-71aed415542b` (current
  equal-invocation comparator limit) and mis-scoped
  `14886294-482e-4e21-953d-4431a97aaa66` (selector 32 bytes for a nine-record
  chain; O/G inv 351 exact only). Prior O/G 352↔M 351 reviewed exactness from
  question `2fdf2b0c` used older comparator revision `2d68989d` and artifacts
  `733addd7…`/`7d9a1eb3…`; it remains historical evidence and is not weakened
  or silently renumbered. No current-artifact M correspondence claim is made
  for this single-level/instance shift without an approved equal-invocation
  mechanism.
