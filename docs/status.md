# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; inspect the
  active dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
  Active question `bd6aa271` tracks `caps[10]` (`master+0x192`) live MSAA
  render-target/resolve parity ([`_GfxResolve.md`](knowledge/gfx/textures/_GfxResolve.md#caps10-msaablit-parity-gap-2026-12-24)).
- **Integrated renderer (`redevelopment`, Windows 1–10 + C1–C5 + V1/T1/T3 + H1–H3 + W6-H1/H2 + W8-H1 + PR #376):**
  Exclusive Metal covers `_GfxInit`, dynamic GLSL 1.20→MSL (`flip_v` incl. Allman
  `\)\s*([;{])`, `sampler2D` params, arity-aware overload pruning, target-backed
  `1e-6` nearest-boundary nudge), 6-slot/64-vec4 uniforms, 4 vertex streams,
  16 samplers, 16-bit indexed draws, anisotropy, offscreen targets
  (RGBA8/RGB8/R32F/fmt=9), 4× MSAA targets/partial clears/resolve-to-standalone
  2D texture copies (`kCopyShaderSource`), BC mip chains incl. sub-4×4 low mips,
  `GL_RGB8` opaque-alpha and `GL_LUMINANCE8` upload/update expansion, non-separate
  `blend[2]==0` alpha normalization (`eu4_metal_live.mm` + `live_host.mm`),
  `_GfxResolve`, `_GfxPresent`, and ordinal-302 readback. G `_GfxSetVertexBuffers`
  preserves the attribute-disable walk; cumulative G supports `site: "all"`;
  reviewed `validation/function_compare.py` admits shader-present vertex bindings,
  cached-sig texture rebinds, and null-RSI `_GfxSetBlendState`.
- **Window 10 Metal progress (`session-d3e9729f`, settled `11f7ab04`, integrated with C1–C4):**
  - *Consumer boundary fix:* `1e-6` flipped-V nudge made Credits/Options top strip
    (`x=696..1031, y=1052..1062`) **exact, 0 / 3,696 BGRA px (MAE 0)** in
    exploratory M `dsh-trace-a9ykyxxj`, fixed the 1-row shift across all 63 rows,
    and cut full-cell MAE to 6.31/6.36; residual rows are GL rasterizer ties
    ([`_GfxDraw.md`](knowledge/gfx/draw/_GfxDraw.md#target-backed-consumer-boundary-sampling-fix-2026-12-24)).
  - *Complete 655-op authentic 2-frame Metal replay (experimental):* overload-aware
    reachability admits all **317 / 317 draws and 17 / 17 programs** of
    `dsh-capture-wmqm7sic/acquisition` (closing programs 262/346 refusals) and
    `eu4-metal-host` executes all 655 ops in 2 submissions. Metal vs exact O/G is
    **not exact** (~842k / 1,930,176 differing px, MAE 0.74, max 47/63, 516 alpha
    mismatches; static UI 0–372 px max 1). Single-sample and synthetic
    constant-vs-varying UV controls (`(0.5/2816, 0.5/1024)` exact **0 / 1,930,176**)
    isolate the dominant residual to legacy-GL vs Metal vertex-attribute
    interpolation precision; `4fad7ba3`..`e0a19301` deferred
    ([`_GfxPresent.md`](knowledge/gfx/init/_GfxPresent.md#native-metal-replay-of-the-complete-authentic-two-frame-workload-2026-12-24)).
- **Cumulative G & authentic OpenGL replay:**
  - *Extended menu exactness:* offline comparison of verified anchor-901 O
    (`i8r7ynne`), O repeat (`chob_imu`), and cumulative G `site="all"` (`nligsrcy`,
    25 slots) is **0 mismatches incl. alpha** across **141,033 distinct px (7.307%**
    of 1,930,176). Full-frame O/O differs at 1,067,623 px; no full-frame claim
    ([`_GfxPresent.md`](knowledge/gfx/init/_GfxPresent.md#extended-reproducible-main-menu-regions-under-cumulative-g-2026-12-24)).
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
    `_GfxDestroyShader`, `_GfxSetBlendState` (non-null + null-RSI `0x146eaaa` inv 6
    re-settled: O `6b3nkqck`, G `2js5jz_4`, M `y3r6w3n_`), `_GfxClear`/`_GfxClearTexture`,
    `_GfxSetRasterizerState`, `_GfxUpdateTexture`, `_GfxCreateRenderTargetTexture`
    (1 + `fmt=9` 37), `_GfxSetRenderTarget`.
- **Open priorities:** (1) active `bd6aa271`: wire `samples=4` live MSAA target +
  `metal_incremental_resolve_texture`, acquire authentic O/G `samples>=2` + GPU
  destination evidence before enabling `caps[10]`; (2) broader cumulative O/G
  beyond 7.307% (`680fd074`) and traceable M/O/G consumer parity (`5de2ff75`);
  (3) `caps[7..9]` (`0dd9142a`) and rasterizer interpolation precision (`4fad7ba3`..`e0a19301`).
- **Independent qualification:** Candidate `6590d58` passed **14/14 mandatory
  `exact`** cases (`pass`, independent, unfocused) on clean validator
  `eu4-validator-f049bf6a` (`f049bf6a`, `qualification/val-6590d58-f049bf6a/qualification.json`).
  Harness T1–T3 integrated at `f049bf6a` (idle closeout near reserve, compact `eu4_progress`, Seatbelt sprite probe).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md); migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
