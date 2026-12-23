# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; check its
  latest dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
- **Integrated renderer on `redevelopment` (Windows 1–8 + C1–C5 + V1/T1/T3 +
  H1–H3 + W6-H1/H2 + W8-H1).** Exclusive Metal covers `_GfxInit`, dynamic GLSL 1.20→MSL
  (`flip_v` incl. Allman `\)\s*([;{])`, `sampler2D` params), 6-slot/64-vec4
  uniforms, 4 vertex streams, 16 samplers, 16-bit indexed draws, anisotropy,
  offscreen targets (RGBA8/R32F/fmt=9), `_GfxResolve`, `_GfxPresent`, and
  ordinal-302 readback (`checkpoint-present-later.bgra`, `index > 1`). G
  `_GfxSetVertexBuffers` preserves the shader attribute-disable walk; reviewed
  `validation/function_compare.py` admits shader-present vertex bindings,
  cached-sig texture rebinds, and null-RSI `_GfxSetBlendState`.
  - **Experimental reach:** clean `dsh-metal-1lp4u2fl/metal-live` ran **884,882
    ops**, **2,580 presents** into main menu (0 GL traps/prohibited GL/invariant
    failures; Frame 0 `c668b054...` exact vs O `dsh-capture-jl8vap8q`;
    ordinal-302 `7f3df071...`). Against O `dsh-capture-v2sve592` (`156c6b96...`,
    `skip_presentations=300`), Credits/Options labels are upright (MAE
    25.99/23.05 → 8.94/7.80), plain-font Tutorial/Exit (`y=1064..1094`) are
    pixel-exact (MAE 0.000, IoU 1.000), and Window 8 localized the two UI diffs
    to `x=696..1031`: a 1-px downward shift on `y=1052..1062` (`M[y]-O[y-1]`
    MAE 0.008 vs 46.152) and Credits/Options glyph dimming (MAE 4.358/4.741,
    IoU 0.917/0.910; no exact menu pixel claim). Caps at `0x146eaf0` inv 6:
    O/G `caps[7..10]=1,1,1,1` vs M `0,0,0,0` (border state 2 vs 1; `draw_trees=no`).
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
    `_GfxDestroyShader`, `_GfxSetBlendState` (non-null, `0x150489d`, `0x146f6d0`
    inv 6, Window-8 null-RSI `0x146eaaa` inv 6), `_GfxClear` (inv 2 + offscreen
    `0x146e986`), `_GfxSetRasterizerState` (inv 2 O/G, 4↔2 + CCW `0x146ea48`),
    `_GfxClearTexture` (1, 256↔256), `_GfxUpdateTexture`,
    `_GfxCreateRenderTargetTexture` (1 + `fmt=9` 37), `_GfxSetRenderTarget`.
- **Open priorities (T1 callsite-gated `eu4_trace` `caller_rva`):**
  1. Root-cause the two Credits+Options menu residuals ([`_GfxPresent.md`](knowledge/gfx/init/_GfxPresent.md#window-8-main-menu-residual-localization-2026-12-22)):
     `x=696..1031, y=1052..1062` 1-px vertical shift and glyph dimming;
     candidate `.build/r17-menu/diag-draws.txt` retains the 19-program / 256-draw tail.
  2. Advance `caps[7..10]` parity (`_GfxInit.md`): `CPdxMapBorderLayer::DoInit`
     (`caps[8]` base-vertex), MSAA `samples=4` + resolve/blit (`caps[10]`), and
     `_GfxDrawIndexedInstanced` (`caps[7]`/`caps[9]`; `draw_trees=no` in GOG `settings.txt`).
- **Harness tooling (V1/T1/T3 + scientific continuation + H1–H3 + W6-H1/H2 + W8-H1):**
  callsite-gated `E8` traces, compact `window_probes`, full-2s probe deadline
  guard, lossless JSON `eu4_progress` (`defer`)/`eu4_live_compare`, direct
  `eu4_capture` `mode: "gl"`, `dsh-gl-*` inspection, `InventoryTests` isolation.
- **Notes:** Start with the active dossier, [`live-seams.md`](knowledge/renderer/live-seams.md),
  and `eu4_research`. Rosetta `x86_64/eu4-live-host` CA `SIGSEGV`
  ([`status-history.md`](status-history.md#pre-existing-native-flake)): rerun once.
- **Independent qualification:** Window 7 candidate `886e6085` passed 14/14
  mandatory cases `exact` (`pass`, independent, unfocused; clean validator
  `eu4-validator-173b0e75` / `173b0e75`, `qualification/val-886e608-clean/qualification.json`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md);
migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
