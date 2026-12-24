# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; check its
  latest dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
- **Integrated renderer on `redevelopment` (Windows 1–9 + C1–C5 + V1/T1/T3 + H1–H3 + W6-H1/H2 + W8-H1 + Cumulative G).**
  Exclusive Metal covers `_GfxInit`, dynamic GLSL 1.20→MSL (`flip_v` incl. Allman
  `\)\s*([;{])`, `sampler2D` params), 6-slot/64-vec4 uniforms, 4 vertex streams,
  16 samplers, 16-bit indexed draws, anisotropy, offscreen targets (RGBA8/R32F/fmt=9),
  non-separate `blend[2]==0` alpha-factor normalization (`eu4_metal_live.mm` +
  `live_host.mm` GPU control), `_GfxResolve`, `_GfxPresent`, and ordinal-302 readback.
  G `_GfxSetVertexBuffers` preserves the attribute-disable walk; cumulative G supports
  `site: "all"`; reviewed `validation/function_compare.py` admits shader-present
  vertex bindings, cached-sig texture rebinds, and null-RSI `_GfxSetBlendState`.
  - **Experimental reach & Window 9 localization:** clean `dsh-metal-1lp4u2fl/metal-live`
    ran **884,882 ops**, **2,580 presents** into main menu (0 GL traps/prohibited GL/invariant
    failures; Frame 0 `c668b054...` exact vs O `dsh-capture-jl8vap8q`; Tutorial/Exit
    pixel-exact). In Window 9 (`011f8fe`), G final frame `dsh-gl-7b5q8dv0` vs O
    `dsh-capture-v2sve592` is pixel-exact across both full 168×63 Credits/Options cells
    (10,584/10,584, MAE 0), and producer target45/46 RGB matches between G and M after
    vertical flip (10,584/10,584). Fixing M's `blend[2]==0` non-separate alpha bug cut
    exploratory M cell MAE vs O (`dsh-trace-_fo33vhl`, dirty pre-commit) from
    10.6242/10.8138 to 9.5587/9.6014 (glyph rect 9.0956/9.2766 → 4.0479/4.0894; prior M
    traces on `ead8d394...` are stale). Remaining top-strip 1-px shift and central-band
    row duplication are M-only downstream consumer sampling (`p150`/target-backed
    `CTextSprite`). Details: [`_GfxDraw.md`](knowledge/gfx/draw/_GfxDraw.md#window-9-target-backed-producer-content-diagnostic-2026-12-23).
- **39 Metal replacements, 3 destroy wrappers, 3 callsites, 22 guards, 44 traps;
  25 GL live sites (`site="all"` cumulative); 25 `LIVE_CONTRACTS` (`validation/function_compare.py`).**
  - **O/G/M `exact` (scoped):** `_GfxCreateDepthStencilState`, `_GfxCreateBlendState`,
    `_GfxSetVertexBuffers` (null-shader + W7 `0x146f685`/`0x1470457` inv 6), `_GfxSetShader`
    (inv 1, `0x15048a8`, `0x14703d7` inv 6), `_GfxSetTextures` (inv 1, projected inv 6,
    `0x1504891`, W7 `0x146f745`/`0x14703c5`/`0x146eaf0`), `_GfxDraw` (inv 1, Sprite inv 4;
    font inv 8 O/G; R16 callsites; W6 `0x146f6a1` inv 6), `_GfxDrawIndexed` (terrain inv 1),
    `_GfxSetDepthStencilState` (3↔1), `_GfxPresent` (inv 1 + Frame-0 pixel),
    [`_GfxResolve`](knowledge/gfx/textures/_GfxResolve.md) (`0xed7926` inv 1), `_GfxLinkShader`
    (1/8/101), `_GfxInitializeTexture` (1, 125↔124), `_GfxUpdateVertexBuffer`,
    `_GfxCreateIndexBuffer`, `_GfxUpdateIndexBuffer`, `_GfxSetIndexBuffer`, `_GfxBeginScene`,
    `_GfxDestroyShader`, `_GfxSetBlendState` (non-null, `0x150489d`, `0x146f6d0` inv 6,
    W8/W9 null-RSI `0x146eaaa` inv 6), `_GfxClear` (inv 2 + `0x146e986`),
    `_GfxSetRasterizerState` (inv 2 O/G, 4↔2 + CCW `0x146ea48`), `_GfxClearTexture`,
    `_GfxUpdateTexture`, `_GfxCreateRenderTargetTexture` (1 + `fmt=9` 37), `_GfxSetRenderTarget`.
- **Cumulative G main-menu observation:** `dsh-gl-nligsrcy` retained a
  verified frame and all 25 installed slots. Two authentic O runs established
  repeatability in the Tutorial, Credits, Options and Exit label bands.
  Cumulative G matched both at **0 / 20,832 RGBA8 pixels** (~1.08% of the
  1,930,176-pixel framebuffer; 0 / 3,696 in a supplementary Credits/Options
  top-strip check, ~1.27% combined). The earlier `dsh-trace-rk5vqfie` and
  `dsh-trace-odf_n7e6` observations authenticated present and draw dispatch on
  the same G artifact. Full-frame O/O differed.
  [Presentation dossier](knowledge/gfx/init/_GfxPresent.md#reproducible-main-menu-button-regions-under-cumulative-g-2026-12-23)
- **Complete authentic OpenGL main-menu capture & replay (PR #376 candidate `af34bcb6`):**
  Shared OpenGL/Metal workload infrastructure captures, verifies and replays
  complete 2-frame authentic EU4 main-menu workloads (7 targets incl. 4× MSAA
  `RGBA8+D32+S8` drawable, `RGB8+D32`, `R32F+D32`, 67 textures incl.
  `DXT1/3/5`, `LUMINANCE8`, 11-level `DXT1` cube map, 17 programs,
  `glCopyTexSubImage2D` MSAA resolve, 655 ops across 2 consecutive frames) at
  **0 / 1,930,176 differing RGBA8 pixels per frame** on both `x86_64` and
  `arm64` via `eu4-gl-host` (`FBO 0` default drawable), deterministic across
  repeat replays: authentic O (`dsh-capture-wmqm7sic/acquisition`) and
  cumulative G `site="all"` (`dsh-gl-b_oyit9c/gl-live`, all 25 slots), plus
  baseline Gate A (`dsh-capture-rp_erqh0/acquisition`, 0 / 482,112) and prior
  retained `2481bd4b` O/G captures (`dsh-capture-sakoqgqn`, `dsh-gl-c87doqm2`).
  Includes R1–R6 fixes (attachment continuity & witness consistency,
  provenance-driven texture reuse, `glCopyTexImage2D`/`GL_GENERATE_MIPMAP`
  copy refusal, Metal full-transfer init ordering, shared observation
  definedness admission) and Gate G causal omission controls. Development
  evidence, not independent qualification.
  [Replay acceptance section](knowledge/gfx/init/_GfxPresent.md#complete-authentic-2-frame-opengl-capture-and-replay-af34bcb6-2026-12-24)
- **Open priorities (T1 callsite-gated `eu4_trace` `caller_rva`):**
  1. Extend cumulative O/G validation beyond the initial ~1.08% label bands to
     broader reproducible menu regions (starting offline on the three retained
     anchor-901 frames, e.g. both complete 168×63 Credits/Options cells and
     other static UI) and additional rendering effects.
  2. Use established G evidence—and reacquired clean M traces on the rebuilt
     blend-fix artifact—to isolate and fix the remaining M-only Credits/Options
     consumer sampling discrepancy (`p150`/target-backed `CTextSprite` shift and
     row duplication).
  3. Continue autonomously toward the next consequential rendering dependency
     or discrepancy, including `caps[7..10]` parity
     ([`_GfxInit.md`](knowledge/gfx/init/_GfxInit.md):
     `CPdxMapBorderLayer::DoInit` `caps[8]`, MSAA `samples=4` + resolve/blit
     `caps[10]`, `_GfxDrawIndexedInstanced` `caps[7]`/`caps[9]`).
- **Harness tooling (V1/T1/T3 + continuation + H1–H3 + W6-H1/H2 + W8-H1 + Cumulative G):**
  callsite-gated `E8` traces, compact `window_probes`, deadline guard, lossless JSON
  `eu4_progress` (`defer`)/`eu4_live_compare`, direct `eu4_capture` (`gl`/`gl-live`
  `site="all"`/`metal-live`), reviewed O/G frame `eu4_compare`, explicit G refusal settlement.
- **Notes:** Start with the active dossier, [`live-seams.md`](knowledge/renderer/live-seams.md),
  and `eu4_research`. Rosetta `x86_64/eu4-live-host` CA `SIGSEGV`
  ([`status-history.md`](status-history.md#pre-existing-native-flake)): rerun once.
- **Independent qualification:** Window 7 candidate `886e6085` passed 14/14 mandatory cases
  `exact` (`pass`, independent, unfocused; clean validator `eu4-validator-173b0e75` / `173b0e75`,
  `qualification/val-886e608-clean/qualification.json`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md);
migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
