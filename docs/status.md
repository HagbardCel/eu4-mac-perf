# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; inspect the
  active dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
  Active question `bd6aa271` tracks `caps[10]` (`master+0x192`) live MSAA
  render-target/resolve parity ([`_GfxResolve.md`](knowledge/gfx/textures/_GfxResolve.md#caps10-msaablit-parity-gap-2026-12-24)).
- **Integrated renderer (`redevelopment`, Windows 1–10 + C1–C5 + V1/T1/T3 + PR #376 + PR #377):**
  Exclusive Metal covers `_GfxInit`, dynamic GLSL 1.20→MSL (`flip_v` incl. Allman
  `\)\s*([;{])`, `sampler2D` params, arity-aware overload pruning, Knuth `TwoDiff`
  + IEEE-754 1-ULP target-backed V-mirror), 6-slot/64-vec4 uniforms, 4 vertex
  streams, 16 samplers, 16-bit indexed draws, anisotropy, offscreen targets
  (RGBA8/RGB8/R32F/fmt=9), 4× MSAA targets/partial clears/incremental resolve
  (consistent admission & logical format check) & standalone 2D texture transfers,
  BC mip chains incl. sub-4×4 low mips, `GL_RGB8` opaque-alpha and `GL_LUMINANCE8`
  uploads/updates, non-separate `blend[2]==0` alpha normalization, `_GfxResolve`,
  `_GfxPresent`, and ordinal-302 readback. G `_GfxSetVertexBuffers` preserves
  attribute-disable; cumulative G supports `site: "all"`; `function_compare.py`
  admits shader-present vertex bindings, cached-sig rebinds, and null-RSI blend.
- **Offline Metal replay & UV characterization (Windows 10 + PR #377):**
  - *Target-backed V-mirror:* Knuth `TwoDiff` (`precise`) + IEEE-754 1-ULP step
    toward `−∞` (`0.0→-2^-24`) replaces fixed `1e-6`/`3e-8` constants, verified
    exact across 94 permanent GL/Metal GPU cases (`GL_REPEAT -2..3 ± 1 ULP`,
    `GL_MIRRORED_REPEAT`, `GL_CLAMP_TO_EDGE`, `H=2048/4096 GL_LINEAR`, 27
    standalone `k/dim ± 1 ULP` nearest) + 11 live C++ translator GPU checks
    ([`_GfxDraw.md`](knowledge/gfx/draw/_GfxDraw.md#target-backed-consumer-boundary-sampling-fix-2026-12-24)).
  - *Complete 655-op authentic 2-frame Metal replay (experimental):* all 17/17
    programs and 655/655 ops execute in 2 submissions for authentic O
    (`wmqm7sic`: F0 `841,798` / F1 `842,181`, MAE `0.744/0.740`, 516 alpha) and
    cumulative G (`b_oyit9c`: F0 `842,310` / F1 `844,605`, MAE `0.739/0.743`,
    516 alpha). The 27 committed standalone `k/1024` & `k/2816` (`±1 ULP`) cases
    (correcting the prior texel-center `(0.5/2816, 0.5/1024)` overclaim) show
    exact GL/Metal agreement at those tested coordinates; generalized GL
    rasterizer emulation is discouraged at this stage ([`_GfxPresent.md`](knowledge/gfx/init/_GfxPresent.md#native-metal-replay-of-the-complete-authentic-two-frame-workload-2026-12-24)).
- **Cumulative G & authentic OpenGL replay:**
  - *O-only stable-pixel mask & menu exactness:* over 4 retained O runs vs 3
    cumulative G `site="all"` runs (`25` slots), 3-run O-only mask (`344,832` px,
    `17.87%`) yields `92.25%` on leave-one-out O4 vs `89.99%–94.65%` on G1–G3;
    4-run O-only mask (`318,119` px, `16.48%`) yields `98.40%` (G1) / `97.28%` (G3);
    prior static UI boxes remain `0 / 141,033` px (`7.307%`). Adopt O-only masks
    going forward; no full-frame O/G claim ([`_GfxPresent.md`](knowledge/gfx/init/_GfxPresent.md#o-only-stable-pixel-mask-evaluation-across-retained-runs-2026-12-24)).
  - *2-frame GL replay (PR #376 `af34bcb6`):* **0 / 1,930,176** differing RGBA8
    px per frame across 2 frames (655 ops) on `arm64`/`x86_64` for O (`wmqm7sic`)
    and cumulative G (`b_oyit9c`); development evidence, not qualification.
- **39 Metal replacements, 3 destroy wrappers, 3 callsites, 22 guards, 44 traps;
  25 GL live sites (`site="all"`); 25 `LIVE_CONTRACTS`.**
  - **O/G/M `exact` (scoped):** depth/stencil & blend creation, `_GfxSetVertexBuffers`,
    `_GfxSetShader`, `_GfxSetTextures`, `_GfxDraw` (inv 1/4/8/R16/W6), `_GfxDrawIndexed`
    (terrain inv 1), `_GfxSetDepthStencilState`, `_GfxPresent` (inv 1 + Frame-0),
    `_GfxResolve`, `_GfxLinkShader` (1/8/101), `_GfxInitializeTexture`,
    `_GfxUpdateVertexBuffer`, index-buffer lifecycle, `_GfxBeginScene`,
    `_GfxDestroyShader`, `_GfxSetBlendState` (non-null + null-RSI `0x146eaaa` inv 6),
    `_GfxClear`/`_GfxClearTexture`, `_GfxSetRasterizerState`, `_GfxUpdateTexture`,
    `_GfxCreateRenderTargetTexture` (1 + `fmt=9` 37), `_GfxSetRenderTarget`.
- **Open priorities:** (1) complete live MSAA (`bd6aa271`: acquire authentic O/G
  `samples>=2` + resolve destination evidence, wire live MSAA adapter/headers,
  enable `caps[10]` only after validation); (2) strengthen cumulative O/G using
  O-only stable-pixel masks and investigate material divergences; (3) connect
  offline Metal replay to exclusive live Metal observations; (4) expand beyond
  the main-menu situation toward in-game rendering (precision diagnostics on
  demand only; avoid open-ended GL rasterizer emulation).
- **Independent qualification:** PR #377 candidate `3b65ba5a` passed **14/14
  mandatory `exact`** (`pass`, independent, unfocused) on clean validator
  `eu4-validator-f049bf6a` (`f049bf6a`, `qualification/val-3b65ba5a-f049bf6a/qualification.json`;
  docs-only status update follows). Historical: `6590d58` (`val-6590d58-f049bf6a`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md); migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
