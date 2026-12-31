# Hard-Coded Live-Shadow to Replay Migration Loop

**Status:** Target-design architectural roadmap only. Merging this document
authorizes no implementation, source-budget increase, live EU4 session,
validator revision, or execution-model change under
[AGENTS.md](../../AGENTS.md#8-growth-approval). Each phase below requires a
separate §8 approval before code changes begin. Permanent operating policy stays
in [AGENTS.md](../../AGENTS.md), the architecture summary is in
[docs/architecture.md](../architecture.md#intended-live-shadow-to-replay-loop),
and sibling plans are indexed in [docs/plans/README.md](README.md).

## Core Architectural Invariants

1. **Single fixed mode per run.** Each session is launched as either a **G run**
   or an **M run**—never both in the same run.
2. **In-process live shadow with O as the sole live authority (for both G and M).**
   One live EU4 process runs authentic **O** while shadowing calls into candidate
   G or candidate M, eliminating cross-run timing, RNG and animation
   non-determinism. **G** exists to make reverse-engineered semantics explicit,
   readable and verified against O as read-only semantic input for M (and
   optional offline functional equality checks); for the live shadow renderer,
   **O is the only authority**. In-process shadowing alongside O is strictly
   migration-time instrumentation per [AGENTS.md](../../AGENTS.md#1-objective);
   final production M remains exclusive Metal with zero operational GL
   dependency.
3. **Explicit in-scope function boundary.** The shadowed and replayed boundary
   is an explicit, harness-owned **in-scope function list** (initially all
   functions that directly interact with the OpenGL framework—not hard-coded to
   a `_Gfx*` naming prefix).
4. **Uniform completed-frame capture on discrepancy or unimplemented stub.**
   - **G run triggers:** unimplemented in-scope function hit, compared
     memory-state mismatch vs. O, or frame-pixel mismatch vs. O.
   - **M run triggers:** unimplemented in-scope function hit or frame-pixel
     mismatch vs. O (memory state is not a live trigger for M).
   - **In both G and M runs**, when an unimplemented in-scope function or
     mid-frame discrepancy is hit, **O finishes the current frame** and its
     frame pixels are captured; for **G runs**, O's respective exit memory and
     registers at that call are also captured.
5. **Strict loop separation.**
   - The **Outer Loop** runs **live EU4 only** (across configured saves and
     situations, including pause and unpause) and **never runs replay
     scenarios**.
   - The **Inner Loop** runs **offline replay scenarios only** (strictly
     focused on failures detected by the Outer Loop plus prior passed failure
     scenarios as regression) and **never launches live EU4**.
6. **Two self-contained candidate trees (`renderer/g/` and `renderer/m/`).**
   All live-shadow, hook, patching, scenario, replay and controller plumbing
   lives outside both trees and is invisible to the local agent.
   - **G run:** `renderer/g/` is visible and editable; `renderer/m/` is hidden.
   - **M run:** `renderer/g/` is **visible read-only** (`renderer/m/` may
     `#include` and reuse verified pure headers and helpers from `renderer/g/`);
     only `renderer/m/` (M boundary functions, Metal backend and shader
     translation) is editable.
7. **M-vs-G-bug non-blocking rule and escalation.** Because O is M's live
   authority, if M suspects a bug in read-only `renderer/g/`, M does not
   block—it implements O-faithful behavior inside `renderer/m/` and logs a
   non-blocking diagnostic note. `outer_controller` halts, checkpoints and
   escalates to the operator on:
   - a scenario failing to reproduce the live discrepancy before handoff,
   - an immediate repeat of the same live discrepancy after an Inner Loop pass,
   - Inner Loop attempt/time budget exhaustion or explicit agent `escalate`, or
   - an operational or harness failure.
8. **Controller lifecycle.** An explicit small controller in code drives both
   loops (invoking a constrained local agent session per scenario by reusing
   DSH's model/tool runtime or a minimal CLI agent runner), designed to
   eventually **retire** DSH's open-ended `/goal` and `eu4_progress`
   orchestration rather than running two parallel agent controllers.

## Architecture Flow

```mermaid
flowchart TD
  subgraph outer["Outer Loop: Live EU4 + In-Process Shadow (fixed mode: G or M; authority: O)"]
    live["Run live EU4 across configured save(s) / pause & unpause"]
    disc{"First discrepancy?"}
    done["Outer loop clean (all configured live runs passed; not qualification)"]
    repeat{"Same live discrepancy immediately repeated?"}
    build_sc["Finish frame on O & build replay scenario (O pixels; + O memory/registers for G)"]
    repro{"Scenario reproduces failure?"}
    invoke["Invoke Inner Loop with verified failing scenario"]
    check_res{"Inner loop returned trusted passed?"}
    esc["Stop, checkpoint & escalate to operator"]

    live --> disc
    disc -- "No" --> done
    disc -- "Yes" --> repeat
    repeat -- "Yes (incomplete capture)" --> esc
    repeat -- "No" --> build_sc --> repro
    repro -- "No" --> esc
    repro -- "Yes" --> invoke --> check_res
    check_res -- "Yes" --> live
    check_res -- "No" --> esc
  end

  subgraph inner["Inner Loop: Offline Replay Only (constrained local agent, no bash)"]
    agent["Agent investigates & edits (G: g/ RW; M: g/ RO + m/ RW)"]
    val["Replay validator (check_scenario): build + active scenario -> prior scenarios"]
    store[("Trusted receipt store (uneditable by agent)")]
    inner_done{"Trusted outcome == passed?"}
    ret_pass["Return passed"]
    ret_esc["Return escalated / budget exhausted"]

    agent --> val --> store --> inner_done
    inner_done -- "No (within budget)" --> agent
    inner_done -- "Yes" --> ret_pass
    agent -- "escalate / budget exhausted" --> ret_esc
  end

  invoke -. "calls" .-> agent
  ret_pass -. "returns" .-> check_res
  ret_esc -. "returns" .-> check_res
```

## Replay Scenario Contract

- **Boundary:** Explicit harness-owned in-scope function list. The offline
  replay host invokes the candidate's actual compiled G or M boundary functions
  directly—no EU4 process and no artificial state-hydration path.
- **Temporal scope and inputs:** Prefix boundary-call stream from init through
  the failing frame, containing:
  - ordered in-scope calls (exact function RVA, normalized symbol, scalar and
    register arguments, and O-to-candidate handle/pointer mappings),
  - content-addressed, deduplicated binary blobs (vertex/index buffers, texture
    payloads and shader sources),
  - per-call entry memory deltas for engine-owned structs mutated outside the
    boundary between calls, and
  - optional dependency pruning of dead prior-frame draws for deep frames,
    always gated by the mandatory pre-handoff reproduction check.
- **Immutable expected O observation (sole pass/fail authority):**
  - G memory or stub trigger → O's exit registers and compared memory regions
    (with pointer/handle identity normalization) plus O's frame pixels at the
    completed frame boundary.
  - G or M pixel trigger (and M stub trigger) → O's exact frame pixels at the
    completed frame boundary.
- **Pre-handoff self-verification:** `scenario_builder` must replay the
  constructed scenario against the current candidate and confirm it reproduces
  the detected live discrepancy before handoff; otherwise `outer_controller`
  escalates immediately.
- **Diagnostic localization (`inspect_scenario`):** Exposes call, input and diff
  inspection, plus free offline **G-vs-M intermediate draw/target bisection** in
  M runs (diagnostic aid only; O's frame pixels remain the sole pass/fail
  authority) and optional failing-frame O target/draw snapshots in G runs.

## Tool and Component Capabilities

### Outer Loop Components (Harness-Owned Only — Never Exposed to Local Agent)

| Component | Responsibility | Inputs / Scope | Outputs & Trust Boundary |
| --- | --- | --- | --- |
| `live_shadow_runner` | Runs live authentic EU4 in-process with O as sole authority and candidate G or M shadowing the explicit in-scope function list across configured live situations/saves (including pause and unpause). Reuses `tools/live_session.py` and `tools/original_process.py` for host lease, BetterDisplay isolation, focus guard, settings/save restoration and process cleanup. | Fixed mode (`g` or `m`), configured save/situation sequence, compiled `x86_64` candidate live library, pinned EU4 binary and in-scope function table. | Returns `clean` (all configured live runs completed with zero discrepancies), `discrepancy` (first trigger metadata + recorded call/memory/blob stream through completed O frame + O frame pixels [+ O exit memory/registers for G]), or `operational_failure`. Stops immediately on isolation or cleanup failure. |
| `stub_scaffolder` | Pre-generates or auto-scaffolds declarative stubs and shadow hooks for in-scope functions that have not yet been reconstructed, outside the agent's editable tree (placing only the stub function body inside `renderer/g/` or `renderer/m/`). | Explicit in-scope function list (RVA, signature, normalized symbol) and detected unimplemented call. | Ready-to-edit stub file in the active candidate tree plus wired shadow hook in harness plumbing; agent never edits hook/patch tables. |
| `scenario_builder` | Packages a detected live failure into an immutable boundary-call-stream replay scenario (content-addressed blobs, handle mappings, entry memory deltas, optional dead-draw pruning, immutable O expected observation) and runs a mandatory pre-handoff reproduction check against the current candidate. | Raw live-shadow discrepancy capture plus current candidate replay binary. | Verified failing `S_active` bundle stored in harness-owned read-only storage, or `reproduction_failed` (causing immediate Outer Loop escalation). |
| `outer_controller` | Hard-coded outer state machine owning mode selection, live-shadow invocation, repeat-discrepancy detection (halting if the exact same live discrepancy recurs immediately after an Inner Loop pass), Inner Loop invocation/timeout/budget enforcement, Git checkpointing and operator escalation reports. | Launch bindings (mode, saves, deadline, budgets), `live_shadow_runner`, `scenario_builder` and trusted receipt store. | Deterministic transitions: invokes Inner Loop on verified failing scenario; re-runs `live_shadow_runner` only when Inner Loop returns trusted `passed` (never re-runs replay itself); stops cleanly with structured report on `clean`, `escalated` or operational failure. |

### Inner Loop Tools (Constrained Local Agent Surface — Strictly Offline, No `bash`)

| Tool | Purpose & Capabilities | Confinement & Trust Boundary |
| --- | --- | --- |
| Mode-confined file tools (`read`, `grep`, `glob`, `edit`, `write`) | Inspect and edit reconstructed candidate source files. | **G run:** `renderer/g/` RW; `renderer/m/` and all harness/plumbing/tests/validation/docs hidden. **M run:** `renderer/g/` **RO** (M may `#include` pure verified headers/helpers from `renderer/g/`); `renderer/m/` RW; everything else hidden. Rejects symlinks escaping allowed roots, `.git` paths and trusted scenario/receipt storage. |
| `eu4_research` | Read-only static reverse engineering over the pinned original EU4 executable: indexed Ghidra pseudocode operations (`resolve`, `search_text`, `function`, `decompile`, `callers`, `callees`) **plus a new read-only `disassemble` operation** (bounded address/function disassembly of the pinned EU4 binary, replacing ad-hoc `bash` `llvm-objdump`). | Strictly read-only; executable and corpus identity pinned by the harness (agent cannot select binaries, paths or databases). |
| `inspect_scenario` | Read-only inspection of active failing scenario `S_active` and latest `check_scenario` failure diagnostics: trigger metadata, hit unimplemented stubs, bounded boundary-call/argument/struct/shader/resource inspection, differing registers and memory offsets/bytes (G), pixel diff stats/bounding boxes/diff PNG viewing (bounded image inspection). **Pixel localization:** free offline **G-vs-M intermediate draw/target bisection** in M runs (diagnostic only; O's frame pixels remain pass/fail authority), and optional failing-frame O target/draw snapshots in G runs. | Strictly read-only; cannot modify `S_active`, expected O observations or trusted receipts. |
| `check_scenario` *(Replay Scenario Validator)* | Takes no trust-sensitive arguments (always targets controller-bound `S_active` and current editable tree). Runs: (1) source hash of editable tree; (2) harness-owned build of offline replay host (plus `x86_64` live shadow dylib on pass); (3) replay of `S_active` directly against compiled candidate boundary functions (no EU4 process, no state-hydration path) checked against immutable O expected output; (4) **two-stage regression gate:** only when `S_active` passes, replays previously passed failure scenarios for the same mode (`S_1 … S_{k-1}`) against the same build; (5) writes an immutable source-bound receipt (`build_failed`, `failed`, `inconclusive`, `regression_failed` or `passed`) to the **trusted receipt store**. | Harness-owned execution and storage; receipt store is strictly uneditable by the agent. When `passed` is recorded for the current source hash, the Inner Loop terminates and returns `passed` to the Outer Loop (no redundant replay in the Outer Loop). |
| `escalate` | Terminates the Inner Loop early with a structured blocker report (`harness_limitation`, `insufficient_scenario_data`, `blocked`). Also supports a non-blocking diagnostic note option in M runs when M suspects a bug in read-only `renderer/g/` while implementing O-faithful behavior in `renderer/m/`. | Returns `escalated` to `outer_controller` for clean checkpoint and operator report; cannot weaken, skip or modify any gate. |

**Explicitly removed from the local agent:** `bash`, `eu4_capture`, `eu4_trace`,
`eu4_live_compare`, `eu4_progress`, `eu4_qualify`, `eu4_emulate`, `eu4_inspect`
(evidence-root inventory), `eu4_replay`, `eu4_compare`, `eu4_translate`,
`eu4_function_compare` and DSH `/goal` management tools.

## Phased Implementation Roadmap

Each phase is a separate PR track requiring prior operator approval under
[AGENTS.md](../../AGENTS.md#8-growth-approval) (including the §7 harness
budget accounting where applicable) before code changes begin.

### Phase 1 — Candidate G/M Tree Separation & In-Scope Auto-Stubbing

- **Scope:** Extract reconstructed G functions and helpers (`renderer/g/`) and
  reconstructed M functions plus Metal backend and shader translation
  (`renderer/m/`) out of `renderer/live/eu4_gl_live.cpp`,
  `renderer/live/eu4_metal_live.mm` and `renderer/engine/`. Keep hook, patching
  and shadow plumbing outside both trees. Allow `renderer/m/` to `#include`
  verified pure headers and helpers from `renderer/g/` read-only. Introduce the
  explicit harness-owned in-scope function list and `stub_scaffolder` so newly
  reached unimplemented calls enter the loop without the agent editing hook
  tables.
- **Verification:** Both Release architectures (`arm64` and `x86_64`) build;
  existing `eu4-live-host`, `tests.test_trace` and `tests.test_capture` remain
  green; zero behavioral change to independent qualification.
- **Gate:** §8 approval for tree layout and stub-scaffolding enabling code.

### Phase 2 — In-Process O-Authority Live Shadow & Self-Verifying Scenario Builder

- **Scope:** Implement `live_shadow_runner` (single fixed mode G or M,
  multi-save plus pause/unpause sequences, completed-frame O pixel capture and
  G exit memory/register capture) reusing `tools/capture/`,
  `tools/live_session.py` and `tools/original_process.py`. Implement
  `scenario_builder` (prefix boundary-call-stream capture, content-addressed
  blobs, O-to-candidate handle mappings, per-call entry memory deltas, optional
  dead-prior-frame draw pruning, immutable O expected observation and mandatory
  pre-handoff reproduction check).
- **Verification:** Positive and negative native and Python controls proving
  deterministic first-discrepancy stop, completed-frame capture on stub and
  mid-frame triggers, O-only expected observations, non-reproduction refusal and
  preservation of display/focus/settings/save restoration.
- **Gate:** §8 approval for shadow detector, scenario schema and acquisition
  changes.

### Phase 3 — Replay Validator (`check_scenario`), Read-Only Disassembly & No-`bash` Agent Surface

- **Scope:** Implement `check_scenario` (source hash, harness build, direct
  boundary-call-stream replay, two-stage active + prior-scenario regression and
  immutable trusted receipt store with source-change invalidation),
  `inspect_scenario` (including free offline G-vs-M intermediate draw/target
  bisection in M runs and optional failing-frame O snapshots in G runs),
  read-only `disassemble` in `tools/research.py` and mode-confined no-`bash`
  tool enforcement.
- **Verification:** Confinement negative controls verifying that writes to
  `renderer/g/` in M mode are refused, reads or symlinks outside allowed trees
  are refused, receipt tampering is refused and `bash` is absent; plus
  two-stage regression pass/fail and source-hash receipt-invalidation controls.
- **Gate:** §8 approval for new validator/tool surface and confinement policy.

### Phase 4 — Hard-Coded `outer_controller` & Retirement of DSH `/goal` + `eu4_progress`

- **Scope:** Implement `outer_controller` (outer live-only loop,
  repeat-discrepancy guard, Inner Loop invocation, timeout/attempt bounds,
  Git checkpointing and structured operator escalation). Validate end-to-end
  against real G and M discrepancies under separate operator live-session
  approval. Upon cutover approval, retire DSH's open-ended `/goal` and
  `eu4_progress` orchestration and update `AGENTS.md` §§6/12,
  `AGENTS.migration.md` and `dsh/README.md`, recovering superseded harness LOC
  under [AGENTS.md](../../AGENTS.md#7-source-budget).
- **Verification:** Controller state-machine controls (clean pass, single fix
  and re-run, immediate repeat escalation, non-repro escalation, budget
  exhaustion, explicit `escalate`, operational failure) plus approved live G
  and M end-to-end runs.
- **Gate:** §8 approval for execution-model cutover, live validation sessions
  and retirement of legacy DSH orchestration.

## Deferred Phase-Level Engineering Decisions

These details are intentionally left to their respective phase implementation
plans rather than fixed prematurely here:

1. **Exact G compared-memory scope** (which engine struct ranges and indirect
   allocations are included in G live shadow snapshots; Phase 2).
2. **Binary wire format for boundary-call-stream scenarios** (chunking, blob
   deduplication layout, delta encoding and pruning rules; Phase 2).
3. **Inner Loop local agent host binding** (whether the constrained agent runner
   reuses DSH's model/tool core or uses a minimal standalone CLI wrapper;
   Phase 3–4).
