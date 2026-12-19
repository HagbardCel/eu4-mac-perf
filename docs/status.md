# Status

## Migration orientation

- **Current candidate worktree** (checked at `af6a93e`; dirty candidate edits, no commit).
  `renderer/live/eu4_gl_live.cpp` and `validation/function_compare.py`
  (`LIVE_CONTRACTS`) cover depth-stencil creation, blend-state creation, vertex
  binding and `_GfxSetShader`. The shader setter is wired in both live adapters:
  `eu4_gl_live_set_shader` (`EU4_GL_LIVE_SITE=shader`, direct GL calls) and
  `eu4_metal_live_set_shader` (shared CPU transition/dirty bytes; Metal per-draw
  ownership, no persistent GL attribute state).
- **Current shader-selection evidence (2026-12-19).** Invocation 1 of `_GfxSetShader`
  (caller return RVA `0xedfc9b`) was acquired as O `dsh-trace-t2s3cpog` (`gl`, clean
  worktree), G `dsh-trace-7fy49ahc` (`gl-live`, artifact SHA-256
  `0a546a140aebac89910e6e0c17f6e40702f95c7fcb034753edee7427d7b2631f`, dirty candidate)
  and M `dsh-trace-kkl7nhpd` (`metal-live`, artifact SHA-256
  `d58f7ba3ba7d9bb550f8b7fb6c693858f8088ee886c198c302c17cb9709f09c7`, dirty candidate).
  O/G, G/M and O/M comparisons are `exact`; O/M and G/M report the already-open
  diagnostic `input_differences: {"master+0xa8": [4, 1]}` (anisotropy capability
  baseline). The contract covers the observed null-to-new master shader store, both
  dirty bytes (`+0x128`, `+0x170`), header preservation and absence of unexpected
  master changes. Exclusive Metal capture `dsh-metal-78hp_pzm` continued past the
  shader replacement with active context (`ops_executed: 1`) to the next guard
  `_GfxSetTextures` (`0x15ecbf2`, caller `0xedfcc5`). Old-shader non-null transitions,
  the GL effect calls themselves, draw-time program use, rendering and independent
  qualification remain open. Both `eu4-live-host` architectures pass
  (`253`/`257` checks); focused trace contract tests pass. Earlier capture
  `dsh-metal-jd4nko98` had stopped at the `_GfxSetShader` guard.
- **Archived notes from earlier unmerged sessions (`5ef6735d` — NOT in this worktree).**
  None of the `5ef6735d` code exists in this isolated snapshot and there are no
  hidden branches or patches. Its recovered ABI/design notes and diagnostic
  observations are summarized in dossiers for
  [shader selection](knowledge/gfx/shaders/_GfxSetShader.md#phase-7-candidate-evidence-2026-12-19),
  [texture binding](knowledge/gfx/textures/_GfxSetTextures.md#phase-7-candidate-evidence-2026-12-19),
  [loading draw submission](knowledge/gfx/draw/_GfxDraw.md#phase-7-candidate-evidence-2026-12-19)
  and the [present CPU contract](knowledge/gfx/init/_GfxPresent.md#phase-7-candidate-evidence-2026-12-19)
  (plus the resolved [anisotropy producer note](knowledge/gfx/init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19),
  depth-stencil open Metal comparison, and experimental Sprite links stopping at
  [another shader interface](knowledge/gfx/shaders/_GfxLinkShader.md#phase-7-experimental-sprite-links)).
  Implement each capability cleanly in this worktree following O→G→M, reusing
  only retained authentic original (`gl`) traces under `evidence:dsh-trace-*`
  when selectors match. Presented-frame equality remains open.
- **Research starting point.** Start with the single active frontier dossier,
  then [`docs/knowledge/renderer/live-seams.md`](knowledge/renderer/live-seams.md)
  (before touching Metal/backend files) and indexed original code. The
  [historical coverage audit](knowledge/historical_coverage.md#recovery-for-the-autonomous-candidate-2026-12-19)
  records reuse and outstanding evidence without requiring archive access.
- **Known host caveats:** Under Rosetta on this host, `.build/x86_64/eu4-live-host`
  has a known pre-existing intermittent CoreAnimation `SIGSEGV`
  ([`docs/status-history.md`](status-history.md#pre-existing-native-flake),
  reproduced on unmodified `8749848a` in 14/30 runs with no repository frames
  while `arm64` passes). If `.build/arm64/eu4-live-host` passes cleanly and
  `.build/x86_64/eu4-live-host` exits signal 11, rerun once before assuming a
  regression; never weaken tests or spend >2 minutes debugging an arm64-clean
  x86-64 host signal 11.
- Match the current checkout and observed artifacts before reuse. Earlier
  unmerged candidate builds had dirty or unverified source associations. Work
  from this worktree's files and dossiers following authentic O→G→M execution
  under [`AGENTS.migration.md`](../AGENTS.migration.md).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration is the normal development environment. Every
authorized session pursues the same permanent scientific objective defined in
[`AGENTS.migration.md`](../AGENTS.migration.md) within its own bounded envelope; the
autonomous agent determines the scientific scope dynamically from the actual
repository, knowledge and evidence. Session expiry is an operational
interruption, not completion of the mission.

- **Integrated starting revision:** `a4e9a59c` (PR #370 and PR #371 integrated
  on `redevelopment`).
- **Source accounting:** autonomous migration growth is informational only (no
  numerical ceiling, zero-net gate or per-round census).
- [Current orientation](#migration-orientation) supersedes historical starting points.
- **Operational acceptance:** the deferred Phase 4–6 native launch, productive
  continuation, checkpointing, termination, history recovery and D6
  requirements are evaluated externally from normal autonomous work. They are
  not an additional objective for the autonomous agent.

## History

Archived phase logs, corrective harness passes, and historical acceptance
receipts live in [status-history.md](status-history.md). Do not read the
archive during routine migration unless a specific historical receipt is needed.
