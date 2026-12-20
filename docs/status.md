# Status

## Migration orientation

- **Integrated renderer on `redevelopment` (`phase7-180b` `25ba590b` + Workstream 2b/2c + Option A).**
  Exclusive Metal runs from `_GfxInit` through texture upload, 7 prepared shaders,
  `_GfxClear` (`ops_executed: 1`, `checkpoint-clear.bgra` black),
  `_GfxSetShader`, `_GfxSetTextures`, `_GfxDraw` (`ops_executed: 2`,
  `CEU3Graphics::ShowBasicLoadText` on the 1728×1117 default back buffer),
  `_GfxSetDepthStencilState`, and `_GfxPresent` (`drawable_blit_submitted` to
  `CAMetalLayer`, `gl_trap_count: 0`, `prohibited_gl_count: 0`,
  `checkpoint-present.bgra` SHA-256 `c668b054...`; capture `dsh-metal-3k842kjl`),
  stopping at `_GfxLinkShader` invocation 8 (`0x15eb884`, caller `0x1511f76`,
  `"no prepared program matches the reached interface"`).
  **First-frame O/M pixel equality established:** `tools.compare` between
  authentic original-GL `_GfxPresent` inv 1 (`dsh-capture-jl8vap8q/acquisition/frame-0-pre.bgra`,
  `glClear` → `glDrawArrays` `program-0` → `flushBuffer`, `samples: 4`) and
  exclusive Metal (`dsh-metal-3k842kjl/metal-live/checkpoint-present.bgra`)
  returned **`exact: true` (0 / 1,930,176 mismatched pixels, `max_channel_error: 0`)**.
- **Replaced & O/G/M CPU-compared capabilities (`renderer/live/eu4_{gl,metal}_live.*`,
  `validation/function_compare.py` `LIVE_CONTRACTS`):**
  - Depth-stencil create, blend-state create, vertex buffers, retained primitive type.
  - [Graphics settings](knowledge/gfx/init/_GfxGetGraphicsSettings.md) (Metal anisotropy capability `16` at `+0x14`, resolving the `[4, 1]` entry mismatch).
  - [Shader selection](knowledge/gfx/shaders/_GfxSetShader.md) (O/G/M `exact`).
  - [Texture binding](knowledge/gfx/textures/_GfxSetTextures.md) (inv 1 O/M and G/M `exact` with zero `input_differences` in `dsh-trace-7zauts_x`).
  - [Loading draw submission](knowledge/gfx/draw/_GfxDraw.md) (inv 1 O/G/M `exact`; CPU/ABI + Frame-0 pixel-exact O/M).
  - [Depth-stencil state setter](knowledge/gfx/state/_GfxSetDepthStencilState.md) (inv 3↔1 O/G/M `exact`).
  - [Presentation](knowledge/gfx/init/_GfxPresent.md) (inv 1 O/G/M `exact`; drawable blit + first-present readback `checkpoint-present.bgra` pixel-exact vs original GL `dsh-capture-jl8vap8q`).
  - [Shader linking](knowledge/gfx/shaders/_GfxLinkShader.md) (inv 1 O/G/M `exact` under admitted Metal activity semantics; inv 8 O/G `exact`).
- **Active open frontier:**
  1. **Dynamic GLSL→MSL at `_GfxLinkShader` inv 8+ (`0x1511f76`):** UNBLOCKED —
     universal (`arm64`+`x86_64`) static `glslang 16.7.0` + `SPIRV-Cross 1.4.370.0`
     are provisioned read-only at `$EU4_SHADER_DEPS_PREFIX` (prepended to
     `CMAKE_PREFIX_PATH`; standing approval under `AGENTS.md §8`). Never hardcode
     per-shader MSL variants by SHA-256. Continue authentic exclusive-Metal
     execution past `_GfxLinkShader` inv 8 toward subsequent loading/menu draws
     and frames (remember: follow O→G→M for each newly reached replacement).
- **Research starting point.** Start with the active frontier dossier, then
  [`docs/knowledge/renderer/live-seams.md`](knowledge/renderer/live-seams.md)
  before paging large renderer files, plus indexed original code (`eu4_research`).
  Historical reuse audit: [`docs/knowledge/historical_coverage.md`](knowledge/historical_coverage.md#recovery-for-the-autonomous-candidate-2026-12-19).
- **Known host caveats:** Under Rosetta on this host, `.build/x86_64/eu4-live-host`
  has an intermittent CoreAnimation `SIGSEGV`
  ([`docs/status-history.md`](status-history.md#pre-existing-native-flake),
  14/30 on unmodified `8749848a`, `arm64` clean). If `arm64` passes and `x86_64`
  exits signal 11, rerun once before assuming a regression.
- **Note on independent qualification:** `46edc146` passed full 14/14
  independent qualification on clean validator `eu4-validator-46edc146`
  (`qualification/val-46edc146-clean/qualification.json`). Development traces
  (`dsh-trace-7zauts_x`, `dsh-metal-3k842kjl`) carry `worktree_dirty: true`
  prior to commit; reacquire after consequential edits.

## Phase 7 activation (2026-12-17)

Continuous autonomous migration is the normal development environment under
[`AGENTS.migration.md`](../AGENTS.migration.md). Autonomous migration source
growth is informational only; operational acceptance is evaluated externally.
Archived phase logs and receipts live in [status-history.md](status-history.md)
(skip during routine migration).
