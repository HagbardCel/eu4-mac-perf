# Status

## Migration orientation

- **Integrated renderer on `redevelopment` (`phase7-180b` `25ba590b` integrated).**
  Exclusive Metal runs from `_GfxInit` through texture upload, 7 prepared shaders,
  `_GfxClear` (`ops_executed: 1`), `_GfxSetShader`, `_GfxSetTextures`, `_GfxDraw`
  (`ops_executed: 2`, `CEU3Graphics::ShowBasicLoadText` on the 1728×1117 default
  back buffer), `_GfxSetDepthStencilState`, and `_GfxPresent`
  (`drawable_blit_submitted` to `CAMetalLayer`, `gl_trap_count: 0`,
  `prohibited_gl_count: 0`), stopping at `_GfxLinkShader` invocation 8
  (`0x15eb884`, caller `0x1511f76`, `"no prepared program matches the reached
  interface"`, capture `dsh-metal-ucj9m6m3`).
- **Replaced & O/G/M CPU-compared capabilities (`renderer/live/eu4_{gl,metal}_live.*`,
  `validation/function_compare.py` `LIVE_CONTRACTS`):**
  - Depth-stencil create, blend-state create, vertex buffers, retained primitive type.
  - [Shader selection](knowledge/gfx/shaders/_GfxSetShader.md) (O/G/M `exact`; open entry `input_differences`: `master+0xa8` `[4, 1]`).
  - [Texture binding](knowledge/gfx/textures/_GfxSetTextures.md) (O/G/M `exact`; open entry `input_differences`: `master+0xa8`/`sampler+0x14` `[4, 1]`).
  - [Loading draw submission](knowledge/gfx/draw/_GfxDraw.md) (inv 1 O/G/M `exact`; CPU/ABI only).
  - [Depth-stencil state setter](knowledge/gfx/state/_GfxSetDepthStencilState.md) (inv 3↔1 O/G/M `exact`).
  - [Presentation](knowledge/gfx/init/_GfxPresent.md) (inv 1 O/G/M `exact`; CPU/ABI + drawable blit).
  - [Shader linking](knowledge/gfx/shaders/_GfxLinkShader.md) (inv 1 O/G/M `exact` under admitted Metal activity semantics; inv 8 O/G `exact`).
- **Active open frontiers (in priority order):**
  1. **First-frame rendered/presented pixel equality:** `checkpoint-clear.bgra`
     captures only post-clear black (`0x000000ff`) before `_GfxDraw`; post-draw /
     presented 1728×1117 pixel readback and authentic O/M comparison remain open.
  2. **Anisotropy input parity (`[4, 1]`):** `_GfxGetGraphicsSettings` Metal walk
     still writes `0` at output `+0x14` (clamping `master+0xa8` and `sampler+0x14`
     to `1`); see [anisotropy producer note](knowledge/gfx/init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19).
  3. **Dynamic GLSL→MSL at `_GfxLinkShader` inv 8+ (`0x1511f76`):** requires
     x86-64 static `glslang`+`SPIRV-Cross` linkage (standing approval under
     `AGENTS.md §8`; never hardcode per-shader MSL variants by SHA-256).
- **Research starting point.** Start with the active frontier dossier, then
  [`docs/knowledge/renderer/live-seams.md`](knowledge/renderer/live-seams.md)
  before paging large renderer files, plus indexed original code (`eu4_research`).
  Historical reuse audit: [`docs/knowledge/historical_coverage.md`](knowledge/historical_coverage.md#recovery-for-the-autonomous-candidate-2026-12-19).
- **Known host caveats:** Under Rosetta on this host, `.build/x86_64/eu4-live-host`
  has an intermittent CoreAnimation `SIGSEGV`
  ([`docs/status-history.md`](status-history.md#pre-existing-native-flake),
  14/30 on unmodified `8749848a`, `arm64` clean). If `arm64` passes and `x86_64`
  exits signal 11, rerun once before assuming a regression.
- **Note on prior dirty acquisitions:** Candidate traces from `phase7-180b`
  (`dsh-trace-*`, `dsh-metal-ucj9m6m3`) were acquired during development rounds
  (unverified source-to-binary associations); reacquire proportionately after
  consequential edits.

## Phase 7 activation (2026-12-17)

Continuous autonomous migration is the normal development environment under
[`AGENTS.migration.md`](../AGENTS.migration.md). Autonomous migration source
growth is informational only; operational acceptance is evaluated externally.
Archived phase logs and receipts live in [status-history.md](status-history.md)
(skip during routine migration).
