# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; check its
  latest dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
- **Integrated renderer on `redevelopment` (Windows 1–7 + C1–C5 + V1/T1/T3 +
  H1–H3 + W6-H1/H2).** Exclusive Metal covers `_GfxInit` through dynamic GLSL
  1.20 → MSL (`flip_v` including Allman-style `\)\s*([;{])`, `sampler2D`
  params), 6-slot/64-vec4 uniforms, 4 vertex streams, 16 samplers, 16-bit
  indexed draws, anisotropy, offscreen targets (RGBA8/R32F/fmt=9), `_GfxResolve`,
  `_GfxPresent`, and bounded ordinal-302 readback (`checkpoint-present-later.bgra`,
  `index > 1` guard). G `_GfxSetVertexBuffers` preserves the current-shader
  attribute-disable walk; reviewed `validation/function_compare.py` admits
  shader-present vertex bindings, cached-signature texture rebinds, and null-RSI
  `_GfxSetBlendState`.
  - **Experimental reach:** post-fix `dsh-metal-1lp4u2fl/metal-live` ran
    **884,882 ops**, **2,580 presentations** into the main menu (0 GL
    traps/prohibited GL/invariant failures; Frame 0 `c668b054...` exact vs O
    `dsh-capture-jl8vap8q`; ordinal-302 `7f3df071...`). Against authentic O
    main-menu `dsh-capture-v2sve592/acquisition/frame-0-pre.bgra` (`156c6b96...`,
    `skip_presentations=300`), Credits & Options labels are upright (MAE
    25.99/23.05 → 8.94/7.80; button crop 13.83 → 4.83); residual glyph/color/map
    diffs remain (no exact menu pixel claim). Measured runtime caps at
    `0x146eaf0` inv 6: O/G `caps[7..10]=1,1,1,1` vs M `0,0,0,0` (changes
    `CPdxMapBorderLayer::DoInit` border state 2 vs 1; `draw_trees=no`).
- **39 Metal replacements, 3 destroy wrappers, 3 callsites, 22 guards, 44 traps;
  24 GL live sites; 25 `LIVE_CONTRACTS` (`validation/function_compare.py`).**
  - **O/G/M `exact` (scoped):** `_GfxCreateDepthStencilState`,
    `_GfxCreateBlendState`, `_GfxSetVertexBuffers` (null-shader + Window-7
    shader-present `0x146f685`/`0x1470457` inv 6), `_GfxSetShader` (inv 1,
    `0x15048a8`, `0x14703d7` inv 6), `_GfxSetTextures` (inv 1, projected inv 6,
    `0x1504891`, Window-7 cached-sig `0x146f745`/`0x14703c5`/`0x146eaf0` inv 6),
    `_GfxDraw` (inv 1, Sprite inv 4; font inv 8 O/G; Round-16 `0x150d8bb`,
    `0x10d52fc`, `0x1472daf`, `0x1470f20` inv 2, `0x1486ad9`, `0x14f6c1b`,
    `0x10d25c3`; Window-6 `0x146f6a1` inv 6), `_GfxDrawIndexed` (terrain inv 1),
    `_GfxSetDepthStencilState` (3↔1), `_GfxPresent` (inv 1 + Frame-0 pixel),
    [`_GfxResolve`](knowledge/gfx/textures/_GfxResolve.md) (`0xed7926` inv 1, M
    excludes `0x4..0x7`), `_GfxLinkShader` (1/8/101), `_GfxInitializeTexture`
    (1, 125↔124), `_GfxUpdateVertexBuffer`, `_GfxCreateIndexBuffer`,
    `_GfxUpdateIndexBuffer`, `_GfxSetIndexBuffer`, `_GfxBeginScene`,
    `_GfxDestroyShader`, `_GfxSetBlendState` (non-null + `0x146f6d0` inv 6),
    `_GfxClear` (inv 2 + offscreen `0x146e986`), `_GfxSetRasterizerState`
    (inv 2 O/G, 4↔2 + CCW `0x146ea48`), `_GfxClearTexture` (1, 256↔256),
    `_GfxUpdateTexture`, `_GfxCreateRenderTargetTexture` (1 + `fmt=9` 37),
    `_GfxSetRenderTarget`.
- **Open priorities (T1 callsite-gated `eu4_trace` `caller_rva`):**
  1. Complete null-RSI `_GfxSetBlendState` (`0x146eaaa` inv 6) O/G/M now that
     the reviewed comparator admits null RSI, plus `_GfxSetBlendState` `0x150489d`.
  2. Diagnose residual post-fix main-menu UI/button pixel differences vs
     authentic O `dsh-capture-v2sve592` (`frame-0-pre.bgra`).
  3. Advance `caps[7..10]` parity (`_GfxInit.md`): `CPdxMapBorderLayer::DoInit`
     (`caps[8]` base-vertex), MSAA `samples=4` + resolve/blit (`caps[10]`), and
     `_GfxDrawIndexedInstanced` (`caps[7]`/`caps[9]`; note `draw_trees=no` in
     current GOG `settings.txt` suppresses `DrawTrees` on startup).
- **Harness tooling (V1/T1/T3 + scientific continuation + H1–H3 + W6-H1/H2):**
  callsite-gated `E8` traces, compact `window_probes`, lossless JSON
  `eu4_progress` (with `defer`)/`eu4_live_compare`, direct `eu4_capture`
  `mode: "gl"`, `dsh-gl-*` inspection, `InventoryTests` env isolation.
- **Notes:** Start with the active dossier, [`live-seams.md`](knowledge/renderer/live-seams.md),
  and `eu4_research`. Rosetta `x86_64/eu4-live-host` CA `SIGSEGV`
  ([`status-history.md`](status-history.md#pre-existing-native-flake)): rerun once.
- **Independent qualification:** Window 7 candidate `886e6085` passed 14/14
  mandatory cases `exact` (`pass`, independent, unfocused; clean validator
  `eu4-validator-173b0e75` / `173b0e75`, `qualification/val-886e608-clean/qualification.json`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md);
migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
