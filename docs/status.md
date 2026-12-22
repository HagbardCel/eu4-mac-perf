# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; check its
  latest dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
- **Integrated renderer on `redevelopment` (Windows 1–5 integrated + C1–C5 +
  V1/T1/T3 + scientific continuation).** Exclusive Metal covers `_GfxInit`
  through dynamic GLSL 1.20 → MSL (`flip_v`, `sampler2D` params), 6-slot/64-vec4
  uniforms, 4 vertex streams, 16 samplers, 16-bit indexed draws, anisotropy,
  offscreen targets (RGBA8/R32F/fmt=9), `_GfxResolve`, `_GfxPresent`, and
  bounded later-frame readback (`checkpoint-present-later.bgra` at presentation
  ordinal 302, with `index > 1` distinctness guard).
  - **Experimental reach:** `dsh-metal-woiehorz/metal-live` ran **904,365
    operations**, **2,636 presentations** (~35 FPS) into the main menu until
    the 120 s deadline (`status: initialized`, 0 GL traps/prohibited
    GL/invariant failures). Frame 0 `c668b054...` is pixel-exact vs original GL
    `dsh-capture-jl8vap8q`; presentation #302 `checkpoint-present-later.bgra`
    (`e0393624...`) captures the main menu. Diagnostic G menu frame
    `dsh-gl-7b5q8dv0/gl-live` (`gl-live --site present --skip-presentations
    300`; observer `unsupported: depth_attachment_present`, retained
    `frame-0-pre.bgra` `6e47c5a1...`) shows M/G opaque UI pixel-identical
    except **Credits and Options button interiors**, vertically inverted in M
    (Options glyph mask IoU 0.889 vs flipped G, 0.437 unflipped); map camera
    differs. Caveats: original GL menu capture was refused by operator library
    binding; `caps[7..10]` remain zero so `draw_trees=no` and
    `_GfxDrawIndexedInstanced` are skipped.
- **39 Metal function replacements, 3 destroy wrappers, 3 callsites, 22 guards,
  44 traps; 24 GL live sites; 25 `LIVE_CONTRACTS` (`validation/function_compare.py`).**
  - **O/G/M `exact` (scoped invocations):** `_GfxCreateDepthStencilState`,
    `_GfxCreateBlendState`, `_GfxSetVertexBuffers`, `_GfxSetShader`,
    `_GfxSetTextures` (inv 1 + projected inv 6), `_GfxDraw` (inv 1, Sprite inv
    4; font inv 8 O/G; Round-16 shadow-blur `0x150d8bb`, water `0x10d52fc`,
    font `0x1472daf` and `0x1470f20` inv 2 [inv 1 nondeterministic],
    cornered-tile `0x1486ad9`, sprite `0x14f6c1b`, map-sky `0x10d25c3`;
    `0x1472684` absent), `_GfxDrawIndexed` (terrain inv 1),
    `_GfxSetDepthStencilState` (3↔1), `_GfxPresent` (inv 1 + Frame-0 pixel),
    [`_GfxResolve`](knowledge/gfx/textures/_GfxResolve.md) (`0x15ece13`, caller
    `0xed7926` inv 1: O `i2b6m6dc`/G `llksv9op`/M `tfsn8jku`, M excludes
    run-local `0x4..0x7`), `_GfxLinkShader` (inv 1, 8, 101),
    `_GfxInitializeTexture` (inv 1, 125↔124), `_GfxUpdateVertexBuffer`,
    `_GfxCreateIndexBuffer`, `_GfxUpdateIndexBuffer`, `_GfxSetIndexBuffer`,
    `_GfxBeginScene`, `_GfxDestroyShader`, `_GfxSetBlendState`, `_GfxClear`
    (inv 2 + Round-16 offscreen `0x146e986`), `_GfxSetRasterizerState` (inv 2
    O/G, 4↔2 O/G/M + Round-16 CCW `0x146ea48`), `_GfxClearTexture` (inv 1,
    256↔256), `_GfxUpdateTexture`, `_GfxCreateRenderTargetTexture` (inv 1 +
    `fmt=9` inv 37), `_GfxSetRenderTarget`.
- **Open priorities (use T1 callsite-gated `eu4_trace` `caller_rva`):**
  1. Diagnose and fix the Credits/Options vertical inversion in Metal
     (target-backed texture orientation or button draw path), then recheck
     later-frame menu pixel equality.
  2. Obtain an authentic original GL main-menu capture once operator direct
     `gl` capture is enabled, and verify main-menu parity against O.
  3. Restore authentic capability parity (`caps[7..10]`): O→G→M for
     `_GfxDrawIndexedInstanced`, `base_vertex != 0`, and MSAA/blit support so
     EU4 runs with `draw_trees=yes`.
- **Harness tooling (V1 + T1 + T3 + scientific continuation integrated):**
  `eu4_trace` uses callsite-gated breakpoints for direct `E8 rel32` `caller_rva`
  targets; `launch-receipt.json` compacts steady-state `window_probes` with
  `window_probe_count`; `validation/host.mm` and `qualify.py` adopt the expanded
  draw/resolve ABI; `eu4_progress` gates O→G→M scientific continuation.
- **Research & host notes:** Start with the active frontier dossier, then
  [`live-seams.md`](knowledge/renderer/live-seams.md) and `eu4_research`.
  Under Rosetta, `.build/x86_64/eu4-live-host` has an intermittent CoreAnimation
  `SIGSEGV` ([`status-history.md`](status-history.md#pre-existing-native-flake)):
  if `arm64` passes and `x86_64` hits signal 11, rerun once.
- **Independent qualification:** Window 5 candidate `a6d54f03` passed 14/14
  mandatory cases `exact` (`verdict: "pass"`, `independent: true`, `focused:
  false`) under clean validator `eu4-validator-173b0e75` (`173b0e75`; receipt
  `qualification/val-a6d54f0-clean/qualification.json`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md);
migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
