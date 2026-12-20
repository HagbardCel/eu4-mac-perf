# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; check its
  latest dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
- **Integrated renderer on `redevelopment` (Windows 1–3 `cffeedc7..9fdd0823`
  integrated + bug/comparator/tooling fixes).** Exclusive Metal advances from
  `_GfxInit` through live dynamic GLSL 1.20 → MSL translation (`glslang` +
  `SPIRV-Cross`, active sampler/attribute binding, multi-level & BC1/BC3/L8
  textures, index/vertex buffer updates, shader destruction), `_GfxBeginScene`,
  `_GfxSetBlendState`, `_GfxSetDepthStencilState`, `_GfxSetRasterizerState`,
  `_GfxCreateRenderTargetTexture` (RGBA8, R32F, RGB8-as-RGBA8 `fmt=9`),
  `_GfxSetRenderTarget`, offscreen `_GfxClear`, offscreen/Sprite/font `_GfxDraw`,
  `_GfxClearTexture`, `_GfxUpdateTexture`, and `_GfxPresent` to **13,288
  operations** (`dsh-metal-xghd5g4u/metal-live`, 0 GL traps, 0 prohibited GL,
  first presented frame `checkpoint-present.bgra` SHA-256 `c668b054...` exact
  vs original GL `dsh-capture-jl8vap8q` across all 1,930,176 pixels), stopping
  at **`_GfxSetIndexBuffer`** (`0x15ec28e`, caller `0x10d4b7c`
  `CPdxMapTerrainLayer::DrawTerrain`).
- **36 Metal function replacements, 1 intercepted callsite, 25 guards; 22 GL
  live sites; 23 `LIVE_CONTRACTS` (`validation/function_compare.py`).**
  Option C1 exactness approved 2026-12-20: GL↔GL stays byte-exact; cross-Metal
  backend-local resource IDs and rasterizer struct padding are normalized with
  explicit `excluded_offsets`.
  - **O/G/M `exact` (scoped invocations):** `_GfxCreateDepthStencilState`,
    `_GfxCreateBlendState`, `_GfxSetVertexBuffers`, `_GfxSetShader`,
    `_GfxSetTextures` (inv 1 + projected inv 6), `_GfxDraw` (inv 1 loading +
    inv 4 Sprite; inv 8 font O/G exact), `_GfxSetDepthStencilState` (3↔1),
    `_GfxPresent` (inv 1 + Frame-0 pixel-exact), `_GfxLinkShader` (inv 1, 8,
    101), `_GfxInitializeTexture` (inv 1, 125↔124 BC3), `_GfxUpdateVertexBuffer`
    (inv 1), `_GfxCreateIndexBuffer` (inv 1), `_GfxUpdateIndexBuffer` (inv 1),
    `_GfxBeginScene` (inv 1), `_GfxDestroyShader` (inv 1), `_GfxSetBlendState`
    (inv 1), `_GfxClear` (inv 2 default target), `_GfxSetRasterizerState`
    (inv 2 O/G, 4↔2 O/G/M default CW), `_GfxClearTexture` (inv 1, 256↔256 FBO),
    `_GfxUpdateTexture` (inv 1), `_GfxSetRenderTarget` (inv 1).
  - **O/G `exact`, M pending or partial:**
    - [`_GfxSetIndexBuffer`](knowledge/gfx/buffers/_GfxSetIndexBuffer.md): O
      `dsh-trace-px27plss` ↔ G `dsh-trace-1wm9sgac` inv 1 `exact` — **active
      frontier for M replacement**.
    - [`_GfxCreateRenderTargetTexture`](knowledge/gfx/textures/_GfxCreateRenderTargetTexture.md):
      inv 1 O/G/M `exact`; `fmt=9` (inv 37) O/G `exact`, M inv 37 trace open
      (use `eu4_trace` with `caller_rva`).
- **Open verification gaps (use `eu4_trace` `caller_rva` to close cleanly):**
  - `_GfxSetIndexBuffer` (`0x15ec28e`): implement M replacement, verify O/M and
    G/M, then resume exclusive-Metal capture past 13,288 ops.
  - `_GfxCreateRenderTargetTexture` `fmt=9` M trace; offscreen `_GfxClear`
    (`caller_rva: "0x146e986"`); non-default CCW `_GfxSetRasterizerState`
    (`caller_rva: "0x146ea48"`); offscreen/later-frame pixel equality beyond
    Frame 0; clean-HEAD re-capture after candidate settlement.
- **Research & host notes:** Start with the active frontier dossier, then
  [`live-seams.md`](knowledge/renderer/live-seams.md) and `eu4_research`.
  Under Rosetta, `.build/x86_64/eu4-live-host` has an intermittent CoreAnimation
  `SIGSEGV` ([`status-history.md`](status-history.md#pre-existing-native-flake)):
  if `arm64` passes and `x86_64` hits signal 11, rerun once.
- **Harness tooling (Package A+B, T1–T4 integrated):** `eu4_trace` now uses a
  relative `inner_budget` (fixing cross-runtime monotonic skew) with
  `breakpoint_hit_count`/`caller_match_count` reporting, aborts promptly on
  fatal Mach exceptions/crash signals, resolves 5-byte `E9 rel32` patches in
  `resolve_dispatch`, and supports optional `caller_rva` filtering.
- **Independent qualification:** `e7311fde` passed 14/14 mandatory cases `exact`
  (`verdict: "pass"`, `independent: true`, `focused: false`) under clean
  validator `eu4-validator-5e9d24c9` (`5e9d24c9`; receipt
  `qualification/val-e7311fde-clean-wt/qualification.json`, SHA-256
  `b7c315ee...`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md);
migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
