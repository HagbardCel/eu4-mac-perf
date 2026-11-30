# Architecture budget and functional ownership

This document establishes the hierarchical functional decomposition,
reproducible source ownership, R5 reconciliation and contraction target. It is
the quantitative companion to the [permanent architecture](architecture.md)
and the binding principles in [AGENTS.md](../AGENTS.md). It does not implement
the migration.

**Baseline:** `e5089a3e35fd8b41f5bc304b27e5216c7462255a` (`origin/main`).
**Target:** fewer than 30,000 maintained source LOC, including tests, at
approximately the current scientific capability level.

The target is a capability-level design budget, not an immutable lifetime
ceiling and not a feasibility claim. Future reconstructed engine semantics,
additional renderer functionality and other genuinely useful scientific
advances may justify growth after explicit review. The target does not budget
all still-unreconstructed EU4 semantics or complete live renderer replacement.

## 1. Measurement and ownership

### 1.1 Method

The census preserves the R0 physical-line methodology:

- Each tracked path is counted once from its Git blob.
- Authored UTF-8 source is counted as physical LF-delimited lines plus a final
  unterminated line. Blank lines and comments are included.
- Source extensions are C, C++, Objective-C, Objective-C++, assembly, Python,
  JavaScript, Java, Swift, Metal, GLSL, shell, headers, `.def` and maintained
  source definitions. Project-specific build scripts, CI/execution scripts and
  DSH integration are included.
- A small set of executable configuration files is counted as source:
  campaign, DSH runtime/profile and repository lifecycle configuration.
