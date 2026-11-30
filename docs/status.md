# Current project status

The production target is a native Metal renderer behind the Clausewitz/Gfx
boundary. Original EU4 observations are authoritative. A reconstructed OpenGL
result becomes a reference only within the conditions independently exercised.
[Permanent architecture](architecture.md) · [Architecture budget](architecture-budget.md) ·
[Near-term strategy](eu4_recommended_strategy.md) · [Renderer knowledge](renderer/README.md)

## Workstreams

| Workstream | Established scope and next gap |
| --- | --- |
| Faithful OpenGL | An independently executed selected draw at caller `0xed7ba9` exactly reproduced an original 864 × 558 RGBA8 offscreen attachment with x86-64 legacy Apple GL. A paired omission preserved initialization, issued no draw and differed at all 482,112 pixels. Extend evidence scope to other selected draws and target contracts as applicable. [Original observation and qualification](../plans/repository-refactor/r3-capture-preparation.md#authenticated-selected-draw-qualification) |
| Faithful Metal | The retained Metal replay and original observations support the specific M4, M5, M6 and M7 scopes below. Neither general OpenGL equivalence nor the complete upstream terrain re-render is established. [Metal renderer and boundary](renderer/metal.md) |
| Metal optimization | Measure a controlled workload against its qualified Metal revision. The documented optimization strategy supplies measurement and feature targets. A general policy for independently qualifying optimizations has yet to be established. [Workload and measurement scope](renderer/metal_optimized.md) |

The native goal text chooses the workstream. The trusted deployment selects
references and required observations. Refuse an inapplicable case and preserve
its reason. Case inspection and successful focused execution can inform a
candidate without advancing its qualified reference.

## Supported operations

1. Provision a trusted DSH checkout and independent qualification deployment.
2. Run `./dsh/scripts/run.sh --workspace <linked-worktree>`. The native Web
   session has a 120-minute default and keeps its original deadline on reconnect.
3. Start the goal in the assigned workspace. DSH owns continuation and Git
   checkpoints recover changed rounds. Review the worktree and release the
   session marker after shutdown.
4. Request `eu4_qualify` for a completed immutable checkpoint. The
   independent qualifier publishes keyless decisions to protected storage.
   An applicable, successful mandatory run can advance the protected ref.
   Focused results are diagnostic.

[Launcher, recovery and credential handling](../dsh/README.md#bounded-native-reconstruction) ·
[CLI and native tools](agent-tools.md) ·
[Historical campaign recovery](dsh-native-goal.md)

Live EU4 capture requires explicit operator authorization and a concrete
evidence gap. Routine reconstruction and qualification use retained evidence.
Use [profiler and benchmark operations](reference/profiler-and-benchmark-operations.md)
for reproducible performance measurements.

## Scientific evidence in current use

| Evidence | Scope |
| --- | --- |
| R2b synthetic OpenGL | The archived native executor reproduced all 16 default-framebuffer pixels. The original signed result is verifiable at `07453ebc`. [Retention and recovery](evidence-retention.md#r2b-opengl-authority) |
| Authentic default drawable `90825686…` | Draw 18 → checkpoint 19 at `fb:0` lacks drawable equivalence and lossless D32 prestate. The 347-pixel historical comparison is diagnostic. [Evidence](../analysis/m7/gl-control-qualification-90825686.md) |
| R3 protected qualification | The archived signed mandatory decision binds nine cases. The keyless qualifier preserves those case rules, including the 414-input emulated-original constant-buffer differential, the synthetic OpenGL control, the authentic offscreen OpenGL case and the scoped Metal regressions. [Protected record](evidence-retention.md#r3-authentic-opengl-selected-draw) |
| M4 Simple draw and M5 composition | M4 matched the fixed logical M4 OpenGL/Metal comparison with separately observed window presentation. M5 retains the scoped sprite-rendering and composition observations. [M4](../analysis/m4/qualification-report.md) · [Metal findings](renderer/metal.md) |
| M6 `menu-occ300` | Captured-state replay encoded 326 events and matched all 1,930,176 pixels including alpha. It uses captured inputs at the replay boundary. [M6 scope](../analysis/m6/qualification-report.md#offline-captured-state-replay) |
| M7 `47590918…` | The trusted R0 prefix matches event 0. Event 1 differs at 23 RGB pixels (max channel error 1) on `tex:433`. The separately built historical 20-pixel candidate falsified one-pixel axial displacement under its matched-null test. Sparse seal `1efc8880…` measured D32, refused a 24-bit depth control and found no matched UV2 fragments. [M7 event-1 dossier](../analysis/m7/event1-investigation.md) |
| M7 same-frame localization | Retained authentic observations from presents 616 and 904 bound the earliest observed difference to events 14–15. The previously observed 615 interval is 14–17; its payload is missing. [M7 evidence](../analysis/m7/m7-readiness.md) |
| `_GfxSetConstantBuffer` | Static audit of 62 direct sites in 39 callers found no fall-through read of the returned `RAX` value before an overwrite or intervening call. The pinned body overwrites incoming `RDX` before reading the scratch register and never reads `R8`. These observations leave the declared return type, indirect callers and dynamic behavior open. [Function contract and audit](../analysis/reconstruction/_GfxSetConstantBuffer/contract.md#abi) |
| L3.2b draw packets | The v1 and v2 campaign checkers, the completion and contract campaigns, the versioned contract registry and the provisional-checkpoint/ledger machinery are retired from maintained main; recover the corrected original verification environment at `8f154e4a` and the completion/contract manifests and implementations at `b633b9ad`. `automation/gfx_packet_validation.py` is the surviving independent packet validator; it still distinguishes validated, provisional, missing and invalid fields and never promotes a packet to qualified renderer behavior. `packet_ready=false` and the private producer holds are unchanged. [Packet recovery](evidence-retention.md#protected-collections-and-recovery-status) |

## Recovery and open gaps

- The 64 original function-oracle transcripts from
  `gfx-live-20261025T155406Z` are missing. The Git manifest and certificate
  survive. The P-code differential uses separate emulated inputs.
  [Function-oracle recovery](evidence-retention.md#protected-collections-and-recovery-status)
- M7 present 615 remains missing. Preserve its published seal, stream and
  reference identities for recovery.
  [M7 retention](evidence-retention.md#protected-collections-and-recovery-status)
- The November 14 raw pair remains an approved diagnostic. The original
  complete-manifest bytes are missing.
  [Retention disposition](../plans/repository-refactor/r3-consolidation.md#november-14-approved-retention-disposition)
- Authentic default-drawable equivalence, M7 event-1 fragment correspondence
  and broader faithful renderer coverage remain open.
  [OpenGL and Metal verification boundary](renderer/metal.md#current-verification-boundary)
- R2b and L3.2b retain producer holds for archive dependencies. Follow
  the [existing retention records](evidence-retention.md) for independent
  restore status.

## History and next work

Proceed with the R6 operating-model proof and the contraction work packages in
the [architecture budget](architecture-budget.md). R5a, R5b and R5d have merged.
R5c1, R5c2 and R5e are partially complete; their residual scope is proposed for transfer
to the contraction owners and requires operator review. The R5 programme is not
claimed complete. The
[agent recovery record](dsh-native-goal.md) links retired workflows to their
pinned source and evidence. The dated status history through R4 remains
available at its
[pinned revision](https://github.com/HagbardCel/eu4-mac-perf/blob/804d74996f60c64d0336e45252ee0b603ad8949d/docs/status.md).
