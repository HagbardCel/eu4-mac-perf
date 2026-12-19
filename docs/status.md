# Status

## Migration orientation

- **Integrated renderer** (`redevelopment`, checked at `f123fae5`).
  Exclusive Metal capture `dsh-metal-jd4nko98` continued through the retained
  primitive setter ([`docs/knowledge/gfx/buffers/_GfxSetPrimitiveType.md`](knowledge/gfx/buffers/_GfxSetPrimitiveType.md))
  to the shader guard at `0x15ebbb0` ([`docs/knowledge/gfx/shaders/_GfxSetShader.md`](knowledge/gfx/shaders/_GfxSetShader.md)).
  Vertex binding ([`docs/knowledge/gfx/buffers/_GfxSetVertexBuffers.md`](knowledge/gfx/buffers/_GfxSetVertexBuffers.md))
  has scoped differential evidence. Continuation through the primitive setter
  adds no new equivalence claim.
- **Unmerged candidate experiments** (absent from `redevelopment`; treat as leads only):
  - `phase7/continuous-migration-60` (`0100a9e0`): shader-only G/M replacement
    with exact O/G (`byevv23y`/`jlwh7mjh`), G/M (`jlwh7mjh`/`0_hkeitr`), and O/M
    (`byevv23y`/`0_hkeitr`) on null-to-new CPU effects; exclusive Metal capture
    `dsh-metal-cpm0j09s` reached the `_GfxSetTextures` guard (`0x15ecbf2`).
  - `phase7/continuous-migration-30` (`472d4759`): shader + texture G/M
    exploration. Texture O/G was exact in scope; G/M and O/M remain incomparable.
    See [`docs/knowledge/gfx/init/_GfxGetGraphicsSettings.md`](knowledge/gfx/init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19)
    for trace IDs, input differences (`master+0xa8`), and the settings hypothesis.
- Match the current checkout and observed artifacts before reuse. Candidate
  builds had dirty or unverified source associations. Work from this checkout's
  files and dossiers rather than diff-mining unmerged branches. Follow authentic
  execution under [§1](../AGENTS.md#1-objective).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration is the normal development environment. Every
authorized session pursues the same permanent scientific objective defined in
[AGENTS.md](../AGENTS.md#1-objective) within its own bounded envelope; the
autonomous agent determines the scientific scope dynamically from the actual
repository, knowledge and evidence. Session expiry is an operational
interruption, not completion of the mission.

- **Integrated starting revision:** `a4e9a59c` (PR #370 and PR #371 integrated
  on `redevelopment`).
- The [source policy](budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18)
  accounts for harness development cumulatively from `bd719b90` (54,390 LOC
  including tests). The launcher reports autonomous migration growth separately
  as information. The architectural target remains **29,500 LOC**.
- [Current orientation](#migration-orientation) supersedes historical starting points.
- **Operational acceptance:** the deferred Phase 4–6 native launch, productive
  continuation, checkpointing, termination, history recovery and D6
  requirements are evaluated externally from normal autonomous work. They are
  not an additional objective for the autonomous agent.

## History

Archived phase logs, corrective harness passes, and historical acceptance
receipts live in [status-history.md](status-history.md). Do not read the
archive during routine migration unless a specific historical receipt is needed.
