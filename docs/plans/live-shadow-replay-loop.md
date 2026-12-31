# G-first live shadow and offline replay

**Target design only.** This roadmap grants no implementation, budget,
live-session, validator or cutover approval. The [current operating rules](../../AGENTS.md)
remain in force. Each phase requires prior [§8 approval](../../AGENTS.md#8-growth-approval).

Build the smallest loop that can discover a real rendering defect, reproduce
it offline, correct it and verify the correction in EU4. Add capabilities
when a measured limitation or observed failure calls for them. Preserve
isolation, evidence integrity and candidate-produced state from the first
experiment.

## Migration order

The [G completion criteria](../architecture.md#complete-g-before-resuming-metal-migration)
govern both loops. The phases below deliver the harness. Completing a harness
phase never authorizes Metal migration.

1. **Reconstruct G first.** Run authentic original OpenGL (O) with reconstructed
   OpenGL (G) as the shadow. Preserve the existing Metal (M) implementation
   and controls. Adapt their integration only as needed. Review every rendering
   boundary, exact O/G proof for all required replacements and clean cumulative
   execution across the agreed situations before opening M work.
2. **Resume M after that review.** Reuse the loop with M as the shadow. O
   remains the live reference. Use verified G read-only to understand and
   localize differences. Establish applicable G/M and direct O/M agreement.
   Investigate suspected G defects against O. A confirmed G gap suspends
   affected M work until a separate G run corrects it and the affected
   evidence has been revalidated and reviewed.

Bind one mode per session. A clean shadow run covers the exercised situations.
Exclusive M execution and [independent qualification](../architecture.md#qualification)
remain separate requirements.

## Architecture flow

```mermaid
flowchart TD
  subgraph outer["Outer Loop · live EU4"]
    live["O drives EU4 alongside the selected shadow"] --> issue{"Discrepancy detected?"}
    issue -->|Yes| retain["Retain the first trigger and finish the O frame if possible"]
    issue -->|No| settle["Settle the launch and verify restoration"]
    retain --> settle
    settle -->|Verified clean run| more{"More configured situations?"}
    more -->|Yes| live
    more -->|No| clean["Report observed coverage"]
  end
  settle -->|Failed restoration or incomplete evidence| halt["Checkpoint and escalate"]
  settle -->|Verified discrepancy| repeatQ{"Immediate repeat after a pass?"}
  repeatQ -->|Yes| halt
  repeatQ -->|No| build["Build the scenario from the recorded prefix"]
  build --> repro{"Offline executor reproduces the same failure?"}
  repro -->|No| halt
  subgraph inner["Inner Loop · offline only"]
    edit["Inspect and edit the candidate"] --> check["Replay the active scenario"]
    check -->|Build failure or unresolved effect| edit
    check -->|Pass| regression["Replay prior passed scenarios for this mode"]
    regression -->|Regression| edit
    regression -->|Pass| receipt["Record trusted pass for this build"]
  end
  repro -->|Yes| edit
  edit -->|Blocked or budget exhausted| halt
  receipt --> live
```

The Outer Loop detects missing implementations and frame differences in
both modes. In G it also checks selected memory effects against O. Compare
consequential engine-visible and GPU effects in either mode as needed.
Stop shadow execution at the first discrepancy and let O continue recording.

The controller owns the deadline, checkpoints and escalation. A terminal
operational failure at any step stops execution and invokes the existing
cleanup and reporting rules. A clean run requires all requested observations
and verified settlement. The controller accepts a trusted pass only for the
current source and bound scenarios. It then verifies continued live
execution without repeating offline validation.

## Reuse and ownership

Start with the existing [implementation owners](../architecture.md#owners).
Separate candidate code from trusted instrumentation only where a function
needs an independent execution context or a narrower edit boundary.

| Existing implementation | Adaptation |
| --- | --- |
| `renderer/live/eu4_gl_live.cpp` and `eu4_metal_live.mm` | Reuse reconstructed function bodies. Separate access to process state, patch installation, window handling and process termination from callable rendering behavior as needed. |
| `renderer/engine/`, `renderer/gl/` and `renderer/metal/` | Maintain one implementation of shared recovered semantics. Reuse each backend's native resources, shaders, synchronization and submission strategy. |
| Live patcher, `tools/capture/` and trace observations | Reuse admitted sites, ABI knowledge and GPU readback to observe boundary inputs and original effects. |
| `tools/live_session.py` and `tools/original_process.py` | Keep lease, display and focus isolation, owned process cleanup, settings and save restoration, and receipts with their current owners. |
| `validation/live_host.mm` and the existing replay host | Extend direct calls to compiled candidate functions for boundary replay. Keep canonical workload replay for backend and shader diagnosis. |
| Shared observation schedule, `tools/compare.py` and `validation/function_compare.py` | Reuse logical resource identities, normalized pixels, effect contracts, provenance and regression controls across both modes. |
| DSH and existing research tools | Reuse model execution, confinement, pinned research, session history, deadlines, cancellation and checkpoints. |

The harness inventories direct GL callers, then accounts for indirect
dependencies, initialization, lifetimes and shutdown. Classify observed
behavior as retained, partially replaced or fully reconstructed. Preserve
compatible original work. Scaffold a missing replacement only after its ABI
and scope are established. Keep hooks and patch tables harness-owned.

### Live isolation

Start with in-process shadowing. O alone controls game state, the window and
presentation. Give the shadow independent mutable storage, resource lifetimes
and offscreen rendering, including a separate GL context for G. Preserve O's
context and bindings. Keep exclusive-M initialization and global GL traps out
of O's execution. Report a candidate refusal without terminating O.

If controls show interference, stop crediting affected observations. Evaluate
isolated candidate execution on the same recorded inputs before expanding the
in-process machinery. A shared process alone cannot establish equal inputs.

## Replay scenario contract

- **Record before the failure.** Retain a bounded prefix from initialization
  through the failing frame. Package it only for a detected issue. Include
  ordered calls, nesting, entry and caller RVAs, occurrence, arguments,
  external memory changes, resource lifetimes and required payloads.
  Track logical objects across pointer or handle reuse. Execute each nested
  effect exactly once.
- **Preserve causality.** Apply only demonstrated external changes to mixed
  structures. Preserve candidate writes, allocations and GPU contents across
  calls. Recreate predecessor state by executing the candidate. Keep original
  outputs out of candidate execution. Missing dependencies or exhausted
  capture bounds make the scenario incomplete.
- **Retain immutable O expectations.** Capture O frame pixels for each
  discrepancy. For a stub or mid-frame mismatch, also retain the first trigger,
  relevant O exit registers and memory for G, and applicable resource observations.
  Continue recording O through frame completion when safe. If the frame never
  completes, preserve bounded partial evidence and report the missing frame.
  Never award a frame pass for partial evidence.
- **Verify reproduction.** One offline executor calls the actual compiled
  functions without launching EU4. Before handoff, check the original failing
  candidate, corresponding inputs and predecessor execution, then match the
  logical boundary, occurrence, failure type and deterministic observations.
  A different mismatch or insufficient evidence requires escalation.
- **Continue within the scenario.** Once a correction exposes another missing
  function in the same frame, advance to that boundary using the retained
  inputs. Keep the scenario open until all required effects and regressions
  pass. An immediate recurrence of the same live failure after a trusted pass
  requires checkpointing and escalation using the same reproduction criteria.

### Evidence and decisions

Keep acquisition, corresponding inputs, measured agreement and proof scope
distinct. Use exact comparisons for each applicable effect.

| Evidence | Claim supported |
| --- | --- |
| CPU transition | Observed ABI, return values and engine-visible memory changes |
| Graphics operation | Observed API behavior where the operation itself matters |
| GPU resource | Contents of the corresponding resource at the required point, before later mutation |
| Frame | Full pixels of the corresponding completed presentation |

Start with the cheapest detector that exposes the issue. Add observations
when a consequential effect remains unverified. A later matching frame cannot
prove an earlier resolve. A local CPU result remains valid within its scope.
M can implement the same observable behavior with different internal storage
and native commands. Unresolved differences stay visible and block the
affected claim.

## Inner Loop tools and trust

The offline agent receives one verified failing scenario, the relevant source
and bounded diagnostics. Expose only the following tools.

| Tool | Responsibility |
| --- | --- |
| `read`, `grep`, `glob`, `edit`, `write` | G runs can edit G and recovered shared semantics, with M hidden. M runs can edit M and read G and shared semantics. Expose required public contracts read-only. Confine access by responsibility without moving whole trees. |
| `eu4_research` | Use pinned indexed research and bounded read-only disassembly of the original executable. |
| `inspect_scenario` | Show call inputs, state differences, resource history, shaders and pixel differences. Use retained O observations in either mode and offline G/M bisection where available. |
| `check_scenario` | Build the bound candidate, replay the active scenario, then run previously passed failure scenarios for that mode on the same build. Return diagnostics or a trusted receipt. |
| `escalate` | Report missing data, unsupported behavior, a suspected G defect or a blocker with its evidence. |

The agent cannot launch a shell or EU4, change hooks or validation rules,
or write expectations or receipts. Confine compiled candidate execution
separately from file tools. The trusted executor writes immutable receipts
bound to the candidate and shared dependencies, harness and
validator revisions, build environment, executed artifacts, scenario and
expectation digests, regression set and comparison rules. Reject stale or
tampered results. A development pass establishes only the tested correction.

## Phased implementation roadmap

For each phase, document reuse, adaptations, additions and retirements,
including expected and actual [source costs](../budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18)
and temporary overlap. Keep existing controls until their replacements
demonstrate the same protections. Use approved live sessions for authentic
checks.

### Phase 0 — Minimal Outer Loop

Start with one authentic situation and existing G functions. Reuse the
launch envelope and live patching. Detect a missing boundary or observed
mismatch, retain its identity and applicable O evidence, then settle safely.

**Exit check.** Detect a deliberate G defect. Verify O can finish the frame
without interference and the launch owner restores settings and saves,
preserves display isolation and reaps the process.

### Phase 1 — Capture and replay a failing scenario

Record the bounded prefix, package it on detection and reproduce the failure
through the shared offline executor. Start with straightforward storage and
full predecessor execution.

**Exit check.** Reproduce the same authentic failure offline. Show a correct
candidate passes. Reject a different failure, missing input and any attempt
to overwrite a candidate-produced effect with O state.

### Phase 2 — Verify one manual correction

Use an existing boundary such as `_GfxClear` or `_GfxResolve`. Inspect the
scenario, fix the candidate manually and rerun the same offline check.
This is an integration exercise using Phases 0 and 1.

**Exit check.** Demonstrate detection, reproduction and correction without
another live acquisition during editing. Re-enter EU4 and verify execution
continues beyond the original failure.

### Phase 3 — Minimal Inner Loop

Connect the constrained agent to that same correction path. Enforce active
scenario and regression checks, trusted outcomes, attempt and time limits,
and automatic return to live execution after a pass.

**Exit check.** The agent corrects a controlled G defect offline and passes
authentic revalidation. Verify a regression, stale receipt, prohibited write
or exhausted budget prevents advancement.

### Phase 4 — Test, expand and refine

Use observed problems to expand boundary coverage, scaffolding and GPU
observations. Exercise multiple pinned saves and paused and running gameplay
through admitted background-safe controls. Test multiple missing functions,
resource reuse, later mutation, repeated failures, cancellation, isolation
and restoration. Preserve M regression coverage while G reconstruction
continues.

Measure recording overhead, retained bytes, build and replay latency,
regression cost and verified progress per hour. Consider compression, pruning,
checkpoints or scheduling changes only after measurements show a need.
Recheck causality and reproduction after each optimization.

**Exit check.** Demonstrate reliable autonomous G progress across representative
situations, fail-closed evidence controls and bounded operational recovery.

### Phase 5 — Cut over and remove redundant functionality

After separate cutover approval, retire DSH's open-ended `/goal` orchestration
and manual `eu4_progress` interactions. Preserve applicable effect checks,
evidence invalidation, paired observation identities, operator CLIs and
independent qualification. Update `AGENTS.md`, `AGENTS.migration.md` and the
DSH operating guide, remove duplicate paths and reconcile source costs and
overlap.

**Exit check.** Demonstrate a single controller and shared scenario executor.
Name the surviving control for each retired obligation. Confirm checkpoints,
cancellation, scientific safeguards and restoration still work. Continue G
until its separate completion review permits M migration.