- Documentation, scientific knowledge, original and derived evidence, captured
  payloads, declarative regression inputs, generated outputs, third-party
  dependencies and removed historical implementations are excluded from the
  primary target and accounted separately in [§8](#8-documentation-and-evidence-budget).

The census uses `tooling.common.repo_snapshot` and `tooling.common.repo_audit`
at the pinned commit. The complete source-selection recipe remains in
[§10.1](#101-one-shot-verification-from-the-pr-checkout).

### 1.2 Exact current measurement

| Category | Files | Authored physical LOC | Notes |
| --- | ---: | ---: | --- |
| Maintained source including tests | 672 | **260,372** | Primary target denominator |
| — Scientific production (renderer semantics) | — | 15,336 | Region-adjusted view, [§5](#5-scientific-production-and-enabling-infrastructure) |
| — Enabling infrastructure | — | 148,654 | Region-adjusted view |
| — Tests | — | 96,382 | Maintained tests and native test hosts |
| Documentation | 431 | 43,851 | Not in primary target |
| Generated/evidence/captured data | 856 | 58,537,547 bytes | Not in primary target |
| **All tracked paths** | **1,959** | **304,223** including docs | 72,328,635 logical bytes |

Functional-domain totals and the growth-policy view differ where a file mixes
scientific and enabling responsibilities. Both reconcile to 260,372.

### 1.3 Version-controlled source ownership census

`docs/architecture-census.csv` assigns every counted source path exactly once:

| Column | Meaning |
| --- | --- |
| `path` | Repository-relative tracked source path |
| `node` | Primary functional budget node |
| `class` | `scientific`, `enabling` or `test` for the primary node |
| `loc` | Authored physical LOC at the pinned baseline |
| `regions` | Optional `leaf:loc;leaf:loc` split for mixed modules; empty for a single-leaf file |

The CSV has 672 data rows and sums to 260,372. It is measurement data, not
maintained source, and is excluded from the LOC target. The primary node is the
growth-policy and file-ownership assignment. For files that mix several leaves,
the CSV uses the largest region as primary and records the regional split in
`regions`; [§4.9](#49-mixed-module-source-region-allocations) explains the
estimates. The regional split redistributes only within the same parent; parent
totals are unchanged.

File-primary class totals from the CSV are:

- Scientific: 11,536.
- Enabling: 152,454.
- Tests: 96,382.

Region-adjusted class totals are:

- Scientific: 15,336.
- Enabling: 148,654.
- Tests: 96,382.

The 3,800-line difference is the scientific region of
`renderer/metal/eu4_gfx_frame_replay.mm`, whose primary node is the enabling
offline adapter A1e. `benchmark/eu4_gfx_shadow_worker.py` (130 lines) is the
enabling compiler/process/communication wrapper A1e. The native
`eu4_gfx_shadow_worker.mm` is predominantly operation dispatch, input
validation, resource-identity tracking, observation and response construction;
it delegates rendering to existing functions and is enabling C2a, not scientific
pipeline/state semantics. The region-adjusted view is authoritative for growth
policy; the file-primary view is authoritative for one-file-one-owner
accounting and new-file assignment.

### 1.4 Ownership rules

Each counted path has one primary functional owner. Shared implementations are
assigned once to the provider; consumers reference that ownership and are not
double-counted. Pure moves count as zero. A functional transfer between nodes
must not appear as an overall saving.

New files are assigned to the permanent capability they implement, not to the
directory that happens to contain them. If a file spans leaves, assign the
largest or dominant region as primary and record the regional split in the
census notes or a table in this document. Do not create a second row for the
same path.

The DSH plugin tests under `dsh/eu4-goal-plugin/tests/` (154 LOC) and
`dsh/eu4-tools-plugin/tests/` (119 LOC) are test responsibility, node G3, not
enabling E2. This corrects the earlier draft.

Ambiguous ownership resolutions:

| Capability | Owner | Distinction |
| --- | --- | --- |
| Oracle replay | D2c/D3b | Emulated/recorded function execution, not generic renderer replay |
| Generic renderer replay | C2 | Frame, operation and sequence execution |
| Replay checkpoints | C2c | Initial state and sequence continuity |
| Historical provisional checkpoints | C1b | Case/evidence handoff bundle, not replay state |
| Capture | B1 | Observation production |
| Evidence materialization | C1c | Input reconstruction from verified evidence |

## 2. R5 programme reconciliation

### 2.1 Actual R5 work packages

The original R5 programme included five work packages. R5c was later divided
into internal scientific/replay consolidation and public-interface/
qualification integration to permit parallel development.

| Work package | Implemented by | Status | Remaining scope |
| --- | --- | --- | --- |
| R5a Lean autonomous migration agent | #308 | Completed | No maintained LOC. The R5d fixture split removed duplicate supervisor campaigns; monitor the retained timeout test. |
| R5b Historical and legacy implementation retirement | #309 | Completed | No active implementation. Recovery remains at pinned revisions. |
| R5c1 Internal scientific/replay consolidation | #307, #308 partial | Partial | Canonical workload/case representation, shared replay execution and comparison consolidation remain. Proposed transfer to C1–C3. |
| R5c2 Public replay/qualification integration | #307 partial | Partial | #307 completed keyless qualification simplification and legacy signing removal. Public replay interface consolidation, qualification orchestration, case lifecycle, compatibility removal and post-R5a integration remain. Proposed transfer to C1–C4. |
| R5d Surviving scientific test simplification | #310 | Completed for test-module reuse | Protected replay build improvements were explicitly deferred; invocation-local Metal build reuse is completed separately, and broader build improvements remain outstanding; proposed transfer to F2b/C2. |
| R5e Knowledge base and repository infrastructure simplification | #307, #308, #309, #311 partial | Partial | Knowledge consolidation is partly this PR. Obsolete repository-management mechanisms and compatibility-layer removal remain. Proposed transfer to F2c/C1/E3 and documentation. |

**Do not re-propose completed work.** The keyless independent qualifier and the
retirement of signed qualification controls are completed parts of R5c2, not
completion of the whole R5c2 scope. The governed campaign/OpenCode lifecycle
removal, Phase C profiler retirement and R5d test-fixture reuse are also already
implemented and are not counted again.

### 2.2 Completed, partial, outstanding and superseded requirements

| Requirement | Status | Evidence or disposition |
| --- | --- | --- |
| Lean native DSH agent and public scientific tools | Completed | R5a #308 |
| Historical governed campaign and OpenCode lifecycle removal | Completed | R5a #308 |
| Closed Phase C profiler and rejected optimization experiment removal | Completed | R5b #309 |
| Keyless independent qualification and protected authority | Completed subset | #307; does not complete R5c2 |
| Legacy signed qualification control removal | Completed subset | #307; does not complete R5c2 |
| Public replay interface consolidation | Partial | `gfx_frame`, `gfx_independent_replay`, `m7_continuous`; C2 |
| Qualification orchestration and case lifecycle | Partial | `gfx_revision`, case/evidence owners; C1/C4 |
| R5c2 compatibility removal and post-R5a integration | Outstanding | Legacy readers and acceptance layers; C1/C4 |
| Surviving test module build/fixture reuse | Completed | R5d #310 |
| Canonical workload and case representation | Partial | Multiple case/manifest/graph paths remain; C1 |
| Shared replay execution infrastructure | Partial | `gfx_frame`, `gfx_independent_replay` and `m7_continuous` remain; C2 |
| Comparison consolidation | Partial | Frame, pixel, prefix and legacy comparison layers remain; C3 |
| Protected replay build improvements deferred from R5d | Partial | Invocation-local Metal build reuse completed in this PR (F2b/C2). Other protected replay build improvements remain outstanding. |
| Historical lifecycle and acceptance retirement | Partial | First-generation draw checker and effective-state campaign retired; remaining campaigns/acceptance wrappers remain; E3/C4c |
| Knowledge consolidation | Partial | This PR and #307/#309 consolidate canonical documents; ongoing |
| Obsolete repository-management mechanisms | Partial | Repository audit remains useful; campaign wrappers and compatibility readers remain; F2c |
| Compatibility-layer removal | Outstanding | Milestone schemas and legacy readers remain; C1/C2 |

The invocation-local protected Metal build reuse change adds 27 net production
lines (33 added, 6 removed) and 75 test lines. The 260,372 census above is the
architecture baseline at `e5089a3e35fd8b41f5bc304b27e5216c7462255a`; it uses the
R0 counting methodology but is not the original R0 baseline. The pinned
historical census is unchanged; this delta is recorded separately until the
next census refresh.

The draw-acceptance retirement deletes 3,209 census-counted source lines:
1,003 enabling lines for `automation/gfx_draw_accept.py`, 49 enabling lines for
the effective-state campaign driver and configuration, 1,815 duplicated frozen
native-host lines and 342 test lines for `tests/test_gfx_draw_accept.py` (G1d).
The net-zero `automation/candidate_snapshot.py` docstring correction adds and
removes one enabling line. Surviving-owner test changes are +130/−30 in
`tests/test_gfx_draw_packet.py` (G1c) and +77/−53 in
`tests/test_gfx_infra_frozen.py` (G3a), including the retired historical
requalification class. Added maintained source: 208 lines. Removed maintained
source: 3,293 lines. Net maintained source reduction: **3,085 lines**, with a
net test reduction of 218 lines. The campaign's 462 documentation and manifest
lines are retired separately and are not source census lines. The 29,500 target
and the pinned totals are unchanged.

The historical campaign and acceptance retirement removes the remaining five
campaign directories, the v2 draw-acceptance checker (replaced by
`automation/gfx_packet_validation.py`), the versioned contract registry and
runner, the provisional-checkpoint and launch-ledger machinery, Oracle
promotion, historical acceptance helpers and the three command aliases. It
adds the surviving packet validator (759 lines), presentation identity/extent
checks in `live_gfx._presentation_block`, `gfx_compare.contribution_metrics`
and replacement test cases. Measured three ways:

1. **Complete Git diff, including documentation:** 1,548 lines added, 10,766
   removed, 9,218 net removed.
2. **Maintained source tree relative to the actual PR base (`a9cac264`):**
   1,464 lines added, 10,480 removed, 9,016 net removed (all non-Markdown
   files, including campaign manifests).
3. **Cumulative contraction against the pinned census:** 8,713 net
   census-counted lines removed by this PR (3,315 production/enabling,
   4,207 campaign source and 1,191 test source), plus #313's 3,085 lines
   counted once, for **11,798 lines** since the pinned baseline.

Replacement test source is 542 lines against 1,733 removed, a net 1,191-line
test reduction. The additional replacement lines restore the field-range,
cross-resource, seven-validator and production-probe controls requested in
review; they remain within the achieved contraction. The remaining
campaigns were deleted rather than archived; recover them at `c6fb68c7` and
the completion/contract manifests at `b633b9ad`. The measurement runner
(`benchmark/autonomous_runner.py`) and the M6 orientation diagnostics remain
outstanding under their functional consolidation scopes. The pinned census and
the 29,500 target are unchanged.

### 2.3 Proposed scope transfer requiring operator review

The residual R5c and R5e requirements overlap the contraction owners C1, C2,
C3, C4, E3, F2 and G. Maintaining a separate R5 programme would create duplicate
owners and a second completion gate.

**Proposed:** transfer the residual R5c1/R5c2/R5e requirements and the deferred
R5d protected replay build improvements listed above into the contraction
packages, with the canonical owners in this budget (F2b/C2 for the build
improvements). Partial and
outstanding requirements would be superseded as separate R5 gate items. This is
a scope transfer requiring operator review. It is not an assertion that R5 is
complete. If the transfer is not approved, R5c1/R5c2 and R5e remain open, the remaining deferred
R5d build work remains outstanding, and the post-R5 estimate below remains a
planning estimate, not a completed milestone.

Credit already achieved R5 reductions in the measured baseline. Do not count
them again in the residual estimate.

### 2.4 Post-R5 residual estimate

This is an estimated value, not a measurement. It subtracts only the remaining
agreed R5c1/R5c2/R5e scope; completed work is already in the 260,372 baseline.

| Domain | Measured current | Estimated residual R5 saving | Estimated post-R5 | Range | Main uncertainty |
| --- | ---: | ---: | ---: | ---: | --- |
| A Renderer | 27,813 | 0 | 27,813 | exact | No residual R5 work; A6 retirement blocked by test consumers |
| B Capture/observation | 38,085 | 0 | 38,085 | exact | No residual R5 work |
| C Replay/validation | 42,567 | 4,800 | 37,767 | 34,600–38,100 | Case/replay/comparison consolidation estimates |
| D Reverse engineering | 31,853 | 419 | 31,434 | 31,000–31,900 | Oracle orchestration removal only |
| E Agent integration | 11,214 | 3,200 | 8,014 | 6,700–9,200 | Historical lifecycle/acceptance retirement minus transferred orchestration |
| F Profiling/infrastructure | 12,458 | 0 | 12,458 | 12,000–12,500 | Repo-management saving offset by transferred orchestration |
| G Tests | 96,382 | 800 | 95,582 | 94,500–96,400 | Acceptance/campaign test retirement |
| **Total** | **260,372** | **9,219** | **251,153** | **248,400–253,400** | Planning estimate |

The post-R5 estimate is **251,153** (central), with a plausible range of
248,400–253,400, derived directly from the residual saving range of
7,000–12,000. It is not a measured value and must not be reported as one.

The residual is a planning scenario built from concrete implementation
families, not a measured delta:

| Residual family | Expected deletions | Replacement additions | Net saving | Uncertainty |
| --- | ---: | ---: | ---: | --- |
| Case/workload representation (C1) | 1,500 | 200 | 1,300 | 1,000–1,800 |
| Shared replay (C2) | 2,200 | 400 | 1,800 | 1,300–2,500 |
| Comparison consolidation (C3) | 900 | 200 | 700 | 500–1,000 |
| Legacy acceptance/qualification (C4c) | 1,300 | 300 | 1,000 | 700–1,500 |
| Oracle orchestration (D4) | 419 | 0 | 419 | exact |
| Historical lifecycle/acceptance (E3) | 3,400 | 200 | 3,200 | 2,200–4,200 |
| Transferred orchestration to F1f attribution | 0 | 300 | −300 | −300 to −500 |
| Repository management (F2c) | 400 | 100 | 300 | 150–500 |
| Acceptance/campaign tests (G) | 1,000 | 200 | 800 | 500–1,200 |
| **Total** | **11,119** | **1,900** | **9,219** | **7,000–12,000** |

Transfers are shown explicitly rather than netted invisibly. Roughly 300 lines
of measurement orchestration move from historical campaign code into F1/F2: the
E3 row keeps only its in-domain 200 replacement lines and a 3,200 net saving,
while the transfer row adds 300 lines and a −300 net. The 300 lines are
provisionally charged to **F1f attribution** (F1f post-R5 2,166). F2c's 300-line
repository-management saving offsets them (F2c post-R5 1,529), so F's aggregate
post-R5 estimate stays at 12,458. The central repository total is unchanged;
only its destination-domain attribution moves. Reductions already delivered by
#307–#310 are in the measured baseline and are not counted again.

### 2.5 Reconciliation with the previous estimate

The previous planning estimate of ~266,000 post-R5 source LOC was not an
independently verified measurement. The measured current tree is 260,372; the
remaining-scope estimate is 251,153. The previous domain allocation materially
overstated retired profiler/campaign code and understated retained capture,
replay and test code.

| Domain | Previous post-R5 estimate | Measured current | Estimated residual post-R5 | Reason |
| --- | ---: | ---: | ---: | --- |
| A Renderer | 27.5 | 27.813 | 27.813 | Metal replay retained |
| B Capture | 29.0 | 38.085 | 38.085 | Authentic capture retained |
| C Replay/validation | 32.0 | 42.567 | 37.767 | Case/replay/comparison residual |
| D Reverse engineering | 31.5 | 31.853 | 31.434 | Oracle scope |
| E Agent integration | 17.0 | 11.214 | 8.014 | Campaign reduction partly complete; 300 transferred to F |
| F Profiling/infrastructure | 36.0 | 12.458 | 12.458 | Phase C/profiler retired; transferred orchestration offsets F2 saving |
| G Tests | 93.0 | 96.382 | 95.582 | Retained coverage |
| **Total** | **266.0** | **260.372** | **251.153** | Planning estimate |

## 3. Functional budget summary

### 3.1 Domain totals

Targets are thousands of authored physical source lines.

| Functional node | Measured current | Estimated post-R5 | Target | Saving (current−target) | Post-R5 saving (post−target) | Confidence |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **A Renderer** | 27.813 | 27.813 | 7.5 | 20.313 | 20.313 | Medium |
| A1 Metal draw and replay | 11.841 | 11.841 | 3.4 | 8.441 | 8.441 | Medium |
| A2 Resources and shaders | 4.772 | 4.772 | 1.2 | 3.572 | 3.572 | Medium–high |
| A3 Faithful OpenGL | 1.646 | 1.646 | 0.9 | 0.746 | 0.746 | Medium |
| A4 Engine semantics | 0.167 | 0.167 | 0.3 | −0.133 | −0.133 | Low–medium |
| A5 Native integration | 8.161 | 8.161 | 1.7 | 6.461 | 6.461 | Medium |
| A6 Historical prototypes | 1.226 | 1.226 | 0 | 1.226 | 1.226 | High |
| **B Capture/observation** | 38.085 | 38.085 | 3.5 | 34.585 | 34.585 | Low–medium |
| B1 Native capture/observation | 33.415 | 33.415 | 2.7 | 30.715 | 30.715 | Low–medium |
| B2 Session/launch/termination | 4.670 | 4.670 | 0.8 | 3.870 | 3.870 | Medium |
| **C Replay/validation** | 42.567 | 34.746 | 3.4 | 39.167 | 31.346 | Medium |
| C1 Evidence and cases | 12.944 | 10.604 | 0.9 | 12.044 | 9.704 | Medium |
| C2 Replay execution | 11.458 | 9.658 | 1.0 | 10.458 | 8.658 | Medium |
| C3 Differential diagnostics | 7.326 | 6.626 | 0.7 | 6.626 | 5.926 | Medium–high |
| C4 Independent qualification | 10.839 | 7.858 | 0.8 | 10.039 | 7.058 | Medium |
| **D Reverse engineering** | 31.853 | 31.434 | 3.5 | 28.353 | 27.934 | Medium |
| D1 Static reverse engineering | 12.962 | 12.962 | 1.3 | 11.662 | 11.662 | Medium |
| D2 Dynamic tracing/emulation | 8.251 | 8.251 | 0.8 | 7.451 | 7.451 | Medium |
| D3 Function oracle | 10.221 | 10.221 | 1.4 | 8.821 | 8.821 | Medium |
| D4 Oracle orchestration | 0.419 | 0 | 0 | 0.419 | 0 | High |
| **E Agent integration** | 11.214 | 4.843 | 1.5 | 9.714 | 3.343 | Medium |
| E1 Scientific tool interface | 2.738 | 2.738 | 0.6 | 2.138 | 2.138 | High |
| E2 Native DSH integration | 1.376 | 1.376 | 0.9 | 0.476 | 0.476 | Medium–high |
| E3 Historical campaign orchestration | 7.100 | 0.729 | 0 | 7.100 | 0.729 | Medium |
| **F Profiling/infrastructure** | 12.458 | 12.458 | 2.5 | 9.958 | 9.958 | Medium |
| F1 Profiling and attribution | 8.079 | 8.379 | 2.2 | 5.879 | 6.179 | Medium |
| F2 General repository tooling | 4.136 | 3.836 | 0.3 | 3.836 | 3.536 | Medium |
| F3 Historical optimization | 0.243 | 0.243 | 0 | 0.243 | 0.243 | High |
| **G Tests** | 96.382 | 94.347 | 7.6 | 88.782 | 86.747 | Low–medium |
| G1 Renderer/capture/replay tests | 60.927 | 60.516 | 3.8 | 57.127 | 56.716 | Low |
| G2 RE/function tests | 19.904 | 19.904 | 1.8 | 18.104 | 18.104 | Low–medium |
| G3 Agent/qualification tests | 9.017 | 7.393 | 0.9 | 8.117 | 6.493 | Medium |
| G4 Profiling/tooling tests | 6.534 | 6.534 | 1.1 | 5.434 | 5.434 | High |
| **Total** | 260.372 | 243.726 | 29.5 | 230.872 | 214.226 | Medium |

The proposed target split, before any approved reallocation, is **5,150
scientific production, 16,750 enabling infrastructure and 7,600 tests**. The
7,500 renderer-domain budget is not the scientific-production budget. The
current and post-R5 saving columns are distinct; the residual R5 saving is
9,219 and is reconciled in [§2.4](#24-post-r5-residual-estimate).

### 3.2 Growth-policy view

| Responsibility | Measured current | Estimated post-R5 | Target | Saving (current−target) | Post-R5 saving |
| --- | ---: | ---: | ---: | ---: | ---: |
| Scientific production | 15,336 | 15,336 | 5,150 | 10,186 | 10,186 |
| Enabling infrastructure | 148,654 | 140,235 | 16,750 | 131,904 | 123,485 |
| Tests | 96,382 | 95,582 | 7,600 | 88,782 | 87,982 |
| **Total** | **260,372** | **251,153** | **29,500** | **230,872** | **221,653** |

Scientific production is limited to reconstructed engine and renderer
semantics: A1a–A1d, A2a–A2d, A3a–A3c, A4 and, currently, the historical A6
prototypes. Offline adapters, observation/readback, ABI/live adaptation,
capture, replay, reverse-engineering tooling, qualification, agent integration,
profiling and repository tooling are enabling infrastructure even when they
live under `renderer/`.

### 3.3 Review thresholds and cumulative growth

These are proposed review defaults and do not weaken stricter approval rules.

| Net maintained source LOC increase | Required review |
| ---: | --- |
| Up to 100 | Ordinary review and concise LOC accounting |
| 101–300 | Explicit necessity and reuse justification |
| 301–500 | Detailed comparison of implementation alternatives |
| More than 500 | Prior operator approval and architectural justification |
| Increase of an approved target budget | Explicit operator approval |

Additional binding principles:

- Any net enabling-infrastructure growth requires explicit justification and
  review. Significant enabling growth, a substantial new maintained subsystem
  or an increase to an approved architectural budget requires prior operator
  approval. Overall repository savings do not excuse unjustified growth in an
  individual enabling subsystem.
- Enabling infrastructure should normally have nonpositive net LOC growth.
- An architectural change may require detailed justification regardless of LOC
  impact.
- New scientific code is not exempt from reuse and simplicity requirements.
- Tests grow with behavioral invariants, not implementation layers.
- Multiple small changes must not circumvent cumulative review. Compare against
  the last relevant approved baseline, not only the previous commit.
- Temporary parallel implementations require an explicit retirement condition.
- During contraction, current LOC will exceed target allocations. A change must
  not increase an approved target budget, materially worsen the contraction
  trajectory or add substantial permanent infrastructure without justification.
- Do not create a governance engine, exception database, approval token or
  elaborate CI enforcement mechanism. Use ordinary review and existing
  accounting.

## 4. Deep functional tree

Current LOC is measured at the pinned baseline or explicitly estimated for
mixed modules. Post-R5 is the residual estimate. Target allocations are design
targets. `Save = current − target`; negative values are planned growth.
Children reconcile to parents in [§4.8](#48-parent-child-reconciliation).

### 4.1 A Renderer

| Node | Responsibility | Current owner (representative) | Cur | Post | Target | Save | Main lever | Consequences / risks / preservation | Conf |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| A1a Draw encoding | Encode captured draws into Metal | `renderer/metal/*draw_encode*`, `generic_draw`, `simple_draw`, `sprite_draw` | 3,881 | 3,881 | 1,200 | 2,681 | One draw encoder over typed operations | Preserve exact draw and attachment behavior | High |
| A1b Pipeline/state | Pipeline, blend, depth/stencil, sampler, culling, viewport | `eu4_gfx_frame_replay.mm` pipeline regions | 2,164 | 2,164 | 700 | 1,464 | One state translation layer; drop duplicate shadow path | State-only divergences must remain detectable | Medium |
| A1c Passes/attachments | Render passes, target allocation, clear/copy | `eu4_gfx_frame_replay.mm` pass regions | 1,000 | 1,000 | 600 | 400 | One pass/attachment model | Preserve clear/copy/readback and target identity | Medium |
| A1d Sync/submission | Command buffers, completion waits, frame submission | `eu4_gfx_frame_replay.mm` sync regions | 800 | 800 | 400 | 400 | One submission/wait policy | Preserve ordering and completion semantics | Medium |
| A1e Offline adapter | Replay entry, manifest validation, session lifecycle, shadow-worker wrapper | `eu4_gfx_frame_replay.mm`, `*_cli`, `metal_replay.h`, enabling `shadow_worker.py` | 3,996 | 3,996 | 500 | 3,496 | Shared backend adapter; remove duplicate host path | Preserve case execution and failure semantics | Medium |
| A2a Buffers | Vertex/index/constant buffers | `eu4_gfx_buffers.mm` | 1,012 | 1,012 | 300 | 712 | Direct Metal buffers; one layout owner | Preserve strides, indices and constant layout | High |
| A2b Textures/samplers | Texture creation, compression, samplers | `eu4_gfx_texture.mm` | 1,533 | 1,533 | 300 | 1,233 | Direct Metal textures; one sampler state key | Preserve format, compression and sampler behavior | High |
| A2c Shader translation | GLSL/SPIR-V/MSL translation and compilation | `eu4_gfx_shader.mm`, `gfx_shader_translate.py` | 2,227 | 2,227 | 400 | 1,827 | One effective shader key/cache | Preserve shader identity and cache invalidation | Medium–high |
| A2d Resource lifecycle | Resource creation/destruction/cache policy | Inside A2a/A2b; no separate current owner | 0 | 0 | 200 | −200 | Explicit lifecycle owner if needed | Growth; avoid a second resource framework | Low |
| A3a GL state | Apply original GL state | `renderer/gl/eu4_gfx_draw_control.c` region | 400 | 400 | 250 | 150 | One GL state applier | Preserve qualified state scope | Medium |
| A3b GL resources | Bind original GL resources | `eu4_gfx_draw_control.c` region | 350 | 350 | 200 | 150 | Reuse capture resources | Preserve exact resource identity | Medium |
| A3c GL draw execution | Execute the qualified GL draw | `eu4_gfx_draw_control.c` region | 576 | 576 | 300 | 276 | One GL executor for offline/live | Preserve qualified offscreen draw | Medium–high |
| A3d GL readback | Observation/readback support | `eu4_gfx_draw_observer.c` | 320 | 320 | 150 | 170 | Reuse common attachment capture | Preserve exact bytes and missing-observation semantics | Medium |
| A4 Engine semantics | Reconstructed original functions | `renderer/engine/` | 167 | 167 | 300 | −133 | Extend the existing semantics owner | Growth; qualify per function | Low–medium |
| A5a ABI hooks | Entry registry, hooks, patches, draw routes | `renderer/integration/` hook/route files | 2,041 | 2,041 | 600 | 1,441 | One ABI seam and entry registry | Preserve entry identity and fail-closed patching | Medium |
| A5b Live adaptation | Adapt engine calls/state to backend operations | `eu4_gfx_init.mm`, `shadow_bridge` | 4,309 | 4,309 | 600 | 3,709 | One live adapter shared with offline | Preserve context, lifetime and shadow behavior | Medium |
| A5c Context/presentation | Boot, window, geometry, presentation | `eu4_metal_boot*`, `geometry_view`, init region | 1,811 | 1,811 | 500 | 1,311 | Reuse AppKit/Metal presentation | Preserve display restoration and launch safety | Medium |
| A6 Historical prototypes | Historical Metal/shader prototypes | `analysis/metal-stage-d/`, `analysis/gfx-shader/` | 1,226 | 1,226 | 0 | 1,226 | Archive after migrating test fixtures | Consumers: `test_metal_color_ref`, `test_metal_simple_ref`, `test_gfx_draw_indexed`; preserve findings | High |

### 4.2 B Capture and observation

| Node | Responsibility | Current owner (representative) | Cur | Post | Target | Save | Main lever | Consequences / risks / preservation | Conf |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| B1a Interception | Native hooks, detours, dylibs, gateways | `*_detour`, `*_gateway`, `gl_interpose`, `site_patch` | 3,762 | 3,762 | 500 | 3,262 | One interposition layer with configurable triggers | Preserve capture health and fail-closed behavior | Medium |
| B1b Function observation | Function/draw entry observation | `set_constant_buffer_capture`, `draw_capture`, `draw_indexed*`, `op_capture` | 4,055 | 4,055 | 400 | 3,655 | One function/draw observation contract | Preserve selected-draw and ABI observations | Medium |
| B1c Operation observation | Frame/operation/startup/continuous observation | `frame_trace.c`, `frame_observe`, `live_capture`, `startup_trace`, `m7_live` observation paths | 17,963 | 17,963 | 500 | 17,463 | One observation system with scopes/triggers/observables | Preserve frame, startup, selected-draw and continuous evidence | Low–medium |
| B1d Resource/shader capture | Capture buffers, textures, shaders, blobs | `observe_buffers`, `gfx_observation`, observation matrices | 2,126 | 2,126 | 400 | 1,726 | Shared resource capture and blob store | Preserve resource identity and payloads | Medium |
| B1e State capture | Sampler, viewport, scissor, render state | Inside `frame_trace` state regions | 1,200 | 1,200 | 200 | 1,000 | Typed state observations | Preserve state-only divergence detection | Medium |
| B1f Attachment capture | Targets, framebuffers, pixels, readback | `observe_framebuffer*`, `r0_readback`, `viewport`, display observation | 2,983 | 2,983 | 350 | 2,633 | One attachment/readback model | Preserve color/depth/stencil and drawable identity | Medium |
| B1g Serialization/health | Event streams, manifests, seals, capture health | `frame_seal`, `observe_registry`, trace header | 1,326 | 1,326 | 350 | 976 | Typed serialization and one health model | Preserve missing/unsupported observation semantics | Medium |
| B2a Launch/lease | Bounded launch, host/GPU lease, campaign guard | `gfx_launch`, `launch_lease`, `campaign_guard` | 879 | 879 | 300 | 579 | One launch/safety owner | Preserve host/GPU lease, deadline/cancellation, offline/live separation and process cleanup | High |
| B2b Session/lifecycle | Session start, wait, termination | `gfx_session`, `gfx_wait`, `fixture_manager` | 1,290 | 1,290 | 300 | 990 | One session/termination owner | Preserve cancellation and child cleanup | High |
| B2c Display/window | Virtual display, window placement and restoration | `gfx_display`, `metal_boot.py`, window/display helpers | 2,501 | 2,501 | 200 | 2,301 | Reuse AppKit/OS APIs | Preserve display restoration and error cleanup | Medium |

### 4.3 C Replay and validation

| Node | Responsibility | Current owner (representative) | Cur | Post | Target | Save | Main lever | Consequences / risks / preservation | Conf |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| C1a Case representation | Case manifests, scenario, graph, artifacts | `gfx_case`, `gfx_scenario`, `gfx_frame_graph`, `gfx_replay_case` | 4,553 | 3,760 | 400 | 4,153 | One canonical case/workload representation | Preserve case identity, portability and provenance | Medium |
| C1b Evidence discovery | Discovery, verification, policy | `case_locator`, `evidence_index`, `evidence_policy` | 4,366 | 3,419 | 300 | 4,066 | Reuse existing index/manifest owners | Preserve verified identity, bounds and refusal semantics | Medium |
| C1c Resource materialization | Materialize inputs, validate paths/budgets | `gfx_replay_case`, `gfx_frame_graph`, `gfx_gl_replay_input` | 4,025 | 3,425 | 200 | 3,825 | Materialize on demand from verified evidence | Preserve path safety, budgets and missing-resource reporting | Medium |
| C2a Function/operation replay | Function/operation execution and shadow-worker dispatch | `replay_primitive`, `gfx_sprite_replay`, `eu4_gfx_shadow_worker.mm`, shims | 2,826 | 2,526 | 400 | 2,426 | One typed operation/function replay contract | Preserve function evidence tiers | Medium |
| C2b Frame/sequence replay | Frame, sequence, continuous execution | `gfx_frame`, `gfx_independent_replay`, `m7_continuous` | 7,531 | 6,031 | 400 | 7,131 | One replay interface; consolidate three owners | Preserve checkpoints, ordering and first divergence | Medium |
| C2c Checkpoints | Initial state and sequence checkpoints | Inside C2b/C1c | 1,101 | 1,101 | 200 | 901 | One checkpoint contract | Preserve verified pre-state and sequence continuity | Medium |
| C3a Observation comparison | Compare typed observations | `gfx_compare`, `gfx_frame_compare`, `gfx_frame_pixels` | 2,568 | 2,268 | 300 | 2,268 | One typed comparison engine | Preserve exactness and tolerance separation | Medium–high |
| C3b First divergence | Localize earliest difference | `gfx_align`, `gfx_diagnostics` | 1,542 | 1,342 | 200 | 1,342 | One divergence engine | Preserve negative and state-only cases | Medium |
| C3c Diagnostic reporting | Reports, classification, CLI projections | `gfx_gl_control`, `op_diff`, `startup_diff` | 3,216 | 3,016 | 200 | 3,016 | Reuse one report projection | Preserve actionable diagnostics and missing evidence | Medium |
| C4a Reference selection | Protected mandatory reference selection | `gfx_prefix_check`, `gfx_qualification`, `verification_manifest` | 1,653 | 1,653 | 200 | 1,453 | One protected policy/selection owner | Preserve independence and mandatory coverage | High |
| C4b Trusted execution | Sandboxed independent execution | `qualification_sandbox`, `dual_run`, `correction_accept` | 4,412 | 4,412 | 300 | 4,112 | One trusted execution path | Preserve isolation and address-space limits | Medium–high |
| C4c Decision/receipt | Decision, receipt, publication, independent packet validation | `gfx_revision`, `gfx_packet_validation` | 4,774 | 1,793 | 300 | 4,474 | One qualifier; retire legacy acceptance after coverage migration | Preserve keyless receipt and historical verification | Medium |

### 4.4 D Reverse engineering

| Node | Responsibility | Current owner (representative) | Cur | Post | Target | Save | Main lever | Consequences / risks / preservation | Conf |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| D1a Ghidra extraction/queries | Ghidra headless, decompilation, research queries | `ghidra/`, `ghidra_query`, `re_query`, `research`, corpus | 7,896 | 7,896 | 500 | 7,396 | Thin adapter over existing Ghidra/index | Preserve pseudocode, instructions and pinned identity | Medium |
| D1b Symbols/addresses | Symbols, RVAs, Mach-O reads, index | `symbol_resolve`, `macho_rva`, `index_db`, `manifest` | 1,363 | 1,363 | 300 | 1,063 | Reuse existing mapper/index | Preserve address and image-base semantics | Medium–high |
| D1c Call graphs/xrefs | Callers, callees, xrefs, renderer extraction | `call_graph`, `callsite_audit`, `renderer_extract`, `metal_census` | 3,596 | 3,596 | 300 | 3,296 | Query existing corpus; retire census pipelines | Preserve caller/xref evidence and provenance | Medium |
| D1d ABI/structures | ABI and structural analysis | `mesh_record_layout` | 107 | 107 | 200 | −93 | One ABI/offset description owner | Growth; preserve inferred-vs-established distinction | Low |
| D2a Original observation | Native trace and original execution observation | `reconstruction_trace/harness`, `tr3` | 4,200 | 4,200 | 300 | 3,900 | One observation contract; reuse LLDB/QBDI | Preserve actual-execution tier | Medium |
| D2b Memory/register | Memory/register observation, shadow worker | `qbdi`, `oracle/shadow` | 2,173 | 2,173 | 200 | 1,973 | Reuse QBDI/native interception | Preserve register/memory evidence | Medium |
| D2c Emulated execution | P-code/emulated original execution | `pcode`, `fixture`, `schema`, `oracle/replay` | 1,878 | 1,878 | 300 | 1,578 | Reuse Ghidra P-code | Preserve emulated tier distinction | Medium |
| D3a Input preparation | Function fixtures and input descriptors | `oracle/function`, `recorder/materialize`, analysis reconstruction | 2,455 | 2,455 | 300 | 2,155 | One function fixture contract | Preserve declared inputs/effects | Medium |
| D3b Original/candidate execution | Recorder, drivers, replay, certification record | `oracle/recorder`, `function/replay`, `build_record` | 4,289 | 4,289 | 500 | 3,789 | One recorder/replay owner | Preserve byte-level execution and tiers | Medium |
| D3c Observation comparison | Oracle comparison and certification | `certify`, `reconstruction_diff` | 2,884 | 2,884 | 300 | 2,584 | Reuse typed comparison | Preserve exact before/after and negative controls | Medium |
| D3d Qualification integration | Oracle qualification integration | `certify/__init__`, `recorder/schema`, `policy_reference` | 593 | 593 | 300 | 293 | Share C4 policy/receipt | Preserve protected scope and promotion | Medium |
| D4 Oracle orchestration | Retired historical oracle promotion | Removed in this PR; recover at `c6fb68c7` | 419 | 0 | 0 | 419 | Retired; promotion provenance remains in Git | Preserve promotion provenance | High |

### 4.5 E Agent integration

| Node | Responsibility | Current owner (representative) | Cur | Post | Target | Save | Main lever | Consequences / risks / preservation | Conf |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| E1a RE/knowledge tools | Function, evidence and research tools | `agent_tools` regions; `call_chain` | 593 | 593 | 150 | 443 | One catalog over existing owners | Preserve tool envelopes and provenance | High |
| E1b Capture/replay tools | Capture, replay, diagnosis tools | `agent_tools` regions; `next_blocker` | 1,400 | 1,400 | 150 | 1,250 | Delegate to canonical capture/replay | Preserve supported CLI/DSH consumers | High |
| E1c Comparison/qualification tools | Compare, inspect, qualify | `agent_tools` regions; `next_blocker` | 607 | 607 | 150 | 457 | Delegate to C3/C4 | Preserve qualification boundary | High |
| E1d Profiling tools | Profiling tool surface | `agent_tools` region | 138 | 138 | 150 | −12 | Thin profiling facade | Growth; preserve measurement access | Medium |
| E2a Workspace preparation | DSH workspace/profile | DSH profile, provision | 132 | 132 | 200 | −68 | Keep thin launcher | Preserve workspace binding | Medium–high |
| E2b Tool registration | DSH tools plugin | tool/goal plugin code | 264 | 264 | 300 | −36 | Keep catalog adapter | Preserve tool registration contract | Medium–high |
| E2c Bounded execution | Bounded launch and scripts | DSH scripts, profile | 310 | 310 | 200 | 110 | Reuse DSH lifecycle | Preserve deadline/cancellation | Medium |
| E2d Git checkpoint/recovery | Candidate snapshot and receipts | `candidate_snapshot`, `dsh_receipts` | 670 | 670 | 200 | 470 | Reuse Git/DSH checkpoint | Preserve recovery and immutability | Medium |
| E3a Campaign drivers | Historical autonomous runner | `autonomous_runner` | 1,029 | 729 | 0 | 1,029 | Move measurement orchestration to F1/F2; archive campaign paths | Preserve findings, measurement behavior and recovery | Medium |
| E3b Historical acceptance | Campaign acceptance wrappers | Retired; recover at `c6fb68c7` | 2,441 | 0 | 0 | 2,441 | Archive after case migration | Preserve case identities and negatives | Medium |
| E3c Frozen duplicate hosts | Frozen campaign capture hosts | Retired; maintained fixtures are in `tests/` | 3,630 | 0 | 0 | 3,630 | Archive; use canonical capture | Preserve reproduction and evidence | Medium |

### 4.6 F Profiling and infrastructure

| Node | Responsibility | Current owner (representative) | Cur | Post | Target | Save | Main lever | Consequences / risks / preservation | Conf |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| F1a Workload definition | Reproducible workload definition | No separate current owner | 0 | 0 | 200 | −200 | Declarative workload/case data | Growth; avoid a second workload system | Low |
| F1b Frame timing | Frame counter/FPS | `eu4_frame_counter`, `stream_bench` | 560 | 560 | 300 | 260 | One frame-timing owner | Preserve distributions and conditions | Medium–high |
| F1c CPU/thread | libproc/mach CPU and reconcile | `thread_cpu_*`, `cpu_reconcile`, `cpu_delta` | 1,253 | 1,253 | 400 | 853 | Reuse OS APIs and one reconciliation | Preserve CPU accounting and failure semantics | Medium |
| F1d GPU | GPU execution timing | `eu4_gfx_perf` | 450 | 450 | 300 | 150 | Metal completion timing; Instruments | Preserve GPU timing limits | Medium |
| F1e Power | powermetrics power | `r0_*`, powermetrics helpers | 2,827 | 2,827 | 200 | 2,627 | Reuse powermetrics; preserve protocol as data | Preserve power identity and startup ownership | Medium |
| F1f Attribution | Engine/renderer attribution analysis | `analysis/tools`, cache profile | 1,866 | 2,166 | 500 | 1,366 | One attribution report | Preserve measured attribution and negative findings | Low–medium |
| F1g Statistics/reporting | Benchmark CLI and statistics | `eu4_benchmark` | 1,123 | 1,123 | 300 | 823 | Reuse NumPy/statistics; one report owner | Preserve measurement identity | Medium |
| F2a Test runner/profiles | Offline gate, profiles, runner | `test_runner`, `test_profiles` | 1,337 | 1,337 | 150 | 1,187 | Reuse unittest; keep mandatory gate | Preserve coverage floor and logs | Medium |
| F2b Native build support | Build/dependency closure | `native_build`, `replay_host_dependencies`, `python_runtime`, `state` | 970 | 970 | 100 | 870 | Reuse compiler/Git; one closure | Preserve build reuse and failure distinction | Medium |
| F2c Repository audit/CI | Repo audit, link/path guards, CI | `tooling/common`, CI, hooks | 1,829 | 1,529 | 50 | 1,779 | Keep only project-specific guards | Preserve link/inventory/evidence checks | Medium |
| F3 Historical optimization | Historical efficiency trials | `analysis/.../trials.py` | 243 | 243 | 0 | 243 | Archive findings | Preserve negative results | High |

### 4.7 G Tests

G1–G3 are behavioral invariants, not test infrastructure. G4b and F2a are test
infrastructure. Test reduction follows functionality consolidation.

| Node | Responsibility | Current owner (representative) | Cur | Post | Target | Save | Main lever | Consequences / risks / preservation | Conf |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| G1a OpenGL backend contracts | GL state/resource/draw/readback invariants | `test_gfx_gl*`, `test_gl_reference`, GL hosts | 2,286 | 2,286 | 500 | 1,786 | Consolidate GL hosts; parameterize cases | Preserve qualified offscreen draw and refusal cases | Medium |
| G1b Metal backend contracts | Metal state/resources/draw/init/presentation invariants | `test_gfx_metal*`, `test_metal*`, `gfx_*_host`, `metal_boot_host` | 14,227 | 14,227 | 900 | 13,327 | Consolidate native hosts; retain state/ABI/lifetime | Preserve scoped M4/M5/M6 behavior | Low–medium |
| G1c Capture/observation contracts | Capture health, observables, serialization | `test_gfx_capture*`, observe/frame/startup/UV2 tests, packet validation | 25,597 | 25,947 | 500 | 25,097 | Parameterize observables; delete wrapper tests | Preserve missing/unsupported observations and health | Low |
| G1d Replay/comparison contracts | Replay, sequence, comparison, divergence cases | `test_gfx_replay*`, `test_gfx_frame*`, `test_gfx_compare*`, sequence supervisor tests | 17,923 | 17,595 | 900 | 17,023 | Share cases and builds; one comparison contract | Preserve exact/negative/state-only cases | Low–medium |
| G1e Authentic regression cases | M4/M5 and authentic retained cases | event-prefix region | 894 | 461 | 1,000 | −106 | Keep case identities; consolidate per invariant | Preserve authentic evidence and case scope | Medium |
| G2a Engine semantic contracts | Reconstructed function/renderer contracts | `test_reconstruction_faithful`, semantic dossiers | 856 | 856 | 400 | 456 | Consolidate semantic contracts | Preserve ABI and byte-level claims | Medium |
| G2b Function oracle/ABI contracts | Oracle, recorder, ABI, RE tests | `test_oracle*`, `test_re*`, `test_ghidra*`, `test_trace*` | 19,048 | 19,048 | 1,400 | 17,648 | Parameterize corpus rows; share native harnesses | Preserve tiers, diversity and negative rows | Low–medium |
| G3a Qualification invariants | Policy, independence, receipts, sandbox, trusted-prefix validation | `test_correction_accept`, prefix region | 3,052 | 2,101 | 500 | 2,552 | One qualification contract | Preserve independence and fail-closed behavior | Medium |
| G3b Agent integration | DSH, tools, campaign/workflow tests | DSH plugin tests, `test_agent_tools` | 5,965 | 5,292 | 400 | 5,565 | Retire campaign tests; one tool contract | Preserve cancellation and trust boundaries | Medium |
| G4a Profiling contracts | CPU/power/frame measurement tests | `test_r0*`, `test_cpu*`, `test_thread_cpu*` | 3,464 | 3,464 | 700 | 2,764 | Test measurement mechanics | Preserve unavailable-counter and reconcile failures | High |
| G4b General tooling tests | Runner, profiles, repo guards, build | `test_test_runner`, `test_repo_inventory`, `test_test_profiles`, runtime and doc guards | 3,070 | 3,070 | 400 | 2,670 | Reuse standard runner; keep guards | Preserve mandatory gate and build failures | High |

### 4.8 Parent-child reconciliation

| Parent | Children | Sum | Status |
| --- | --- | ---: | --- |
| A 27,813 | 11,841 + 4,772 + 1,646 + 167 + 8,161 + 1,226 | 27,813 | Reconciles |
| B 38,085 | 33,415 + 4,670 | 38,085 | Reconciles |
| C 42,567 | 12,944 + 11,458 + 7,326 + 10,839 | 42,567 | Reconciles |
| D 31,853 | 12,962 + 8,251 + 10,221 + 419 | 31,853 | Reconciles |
| E 11,214 | 2,738 + 1,376 + 7,100 | 11,214 | Reconciles |
| F 12,458 | 8,079 + 4,136 + 243 | 12,458 | Reconciles |
| G 96,382 | 60,927 + 19,904 + 9,017 + 6,534 | 96,382 | Reconciles |
| **Production** | A–F | 163,990 | Reconciles with tests |
| **Total** | production + tests | 260,372 | Matches census |

Target reconciliation:

| Parent | Children | Sum |
| --- | --- | ---: |
| A 7,500 | 3,400 + 1,200 + 900 + 300 + 1,700 + 0 | 7,500 |
| B 3,500 | 2,700 + 800 | 3,500 |
| C 3,400 | 900 + 1,000 + 700 + 800 | 3,400 |
| D 3,500 | 1,300 + 800 + 1,400 + 0 | 3,500 |
| E 1,500 | 600 + 900 + 0 | 1,500 |
| F 2,500 | 2,200 + 300 + 0 | 2,500 |
| G 7,600 | 3,800 + 1,800 + 900 + 1,100 | 7,600 |
| **Total** | | **29,500** |

### 4.9 Mixed-module source-region allocations

These allocations are planning estimates. They redistribute only within the
same parent. The CSV uses the largest region as the file's primary node.

`renderer/metal/eu4_gfx_frame_replay.mm` (7,115):

| Region | Leaf | LOC |
| --- | --- | ---: |
| Pipeline, blend, depth/stencil, sampler, viewport, scissor, shader/resource binding | A1b | 2,000 |
| Target allocation, passes, clear/copy | A1c | 1,000 |
| Command buffer, completion wait, submission | A1d | 800 |
| Replay entry, validation, session lifecycle, offline adapter | A1e | 3,315 |
| **Total** | | **7,115** |

`benchmark/eu4_gfx_frame_trace.c` (10,048):

| Function group | Leaf | LOC |
| --- | --- | ---: |
| Interposition, entry/exit, frame lifecycle, caller tracking, environment | B1a | 1,200 |
| Selected draw/submission, draw state, attributes, uniforms | B1b | 1,200 |
| Prefix/clear, operation flow, continuous frame/sequence, UV2 probe | B1c | 2,500 |
| Texture/shader/blob capture and caches | B1d | 1,800 |
| Sampler, viewport, scissor, render-state capture | B1e | 1,200 |
| Target, pixels, seed, reference, checkpoints, readback | B1f | 1,300 |
| Event/JSON, manifests, seal, health, campaign output | B1g | 848 |
| **Total** | | **10,048** |

`renderer/integration/eu4_gfx_init.mm` (3,735): A5a 600, A5b 2,500, A5c 635.

`automation/gfx_replay_case.py` (2,819): C1a 1,200, C1b 500, C1c 1,119.
`automation/gfx_frame_graph.py` (2,455): C1a 500, C1b 500, C1c 1,455.
`automation/gfx_frame.py` (4,317): C2a 500, C2b 3,300, C2c 517.
`automation/gfx_independent_replay.py` (4,084): C2a 500, C2b 3,000, C2c 584.
`automation/agent_tools.py` (1,738): E1a 500, E1b 700, E1c 400, E1d 138.
`automation/next_blocker.py` (907): E1b 700, E1c 207.
`renderer/gl/eu4_gfx_draw_control.c` (1,326): A3a 400, A3b 350, A3c 576.

Unattributed current LOC: **0**. Every source path is in the CSV.

## 5. Scientific production and enabling infrastructure

Functional domain ownership and growth-policy responsibility are separate
dimensions.

Scientific production is limited to reconstructed engine and renderer
semantics:

- A1a–A1d: draw encoding, pipeline/state, passes/attachments, synchronization
  and submission.
- A2a–A2d: buffer, texture, shader and resource lifecycle semantics.
- A3a–A3c: faithful OpenGL state, resources and draw execution.
- A4: reconstructed engine functions.
- A6: historical renderer prototypes, currently retained.

Enabling infrastructure includes A1e offline adapter, A3d observation/readback,
A5 ABI/live adaptation/presentation, all capture, replay, reverse-engineering
tooling, qualification, agent integration, profiling and repository tooling.
This prevents renderer-directory placement from bypassing the enabling-growth
policy.

| Responsibility | Current | Post-R5 | Target |
| --- | ---: | ---: | ---: |
| Scientific production | 15,336 | 15,336 | 5,150 |
| Enabling infrastructure | 148,654 | 140,235 | 16,750 |
| Tests | 96,382 | 95,582 | 7,600 |
| **Total** | **260,372** | **251,153** | **29,500** |

Ambiguous ownership assumptions:

- `eu4_gfx_frame_replay.mm` is primarily the enabling offline adapter; its
  pipeline/pass/sync regions are scientific.
- `benchmark/eu4_gfx_shadow_worker.mm` is predominantly operation dispatch,
  input validation, resource-identity tracking, observation/response
  construction and adaptation to existing renderer functions. It delegates
  actual rendering to `eu4_gfx_init`, buffer, offscreen and clear functions and
  is enabling C2a. `benchmark/eu4_gfx_shadow_worker.py` is a 130-line
  compiler/process/communication wrapper and is enabling A1e.
- A2c is scientific because it implements renderer-semantic shader evaluation
  and GLSL→MSL translation. `eu4_gfx_shader_translate.py` is that semantic
  translation path, not a generic build system. Its generic compiler-invocation,
  cache and process plumbing is supporting code inside the owner; a future
  generic build-time translator that does not define renderer semantics would be
  enabling, not scientific. This dominant classification is recorded explicitly
  rather than moving the whole file to enabling.
- A6 is currently classified scientific as a historical prototype family; its
  target is zero and it must not be used to justify scientific-growth claims.
- Test hosts are tests even where they compile scientific code.

## 6. Dispositions and historical dependencies

### 6.1 Disposition categories

| Disposition | Meaning |
| --- | --- |
| Retain | Necessary maintained functionality |
| Simplify | Same capability through a more compact implementation |
| Consolidate | Merge overlapping capabilities into a common owner |
| Generalize | Extend an existing owner to support additional cases |
| Replace | Use a simpler implementation or established external tool |
| Convert to data | Represent historical behavior through cases or declarative inputs |
| Archive | Preserve historical reproduction without active maintenance |
| Remove | No remaining useful capability or reproduction requirement |

Zero target LOC means no separate maintained implementation survives. The
capability moves to a canonical owner or remains recoverable with evidence and
findings.

### 6.2 Major implementation dispositions

| Current implementation | Disposition | Owner | Action and retirement condition |
| --- | --- | --- | --- |
| `renderer/metal/eu4_gfx_frame_replay.mm` | Simplify/Consolidate | A1 | Keep one Metal execution path; split only independently testable state/attachment/sync responsibilities |
| `renderer/metal/eu4_gfx_generic_draw.mm` | Consolidate | A1 | Merge into common draw encoder |
| `renderer/integration/eu4_gfx_init.mm` | Consolidate | A5 | One ABI seam; retire duplicate init/route layers after live/offline sharing |
| `benchmark/eu4_gfx_frame_trace.c` | Consolidate | B1 | Fold into common observation system; convert historical branches to functional capabilities |
| `automation/gfx_independent_replay.py` | Consolidate | C2 | Merge with replay owner; independent comparison authority stays C4 |
| `automation/gfx_frame.py` | Consolidate | C2 | Keep build/translate/replay primitives; remove duplicate case/report projections |
| `automation/gfx_replay_case.py` | Simplify | C1 | Reuse case/manifest owner; remove duplicate path/hash/budget checks |
| `automation/gfx_frame_graph.py` | Consolidate | C1 | Keep graph verification; merge materialization into case owner |
| `automation/agent_tools.py` | Simplify | E1 | One catalog; move descriptions/dispatch to functional owners where practical |
| `automation/campaign_guard.py` | Consolidate | B2 | Active launch/campaign safety consumed by live entry points; merge into B2a after live safety unification |
| `automation/gfx_display.py` | Retain/Simplify | B2c | Virtual-display/window isolation and restoration; reuse AppKit/OS APIs; preserve cleanup |
| `automation/launch_ledger.py` | Retired | C1b | Removed; finite-positive timeout validation now lives in `automation/live_gfx.py`. Recover the workflow ledger and receipt selection at `b633b9ad` |
| `benchmark/eu4_gfx_shadow_worker.py` | Retain enabling wrapper | A1e | Compiler/process/communication wrapper |
| `benchmark/eu4_gfx_shadow_worker.mm` | Simplify | C2a | Operation dispatch, validation, resource tracking and observation; delegates rendering to existing renderer functions |
| `automation/autonomous_runner.py` | Simplify/Archive | E3 → F1/F2 | Move measurement orchestration used by profiling to F1/F2; retire campaign-specific paths after migration |
| `automation/gfx_draw_accept.py` | Retired | C4c | Retired from maintained main. Recover the corrected original verification environment at `8f154e4a`. The effective-state campaign and its duplicated native fixture pair were retired with it. |
| `automation/gfx_draw_accept_v2.py` | Retired; replaced | C4 | `automation/gfx_packet_validation.py` retains the scientific validation (validated/provisional/missing/invalid, original-byte binding, static spans) without campaign orchestration |
| `automation/gfx_dual_run.py` | Consolidate | C2/C4 | Retain alignment/dump primitives; remove campaign coordinator role |
| `automation/acceptance.py`, `gfx_contract_accept.py`, `gfx_contract_runner.py`, `gfx_infra_accept.py` | Removed | C4 | Retired; no replacement acceptance layer |
| `benchmark/r0_*.py`, `benchmark/eu4_r0_*.c/.h` | Generalize/Simplify | F1/B1 | Preserve measurement protocol as data/constants; rename to functional roles |
| `automation/m7_continuous.py` | Rename/Consolidate | C2 | Express as sequence replay; historical case IDs remain data |
| `automation/m6_live_capture.py`, `m6_live_accept.py` | Consolidate | B1/C4 | Fold into capture/session and qualification |
| `automation/m5_replay.py`, `m6_compare.py`, `m6_frame.py` | Removed | C2 | Retired; use `gfx_sprite_replay`, `gfx_frame_pixels` and `gfx_frame` |
| `analysis/metal-stage-d/`, `analysis/gfx-shader/` | Archive | A6 | Migrate `test_metal_color_ref`, `test_metal_simple_ref`, `test_gfx_draw_indexed`; preserve findings |
| `analysis/harness-remediation/evidence/efficiency/trials.py` | Archive | F3 | Preserve negative efficiency findings |
| `tooling/common/repo_*`, doc/link/tracked-path guards | Retain | F2 | Keep repository audit and CI guards; no new governance engine |

Verified recovery pins:

- `automation/dsh_bridge.py` is present at `3db24b6d` and removed by #308.
- `benchmark/eu4_frame_model.py` is present at `1a016ea1` and removed by #309.
- `oracle/slice/` and `oracle/function_agent/` are present at `10afc9ab`
  and were retired before R5.
- `campaigns/eu4-*` and `analysis/metal-stage-d/` still have test, doc or
  operator consumers; they are not "no runtime consumers" claims.

### 6.3 Milestone-driven implementation inventory

Categories:

1. Harmless historical comments.
2. Legitimate immutable case/evidence identities.
3. Required legacy readers.
4. New production of historical runtime records.
5. Historical execution dependencies.
6. Duplicated implementation pipelines.

| Location | Category | Evidence and intended owner | Migration/retirement condition |
| --- | --- | --- | --- |
| `renderer/metal/eu4_gfx_frame_replay.mm` M5 comment | 1 | Comment only; A1 | May remain as provenance |
| `renderer/gl/eu4_gfx_draw_control.c` M7 comment | 1 | Comment only; A3 | May remain |
| `benchmark/eu4_gfx_frame_trace.h` `automation.m6_frame` comment | 0 | Comment only; B1 | Updated to `automation.gfx_frame` in this PR |
| Historical seals and `m7-live-frame-*`/`m7-continuous-frame-*` case IDs | 2/4 | Stored case IDs are legitimate; newly generated IDs are historical naming in new records | Convert new IDs to functional case identities; retain old IDs as data |
| `automation/gfx_prefix_check.py` accepts `m7-trusted-evidence/v1` | 3 | Legacy reader; C4 | Keep until retained cases migrate; document compatibility |
| `automation/case_locator.py` accepts `m7-trusted-evidence/v1` | 3 | Legacy reader; C1 | Keep until locator records migrate |
| `automation/gfx_independent_replay.py` accepts `m7-state-equivalence/v1`, `m7-shadow-shader-receipt/v1` | 3 | Legacy readers; C2/C3 | Keep compatibility; stop producing new variants |
| `automation/gfx_frame.py` produces/consumes `m7-shadow-coordinator/v1`; produces `m6-frame-capture/v1`, `m6-frame-inspection/v1` | 4/5 | New historical runtime records and execution dependency; C1/C2 | Replace with functional capture/diagnosis schemas; migrate readers |
| `automation/m7_continuous.py` schemas `m7-continuous-campaign/v1`, `m7-continuous-output/v1`, marker `.m7-continuous-output.json`, `m7-shadow-shader-receipt/v1`, `m7-sequence-checkpoints/v1` | 4/5 | Sequence replay owner C2 | Rename schemas/marker; retain readers for retained cases |
| `automation/gfx_replay_case.py` produces `m7-shadow-shader-receipt/v1` | 4 | Case/packaging C1 | Replace with functional shader receipt schema |
| `automation/gfx_independent_replay.py` produces `m7-qualification-contract/v1` | 4 | Replay/qualification C2/C4 | Replace with functional contract; migrate cases |
| `renderer/integration/eu4_gfx_shadow_bridge.mm` produces `m7-shadow-report/v1`, `m7-shadow-shader-receipt/v1` | 4 | Metal integration A1/A5 | Replace with functional shadow report schema |
| `automation/gfx_revision.py` imports `campaign_guard` and `require_active_from_env` | 5 | Qualification C4 | Remove campaign dependency after live launch safety unification |
| `automation/agent_tools.py` M7 help/reasons and sequence dispatch | 5 | Tool interface E1 | Rename to frame/sequence/diagnosis by function |
| `automation/gfx_frame.py` vs `gfx_independent_replay.py` vs `m7_continuous.py` | 6 | Duplicated replay pipelines; C2 | Consolidate under one replay owner |
| `automation/gfx_draw_accept_v2.py` vs contract/infra acceptance | 0 | Duplicated acceptance pipelines; C4 | v1, v2 and the contract/infra acceptance layers are retired; one independent packet validator remains |
| `campaigns/eu4-l32b-complete/frozen/gfx_startup_trace_host.c` duplicates `tests/gfx_startup_trace_host.c` | 6 | Duplicate historical host; B1/E3 | `tests/` is the maintained fixture; the completion campaign copy is the remaining historical duplicate |
| `tests/test_m4_accept.py`, `test_m5_accept.py`, `test_m6_*`, `test_m7_*`, `test_r0_*` | 2/6 | Case identities legitimate; module names historical | Consolidate tests by functional contract; keep case IDs |

Required compatibility readers may remain only with a documented consumer and
retirement condition. New maintained runtime functionality must not produce
new milestone-specific runtime schemas, receipt formats, output-directory
conventions, environment variables or internal dispatch identifiers.

## 7. Scientific preservation and qualification invariants

LOC contraction may not sacrifice:

- Original EU4 reverse-engineering capability and executable/evidence identity.
- Ghidra pseudocode and static analysis access.
- Dynamic function observations, ABI and byte-level qualification.
- Authentic selected-draw capture and full-frame/continuous observation.
- Offline OpenGL and Metal replay, and future live OpenGL/Metal execution.
- Differential state and attachment comparison, first-divergence localization.
- Independent qualification and meaningful profiling/attribution.
- Autonomous reconstruction, Git recovery and scientific knowledge.

Bounded live capture uses explicit operator authorization, a fresh output
destination, the host/GPU lease, a deadline and cancellation, and terminates
only owned processes. Offline qualification cannot launch original EU4. These
practical constraints are part of the scientific contract, not a new
authorization layer.

Qualification validity constraints are canonical in
[architecture §5.7](architecture.md#57-independent-qualification) and include:
independent command/environment verification, original/derived/restricted
evidence separation, shared-address-space limits, historical receipt
verification without rebuilding, current applicability checks, aggregate
verification, offline-vs-live distinction, negative controls and explicit
cross-environment applicability.

Test reduction follows functionality consolidation. Do not delete meaningful
independent behavioral invariants merely because the suite exceeds allocation.
Prefer shared parameterized tests and declarative cases. Preserve negative tests
for missing observations, altered inputs, state-only divergences and
false-success mechanisms. Current availability and historical reproducibility
are distinct; archiving is insufficient if the capability is needed.

## 8. Documentation and evidence budget

| Category | Current | Policy |
| --- | ---: | --- |
| Maintained source | 260,372 LOC | Primary 29,500 target |
| Source ownership census | 672 rows / 673 lines | Measurement data; not source LOC |
| Documentation | 43,851 lines / 431 files | Not subject to source target; consolidate duplicates |
| Scientific knowledge/evidence | 58,537,547 bytes / 856 paths | Preserve identity and provenance |
| Declarative regression inputs/captures | Included in evidence/data | Preserve required cases |
| Third-party dependencies | 0 separately vendored paths detected at R0 | No relocation of custom code |
| Generated outputs | Included in evidence/data | Regenerate; do not hand-edit |

Moving active code to an archive directory is not a reduction. Code remains
maintained if current runtime or normal validation depends on it. An external
dependency is not a legitimate reduction if it merely relocates custom project
implementation elsewhere.

## 9. Largest contraction work packages

These are future work packages, not implementation PRs.

| Package | Nodes | Current → target | Saving | Main risk / prerequisite |
| --- | --- | ---: | ---: | --- |
| Consolidate the maintained test suite | G1–G4 | 96,382 → 7,600 | 88,782 | Unique negatives and authentic cases; depends on A–F |
| Unify capture and observation | B1 | 33,415 → 2,700 | 30,715 | Rare observables and capture health |
| One evidence/case representation | C1 | 12,944 → 900 | 12,044 | Case portability and provenance |
| Thin static-RE adapter | D1 | 12,962 → 1,300 | 11,662 | Unique historical exports |
| One independent qualifier | C4 | 10,839 → 800 | 10,039 | Independence and mandatory coverage |
| One Metal execution backend | A1 | 11,841 → 3,400 | 8,441 | Scoped M4/M5/M6 behavior |
| One replay interface | C2 | 11,458 → 1,000 | 10,458 | Sequence and checkpoint semantics |
| One function oracle | D3 | 10,221 → 1,400 | 8,821 | Byte-level corpus and tiers |
| Profiling and general repository tooling consolidation | F1+F2 | 12,215 → 2,500 | 9,715 | Attribution, power and offline gate |
| Retire campaign orchestration | E3 | 7,100 → 0 | 7,100 | Evidence reproduction; R6/R7 |
| Dynamic tracing consolidation | D2 | 8,251 → 800 | 7,451 | Evidence-tier separation |
| One typed comparison engine | C3 | 7,326 → 700 | 6,626 | Exactness and missing observations |
| One native ABI seam | A5 | 8,161 → 1,700 | 6,461 | Game stability and entry identity |
| Resources/shader consolidation | A2 | 4,772 → 1,200 | 3,572 | Shader identity and cache |
| Session/launch consolidation | B2 | 4,670 → 800 | 3,870 | Lease and termination safety |
| One scientific tool catalog | E1 | 2,738 → 600 | 2,138 | CLI/DSH compatibility |
| Archive historical renderer prototypes | A6 | 1,226 → 0 | 1,226 | Migrate test fixtures; preserve findings |
| Faithful GL offline/live sharing | A3 | 1,646 → 900 | 746 | Qualified offscreen scope |
| Remove oracle orchestration | D4 | 419 → 0 | 419 | Promotion provenance |
| Remove historical optimization trials | F3 | 243 → 0 | 243 | Negative findings |

The profiling package is **F1+F2**, not F1 alone. F1 is 8,079 → 2,200
(saving 5,879); F2 is 4,136 → 300 (saving 3,836); combined 12,215 → 2,500
(saving 9,715).

## 10. Reproduction and validation

### 10.1 One-shot verification from the PR checkout

Run this from the PR checkout. It reads the pinned baseline through
`RepoSnapshot.from_ref()` without checking it out, reads the current
`docs/architecture-census.csv`, enumerates the baseline source paths, loads all
source blobs in one batch, checks every path and LOC, verifies every mixed
allocation and reproduces the functional and responsibility totals.

```python
import csv, io
from pathlib import Path
from collections import defaultdict
from tooling.common import repo_audit, repo_lifecycle
from tooling.common.repo_snapshot import RepoSnapshot

root = Path.cwd()
pin = "e5089a3e35fd8b41f5bc304b27e5216c7462255a"
snap = RepoSnapshot.from_ref(root, pin)
files, _ = repo_audit.generate(root, pin, False, repo_lifecycle.DEFAULT_POLICY_PATH)
inventory = list(csv.DictReader(io.StringIO(files["docs/repo-inventory.csv"])))

source_ext = {".py", ".c", ".h", ".cc", ".cpp", ".hpp", ".m", ".mm", ".s",
              ".swift", ".sh", ".js", ".ts", ".metal", ".glsl", ".vert",
              ".frag", ".java", ".def", ".inc", ".yml", ".yaml", ".toml", ".ini"}
special = {".githooks/pre-commit", "benchmark/powermetrics_helper",
           "benchmark/power_mode_helper", "dsh/scripts/probe"}
generated = {"docs/repo-audit-context.json", "docs/repo-inventory.csv",
             "docs/repo-edges.csv", "docs/repo-lifecycle.csv",
             "benchmark/submission_counter_schema.h",
             "benchmark/submission_counter_schema.py",
             "benchmark/subrecord_equivalence_ranges.inc"}
evidence = ("analysis/evidence/", "analysis/output/", "analysis/renderer-corpus/",
            "analysis/held-out/", "analysis/held-out-source/", "results/")

def source(path):
    p = Path(path); ext = p.suffix.lower()
    if path in generated or set(p.parts[:-1]) & {"vendor", "third_party", "node_modules"}:
        return False
    if path.startswith(evidence) and ext != ".md" and p.name != "trials.py":
        return False
    if ext in {".md", ".rst"}:
        return False
    cfg = (ext == ".json" and path.startswith(("automation/", "campaigns/", "dsh/", "tooling/"))
           and (p.name in {"campaign.json", "package.json", "runtime.json", "repo_lifecycle.json"}
                or path.startswith("dsh/campaigns/")))
    return (ext in source_ext or cfg or path in special or p.name in {
        "Makefile", ".gitignore", "requirements.txt", "requirements-test.txt", "CMakeLists.txt"})

counted = [row for row in inventory if source(row["path"])]
blobs = snap.read_many([row["path"] for row in counted], max_bytes=None)
assert len(counted) == len(blobs) == 672

census = list(csv.DictReader(open("docs/architecture-census.csv")))
assert len(census) == 672
assert {row["path"] for row in census} == {row["path"] for row in counted}

scientific = {"A1a", "A1b", "A1c", "A1d", "A2a", "A2b", "A2c", "A2d",
              "A3a", "A3b", "A3c", "A4", "A6"}
primary = defaultdict(int)
region = defaultdict(int)
region_class = defaultdict(int)

for row in census:
    blob = blobs[row["path"]]
    lines = blob.count(b"\n") + int(bool(blob) and not blob.endswith(b"\n"))
    assert lines == int(row["loc"]), (row["path"], lines, row["loc"])
    primary[row["node"]] += lines
    parts = dict(part.split(":") for part in row["regions"].split(";") if part)
    if parts:
        assert sum(int(value) for value in parts.values()) == lines, row["path"]
        allocations = parts.items()
    else:
        allocations = [(row["node"], lines)]
    for leaf, value in allocations:
        value = int(value)
        region[leaf] += value
        cls = "test" if leaf.startswith("G") else "scientific" if leaf in scientific else "enabling"
        region_class[cls] += value

expected = {"A": (27813, 27813, 7500), "B": (38085, 38085, 3500),
            "C": (42567, 37767, 3400), "D": (31853, 31434, 3500),
            "E": (11214, 8014, 1500), "F": (12458, 12458, 2500),
            "G": (96382, 95582, 7600)}
for parent, (current, post_r5, target) in expected.items():
    assert sum(value for leaf, value in region.items() if leaf.startswith(parent)) == current
assert sum(region.values()) == 260372
assert sum(value[1] for value in expected.values()) == 251153
assert sum(value[2] for value in expected.values()) == 29500
assert dict(region_class) == {"scientific": 15336, "enabling": 148654, "test": 96382}
assert sum(primary.values()) == 260372

print("paths", len(census), "current", sum(region.values()))
print("classes", dict(region_class))
for parent in "ABCDEFG":
    print(parent, sum(value for leaf, value in region.items() if leaf.startswith(parent)))
```

The current parent and responsibility totals are reproduced from the pinned
baseline. The post-R5 and target values in the expected table are documented
planning allocations, not baseline measurements; the script checks only that
they sum consistently. The script prints 672 paths, 260,372 current source LOC,
the three responsibility totals and the seven domain totals. It fails if any
path, LOC, mixed allocation, current parent/current responsibility total,
post-R5 aggregate or target aggregate differs.

### 10.2 Validation performed

- Source census reproduces 672 files and 260,372 authored physical lines.
- CSV paths equal the counted source path set; every CSV LOC equals its Git
  blob line count; every mixed-region allocation sums to its file total.
- Current parent totals reproduce A 27,813; B 38,085; C 42,567; D 31,853;
  E 11,214; F 12,458; G 96,382.
- Responsibility totals reproduce scientific 15,336; enabling 148,654; tests
  96,382.
- Documented post-R5 totals sum to 251,153; documented targets sum to 29,500.
- R5c1/R5c2/R5e residual scope is reconciled against #307-#310 and this PR;
  the post-R5 estimate is explicitly labelled an estimate.
- Documentation and link tests pass; `git diff --check` passes.
- No runtime code, tests, CI or qualification behavior changed.

## 11. Budget confidence

Architectural direction: **high confidence**. The functional ownership,
shared-backend target, qualification independence and contraction direction are
approved.

Quantitative allocation: **low-to-medium confidence**. The reductions are
desirable; exact target sizes are not demonstrated.

| Node | Confidence | Why | Proof needed |
| --- | --- | --- | --- |
| A1 Metal draw/replay | Medium | 11.8k → 3.4k; frame replay mixes four responsibilities | Consolidated backend prototype with retained M4/M5/M6 behavior |
| B1 Capture/observation | Low–medium | 33.4k → 2.7k; largest single contraction | One observation prototype covering draw/frame/startup/continuous |
| C2 Replay | Medium | 11.5k → 1.0k; three replay owners | Unified replay over retained cases with sequence/checkpoint parity |
| C3 Differential | Medium–high | One typed comparator is plausible | Comparator covering state/pixels/first-divergence |
| D1 Static RE | Medium | 13.0k → 1.3k; Ghidra/index already does the work | Adapter-only queries without custom extraction |
| C4 Qualification | Medium | 10.8k → 0.8k; legacy acceptance is large | One qualifier after case migration; authority preserved |
| F2 Repository tooling | Medium | 4.1k → 0.3k; test runner/build/audit overlap | Standard test/build/CI path with mandatory gate |
| G1 Renderer/capture/replay tests | Low | 60.9k → 3.8k; many invariants | Consolidation by invariant with retained assertions |

Possible gaps:

- **G1**: 3,800 may be insufficient; 3,800–6,000 is credible. Do not delete
  negative coverage; expose the gap.
- **B1**: 2,700 may be insufficient; 2,700–5,000 is credible.
- **F2**: 300 may be insufficient for the offline gate/build closure; 300–800.
- **A1**: 3,400 may need +500 if shared live/offline adaptation is retained.
- **C4**: 800 depends on retiring legacy acceptance; if not, 1,200–1,500.

The total target remains 29,500 unless explicitly approved otherwise. If a
domain cannot fit, report the gap and the alternatives; do not silently remove
scientific invariants or increase the overall target.

## 12. Open issues, decisions and contradictions

### 12.1 Decisions made without explicit operator guidance

- Pinned `e5089a3e`.
- Used the measured baseline plus a separately labelled residual R5 estimate.
- Treated R5a/#308, R5b/#309 and R5d/#310 as completed; R5c1/R5c2/R5e as
  partial.
- Proposed transferring residual R5c1/R5c2/R5e scope into contraction owners,
  requiring operator review.
- Attributed mixed modules by largest region and recorded regional estimates.
- Moved `campaign_guard` to B2, `gfx_revision` to C4c, DSH plugin tests to G3,
  reconstruction differential files to D3c and `draw_sites` to D1c.
- Reassigned renderer test hosts to G1b, repository-tooling tests to G4b,
  `gfx_display` to B2c, historical `launch_ledger` provenance to C1b, the native
  shadow-worker module to enabling C2a and its Python wrapper to enabling A1e.
- Classified M7-named tests by tested function: sequence/supervisor and
  checkpoint tests to G1d, shader/target/shadow-receipt tests to G1b,
  drawable/frame-history tests to G1c, and the event-prefix test as mixed
  G3a/G1e.
- Classified renderer adapters/observation/ABI support as enabling, not
  scientific.
- Kept A6 at 1,226 in the post-R5 estimate because its test consumers remain.
- Did not add a maintained accounting subsystem; the CSV plus documented
  recipes are the reproducibility mechanism.

### 12.2 Operator review required

- Approval of the proposed R5c1/R5c2/R5e scope transfer to the contraction
  programme.
- Approval of the 29,500 strategic design budget and its domain allocations.
- Approval of any increase if a demonstrated budget gap cannot be offset.

### 12.3 Contradictions resolved

- The earlier draft claimed R5 was complete for R5a/R5b/R5d and that R5c did
  not exist. R5c1, R5c2 and R5e are now reconciled as partially completed with
  residual scope.
- The earlier draft classified all renderer code as scientific. Renderer
  adapters, observation, ABI/live support and execution tooling are enabling
  infrastructure.
- The earlier execution-mode matrix used one shared status. OpenGL and Metal
  now have separate current statuses.
- The earlier draft said historical prototypes had no runtime consumer.
  Tests consume `analysis/metal-stage-d/` and `analysis/gfx-shader/`.
- The earlier draft treated `campaign_guard` as historical campaign code. It is
  active launch safety consumed by live entry points.
- Decision 0001's blanket prohibition is clarified by
  [0005](../docs/decisions/0005-faithful-gl-reference-and-live-replacement.md):
  faithful OpenGL live replacement is a permanent target; production Metal
  still does not depend on GL/Metal interoperation.

### 12.4 Unresolved preservation risks

- Unique negative tests may be lost during G consolidation.
- Rare capture observables and capture-health distinctions may be lost in B1.
- Static-RE extraction behavior may not be reproducible through the current
  index.
- Live renderer replacement requires engine semantics not budgeted here.
- Optimized-Metal qualification policy is not established.
- Missing evidence (oracle raw transcripts, M7 present 615) remains external.
- R5c1/R5c2/R5e residual scope may be larger than estimated if legacy readers and
  acceptance cases require more compatibility work than expected.
