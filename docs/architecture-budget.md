# Architecture budget and functional ownership

This document establishes the hierarchical functional decomposition,
measurable ownership and contraction target for the repository. It is the
quantitative companion to the [permanent architecture](architecture.md) and the
binding principles in [AGENTS.md](../AGENTS.md). It does not implement the
migration.

**Baseline:** `e5089a3e35fd8b41f5bc304b27e5216c7462255a` (`origin/main`). Use the
commit identity; the exact tree identity is recorded by Git and reproduced by
the commands in [§11](#11-reproduction-and-validation).
**Target:** fewer than 30,000 maintained source LOC, including tests, at
approximately the current scientific capability level.

The target is a capability-level budget, not an immutable lifetime ceiling.
Future reconstructed engine semantics, additional renderer functionality and
other genuinely useful scientific advances may justify growth after explicit
review. The target does not budget the implementation of all still-
unreconstructed EU4 semantics or complete live renderer replacement.

## 1. Measurement method

The census reuses the existing R0 physical-line methodology and the existing
snapshot/audit tooling:

- Each tracked path is counted once from its Git blob.
- Authored UTF-8 source is counted as physical LF-delimited lines plus a final
  unterminated line. Blank lines and comments are included.
- Source extensions are the R0 set: C, C++, Objective-C, Objective-C++,
  assembly, Python, JavaScript, Java, Swift, Metal, GLSL, shell, headers,
  `.def`, and maintained source definitions. Project-specific build scripts,
  CI and execution scripts and project-specific DSH integration are included.
- A small set of executable configuration files are counted as source:
  campaign, DSH runtime/profile and repository lifecycle configuration.
  Handwritten executable behavior embedded in configuration is not excluded.
- Documentation and scientific knowledge, original and derived evidence,
  captured payloads, declarative regression inputs, generated outputs,
  third-party dependencies and removed historical implementations are excluded
  from the primary target and accounted separately in [§9](#9-documentation-and-evidence-budget).

The measurement is reproducible with `tooling.common.repo_snapshot` and
`tooling.common.repo_audit` at the pinned commit. A temporary counting script
was used for the functional attribution; it is not a maintained subsystem.
The counting recipe and ownership rules are in [§11](#11-reproduction-and-validation).

### 1.1 Exact current measurement

| Category | Files | Authored physical LOC | Notes |
| --- | ---: | ---: | --- |
| Maintained source, including tests | 672 | **260,372** | Primary target denominator |
| — Scientific production | — | 29,128 | Renderer semantics and execution (A) |
| — Enabling infrastructure | — | 134,862 | Capture, replay, RE, agent integration, profiling and tooling (B–F) |
| — Tests | — | 96,382 | Maintained tests and native test hosts (G) |
| Documentation | 431 | 43,851 | Not in primary target |
| Generated, evidence and captured data | 856 | — | 58,537,547 logical bytes; not in primary target |
| **All tracked paths** | **1,959** | **304,223** (authored, including docs) | 72,328,635 logical bytes |

The strict split follows the architecture's accounting rule: scientific
production means genuine reconstructed engine and renderer semantics.
Reverse-engineering, capture, replay, comparison, qualification, agent
integration, profiling and general tooling are enabling infrastructure. This
avoids classifying infrastructure as scientific production to avoid the
enabling-growth policy.

### 1.2 Ownership rule and exceptions

Each counted path has one primary functional owner. Shared implementations are
assigned once to the owner that provides the capability; consumers reference
that ownership and are not double-counted. The sum of leaves equals the
repository total.

Important mixed-responsibility modules are assigned by dominant responsibility
and flagged as architectural separation opportunities:

- `renderer/metal/eu4_gfx_frame_replay.mm` combines draw execution, pipeline
  and attachment state, synchronization and the offline adapter. It is assigned
  to Metal execution (A1) and is the largest single-file consolidation target.
- `benchmark/eu4_gfx_frame_trace.c` combines interception, operation
  observation, resource capture and serialization. It is assigned to native
  capture and observation (B1).
- `automation/gfx_frame.py` and `automation/gfx_independent_replay.py` combine
  build, input materialization, replay and diagnostics. They are assigned to
  replay execution (C2).
- `automation/gfx_replay_case.py` and `automation/gfx_frame_graph.py` combine
  case representation, evidence verification and resource materialization.
  They are assigned to evidence and cases (C1).
- `automation/gfx_draw_accept_v2.py`, `gfx_dual_run.py` and the other
  acceptance modules combine historical campaign, capture and independent
  comparison duties. They are assigned to independent qualification (C4).
- `oracle/` combines fixture recording, replay and certification. It is
  assigned to the function oracle (D3), with actual/emulated execution tiers
  kept distinct.
- Native tests under `tests/` include hosts for several functional areas; the
  test leaf is selected by the invariant the module primarily exercises.

Current LOC is attributed at the subnode level (A1, B1, …, G4). The deeper
target leaves partition each subnode's target; current leaf attribution is
given only where a file group cleanly separates. No numerical precision is
claimed for a single file that mixes responsibilities.

## 2. Reconciliation with R0 and R5

R0 measured **347,406 authored source lines** excluding documentation at
`6710a341d864466d7b0ab2d297ab513922d582b6` (395,033 including 47,627
documentation lines). The current source tree is **260,372**, a reduction of
**87,034** authored source lines since R0.

### 2.1 R5 status

| R5 work package | Pull request | Status | Effect |
| --- | --- | --- | --- |
| R5a lean native migration agent | #308 | Merged | Retired governed campaigns and agent experiments; made native DSH the execution path |
| R5b legacy reduction | #309 | Merged | Retired closed Phase C profiler, rejected optimization experiments and prototypes |
| R5c | — | No such work package exists in the approved plan | — |
| R5d surviving tests | #310 | Merged | Reused native builds and fixtures in the surviving scientific tests |

There are no open pull requests and no R5 branch with commits ahead of
`origin/main`. The R5a, R5b and R5d branches are fully merged. Consequently the
reconciled post-R5 value equals the measured current value; there is no
outstanding R5 delta and no double-counting.

### 2.2 Post-R5 reconciliation of the previous estimate

The previous planning estimate of approximately **266,000** post-R5 source
lines was not an independently verified measurement. It is superseded by the
measured **260,372**. The previous per-domain numbers materially misallocated
several domains:

| Domain | Previous post-R5 estimate | Measured at baseline | Difference | Main reason |
| --- | ---: | ---: | ---: | --- |
| A Renderer | 27.5 | 29.1 | +1.6 | Metal replay and integration retained more than planned |
| B Capture | 29.0 | 38.2 | +9.2 | Authentic capture and observation code retained |
| C Replay/validation | 32.0 | 41.1 | +9.1 | Case, replay and qualification paths retained |
| D Reverse engineering | 31.5 | 31.9 | +0.4 | Close; oracle and trace ownership |
| E Agent integration | 17.0 | 11.3 | −5.7 | Campaigns retired more completely |
| F Profiling/infrastructure | 36.0 | 12.5 | −23.5 | Phase C and optimization experiments retired |
| G Tests | 93.0 | 96.4 | +3.4 | Retained behavioral coverage |
| **Total** | **266.0** | **260.4** | **−5.6** | Estimate only; not a prior measurement |

Differences in this table are rounded to one decimal; the total uses the exact
measured values. The post-R5 value is treated as exact for source attribution
because every R5 change is merged. Uncommitted changes in the primary operator worktree are not
part of `origin/main` and are excluded. Pure moves contribute zero reduction;
no target in this document relies on moving active code to an archive
directory.

## 3. Reconciled functional budget

Targets are thousands of authored physical source lines. Current and post-R5
values are measured. Saving is `current − target`.

| Functional node | Previous current estimate | Previous post-R5 estimate | **Measured current** | **Reconciled post-R5** | **Target** | **Saving** | Confidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **Repository maintained source** | 334.6 | 266.0 | **260.372** | **260.372** | **29.5** | **230.872** | Medium |
| **A Renderer** | 29.6 | 27.5 | **29.128** | **29.128** | **7.5** | **21.628** | Medium–high |
| A1 Metal draw and replay | 13.2 | 13.2 | 13.156 | 13.156 | 3.4 | 9.756 | High |
| A2 Metal resources and shaders | 3.6 | 3.6 | 4.772 | 4.772 | 1.2 | 3.572 | High |
| A3 Faithful OpenGL backend | 1.7 | 1.7 | 1.646 | 1.646 | 0.9 | 0.746 | Medium–high |
| A4 Reconstructed engine semantics | 0.2 | 0.2 | 0.167 | 0.167 | 0.3 | −0.133 | Medium |
| A5 Native engine integration | 8.1 | 8.1 | 8.161 | 8.161 | 1.7 | 6.461 | Medium |
| A6 Historical renderer prototypes | 2.8 | 0.7 | 1.226 | 1.226 | 0 | 1.226 | High |
| **B Capture and observation** | 31.0 | 29.0 | **38.170** | **38.170** | **3.5** | **34.670** | Medium |
| B1 Native capture and observation | 24.0 | 23.0 | 34.609 | 34.609 | 2.7 | 31.909 | Medium |
| B2 Capture session and launch | 7.0 | 6.0 | 3.561 | 3.561 | 0.8 | 2.761 | High |
| **C Replay and validation** | 41.6 | 32.0 | **41.111** | **41.111** | **3.4** | **37.711** | Medium–high |
| C1 Evidence and cases | 11.4 | 8.5 | 12.991 | 12.991 | 0.9 | 12.091 | Medium |
| C2 Replay execution | 12.7 | 10.0 | 10.143 | 10.143 | 1.0 | 9.143 | High |
| C3 Differential diagnostics | 10.4 | 8.0 | 7.326 | 7.326 | 0.7 | 6.626 | High |
| C4 Independent qualification | 7.1 | 5.5 | 10.651 | 10.651 | 0.8 | 9.851 | Medium–high |
| **D Reverse engineering** | 36.7 | 31.5 | **31.853** | **31.853** | **3.5** | **28.353** | Medium |
| D1 Static reverse engineering | 13.3 | 12.0 | 12.962 | 12.962 | 1.3 | 11.662 | Medium–high |
| D2 Dynamic tracing and emulation | 5.9 | 5.5 | 8.251 | 8.251 | 0.8 | 7.451 | Medium |
| D3 Function oracle | 11.4 | 10.0 | 10.221 | 10.221 | 1.4 | 8.821 | Medium |
| D4 Oracle-specific orchestration | 6.1 | 4.0 | 0.419 | 0.419 | 0 | 0.419 | High |
| **E Agent integration** | 29.3 | 17.0 | **11.270** | **11.270** | **1.5** | **9.770** | High |
| E1 Scientific tool interface | 4.4 | 3.5 | 2.738 | 2.738 | 0.6 | 2.138 | High |
| E2 Native DSH integration | 9.3 | 5.5 | 1.376 | 1.376 | 0.9 | 0.476 | Medium–high |
| E3 Historical campaign orchestration | 15.6 | 8.0 | 7.156 | 7.156 | 0 | 7.156 | High |
| **F Profiling and infrastructure** | 44.1 | 36.0 | **12.458** | **12.458** | **2.5** | **9.958** | Medium–high |
| F1 Profiling and performance attribution | 27.8 | 24.0 | 8.079 | 8.079 | 2.2 | 5.879 | Medium |
| F2 General repository tooling | 2.9 | 2.0 | 4.136 | 4.136 | 0.3 | 3.836 | High |
| F3 Historical optimization experiments | 13.4 | 10.0 | 0.243 | 0.243 | 0 | 0.243 | High |
| **G Tests** | 122.3 | 93.0 | **96.382** | **96.382** | **7.6** | **88.782** | Medium |
| G1 Renderer, capture and replay tests | 58.5 | 46.0 | 61.727 | 61.727 | 3.8 | 57.927 | Medium |
| G2 Reverse engineering and function tests | 27.3 | 20.0 | 19.904 | 19.904 | 1.8 | 18.104 | Medium |
| G3 Agent and workflow tests | 15.5 | 10.0 | 10.096 | 10.096 | 0.9 | 9.196 | High |
| G4 Profiling and other tests | 21.0 | 17.0 | 4.655 | 4.655 | 1.1 | 3.555 | High |

Target subtotals reconcile:

- Scientific production: 7,500 LOC.
- Enabling infrastructure: 14,400 LOC.
- Tests: 7,600 LOC.
- **Total: 29,500 LOC.**

The sum of parent rows equals the total, and each child row sums to its parent.

### 3.1 Review thresholds and cumulative growth

These are proposed review defaults, not a weakening of any existing stricter
approval requirement.

| Net maintained source LOC increase | Required review |
| ---: | --- |
| Up to 100 | Ordinary review and concise LOC accounting |
| 101–300 | Explicit necessity and reuse justification |
| 301–500 | Detailed comparison of implementation alternatives |
| More than 500 | Prior operator approval and architectural justification |
| Increase of an approved target budget | Explicit operator approval |

Additional binding principles:

- Enabling infrastructure should normally have nonpositive net LOC growth.
  Significant enabling growth requires explicit justification even when total
  PR growth is small.
- An architectural change may require detailed justification regardless of its
  LOC impact.
- New scientific code is not automatically exempt from reuse and simplicity
  requirements.
- Tests should grow with newly introduced behavioral invariants, not with
  additional implementation layers.
- Multiple small changes must not be used to circumvent cumulative growth
  review. Increases are evaluated against the last relevant approved baseline,
  not only the immediately preceding commit.
- Temporary parallel implementations during a migration require an explicit
  retirement condition and must not silently become permanent.
- During contraction, the repository will naturally exceed the target
  allocations. A change must not increase an approved target budget, materially
  worsen the contraction trajectory or introduce substantial permanent
  infrastructure without justification.
- Do not create a governance engine, exception database, approval token or
  elaborate CI enforcement mechanism for this policy. Use ordinary review and
  existing LOC accounting.

A4 is the only node whose target exceeds its current measurement; it grows
because the current reconstructed engine semantics are underimplemented. E2 and
several leaf allocations also grow relative to underbuilt current fragments for
the same reason. These are target allocations, not demonstrated feasibility.

## 4. Functional tree and target allocation

The target tree describes permanent responsibilities. It is not a directory
plan. A functional node may contain files currently distributed across several
directories. Every leaf below has a concrete allocation and reconciles to its
parent. Leaf targets within each domain sum to the parent allocation: A 7.5k,
B 3.5k, C 3.4k, D 3.5k, E 1.5k, F 2.5k, G 7.6k.

### A. Renderer (7.5k)

| Leaf | Target | Current primary implementations | Current LOC | Main lever |
| --- | ---: | --- | ---: | --- |
| A1 Metal execution | 3.4 | A1a 1.2k draw encoding; A1b 0.7k pipeline/state; A1c 0.6k passes/attachments; A1d 0.4k sync/submission; A1e 0.5k offline adapter | 13.2 | One Metal backend shared by offline and live; delete duplicate replay host/state construction |
| A2 Resources and shaders | 1.2 | A2a 0.3k buffers; A2b 0.3k textures/samplers; A2c 0.4k shader translation/compilation; A2d 0.2k lifecycle/cache | 4.8 | Reuse Metal resource APIs and one effective shader key/cache |
| A3 Faithful OpenGL | 0.9 | A3a 0.25k state; A3b 0.2k resources; A3c 0.3k draw execution; A3d 0.15k observation/readback | 1.6 | One GL executor for offline and live; reuse capture observation |
| A4 Engine semantics | 0.3 | Reconstructed functions under `renderer/engine/` | 0.2 | Extend the existing semantics owner; no per-function framework |
| A5 Native integration | 1.7 | A5a 0.6k ABI hooks/entry points; A5b 0.6k live operation adaptation; A5c 0.5k context/window/presentation | 8.2 | One ABI seam/entry registry shared by live and offline adapters |
| A6 Historical prototypes | 0 | `analysis/metal-stage-d/`, `analysis/gfx-shader/` | 1.2 | Archive in Git; no runtime consumer |

Current leaf attribution: A1a 3.9k (draw encoding/draw modules), A1b 1.6k
(pipeline semantics and shadow worker), A1e 7.7k (frame replay host and CLI);
A1c/A1d are mixed inside `eu4_gfx_frame_replay.mm`. A2a 1.0k, A2b 1.5k, A2c
2.2k (shader plus translation). A3c 1.3k, A3d 0.3k. A5a 2.2k, A5b 4.8k,
A5c 1.2k.

### B. Capture and observation (3.5k)

| Leaf | Target | Current primary implementations | Current LOC | Main lever |
| --- | ---: | --- | ---: | --- |
| B1 Native capture and observation | 2.7 | B1a 0.5k interception; B1b 0.4k function observation; B1c 0.5k operation observation; B1d 0.4k resource/shader capture; B1e 0.2k state; B1f 0.35k attachments; B1g 0.35k serialization/health | 34.6 | One observation system with configurable scope/triggers/observables; retire duplicate capture frameworks |
| B2 Session, launch and termination | 0.8 | Launch, lease, session, wait, display/window, fixture setup | 3.6 | One bounded launch/session owner; reuse OS tools |

Current leaf attribution: B1a 2.6k, B1b 2.9k, B1c 27.0k (includes live capture),
B1d 0.3k, B1e mixed, B1f 1.7k, B1g 0.2k. B2 launch 1.2k, session 1.8k,
presentation/display 0.6k.

### C. Replay and validation (3.4k)

| Leaf | Target | Current primary implementations | Current LOC | Main lever |
| --- | ---: | --- | ---: | --- |
| C1 Evidence and cases | 0.9 | C1a 0.4k case representation; C1b 0.3k discovery/verification; C1c 0.2k materialization | 13.0 | One case representation over existing manifests/index; delete duplicate packers |
| C2 Replay execution | 1.0 | C2a 0.4k function/operation; C2b 0.4k frame/sequence; C2c 0.2k checkpoints | 10.1 | One replay interface; consolidate frame/independent/sequence paths |
| C3 Differential diagnostics | 0.7 | C3a 0.3k comparison; C3b 0.2k first divergence; C3c 0.2k reporting | 7.3 | One typed comparison and divergence engine |
| C4 Independent qualification | 0.8 | C4a 0.2k reference selection; C4b 0.3k trusted execution; C4c 0.3k decision/receipt | 10.7 | One qualifier authority; retire v1/v2/contract/campaign acceptance layers |

Current leaf attribution: C1a 2.9k, C1b 3.0k, C1c 7.2k. C2a 0.5k, C2b 9.6k,
C2c included in C1. C3a 2.7k, C3b 1.5k, C3c 3.1k. C4a 1.7k, C4b 4.4k,
C4c 4.6k.

### D. Reverse engineering (3.5k)

| Leaf | Target | Current primary implementations | Current LOC | Main lever |
| --- | ---: | --- | ---: | --- |
| D1 Static reverse engineering | 1.3 | D1a 0.5k Ghidra extraction/queries; D1b 0.3k symbols/addresses; D1c 0.3k call graphs/xrefs; D1d 0.2k ABI/structures | 13.0 | Thin adapter over existing Ghidra/index; retire census/extraction pipelines |
| D2 Dynamic tracing and emulation | 0.8 | D2a 0.3k original observation; D2b 0.2k memory/register; D2c 0.3k emulation | 8.3 | Reuse LLDB/QBDI/Ghidra P-code; one observation contract |
| D3 Function oracle | 1.4 | D3a 0.3k input preparation; D3b 0.5k execution; D3c 0.3k comparison; D3d 0.3k qualification integration | 10.2 | One function fixture/recorder/replay/certify owner |
| D4 Oracle orchestration | 0 | `automation/oracle_promote.py` | 0.4 | Archive/remove; fold promotion into D3/C1 |

Current leaf attribution: D1a 6.8k, D1b 1.4k, D1c 4.8k. D2a 4.2k, D2b 2.2k,
D2c 1.9k. D3a 2.5k, D3b 4.3k, D3c 2.9k, D3d 0.6k.

### E. Agent integration (1.5k)

| Leaf | Target | Current primary implementations | Current LOC | Main lever |
| --- | ---: | --- | ---: | --- |
| E1 Scientific tool interface | 0.6 | E1a 0.15k RE/knowledge; E1b 0.15k capture/replay; E1c 0.15k comparison/qualification; E1d 0.15k profiling | 2.7 | One catalog over existing owners; remove duplicate dispatch |
| E2 Native DSH integration | 0.9 | E2a 0.2k workspace; E2b 0.3k registration; E2c 0.2k bounded execution; E2d 0.2k Git checkpoint/recovery | 1.4 | Keep the thin launcher/plugins; DSH owns lifecycle |
| E3 Historical campaign orchestration | 0 | `campaigns/`, `autonomous_runner`, `campaign_guard` | 7.2 | Retire after evidence recovery; keep pinned Git |

Current leaf attribution: E1 is dominated by `agent_tools.py` (1.7k),
`next_blocker.py` (0.9k) and `call_chain.py` (0.1k), which mix all four tool
families. E2a 0.1k, E2b 0.3k, E2c 0.3k, E2d 0.7k.

### F. Profiling and infrastructure (2.5k)

| Leaf | Target | Current primary implementations | Current LOC | Main lever |
| --- | ---: | --- | ---: | --- |
| F1 Profiling and attribution | 2.2 | F1a 0.2k workload; F1b 0.3k frame timing; F1c 0.4k CPU/thread; F1d 0.3k GPU; F1e 0.2k power; F1f 0.5k attribution; F1g 0.3k statistics/reporting | 8.1 | One measurement/attribution owner; reuse Instruments, Metal tools, powermetrics |
| F2 General repository tooling | 0.3 | Test runner/profiles, native build support, repo audit/CI guards | 4.1 | Reuse unittest, Git, CI; keep only project-specific guards |
| F3 Historical optimization experiments | 0 | `analysis/harness-remediation/evidence/efficiency/` | 0.2 | Archive findings; remove active experiment |

Current leaf attribution: F1a 1.1k, F1b 1.0k, F1c 1.3k, F1d mixed in Metal
perf, F1e 2.5k, F1f 2.2k. F2 4.1k. F3 0.2k.

### G. Tests (7.6k)

| Leaf | Target | Current primary implementations | Current LOC | Main lever |
| --- | ---: | --- | ---: | --- |
| G1 Renderer/capture/replay tests | 3.8 | OpenGL backend 0.5k; Metal backend 0.9k; capture/observation 0.5k; replay/comparison 0.9k; authentic regression cases 1.0k | 61.7 | Consolidate native hosts and parameterize cases; retain failure invariants |
| G2 RE/function tests | 1.8 | Engine semantic contracts 0.4k; function oracle/ABI 1.4k | 19.9 | Consolidate corpus and ABI tests; keep byte-level negatives |
| G3 Agent/qualification tests | 0.9 | Qualification invariants 0.5k; agent integration 0.4k | 10.1 | Test one tool interface and one qualification authority |
| G4 Profiling/tooling tests | 1.1 | Profiling contracts 0.7k; general tooling 0.4k | 4.7 | Test measurement mechanics, not historical experiments |

Current G1–G4 totals are exact; deeper test-leaf attribution is not claimed
because many modules exercise several invariants at once. Test reduction must
follow functionality consolidation.

## 5. Node assessments

Confidence expresses confidence in the reduction estimate, not in the target's
desirability. Current paths are representative owners, not exhaustive.

### A1 — Metal draw and replay

- **Responsibility:** Metal draw encoding, pipeline and render state, passes and
  attachments, synchronization and submission, offline execution adapter.
- **Current:** `renderer/metal/eu4_gfx_frame_replay.mm` (7,115),
  `eu4_gfx_frame_replay_cli.mm` (443), `eu4_gfx_generic_draw.mm` (2,638),
  `eu4_gfx_simple_draw.mm` (443), `eu4_gfx_sprite_draw.mm` (389),
  `eu4_gfx_draw_encode.mm` (69), `eu4_gfx_draw_semantics.h` (164),
  `benchmark/eu4_gfx_shadow_worker.mm` (1,315) and its Python wrapper (130).
- **Current / post-R5 / target / saving:** 13,156 / 13,156 / 3,400 / 9,756.
- **Main lever:** one Metal backend used by offline and live adapters; retire
  duplicated state construction and the separate shadow-worker path; keep the
  existing Metal encoder and draw semantics.
- **Surviving owner:** `renderer/metal/` as the single Metal execution owner.
- **External tools:** Metal framework, Metal validation and GPU capture tools;
  no new rendering framework.
- **Consequences:** one state and submission path; historical shadow receipts
  become case inputs rather than execution modes.
- **Risks:** losing scoped M4/M5/M6 draw behavior or exact attachment results.
- **Preservation:** exact per-case state, attachment and draw-omission results;
  failure and unsupported-state diagnostics.
- **Dependencies:** A5 live adapter, B1 observation, C2 replay.
- **Confidence:** high.

### A2 — Metal resources and shaders

- **Responsibility:** vertex/index/constant buffers, textures and samplers,
  shader translation and compilation, resource lifecycle and caching.
- **Current:** `eu4_gfx_buffers.mm` (908), `eu4_gfx_texture.mm` (1,368),
  `eu4_gfx_shader.mm` (1,201), `automation/gfx_shader_translate.py` (861).
- **Current / post-R5 / target / saving:** 4,772 / 4,772 / 1,200 / 3,572.
- **Main lever:** use Metal resource APIs directly; one effective shader key
  and compilation cache; delete duplicate buffer/texture wrappers.
- **Surviving owner:** `renderer/metal/` resources/shader modules, with one
  shader translation owner.
- **External tools:** Metal compiler, existing glslang/SPIRV-Cross.
- **Consequences:** fewer resource wrappers and one cache identity.
- **Risks:** shader identity, cache-key and texture-format regressions.
- **Preservation:** effective shader identity, compression and sampler
  behavior, cache invalidation tests.
- **Dependencies:** A1, C1.
- **Confidence:** high.

### A3 — Faithful OpenGL backend

- **Responsibility:** OpenGL state application, resource handling, draw
  execution and observation/readback.
- **Current:** `renderer/gl/eu4_gfx_draw_control.c` (1,326),
  `eu4_gfx_draw_observer.c` (320).
- **Current / post-R5 / target / saving:** 1,646 / 1,646 / 900 / 746.
- **Main lever:** one GL executor shared by offline replay and future live
  replacement; reuse capture observation rather than a second readback path.
- **Surviving owner:** `renderer/gl/`.
- **External tools:** Apple CGL/OpenGL, existing native executor.
- **Consequences:** live GL replacement becomes an adapter on the same backend.
- **Risks:** losing the exact qualified offscreen selected-draw scope.
- **Preservation:** the qualified caller/attachment scope, refusal semantics
  and paired omission control.
- **Dependencies:** B1, C4.
- **Confidence:** medium–high.

### A4 — Reconstructed engine semantics

- **Responsibility:** handwritten faithful semantics for reconstructed original
  engine functions.
- **Current:** `renderer/engine/gfx_set_constant_buffer.{cpp,hpp}` and replay
  semantics header (167).
- **Current / post-R5 / target / saving:** 167 / 167 / 300 / −133.
- **Main lever:** extend the existing semantics owner; implement only functions
  supported by static/dynamic evidence; reuse the function oracle.
- **Surviving owner:** `renderer/engine/`.
- **External tools:** existing Ghidra/p-code and oracle machinery.
- **Consequences:** target intentionally grows with reconstructed semantics;
  this is not contraction savings.
- **Risks:** claiming semantics beyond evidence.
- **Preservation:** ABI and byte-level qualification per function.
- **Dependencies:** D1, D2, D3, C4.
- **Confidence:** medium.

### A5 — Native engine integration

- **Responsibility:** ABI hooks and entry points, live operation adaptation,
  context/window/presentation.
- **Current:** `renderer/integration/eu4_gfx_init.mm` (3,735),
  `eu4_gfx_shadow_bridge.mm` (994), checkpoint, draw route, entry patch,
  Metal boot and geometry view.
- **Current / post-R5 / target / saving:** 8,161 / 8,161 / 1,700 / 6,461.
- **Main lever:** one ABI seam and entry registry; share the live adapter with
  offline operations; retire duplicate boot/patch/route layers.
- **Surviving owner:** `renderer/integration/`.
- **External tools:** Objective-C runtime, existing pinned entry signatures,
  Ghidra ABI evidence.
- **Consequences:** fewer launch and hook paths; live replacement becomes a
  configuration of the same seam.
- **Risks:** game stability, symbol/entry drift, launch safety.
- **Preservation:** pinned entry identities, context ownership, presentation
  and safety behavior.
- **Dependencies:** A1, A3, E2, C4.
- **Confidence:** medium.

### A6 — Historical renderer prototypes

- **Responsibility:** historical Metal/shader prototypes retained for
  reproduction.
- **Current:** `analysis/metal-stage-d/v1/` (1,168),
  `analysis/gfx-shader/v0/` (58).
- **Current / post-R5 / target / saving:** 1,226 / 1,226 / 0 / 1,226.
- **Main lever:** archive in Git after preserving unique findings; no runtime
  consumer.
- **Surviving owner:** none active; renderer knowledge and Git history.
- **External tools:** none.
- **Consequences:** prototypes leave the maintained tree.
- **Risks:** unique shader translation findings could be lost.
- **Preservation:** knowledge links and pinned source recovery.
- **Dependencies:** renderer knowledge consolidation.
- **Confidence:** high.

### B1 — Native capture and observation

- **Responsibility:** interception, function observation, rendering operation
  observation, resource/shader capture, state capture, attachment capture,
  event serialization, health and completeness.
- **Current:** `benchmark/eu4_gfx_frame_trace.c` (10,048), observe family
  (≈4,500), live capture (≈3,600), startup trace (≈2,500), draw capture/indexed
  (≈1,400), logical capture (556), draw trace (1,160), diagnostic (1,517),
  live capture orchestration (1,967), plus small Python observation adapters.
- **Current / post-R5 / target / saving:** 34,609 / 34,609 / 2,700 / 31,909.
- **Main lever:** one observation system with configurable scope, triggers and
  observables; retire separate selected-draw, startup, frame and continuous
  capture frameworks; use external capture tools for generic API traces where
  they preserve required evidence.
- **Surviving owner:** a single native observation owner under `benchmark/`
  with thin Python adapters.
- **External tools:** Instruments, Metal/GPU capture, LLDB, existing native
  interposition; no new capture framework.
- **Consequences:** one capture health and completeness model; fewer record
  formats and launch modes.
- **Risks:** losing rare observables, selected-draw fidelity or capture-health
  distinctions.
- **Preservation:** authentic selected-draw, frame, startup and continuous
  evidence, original identities, missing/unsupported observables and negative
  controls.
- **Dependencies:** A5, B2, C1.
- **Confidence:** medium.

### B2 — Session, launch and termination

- **Responsibility:** bounded launch, host lease, session lifecycle, wait,
  display/window preparation and termination.
- **Current:** `automation/gfx_launch.py` (336), `gfx_session.py` (808),
  `gfx_wait.py` (359), `launch_lease.py` (487), `launch_ledger.py` (141) and
  display/window helpers (≈1,000).
- **Current / post-R5 / target / saving:** 3,561 / 3,561 / 800 / 2,761.
- **Main lever:** one launch/session/termination owner; reuse OS display and
  window APIs; remove duplicate helper binaries.
- **Surviving owner:** `automation/` launch/session modules.
- **External tools:** AppKit/LaunchServices, `ps`/`libproc`, existing lease.
- **Consequences:** one process lifecycle and recovery path.
- **Risks:** loss of one-use claims, host locking or cleanup behavior.
- **Preservation:** host/GPU lease, bounded termination, display restoration
  and authorization refusal.
- **Dependencies:** none.
- **Confidence:** high.

### C1 — Evidence and cases

- **Responsibility:** case representation, evidence discovery and verification,
  resource materialization.
- **Current:** `gfx_replay_case.py` (2,819), `gfx_frame_graph.py` (2,455),
  `gfx_gl_replay_input.py` (1,274), `case_locator.py` (1,235),
  `gfx_event_evidence.py` (627), `gfx_checkpoint.py` (442),
  `gfx_scenario.py` (401), `case_baseline.py` (514), `gfx_case.py` (470),
  evidence index and contracts.
- **Current / post-R5 / target / saving:** 12,991 / 12,991 / 900 / 12,091.
- **Main lever:** one case representation over the existing manifest, graph and
  locator; materialize only required resources from verified evidence; delete
  duplicate path/hash/budget checks.
- **Surviving owner:** existing `case_locator`, `evidence_index`,
  `gfx_replay_case` and frame-graph primitives consolidated under one case
  owner.
- **External tools:** JSON/JSONL, SHA-256, SQLite FTS5 already used for the
  index.
- **Consequences:** fewer case formats and readers; one verification boundary.
- **Risks:** moving paths, hashes or provenance; losing portability and
  directory-escape checks.
- **Preservation:** immutable case identities, seal/manifest verification,
  missing-resource reporting and bounded materialization.
- **Dependencies:** B1, C2.
- **Confidence:** medium.

### C2 — Replay execution

- **Responsibility:** function/operation replay, frame/sequence replay,
  checkpoints.
- **Current:** `gfx_frame.py` (4,317), `gfx_independent_replay.py` (4,084),
  `m7_continuous.py` (1,231), `gfx_sprite_replay.py` (234),
  `replay_primitive.py` (180), `gfx_flight.py` (79), compatibility shims.
- **Current / post-R5 / target / saving:** 10,143 / 10,143 / 1,000 / 9,143.
- **Main lever:** one replay interface with typed function and rendering
  contracts; consolidate build/input/replay/diagnostic layers; rename
  `m7_continuous` to its functional sequence role.
- **Surviving owner:** one replay owner in `automation/`, backed by the native
  Metal/GL hosts.
- **External tools:** existing native hosts, standard subprocess handling.
- **Consequences:** no separate historical replay framework.
- **Risks:** loss of sequence continuity, checkpoint semantics or
  first-divergence behavior.
- **Preservation:** initial-state validation, checkpoints, sequence ordering,
  negative and forged-observation tests.
- **Dependencies:** A1, A3, C1.
- **Confidence:** high.

### C3 — Differential diagnostics

- **Responsibility:** observation comparison, first-divergence localization,
  diagnostic reporting.
- **Current:** `gfx_frame_compare.py` (1,353), `gfx_compare.py` (674),
  `gfx_frame_pixels.py` (541), `gfx_align.py` (515), `gfx_diagnostics.py`
  (1,027), `gfx_gl_control.py` (610), `eu4_gfx_op_diff.py` (1,355),
  `eu4_gfx_startup_diff.py` (1,097).
- **Current / post-R5 / target / saving:** 7,326 / 7,326 / 700 / 6,626.
- **Main lever:** one typed comparison engine; retire operation/startup
  differential wrappers once their semantics are expressed as cases.
- **Surviving owner:** existing comparison and frame-pixel primitives under one
  comparison owner.
- **External tools:** NumPy (already used), standard statistics.
- **Consequences:** one exact/tolerance policy and one first-divergence result.
- **Risks:** tolerance leaking into exact claims; missing-observation handling.
- **Preservation:** exact byte/state comparisons, explicit tolerance scope,
  missing/unsupported distinction, negative controls.
- **Dependencies:** C1, C2.
- **Confidence:** high.

### C4 — Independent qualification

- **Responsibility:** mandatory reference selection, trusted execution,
  qualification decision and receipt.
- **Current:** `gfx_revision.py` (188), `gfx_prefix_check.py` (1,204),
  `gfx_dual_run.py` (2,190), `gfx_draw_accept_v2.py` (1,671),
  `gfx_draw_accept.py` (1,003), `correction_accept.py` (1,416),
  `gfx_gl_control_qualification.py` (672), contract/infra/draw
  acceptance modules (≈1,700).
- **Current / post-R5 / target / saving:** 10,651 / 10,651 / 800 / 9,851.
- **Main lever:** one qualification authority and policy; retire duplicate
  draw/contract/infra acceptance layers after their coverage moves to protected
  cases; retain the keyless protected-ref receipt.
- **Surviving owner:** `gfx_revision` plus the independent sandbox and
  protected reference checks.
- **External tools:** macOS Seatbelt sandbox, Git, existing build/test owners.
- **Consequences:** one mandatory-case policy and one receipt format.
- **Risks:** weakening independence or mandatory coverage; candidate-controlled
  policy.
- **Preservation:** immutable candidate identity, protected policy, independent
  execution, exact observations and fail-closed behavior.
- **Dependencies:** C1–C3, E2.
- **Confidence:** medium–high.

### D1 — Static reverse engineering

- **Responsibility:** Ghidra extraction and queries, symbols and addresses,
  call graphs and cross-references, ABI and structural analysis.
- **Current:** `reverse_engineering/` D1-owned modules (12,764) including Ghidra Java modules,
  corpus/index builders, `renderer_extract.py` (1,167), `metal_census.py`
  (1,140), `callsite_audit.py` (708), `research.py` (962), `corpus.py` (987).
- **Current / post-R5 / target / saving:** 12,962 / 12,962 / 1,300 / 11,662.
- **Main lever:** thin read-only adapter over existing Ghidra headless and the
  SQLite index; retire specialized census/extraction workflows and duplicate
  Mach-O readers once their capability is available through the pinned corpus.
- **Surviving owner:** `reverse_engineering/` query/index layer.
- **External tools:** Ghidra headless, SQLite FTS5, `otool`/Mach-O tools.
- **Consequences:** fewer extraction pipelines; on-demand decompilation.
- **Risks:** losing unique historical exports or address-resolution behavior.
- **Preservation:** pinned corpus, executable identity, callers/xrefs, ABI and
  provenance.
- **Dependencies:** none.
- **Confidence:** medium–high.

### D2 — Dynamic tracing and emulation

- **Responsibility:** original-function observation, memory/register
  observations, emulated execution.
- **Current:** `reconstruction_trace/` (6,153), `oracle/replay/` (1,102),
  `oracle/shadow/` (996).
- **Current / post-R5 / target / saving:** 8,251 / 8,251 / 800 / 7,451.
- **Main lever:** reuse LLDB, QBDI and Ghidra P-code through one observation
  contract; consolidate the three tracing harness families.
- **Surviving owner:** one dynamic-observation owner, preserving evidence
  tiers.
- **External tools:** LLDB, QBDI, Ghidra P-code, native interception.
- **Consequences:** fewer harnesses and record schemas.
- **Risks:** conflating actual, emulated and synthetic evidence.
- **Preservation:** explicit evidence tier, register/memory observations,
  negative and unsupported cases.
- **Dependencies:** D1, B1.
- **Confidence:** medium.

### D3 — Function oracle

- **Responsibility:** input preparation, original/candidate execution,
  observation comparison, function qualification integration.
- **Current:** `oracle/recorder/` (5,342), `oracle/function/` (1,366),
  `oracle/certify/` (1,559), `reverse_engineering/reconstruction_diff.py`
  (779), `reconstruction_pilot.py` (564), analysis reconstruction (470).
- **Current / post-R5 / target / saving:** 10,221 / 10,221 / 1,400 / 8,821.
- **Main lever:** one function fixture/recorder/replay/certify owner; retire
  duplicate synthetic and recorded drivers; reuse the typed comparison engine.
- **Surviving owner:** `oracle/` consolidated around the existing recorder and
  certification contract.
- **External tools:** existing native recorder, P-code, JSON.
- **Consequences:** one function evidence contract; explicit tiers.
- **Risks:** losing byte-level qualification or the 414-case corpus identity.
- **Preservation:** exact before/after bytes, register observations, corpus and
  transcript identities, negative and diversity limits.
- **Dependencies:** D1, D2, C3, C4.
- **Confidence:** medium.

### D4 — Oracle-specific orchestration

- **Responsibility:** historical oracle promotion workflow.
- **Current:** `automation/oracle_promote.py` (419).
- **Current / post-R5 / target / saving:** 419 / 419 / 0 / 419.
- **Main lever:** fold promotion into the function oracle and case/evidence
  owner; archive the historical workflow.
- **Surviving owner:** D3/C1.
- **External tools:** none.
- **Consequences:** no oracle-specific orchestration layer.
- **Risks:** losing promotion provenance.
- **Preservation:** pinned receipts and historical outcomes.
- **Dependencies:** D3, C1.
- **Confidence:** high.

### E1 — Scientific tool interface

- **Responsibility:** public scientific tools for RE/knowledge, capture/replay,
  comparison/qualification and profiling.
- **Current:** `automation/agent_tools.py` (1,738), `next_blocker.py` (907),
  `call_chain.py` (93), plus DSH catalog adapter.
- **Current / post-R5 / target / saving:** 2,738 / 2,738 / 600 / 2,138.
- **Main lever:** one thin catalog over the actual functional owners; remove
  duplicated dispatch/description logic; rename milestone language in help and
  reasons.
- **Surviving owner:** `automation/agent_tools.py` as the single public tool
  facade, with implementations in their functional owners.
- **External tools:** Python argparse/JSON, DSH tool registration.
- **Consequences:** stable tool names and envelopes; no per-milestone commands.
- **Risks:** breaking supported CLI/DSH consumers during migration.
- **Preservation:** tool envelopes, exit behavior, bounded output and existing
  operation compatibility until consumers migrate.
- **Dependencies:** all tool owners, E2.
- **Confidence:** high.

### E2 — Native DSH integration

- **Responsibility:** workspace preparation, tool registration, bounded
  execution, Git checkpoint/recovery.
- **Current:** `dsh/` (829 including tests), `dsh_profile.py` (150),
  `dsh_receipts.py` (205), `candidate_snapshot.py` (465).
- **Current / post-R5 / target / saving:** 1,376 / 1,376 / 900 / 476.
- **Main lever:** keep a thin launcher and plugins; DSH owns scheduling and
  continuation; remove any remaining project-side lifecycle duplication.
- **Surviving owner:** `dsh/`.
- **External tools:** DSH.
- **Consequences:** no competing scheduler or goal controller.
- **Risks:** lifecycle parity and checkpoint safety.
- **Preservation:** bounded execution, workspace isolation, checkpoint
  recovery and independent qualification.
- **Dependencies:** supported DSH release.
- **Confidence:** medium–high.

### E3 — Historical campaign orchestration

- **Responsibility:** historical campaign drivers, acceptance wrappers and
  frozen duplicate hosts.
- **Current:** `campaigns/` (6,071), `autonomous_runner.py` (1,029),
  `campaign_guard.py` (56).
- **Current / post-R5 / target / saving:** 7,156 / 7,156 / 0 / 7,156.
- **Main lever:** archive findings and manifests; remove active campaign
  wrappers after R6/R7 evidence recovery; merge any remaining launch guard into
  B2.
- **Surviving owner:** none active; pinned Git and evidence retention.
- **External tools:** none.
- **Consequences:** one autonomous path through DSH and the scientific tools.
- **Risks:** losing reproduction or historical, case-specific acceptance.
- **Preservation:** manifest and case identities, pinned revisions, negative
  results and recovery instructions.
- **Dependencies:** R6/R7, evidence retention.
- **Confidence:** high.

### F1 — Profiling and performance attribution

- **Responsibility:** workload definition, frame timing, CPU/thread, GPU,
  power, engine/renderer attribution, statistical comparison and reporting.
- **Current:** `eu4_benchmark.py` (1,123), frame counter (355), `eu4_gfx_perf`
  (450), `eu4_diagnostic` (1,517), thread CPU (656), CPU reconcile (553), R0-M
  probe/session (≈2,500), analysis tools (1,402), cache-profile evidence (794).
- **Current / post-R5 / target / saving:** 8,079 / 8,079 / 2,200 / 5,879.
- **Main lever:** one measurement/attribution owner; retain frame timing,
  libproc thread CPU, powermetrics power, Metal completion timing and useful
  engine/renderer attribution; migrate generic measurement to Instruments,
  Metal tools and `powermetrics`.
- **Surviving owner:** `benchmark/` profiling modules and one attribution
  report path.
- **External tools:** Instruments, Metal profiling/diagnostic tools,
  `powermetrics`, OS process/thread APIs, NumPy.
- **Consequences:** removal of the R0-M special-purpose protocol and duplicate
  analysis scripts while preserving measured artifacts and provenance.
- **Risks:** losing attribution, power-measurement correctness or comparable
  baselines.
- **Preservation:** workload identity, environment, frame-time distribution,
  CPU/GPU/power quantities and controlled comparison.
- **Dependencies:** A1, B1.
- **Confidence:** medium.

### F2 — General repository tooling

- **Responsibility:** test runner/profiles, native build support, repository
  audit/CI guards.
- **Current:** `test_runner.py` (940), `test_profiles.py` (397),
  `native_build.py` (239), `replay_host_dependencies.py` (362),
  `python_runtime.py` (269), `tooling/common/` (1,537), CI/hooks.
- **Current / post-R5 / target / saving:** 4,136 / 4,136 / 300 / 3,836.
- **Main lever:** reuse `unittest`, Git and CI; retain only the project-specific
  offline profile, native dependency closure and evidence guards.
- **Surviving owner:** existing `tooling/common`, test runner and build helpers.
- **External tools:** `unittest`, Git, CI.
- **Consequences:** fewer custom runner features; one standard test path.
- **Risks:** losing offline-gate enforcement, build reuse or log handling.
- **Preservation:** mandatory offline coverage, build-failure distinction,
  artifact reuse after identical inputs.
- **Dependencies:** G.
- **Confidence:** high.

### F3 — Historical optimization experiments

- **Responsibility:** historical efficiency trials.
- **Current:** `analysis/harness-remediation/evidence/efficiency/trials.py`
  (243).
- **Current / post-R5 / target / saving:** 243 / 243 / 0 / 243.
- **Main lever:** preserve findings and remove the active experiment.
- **Surviving owner:** knowledge index and Git.
- **External tools:** none.
- **Consequences:** no historical trial code in the maintained tree.
- **Risks:** losing negative optimization results.
- **Preservation:** recorded findings and provenance.
- **Dependencies:** knowledge consolidation.
- **Confidence:** high.

### G1 — Renderer, capture and replay tests

- **Responsibility:** contracts for engine semantics, OpenGL, Metal, capture,
  replay, comparison and authentic cases.
- **Current:** 61,727 across 152 test modules and native hosts.
- **Current / post-R5 / target / saving:** 61,727 / 61,727 / 3,800 / 57,927.
- **Main lever:** consolidate native hosts, parameterize equivalent cases,
  share proven builds within one execution, and delete tests of retired
  wrappers. Retain state, ABI, lifetime, readback, authority and failure
  invariants.
- **Surviving owner:** the existing `tests/` layout, organized by functional
  contract rather than milestone.
- **External tools:** `unittest`, existing native compilers/hosts.
- **Consequences:** fewer test modules and hosts; same behavioral invariants.
- **Risks:** deleting unique negative coverage or authentic case identities.
- **Preservation:** exact pixel/state negatives, omission controls, missing
  observations, unsupported states and current qualified scopes.
- **Dependencies:** A–F consolidation.
- **Confidence:** medium.

### G2 — Reverse engineering and function tests

- **Responsibility:** engine semantic contracts, function oracle and ABI
  contracts.
- **Current:** 19,904.
- **Current / post-R5 / target / saving:** 19,904 / 19,904 / 1,800 / 18,104.
- **Main lever:** consolidate corpus/ABI harnesses; parameterize rows; retain
  byte-level and evidence-tier negatives.
- **Surviving owner:** `tests/` RE and oracle modules.
- **External tools:** existing corpus and native harnesses.
- **Consequences:** fewer duplicated harnesses.
- **Risks:** losing corpus diversity or negative cases.
- **Preservation:** exact bytes, registers, tier separation and diversity
  limits.
- **Dependencies:** D1–D3.
- **Confidence:** medium.

### G3 — Agent and qualification tests

- **Responsibility:** qualification invariants and agent integration.
- **Current:** 10,096.
- **Current / post-R5 / target / saving:** 10,096 / 10,096 / 900 / 9,196.
- **Main lever:** test the one tool interface and one qualification authority;
  retire campaign and retired-runner tests; retain independence, cancellation,
  sandbox and fail-closed negatives.
- **Surviving owner:** `tests/` qualification and integration modules.
- **External tools:** `unittest`, existing DSH test seam.
- **Consequences:** fewer workflow tests.
- **Risks:** losing trust-boundary coverage.
- **Preservation:** candidate independence, cancellation, negative receipts and
  policy refusal.
- **Dependencies:** C4, E1, E2.
- **Confidence:** high.

### G4 — Profiling and other tests

- **Responsibility:** profiling contracts and general tooling.
- **Current:** 4,655.
- **Current / post-R5 / target / saving:** 4,655 / 4,655 / 1,100 / 3,555.
- **Main lever:** test measurement mechanics and failure handling, not every
  historical experiment; reuse the standard runner.
- **Surviving owner:** `tests/` profiling/tooling modules.
- **External tools:** `unittest`.
- **Consequences:** fewer historical experiment tests.
- **Risks:** losing CPU/power reconciliation negatives.
- **Preservation:** measurement identity, unavailable-counter handling and
  reconciliation failure modes.
- **Dependencies:** F1, F2.
- **Confidence:** high.

## 6. Dispositions of major implementations

| Disposition | Meaning |
| --- | --- |
| Retain | Necessary maintained functionality |
| Simplify | Same capability through a more compact implementation |
| Consolidate | Merge overlapping capabilities into a common owner |
| Generalize | Extend an existing owner to support additional cases |
| Replace | Use a simpler implementation or an established external tool |
| Convert to data | Represent historical behavior through cases or declarative inputs |
| Archive | Preserve historical reproduction without active maintenance |
| Remove | No remaining useful capability or reproduction requirement |

Zero target LOC for a historical domain means that no separate maintained
implementation survives. It does not mean that useful underlying functionality
may disappear; the capability either moves to a canonical owner or remains
recoverable with its evidence and findings.

| Current implementation | Disposition | Functional owner | Intended action and retirement condition |
| --- | --- | --- | --- |
| `renderer/metal/eu4_gfx_frame_replay.mm` (7,115) | Simplify / Consolidate | A1 | Keep one Metal execution path; split only where state, attachment and synchronization responsibilities become independently testable |
| `renderer/metal/eu4_gfx_generic_draw.mm` (2,638) | Consolidate | A1 | Merge into the common draw encoder; preserve exact state and draw behavior |
| `renderer/integration/eu4_gfx_init.mm` (3,735) | Consolidate | A5 | Retain one ABI seam; retire duplicate initialization and route layers after live/offline sharing |
| `benchmark/eu4_gfx_frame_trace.c` (10,048) | Consolidate | B1 | Fold into the common observation system; convert historical format branches to functional capabilities |
| `automation/gfx_independent_replay.py` (4,084) | Consolidate | C2 | Merge with the replay owner; keep independent comparison authority in C4 |
| `automation/gfx_frame.py` (4,317) | Consolidate | C2 | Keep build/translate/replay primitives; remove duplicate case and report projections |
| `automation/gfx_replay_case.py` (2,819) | Simplify | C1 | Reuse the case/manifest owner; remove duplicate path, hash and budget checks |
| `automation/gfx_frame_graph.py` (2,455) | Consolidate | C1 | Keep graph verification; merge materialization into the case owner |
| `automation/agent_tools.py` (1,738) | Simplify | E1 | Keep one catalog; move descriptions and dispatch to functional owners where practical |
| `automation/dsh_bridge.py` | Removed | E2 | Retired in R5a; recover at `3db24b6d` for historical reproduction; do not reintroduce |
| `benchmark/eu4_frame_model.py` | Removed | F1 | Retired in R5b; recover at `1a016ea1`; preserve recorded Phase C conclusions |
| `oracle/slice/`, `oracle/function_agent/` | Removed | D3 | Retired synthetic agent execution; recover at `10afc9ab`; do not reintroduce as a second agent |
| `campaigns/eu4-m4/`, `eu4-m5/`, `eu4-l32b-*/`, `eu4-p52a-closure/` | Archive / Remove | E3 | Preserve manifests/cases; remove active wrappers after R6/R7 evidence recovery |
| `automation/gfx_draw_accept.py` | Remove after migration | C4 | Superseded by the protected qualifier after case coverage transfers |
| `automation/gfx_draw_accept_v2.py` | Simplify | C4 | Retain validated/provisional/missing semantics in the one qualifier; remove duplicated controller |
| `automation/gfx_dual_run.py` | Consolidate | C4/C2 | Retain alignment and dump primitives; remove campaign coordinator role |
| `automation/acceptance.py`, `gfx_contract_accept.py`, `gfx_contract_runner.py`, `gfx_infra_accept.py` | Consolidate / Remove | C4 | Fold reusable checks into one qualification authority; retire wrapper checkers |
| `benchmark/r0_*.py`, `benchmark/eu4_r0_*.c/.h` | Generalize / Simplify | F1/B1 | Preserve the measurement protocol as data/constants; rename to functional measurement roles; retain historical artifacts |
| `automation/m7_continuous.py` | Rename / Consolidate | C2 | Express as sequence replay; historical case IDs remain data |
| `automation/m6_live_capture.py`, `m6_live_accept.py` | Consolidate | B1/C4 | Fold into capture/session and qualification; retire M6-specific acceptance |
| `automation/m5_replay.py`, `m6_compare.py`, `m6_frame.py` | Remove | C2 | Six-line compatibility shims; retire after their last callers migrate |
| `analysis/metal-stage-d/`, `analysis/gfx-shader/` | Archive | A6 | Keep findings; remove active copies |
| `analysis/harness-remediation/evidence/efficiency/trials.py` | Archive | F3 | Preserve negative efficiency findings |
| `tooling/common/repo_*`, doc/link/tracked-path guards | Retain | F2 | Keep repository audit and CI guards; no new governance engine |

## 7. Existing functionality-driven violations

The following are the major current violations. Historical identifiers in
evidence, case identities and reports are not violations.

| Location or family | Classification | Functional owner | Direction |
| --- | --- | --- | --- |
| `automation/m7_continuous.py` | Active functionality with historically driven naming | C2 | Rename and consolidate as sequence replay; case IDs remain data |
| `automation/m6_live_capture.py`, `m6_live_accept.py` | Active functionality with historically driven naming / compatibility adapter | B1, C4 | Fold into capture/session and independent qualification |
| `automation/m5_replay.py`, `m6_compare.py`, `m6_frame.py` | Transitional compatibility adapters | C2 | Retire after callers migrate; no new functionality behind the aliases |
| `benchmark/r0_*.py`, `benchmark/eu4_r0_*.c/.h`, `analysis/tools/r0_stack_analyze.py` | Active functionality with historically driven naming | F1, B1 | Generalize measurement/observation roles; keep R0-M artifacts and protocol as evidence |
| `automation/gfx_draw_accept*.py`, `gfx_contract_*.py`, `gfx_infra_accept.py`, `gfx_dual_run.py`, `acceptance.py` | Duplicate historical implementation / active naming | C4 | Consolidate into one qualifier; retain authority and failure semantics |
| `campaigns/eu4-*` and frozen duplicate hosts | Obsolete historical workflow and duplicate implementation | E3 | Archive evidence and remove active wrappers after R6/R7 |
| `automation/agent_tools.py` M7 help/reason strings | Active functionality with historically driven naming | E1 | Describe frame/sequence/diagnosis by function |
| `automation/test_profiles.py`, `test_runner.py` milestone docstrings | Historical provenance in active code | F2 | Replace with functional descriptions; retain historical rationale in Git |
| `tests/test_m4_accept.py`, `test_m5_accept.py`, `test_m6_*`, `test_m7_*`, `test_r0_*` | Active tests with historically driven naming; case identities are legitimate data | G1/G2/G4 | Consolidate by functional contract; keep case IDs and evidence |
| `oracle/recorder/epoch.py` R0-M protocol naming | Active functionality with historically driven naming / compatibility | D3 | Generalize the epoch protocol or retain it as declared measurement data; no second protocol |
| `renderer/gl/eu4_gfx_draw_control.c`, `renderer/metal/eu4_gfx_frame_replay.mm`, `benchmark/eu4_gfx_logical_capture.mm` milestone comments | Historical provenance inside maintained code | A1/A3/B1 | Comments may retain provenance; behavior must not branch on milestone identity |
| `analysis/m4`, `analysis/m5`, `analysis/m6`, `analysis/m7`, `results/`, historical plans and reports | Historical evidence or provenance | Preserve | Do not rewrite; link canonical findings |

`reconstruction_trace/`, `reverse_engineering/` and `dsh/` contain no maintained
milestone-named top-level modules; their milestone references, where present,
are provenance or test data. A purely cosmetic repository-wide rename is not
the migration. The required
sequence is: identify the permanent capability; identify all implementations;
select the canonical owner; consolidate; migrate consumers; retire redundant
implementations; then apply functional naming. Transitional adapters need a
specific consumer and a retirement condition, and must not become permanent
layers.

## 8. Scientific preservation and regression requirements

LOC contraction may not sacrifice:

- Original EU4 reverse-engineering capability and executable/evidence identity.
- Ghidra pseudocode and static analysis access.
- Dynamic function observations, ABI and byte-level qualification.
- Authentic selected-draw capture and full-frame/continuous observation.
- Offline OpenGL and Metal replay, and future live OpenGL/Metal execution.
- Differential state and attachment comparison and first-divergence
  localization.
- Independent qualification and meaningful profiling/attribution.
- Autonomous reconstruction, Git recovery and scientific knowledge.

Test reduction follows functionality consolidation. Do not delete meaningful
independent behavioral invariants merely because the test suite exceeds its
allocation. Prefer shared parameterized tests and declarative cases. Preserve
scientifically important negative tests, including missing observations,
altered inputs, state-only divergences and false-success mechanisms.

Current operational availability is distinct from historical reproducibility.
Archiving an implementation is insufficient if its capability remains necessary
for new investigations. Unique scientific evidence and findings remain
recoverable and linked.

## 9. Documentation and evidence budget

| Category | Current | Policy |
| --- | ---: | --- |
| Maintained source | 260,372 LOC | Primary 30,000 LOC target |
| Documentation | 43,851 lines / 431 files | Not subject to the source target; consolidate duplicates |
| Scientific knowledge and evidence | 58,537,547 bytes / 856 paths | Not subject to the source target; preserve identity and provenance |
| Declarative regression inputs and captures | Included in evidence/data | Not source; preserve required cases |
| Third-party dependencies | 0 separately vendored paths detected at R0 | Not counted; no relocation of custom code into dependencies |
| Generated outputs | Included in evidence/data | Regenerate, do not hand-edit |

Knowledge is organized by function and component, not milestone. Positive and
negative findings are preserved. Historical prose may be archived where unique
findings are captured canonically and the original report remains recoverable.
No arbitrary size-reduction target is imposed on irreplaceable evidence.

Moving active code into an archive directory is not a reduction. Code remains
maintained if current runtime or normal validation depends on it. An external
dependency is not a legitimate reduction if it merely relocates custom project
implementation elsewhere to evade the budget.

## 10. Largest contraction work packages

These are potential future work packages, not implementation PRs. Savings are
current minus target; dependencies and risk are architectural, not a schedule.

| Package | Nodes | Current → target | Saving | Main risk / prerequisite |
| --- | --- | ---: | ---: | --- |
| Consolidate the maintained test suite | G1–G4 | 96,382 → 7,600 | 88,782 | Unique negative coverage; depends on A–F consolidation |
| Unify capture and observation | B1 | 34,609 → 2,700 | 31,909 | Rare observables and capture health; largest production package |
| One evidence and case representation | C1 | 12,991 → 900 | 12,091 | Case portability and provenance |
| Thin static-RE adapter over Ghidra/index | D1 | 12,962 → 1,300 | 11,662 | Unique historical exports; pinned corpus |
| One independent qualifier | C4 | 10,651 → 800 | 9,851 | Independence and mandatory coverage |
| One Metal execution backend | A1 | 13,156 → 3,400 | 9,756 | Scoped M4/M5/M6 behavior |
| One replay interface | C2 | 10,143 → 1,000 | 9,143 | Sequence and checkpoint semantics |
| One function oracle | D3 | 10,221 → 1,400 | 8,821 | Byte-level corpus and tier separation |
| Profiling consolidation | F1, F2 | 12,215 → 2,500 | 9,715 | Attribution and power correctness |
| Retire campaign orchestration | E3 | 7,156 → 0 | 7,156 | Evidence reproduction; R6/R7 |
| Dynamic tracing consolidation | D2 | 8,251 → 800 | 7,451 | Actual/emulated/synthetic tier separation |
| One native ABI seam | A5 | 8,161 → 1,700 | 6,461 | Game stability and entry identity |
| One typed comparison engine | C3 | 7,326 → 700 | 6,626 | Exactness and missing-observation handling |
| Resources and shader consolidation | A2 | 4,772 → 1,200 | 3,572 | Shader identity and cache invalidation |
| Session/launch consolidation | B2 | 3,561 → 800 | 2,761 | Lease and termination safety |
| One scientific tool catalog | E1 | 2,738 → 600 | 2,138 | CLI/DSH consumer compatibility |
| Archive historical renderer prototypes | A6 | 1,226 → 0 | 1,226 | Findings preservation |
| Faithful GL offline/live sharing | A3 | 1,646 → 900 | 746 | Qualified offscreen scope |
| Remove oracle orchestration | D4 | 419 → 0 | 419 | Promotion provenance |
| Remove historical optimization trials | F3 | 243 → 0 | 243 | Negative findings |

## 11. Reproduction and validation

### 11.1 Census reproduction

From the pinned checkout:

```sh
git checkout --detach e5089a3e35fd8b41f5bc304b27e5216c7462255a
python3.14 - <<'PY'
import csv, io
from pathlib import Path
from tooling.common import repo_audit, repo_lifecycle
from tooling.common.repo_snapshot import RepoSnapshot

root = Path.cwd()
pin = "e5089a3e35fd8b41f5bc304b27e5216c7462255a"
snapshot = RepoSnapshot.from_ref(root, pin)
files, _ = repo_audit.generate(root, pin, False, repo_lifecycle.DEFAULT_POLICY_PATH)
rows = list(csv.DictReader(io.StringIO(files["docs/repo-inventory.csv"])))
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
blobs = snapshot.read_many([r["path"] for r in rows if source(r["path"])], max_bytes=None)
total = sum(blobs[p].count(b"\n") + int(bool(blobs[p]) and not blobs[p].endswith(b"\n"))
            for p in blobs)
print(len(blobs), total)   # 672 260372
PY
```

Functional attribution uses the ownership rules in [§1.2](#12-ownership-rule-and-exceptions)
and the path families in [§4](#4-functional-tree-and-target-allocation). The
temporary classifier is not maintained in the repository because it is a
one-time census; the rules and totals are recorded here so a later revision can
repeat the measurement consistently.

### 11.2 Reconciliation checks

- Parent and child target rows sum to 29,500.
- Production, enabling and test subtotals sum to the source total.
- Each current path has one primary owner; the leaf sum equals 260,372.
- No R5 delta is counted twice; all R5 branches are merged.
- Documentation, evidence and generated data are excluded from the source
  target and reported separately.

### 11.3 Validation performed for this document

- `python3.14 -m tooling.common.check_doc_links` on the changed documentation.
- Census reproduction at the pinned commit yields 672 source files and 260,372
  authored physical lines.
- No runtime, CI, schema, build or application framework was added.
- No test, capture or qualification behavior was changed.

## 12. Open issues and decisions

### 12.1 Nodes whose targets may be insufficient

No target is demonstrated insufficient at this time, but the following carry
the highest uncertainty:

- **G1–G4 (7,600):** the largest risk. Retaining every meaningful negative,
  authentic case and native failure invariant may exceed this allocation. A
  credible range is 7,600–12,000. If the invariants cannot fit, expose the gap
  and seek operator approval rather than deleting coverage.
- **B1 (2,700):** one observation system may need more than 2,700 lines to
  preserve all required observables and capture health. A credible range is
  2,700–5,000. External capture tools may absorb generic API tracing, but
  EU4-specific state and selected-draw semantics remain custom.
- **A4 (300):** target exceeds current because additional reconstructed
  semantics are expected; this is growth, not savings.
- **C4 (800):** one qualifier may need more for durable sandbox, policy and
  receipt handling. Independence must not be traded for LOC.
- **F1 (2,200):** meaningful engine/renderer attribution may exceed a
  minimal measurement layer. The 2,000–4,000 operator range is the budget
  envelope; the initial allocation is 2,200.

If these risks materialize, the budget must show the resulting gap and the
reconciled alternative. The total must not be silently increased.

### 12.2 Unresolved functional-preservation risks

- Unique negative tests may be lost during G consolidation.
- Rare capture observables and capture-health distinctions may be lost during
  B1 consolidation.
- RE extraction pipelines may contain behavior not reproducible through the
  current Ghidra index.
- Live renderer replacement requires engine semantics not budgeted here.
- No qualification policy exists yet for optimized Metal.
- Missing evidence (function-oracle raw transcripts, M7 present 615) remains
  an external recovery dependency.

### 12.3 Decisions made without explicit operator guidance

- Pinned `e5089a3e35fd8b41f5bc304b27e5216c7462255a` as the measurement baseline.
- Treated all merged R5 work as the post-R5 state; no R5 delta remains.
- Used the strict accounting split: scientific production is A only; B–F are
  enabling infrastructure; G is tests.
- Partitioned the operator-provided parent targets into the target leaves in
  §4.
- Attributed mixed modules to a dominant owner rather than inventing precision.
- Used `10afc9ab`, `3db24b6d` and `1a016ea1` as historical recovery pins for
  retired R5-era modules.
- Did not add a census CSV or maintained accounting subsystem.
- Did not change runtime code, tests, CI or qualification behavior.

### 12.4 Architectural contradictions resolved

- The strategy document was described as canonical for architecture while a
  separate permanent architecture is now required. The architecture owns
  permanent decisions; the strategy owns near-term ordering and links here.
- The roadmap pointed to the strategy as the canonical roadmap. It now points
  to the architecture for permanent functionality and to the strategy for
  near-term priorities.
- The status document described R5 as future work after R5 had merged. It now
  points to the contraction programme after R5.
- The conventions document described legacy path responsibilities as current.
  It now distinguishes target functional ownership from migration-era paths.
- Metal case-bound replays existed before general GL equivalence. The
  architecture keeps those as scoped diagnostic/faithful evidence and does not
  present them as general equivalence.
