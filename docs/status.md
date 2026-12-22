# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; check its
  latest dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
- **Integrated renderer on `redevelopment` (Windows 1–5 + C1–C5 + V1/T1/T3 +
  H1–H3).** Exclusive Metal covers `_GfxInit` through dynamic GLSL 1.20 → MSL
  (`flip_v`, `sampler2D` params), 6-slot/64-vec4 uniforms, 4 vertex streams, 16
  samplers, 16-bit indexed draws, anisotropy, offscreen targets
  (RGBA8/R32F/fmt=9), `_GfxResolve`, `_GfxPresent`, and bounded later-frame
  readback (`checkpoint-present-later.bgra` at ordinal 302, `index > 1` guard).
  - **Experimental reach:** `dsh-metal-woiehorz/metal-live` ran **904,365 ops**,
    **2,636 presentations** (~35 FPS) into the main menu until 120 s (0 GL
    traps/prohibited GL/invariant failures). Frame 0 `c668b054...` is exact vs
    original GL `dsh-capture-jl8vap8q`; presentation #302 `e0393624...` captures
    the main menu. Diagnostic G menu `dsh-gl-7b5q8dv0/gl-live`
    (`skip-presentations 300`; observer `unsupported: depth_attachment_present`,
    retained `frame-0-pre.bgra` `6e47c5a1...`) shows opaque UI pixel-identical
    except **Credits and Options button interiors**, vertically inverted in M
    (Options glyph IoU 0.889 flipped vs 0.437 unflipped); map camera differs.
    Caveat: `caps[7..10]` remain zero (`draw_trees=no`, no instancing).
- **39 Metal replacements, 3 destroy wrappers, 3 callsites, 22 guards, 44 traps;
  24 GL live sites; 25 `LIVE_CONTRACTS` (`validation/function_compare.py`).**
  - **O/G/M `exact` (scoped):** `_GfxCreateDepthStencilState`,
    `_GfxCreateBlendState`, `_GfxSetVertexBuffers`, `_GfxSetShader`,
    `_GfxSetTextures` (inv 1 + projected inv 6), `_GfxDraw` (inv 1, Sprite inv
    4; font inv 8 O/G; Round-16 `0x150d8bb`, `0x10d52fc`, `0x1472daf`,
    `0x1470f20` inv 2 [inv 1 nondeterministic], `0x1486ad9`, `0x14f6c1b`,
    `0x10d25c3`), `_GfxDrawIndexed` (terrain inv 1), `_GfxSetDepthStencilState`
    (3↔1), `_GfxPresent` (inv 1 + Frame-0 pixel),
    [`_GfxResolve`](knowledge/gfx/textures/_GfxResolve.md) (`0xed7926` inv 1,
    M excludes `0x4..0x7`), `_GfxLinkShader` (1/8/101), `_GfxInitializeTexture`
    (1, 125↔124), `_GfxUpdateVertexBuffer`, `_GfxCreateIndexBuffer`,
    `_GfxUpdateIndexBuffer`, `_GfxSetIndexBuffer`, `_GfxBeginScene`,
    `_GfxDestroyShader`, `_GfxSetBlendState`, `_GfxClear` (inv 2 + offscreen
    `0x146e986`), `_GfxSetRasterizerState` (inv 2 O/G, 4↔2 + CCW `0x146ea48`),
    `_GfxClearTexture` (1, 256↔256), `_GfxUpdateTexture`,
    `_GfxCreateRenderTargetTexture` (1 + `fmt=9` 37), `_GfxSetRenderTarget`.
- **Open priorities (T1 callsite-gated `eu4_trace` `caller_rva`):**
  1. Diagnose/fix Credits & Options vertical inversion in Metal (target-backed
     texture orientation or button draw path), then recheck menu equality.
  2. Acquire authentic original GL main-menu capture via direct `eu4_capture`
     `{"mode":"gl","selection":{"frames":1,"skip_presentations":300}}` and verify
     main-menu parity against O.
  3. Restore `caps[7..10]` parity: O→G→M for `_GfxDrawIndexedInstanced`,
     `base_vertex != 0`, and MSAA/blit so EU4 runs with `draw_trees=yes`.
- **Harness tooling (V1/T1/T3 + scientific continuation + H1–H3):**
  callsite-gated `E8` `caller_rva` traces; compact `window_probes`; lossless
  JSON `eu4_progress`/`eu4_live_compare`; direct operator-bound `eu4_capture`
  `mode: "gl"` with bounded `selection`; `eu4_inspect` supports `dsh-gl-*` and
  pre-observation GL captures.
- **Notes:** Start with the active frontier dossier, [`live-seams.md`](knowledge/renderer/live-seams.md),
  and `eu4_research`. Rosetta `.build/x86_64/eu4-live-host` intermittent CA
  `SIGSEGV` ([`status-history.md`](status-history.md#pre-existing-native-flake)):
  rerun once if `arm64` passes and `x86_64` hits signal 11.
- **Independent qualification:** Window 5 candidate `a6d54f03` passed 14/14
  mandatory cases `exact` (`pass`, independent, unfocused; clean validator
  `eu4-validator-173b0e75` / `173b0e75`, receipt `qualification/val-a6d54f0-clean/qualification.json`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md);
migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
