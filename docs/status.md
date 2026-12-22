# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; check its
  latest dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
- **Integrated renderer on `redevelopment` (Windows 1–6 + C1–C5 + V1/T1/T3 +
  H1–H3 + W6-H2).** Exclusive Metal covers `_GfxInit` through dynamic GLSL 1.20
  → MSL (`flip_v` including Allman-style functions `\)\s*([;{])`, `sampler2D`
  params), 6-slot/64-vec4 uniforms, 4 vertex streams, 16 samplers, 16-bit
  indexed draws, anisotropy, offscreen targets (RGBA8/R32F/fmt=9), `_GfxResolve`,
  `_GfxPresent`, and bounded ordinal-302 readback (`checkpoint-present-later.bgra`,
  `index > 1` guard).
  - **Experimental reach:** post-fix `dsh-metal-1lp4u2fl/metal-live` ran
    **884,882 ops**, **2,580 presentations** into the main menu (0 GL
    traps/prohibited GL/invariant failures; Frame 0 `c668b054...` exact vs
    original GL `dsh-capture-jl8vap8q`; ordinal-302 `7f3df071...`). Against
    authentic original GL main-menu frame `dsh-capture-v2sve592/acquisition/frame-0-pre.bgra`
    (`156c6b96...`, `skip_presentations=300`, observer `unsupported: depth_attachment_present`),
    **Credits & Options labels are now upright** (label MAE 25.99/23.05 →
    8.94/7.80; button crop 13.83 → 4.83); residual glyph/color/map-camera diffs
    remain (no exact menu pixel claim). Caveat: `caps[7..10]` remain zero
    (`draw_trees=no`, no instancing).
- **39 Metal replacements, 3 destroy wrappers, 3 callsites, 22 guards, 44 traps;
  24 GL live sites; 25 `LIVE_CONTRACTS` (`validation/function_compare.py`).**
  - **O/G/M `exact` (scoped):** `_GfxCreateDepthStencilState`,
    `_GfxCreateBlendState`, `_GfxSetVertexBuffers` (null-shader domain),
    `_GfxSetShader` (inv 1 + CTextSprite `0x15048a8`), `_GfxSetTextures` (inv 1,
    projected inv 6, CTextSprite `0x1504891`), `_GfxDraw` (inv 1, Sprite inv 4;
    font inv 8 O/G; Round-16 `0x150d8bb`, `0x10d52fc`, `0x1472daf`, `0x1470f20`
    inv 2, `0x1486ad9`, `0x14f6c1b`, `0x10d25c3` refreshed on post-fix M;
    Window-6 label producer `0x146f6a1` inv 6), `_GfxDrawIndexed` (terrain inv 1),
    `_GfxSetDepthStencilState` (3↔1), `_GfxPresent` (inv 1 + Frame-0 pixel),
    [`_GfxResolve`](knowledge/gfx/textures/_GfxResolve.md) (`0xed7926` inv 1, M
    excludes `0x4..0x7`), `_GfxLinkShader` (1/8/101), `_GfxInitializeTexture`
    (1, 125↔124), `_GfxUpdateVertexBuffer`, `_GfxCreateIndexBuffer`,
    `_GfxUpdateIndexBuffer`, `_GfxSetIndexBuffer`, `_GfxBeginScene`,
    `_GfxDestroyShader`, `_GfxSetBlendState`, `_GfxClear` (inv 2 + offscreen
    `0x146e986`), `_GfxSetRasterizerState` (inv 2 O/G, 4↔2 + CCW `0x146ea48`),
    `_GfxClearTexture` (1, 256↔256), `_GfxUpdateTexture`,
    `_GfxCreateRenderTargetTexture` (1 + `fmt=9` 37), `_GfxSetRenderTarget`.
- **Open priorities (T1 callsite-gated `eu4_trace` `caller_rva`):**
  1. Restore `caps[7..10]` parity: O→G→M for `_GfxDrawIndexedInstanced`,
     `base_vertex != 0`, and MSAA/blit so EU4 runs with `draw_trees=yes`.
  2. Broaden G `_GfxSetVertexBuffers` & `compare_set_vertex_buffers` beyond
     `shader_null=True` for post-shader callers (e.g. `0x14d2c6f`), and verify
     remaining CTextSprite pre-draw calls (`_GfxSetBlendState` `0x150489d`).
  3. Investigate residual post-fix main-menu glyph/color differences vs authentic
     O `dsh-capture-v2sve592`.
- **Harness tooling (V1/T1/T3 + scientific continuation + H1–H3 + W6-H1/H2):**
  callsite-gated `E8` `caller_rva` traces; compact `window_probes`; lossless
  JSON `eu4_progress` (with `defer` for documented limits)/`eu4_live_compare`;
  direct operator-bound `eu4_capture` `mode: "gl"`; `eu4_inspect` supports
  `dsh-gl-*` and pre-observation GL captures; `InventoryTests` isolates
  `EU4_AGENT_EVIDENCE`.
- **Notes:** Start with the active frontier dossier, [`live-seams.md`](knowledge/renderer/live-seams.md),
  and `eu4_research`. Rosetta `.build/x86_64/eu4-live-host` intermittent CA
  `SIGSEGV` ([`status-history.md`](status-history.md#pre-existing-native-flake)):
  rerun once if `arm64` passes and `x86_64` hits signal 11.
- **Independent qualification:** Window 6 candidate `25a1a69a` passed 14/14
  mandatory cases `exact` (`pass`, independent, unfocused; clean validator
  `eu4-validator-173b0e75` / `173b0e75`, receipt `qualification/val-25a1a69-clean/qualification.json`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md);
migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
