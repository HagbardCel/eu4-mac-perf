# Status

## Migration orientation

- **Integrated renderer** (`redevelopment`, checked at `66824714`).
  Exclusive Metal capture `dsh-metal-jd4nko98` continued through the retained
  primitive setter ([`docs/knowledge/gfx/buffers/_GfxSetPrimitiveType.md`](knowledge/gfx/buffers/_GfxSetPrimitiveType.md))
  to the shader guard at `0x15ebbb0` ([`docs/knowledge/gfx/shaders/_GfxSetShader.md`](knowledge/gfx/shaders/_GfxSetShader.md)).
  Vertex binding ([`docs/knowledge/gfx/buffers/_GfxSetVertexBuffers.md`](knowledge/gfx/buffers/_GfxSetVertexBuffers.md))
  has scoped differential evidence. Continuation through the primitive setter
  adds no new equivalence claim.
- **Unmerged candidate evidence** (retained through `5ef6735d`).
  Scoped diagnostic comparisons cover [shader selection](knowledge/gfx/shaders/_GfxSetShader.md#phase-7-candidate-evidence-2026-12-19),
  [texture binding](knowledge/gfx/textures/_GfxSetTextures.md#phase-7-candidate-evidence-2026-12-19),
  [loading draw submission](knowledge/gfx/draw/_GfxDraw.md#phase-7-candidate-evidence-2026-12-19)
  and the [present CPU contract](knowledge/gfx/init/_GfxPresent.md#phase-7-candidate-evidence-2026-12-19).
  The earlier [anisotropy mismatch](knowledge/gfx/init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19)
  resolved downstream in subsequent candidate traces. Depth-stencil needs a
  corresponding Metal comparison. The experimental Sprite links stopped at
  [another shader interface](knowledge/gfx/shaders/_GfxLinkShader.md#phase-7-experimental-sprite-links)
  and lack authentic O/G link comparisons. Presented-frame equality remains open.
- **Research starting point.** Use the relevant local function dossier,
  then the linked subsystem knowledge and indexed original code. The
  [historical coverage audit](knowledge/historical_coverage.md#recovery-for-the-autonomous-candidate-2026-12-19)
  records reuse and the outstanding evidence without requiring archive access.
- **Known host caveats:** Under Rosetta on this host, `.build/x86_64/eu4-live-host`
  has a known pre-existing intermittent CoreAnimation `SIGSEGV`
  ([`docs/status-history.md`](status-history.md#pre-existing-native-flake),
  reproduced on unmodified `8749848a` in 14/30 runs with no repository frames
  while `arm64` passes). If `.build/arm64/eu4-live-host` passes cleanly and
  `.build/x86_64/eu4-live-host` exits signal 11, rerun once before assuming a
  regression; never weaken tests or spend >2 minutes debugging an arm64-clean
  x86-64 host signal 11.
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
