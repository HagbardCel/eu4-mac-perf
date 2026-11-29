# Permanent functional architecture

This document defines the permanent functionality contract and target
architecture of this repository. It is binding for capability ownership,
scientific tool boundaries, execution modes and development policy. It is not a
current-status report and it does not describe intended work as completed.
Current measured capability and qualification state remain in
[status](status.md); near-term ordering remains in the
[strategy](eu4_recommended_strategy.md); measurable ownership, contraction
targets and the source census are in the
[architecture budget](architecture-budget.md).

## 1. Scientific authority

Original EU4 is the ultimate scientific authority. The pinned executable,
environment, observations and evidence identity define what must be
reconstructed.

A reconstructed OpenGL implementation is authoritative only within an
independently qualified scope. A Metal implementation inherits no authority
from an OpenGL implementation except through explicitly qualified behavior.
Static analysis, emulated original execution, actual original execution,
synthetic fixtures and candidate execution are distinct evidence tiers and are
not interchangeable.

Production Metal rendering must not depend on OpenGL/Metal interoperability.
OpenGL remains available for faithful reconstruction and independent
comparison, and reconstructed faithful OpenGL is a permanent live-replacement
target in its qualified scope. [Decision 0005](decisions/0005-faithful-gl-reference-and-live-replacement.md)
clarifies and partly supersedes [0001](decisions/0001-semantic-gfx-then-metal.md):
the production-interoperation prohibition remains, while a maintained faithful
OpenGL reference and future live replacement are explicit targets. Diagnostic
differential execution is not production interoperation.

Each architectural decision has one authoritative document. This document owns
permanent functionality, tool boundaries, execution modes and naming policy.
[Status](status.md) owns current observed state. The [budget](architecture-budget.md)
owns the functional tree, ownership and LOC targets. The
[renderer knowledge index](renderer/README.md) owns established scientific
findings and evidence links.

## 2. Permanent objectives

The repository is one scientific workbench with four workstreams. They share
the harness, knowledge base, capture and replay machinery, comparison
primitives, qualification authority and development tooling.

| Workstream | Objective | Candidate | Reference authority |
| --- | --- | --- | --- |
| Reverse engineering | Understand the behavior, ABI, state, resources and semantics of the original EU4 engine | Analysis and reconstructed semantics | Original executable and original observations |
| Faithful OpenGL reconstruction | Reconstruct original functionality using OpenGL and establish independent equivalence within qualified scopes | Reconstructed OpenGL | Original EU4 for each qualified scope |
| Faithful Metal migration | Reproduce original and independently qualified OpenGL behavior through Metal | Faithful Metal | Original EU4; qualified OpenGL only inside its scope |
| Metal optimization | Improve Metal performance while preserving required scientific and functional correctness | Optimized Metal | Qualified faithful Metal for the measured workload |

The workstreams are not separate implementations of the harness or scientific
tooling. Only the objective, candidate implementation, reference authority and
relevant evidence differ.

## 3. Capability contract and current status

The permanent target is described here. The current implementation is
summarized below only to prevent this document from claiming capabilities that
have not been demonstrated. Detailed evidence, limitations and open gaps belong
to [status](status.md).

### 3.1 Required permanent functionality

The architecture must support all of the following:

- Function and component knowledge retrieval with evidence provenance,
  positive and negative results, unresolved questions and implementation
  ownership.
- Static reverse engineering through Ghidra symbols, decompiled pseudocode,
  original instructions, function boundaries, callers, callees, call sites,
  cross-references, control flow, globals, ABI and inferred structures.
- Dynamic reverse engineering through function entry/exit observation,
  registers, arguments, memory reads and writes, return values, object and
  global state, call ordering and controlled original-function or emulated
  experiments.
- Capture and observation of functions, operations, draws, selected intervals,
  frames, consecutive frames, continuous execution and startup, with
  configurable triggers and observables.
- Unified replay of functions, operations, draws, intervals, ordered
  sequences, frames and multi-frame sequences with explicit initial state and
  resources.
- Differential comparison at register, byte, memory-region, resource, state,
  operation, draw, attachment and frame granularity, including first-divergence
  localization and honest missing-observation handling.
- Independent qualification of an immutable candidate revision against
  protected mandatory cases and verified reference evidence.
- Reproducible profiling of frame time, CPU and thread cost, GPU execution,
  power, renderer attribution and engine attribution where needed.
- Native builds, focused and full tests, failure logs, revision identity, Git
  checkpoints and valid artifact reuse.
- Offline autonomous reconstruction as the routine default, with future
  autonomous live capture and live differential execution supported by the same
  architecture.

### 3.2 Implemented and independently qualified

These scopes are established; the list is not a general equivalence claim.

| Capability | Qualified scope | Authority and evidence |
| --- | --- | --- |
| `_GfxSetConstantBuffer` semantics | Emulated-original differential over 414 frozen P-code inputs; recorded-original certificate for 64 observed invocations with declared limits | [Status](status.md#scientific-evidence-in-current-use), [renderer knowledge](renderer/README.md#functions) |
| Synthetic OpenGL selected draw | 16-pixel default-framebuffer reproduction with submission, restoration and draw-omission controls | Archived R2b result; see [status](status.md#scientific-evidence-in-current-use) |
| Authentic OpenGL selected draw | One 864 × 558 RGBA8 offscreen draw at caller `0xed7ba9`, with exact attachment bytes and paired omission | [Status](status.md#scientific-evidence-in-current-use) |
| Metal M4 and M6 case replays | Case-bound Simple draw and `menu-occ300` replays with the exact recorded comparisons stated in their reports | [Renderer knowledge](renderer/README.md#findings) |
| Independent qualification mechanism | Protected keyless policy, immutable checkpoint identity, independent execution and protected receipt | [Scientific tool interfaces](agent-tools.md#eu4_qualify) |

Qualification is always scope-bound. A passing case does not qualify a broader
function, renderer, draw class, target or platform.

### 3.3 Implemented but not independently qualified

- Static reverse-engineering queries and the sealed corpus index.
- Native and emulated dynamic tracing infrastructure.
- Authentic function, draw, frame, startup and continuous capture.
- Offline case, frame and sequence replay through Metal.
- Comparison, first-divergence classification and diagnostic reporting.
- Profiling and performance-attribution mechanisms.
- Native build reuse and the offline test gate.
- Knowledge, case and evidence discovery.

These capabilities produce evidence. Their successful execution does not
itself qualify a candidate revision or establish renderer equivalence.

### 3.4 Partial, diagnostic or unsupported

- Metal M5 composition: scoped sprite and composition observations exist, but
  live pixel qualification remained false and the scope is not independently
  qualified as a renderer capability.
- Metal M7 prefix: event 0 matches on the retained seal; event 1 remains
  divergent and diagnostic. This is not a qualified renderer scope.
- One common observation system: current capture implementations overlap and
  are not yet consolidated behind one configurable interface.
- One replay interface: current function, frame and sequence paths overlap and
  are not yet consolidated.
- Live differential replay: current dual-process alignment and live capture
  diagnostics exist, but a general live differential mode is not established.
- Live shadow execution: scoped Metal shadow execution exists; general live
  comparison and renderer replacement do not.
- Live renderer replacement with faithful OpenGL: permanent target, not
  implemented.
- Live Metal renderer replacement: future objective, not implemented.
- Depth and stencil storage equivalence, complete drawable equivalence and
  general shader/pipeline equivalence: only case-specific evidence exists.
- Independent qualification of arbitrary optimization changes: policy not yet
  established.
- Full engine-level and renderer-level performance attribution, and GPU
  utilization where the platform exposes it: partially implemented.
- Autonomous live capture and autonomous live differential execution:
  architectural requirement, not implemented.

Missing, lossy, unsupported or incomplete observations remain explicit. A
completed run is not a comparison; a comparison is not independent
qualification.

### 3.5 Future capabilities the architecture must support

- Complete faithful OpenGL renderer replacement within a declared supported
  scope.
- Live Metal replacement and optimized Metal derived from faithful Metal.
- General live differential execution at function, operation, draw and frame
  granularity.
- Broader reconstruction of original engine and renderer semantics.
- Configurable observation and replay scopes without new capture or replay
  frameworks.
- Qualification of optimization changes against qualified faithful behavior.

### 3.6 Historical capabilities retained only for reproduction

Historical milestone wrappers, campaign drivers, signed qualification
packages, retired profilers and earlier renderer prototypes are not maintained
functionality. Their unique findings and evidence are retained and their source
is recoverable from pinned Git revisions and the
[evidence retention record](evidence-retention.md). Historical identifiers in
preserved evidence, case identities and reproduction instructions are
legitimate; they must not become architectural boundaries.

## 4. Autonomous migration agent

The target agent autonomously executes substantial reverse-engineering,
reconstruction, migration and optimization tasks. A normal session is a
scientific loop, not another workflow engine:

1. Receive a functional objective.
2. Inspect established knowledge and relevant evidence.
3. Inspect original pseudocode, disassembly, ABI and callers.
4. Identify an unresolved behavior or observed divergence.
5. Formulate a concrete hypothesis.
6. Modify the relevant maintained implementation.
7. Build the candidate.
8. Execute focused offline differential experiments.
9. Compare against the applicable reference.
10. Investigate and resolve discrepancies.
11. Execute focused and relevant regression checks.
12. Preserve verified progress with Git checkpoints.
13. Record findings, rejected hypotheses and remaining uncertainty.
14. Request independent qualification where warranted.
15. Continue within the assigned bounded session.

### 4.1 Harness ownership

DSH owns agent continuation, model interaction, native session management, tool
invocation, execution lifecycle and ordinary context management. The repository
supplies only project-specific integration:

- Workspace preparation and bounded execution.
- Scientific tool registration through the existing DSH tools interface.
- Access to knowledge, evidence and original-executable analysis.
- Git checkpoint and recovery.
- Independent scientific qualification.

The project must not implement a competing agent runtime, custom round
scheduler, goal controller, generic agent framework or separate
function-solving agent when DSH provides the capability. The current native
DSH continuation direction is preserved. The repository's scientific tools are
Python interfaces exposed through the thin DSH adapter; they are not an agent
implementation.

### 4.2 Autonomous execution requirements

The architecture supports:

- Offline autonomous scientific development as the routine default.
- Configurable bounded session duration.
- Recovery after interruption from retained Git state.
- Checkpoints of meaningful changed rounds.
- Reuse of retained scientific evidence.
- Focused and full regression execution.
- Independent qualification of immutable revisions.
- Future autonomous live capture and live differential execution.

Live capture remains an explicit architectural requirement and a future
capability. No authorization, signing, campaign-management or security platform
is introduced for hypothetical requirements. Existing practical launch safety
and scientific independence are retained.

## 5. Permanent scientific tool inventory

The names below are functional families, not a requirement to rename existing
CLI operations or add wrappers. Each family has one maintained owner. Existing
operations may cover more than one family where the current boundary is mixed;
the budget identifies consolidation.

### 5.1 Scientific knowledge and evidence

**Purpose:** retrieve established findings, positive and negative experiments,
relevant captures, implementation ownership, qualification scope, provenance,
executable identity, unresolved questions, known divergences and regression
contracts.

**Inputs:** function name, RVA, renderer component, concept, case or session
identifier, evidence root, optional filters.
**Outputs:** bounded records with evidence links, provenance, qualification
scope and explicit gaps.
**Scopes:** known functions, renderer components, retained evidence and
regression cases.
**Failure semantics:** unavailable or unverified evidence is reported as such,
never as an empty success.
**Existing ownership:** renderer knowledge index, semantic dossiers,
`automation.case_locator`, `automation.evidence_index`, `eu4_session`,
`eu4_case_inspect`, `eu4_diff_inspect`.

Knowledge is organized by engine function, renderer component and scientific
concept. Milestone names may identify historical evidence but do not determine
discovery. No graph database, query engine or knowledge service is introduced
unless a concrete requirement proves text or existing indexed retrieval
insufficient.

### 5.2 Static reverse engineering

**Purpose:** resolve symbols, functions, RVAs, Ghidra pseudocode, original
instructions, boundaries, callers, callees, direct and indirect call sites,
cross-references, control flow, globals, ABI, calling conventions, inferred
structures and memory offsets.

**Inputs:** executable or sealed corpus identity, function or RVA, query scope.
**Outputs:** pinned static evidence with executable and analysis revision
identity, explicitly distinguishing Ghidra-inferred pseudocode and types from
established machine behavior.
**Scopes:** the pinned GOG executable and retained analysis corpora.
**Failure semantics:** missing corpus, ambiguous symbol, unsupported query or
stale revision is explicit.
**Existing ownership:** `reverse_engineering/` (`re_query`, `research`,
`ghidra_query`, `ghidra/`, corpus and index builders) and the corresponding
agent tools.

Ghidra pseudocode must be available on demand without a human copying
decompiler output. Existing Ghidra functionality and extraction/indexing
mechanisms are preferred over custom reverse-engineering algorithms. Historical
census and extraction workflows are not retained solely because an earlier
investigation used them.

### 5.3 Dynamic reverse engineering

**Purpose:** observe original runtime behavior and controlled original-function
experiments.

**Inputs:** pinned executable, function or call site, observation specification,
bounded launch or synthetic fixture.
**Outputs:** entry/exit, registers, arguments, memory regions and modifications,
return behavior, object and global state, call order and execution context.
**Scopes:** actual original execution, emulated original execution and recorded
observations, kept distinct.
**Failure semantics:** missing symbols, incomplete capture, unsupported
instructions and capture-health failures are explicit; no tier silently
substitutes for another.
**Existing ownership:** `reconstruction_trace/` (native harness, QBDI, TR3),
`oracle/` recording and replay, Ghidra P-code emulation, LLDB/native
interception tooling.

Static evidence, emulated original execution, actual original execution,
synthetic fixtures and candidate execution remain distinct evidence tiers.

### 5.4 Capture and observation

**Purpose:** capture original and candidate renderer behavior.

**Inputs:** executable or candidate, scope and triggers (function, operation,
draw, interval, frame, multi-frame, continuous, startup), observable selection,
output root.
**Outputs:** captured operations, state, resources, arguments, return values,
registers and memory effects, ordering, vertex/index and constant data,
textures, samplers, shaders, pipeline and render state, viewport/scissor,
attachments, framebuffer and drawable identity, resource lifetime,
synchronization and capture health.
**Scopes:** individual functions, operations, draws, selected intervals, full
frames, consecutive frames, continuous execution and startup.
**Failure semantics:** incomplete, lossy, unsupported or unhealthy capture is
recorded and cannot be promoted as complete evidence.
**Existing ownership:** current native capture and observation paths under
`benchmark/` and `automation/` (frame trace, observe, startup, live capture,
draw capture, display observation).

The architectural objective is one observation system with configurable scope,
triggers and observables. Selected-draw, startup, full-frame and continuous
capture must not require independent scientific capture frameworks. Backend-
specific adapters remain legitimate where APIs or observables differ.

### 5.5 Replay

**Purpose:** execute retained cases and observations against reconstructed
OpenGL and Metal.

**Inputs:** verified case, frame or sequence; explicit initial state and
resources; replay scope; checkpoint requirements; output root.
**Outputs:** candidate execution results, observations, readback artifacts,
checkpoint records and execution receipts.
**Scopes:** individual reconstructed functions, operations, draws, selected
intervals, ordered operation sequences, full frames and multi-frame sequences.
**Failure semantics:** missing state, invalid interval, unavailable checkpoint,
build failure and scientific divergence are distinct. Replay must reconstruct
preceding state or use a verified checkpoint rather than execute an interval
with invalid state.
**Existing ownership:** `automation.gfx_frame`, `automation.gfx_independent_replay`,
`automation.gfx_replay_case`, function replay and Metal replay hosts.

The target is one unified replay interface and common replay infrastructure,
with backend-specific implementations of actual rendering semantics. Separate
replay frameworks for historical milestones, capture families or
investigations are not retained.

### 5.6 Differential testing

**Purpose:** compare candidate behavior against the applicable reference.

**Inputs:** two executions or observation sets, comparison scope and typed
observations, explicit exactness or justified tolerance policy.
**Outputs:** exact comparison result, first known difference, diagnostics,
missing-observation report and scoped verdict.
**Scopes:** original function vs reconstruction; original OpenGL vs faithful
OpenGL and Metal; qualified OpenGL vs Metal; faithful Metal vs optimized Metal;
previously qualified vs current candidates.
**Comparisons:** registers, bytes, changed memory, resources and state,
operation sequences, draws, color attachments, depth and stencil where
observable, frames and frame sequences.
**Failure semantics:** missing, unsupported, incomplete and unverified
observations remain distinguishable from successful comparisons. Tolerance
cannot silently convert an unexplained divergence into an accepted result.
**Existing ownership:** `automation.gfx_compare`, `gfx_frame_compare`,
`gfx_frame_pixels`, `gfx_align`, `gfx_diagnostics`, `gfx_prefix_check`,
function-oracle comparison and correction acceptance.

The target comparison engine operates on typed observations and must be shared
by function and renderer testing. Milestone-specific comparison implementations
are not retained. A successful execution is not a successful differential test; a
successful differential test is not independent qualification.

### 5.7 Independent qualification

**Purpose:** decide whether an immutable candidate revision satisfies protected
mandatory requirements within a declared scope.

**Inputs:** clean immutable candidate revision, operator-owned policy and digest,
protected reference evidence, mandatory case selection, independent execution
environment.
**Outputs:** scoped decision, case results, verified observations and output
bytes, and a protected receipt. A successful mandatory run may advance the
qualified ref.
**Scopes:** the policy's declared mandatory cases and renderer/function scopes.
**Failure semantics:** failed, incomplete, cancelled, inapplicable, unverified
and out-of-scope outcomes are distinct. Candidates cannot choose their own
mandatory coverage or promote themselves.
**Existing ownership:** `automation.gfx_revision`, `qualification_sandbox`,
`gfx_prefix_check`, `gfx_gl_control_qualification`, protected policy and
receipts.

Qualification authority is logically and operationally independent of candidate
development. Independence does not require duplicate replay, build, comparison
or evidence primitives; shared primitives may run from a trusted revision while
qualification authority remains separate. The simplified keyless direction is
retained. Retired signing infrastructure and generalized governance mechanisms
are not reintroduced.

The following scientific validity constraints are permanent:

- Independently verify the effective command, executable identity and execution
  environment, not only the candidate revision.
- Keep original evidence, derived portable evidence and restricted candidate
  inputs distinct.
- State shared-address-space and observation-perturbation limitations
  explicitly; an in-process observation is not automatically equivalent to an
  isolated execution.
- Verify historical receipt authenticity and artifacts without unnecessarily
  rebuilding the historical implementation.
- For current-candidate applicability, check the relevant source closure,
  recipe, environment and reference; a historical match is not current
  applicability.
- Verify aggregates against mandatory policy, individual case results and their
  artifacts.
- Keep offline qualification distinct from live EU4 execution; offline
  qualification cannot launch original EU4, authorize a live run or claim live
  evidence.
- Preserve independently measured negative controls and require them in the
  applicable mandatory policy.
- State comparison applicability across differing architectures, GL
  implementations, contexts, macOS environments and pinned executable
  identities. A result from one environment does not automatically apply to
  another.

These remain requirements even when the maintained qualification path is
keyless. Historical signed receipts keep their existing pinned verification
procedures.

### 5.8 Profiling and optimization

**Purpose:** measure, attribute and compare performance without weakening
scientific correctness.

**Inputs:** reproducible workload and conditions, candidate revision,
measurement tooling, baseline and qualified reference.
**Outputs:** frame time and FPS, frame-time distribution, CPU and thread time,
GPU utilization and execution timing where available, power, renderer and
engine attribution, controlled before/after comparisons and regression
evidence.
**Scopes:** the measured workload and the qualified implementation it compares
against.
**Failure semantics:** unavailable GPU counters, uncontrolled environment,
non-comparable revisions and missing attribution are explicit. A measurement is
not an optimization claim.
**Existing ownership:** `benchmark/eu4_benchmark.py`, frame counter,
`eu4_gfx_perf`, `thread_cpu_*`, `cpu_reconcile`, R0-M measurement session and
existing power helpers.

Established tools are preferred: macOS Instruments, Metal profiling tools,
`powermetrics`, OS process/thread measurements and numerical/statistical
libraries. Existing EU4-specific instrumentation and validated measurement
mechanisms are retained where they provide genuine engine or renderer
attribution. Historical experiment infrastructure is retired once its findings,
measurement capability and reproducibility are preserved.

Permanent profiling is budgeted at approximately 2,000–4,000 production LOC.
Functional consolidation, meaningful attribution and reproducibility are the
target, not minimum FPS-only measurement or preservation of every historical
implementation.

### 5.9 Build, test and source management

**Purpose:** build, test, identify revisions, checkpoint and recover.

**Inputs:** candidate worktree, build inputs, test selection, profile, Git state.
**Outputs:** build artifacts and identity, focused/full test results and logs,
candidate revision identity, Git checkpoints and recovery state.
**Scopes:** native renderer implementations, diagnostic/test hosts, focused
tests and the maintained offline regression suite.
**Failure semantics:** build failure is distinct from scientific failure;
missing prerequisites are distinct from failed assertions; stale artifacts are
not reused when relevant inputs changed.
**Existing ownership:** `automation.native_build`, `replay_host_dependencies`,
`test_runner`, `test_profiles`, `python_runtime`, DSH Git checkpoint integration
and ordinary Git.

Existing compilers, standard build mechanisms, the standard test framework and
Git are used. Project-specific substitutes are introduced only for a
demonstrated functional necessity.

## 6. Unified execution architecture

```text
Original EU4
    |
    +-- Static and dynamic reverse engineering
    |
    +-- Original execution and observation
                |
                v
      Canonical operations, state,
      resources and observations
                |
       +--------+--------+
       |                 |
       v                 v
Retained cases       Live input
       |                 |
       +--------+--------+
                |
                v
      Common execution interface
                |
       +--------+--------+
       |                 |
       v                 v
 Faithful OpenGL      Metal renderer
                         |
                         +-- Faithful execution
                         +-- Optimized execution
       |                 |
       +--------+--------+
                |
                v
      Independent differential
      comparison and qualification
```

This is a conceptual decomposition, not a mandate for a new generic rendering
framework. The original implementation is the reference producer. Executing a
captured operation through reconstructed OpenGL is not original EU4 execution.
Function-level and rendering-level replay may use distinct typed execution
contracts, but they reuse evidence, execution and comparison primitives where
semantically appropriate.

### 6.1 One backend implementation per API

**There is one maintained implementation of faithful OpenGL rendering
semantics and one maintained implementation of Metal rendering semantics.**

The target is that both support offline and live execution:

```text
Offline case adapter ──┐
                      ├── Common backend implementation
Live EU4 adapter ──────┘
```

The offline adapter supplies captured or synthetic state and operations. The
live adapter must translate actual engine calls and state into the same
relevant backend operations. Resource handling, state semantics, shader
handling and draw execution must be shared wherever appropriate; this sharing
is a target requirement, not a current claim. Input acquisition, context
ownership, synchronization and presentation may remain adapter-specific.

Offline replay must not develop into a renderer that differs from the renderer
used by the running game. The Metal backend is the production rendering target.
Optimized Metal evolves from faithful Metal and shares semantic and
resource-management primitives; it is not a third separately maintained
renderer.

### 6.2 Required execution modes

| Execution mode | Faithful OpenGL requirement | Faithful OpenGL current | Metal requirement | Metal current |
| --- | --- | --- | --- | --- |
| Offline selected-operation replay | Required | Partial: selected-draw and function-level evidence; generic operation replay not established | Required | Partial: retained operation/draw cases |
| Offline selected-draw replay | Required | Implemented and independently qualified for one offscreen 864 × 558 RGBA8 draw | Required | Implemented; case-bound qualified draws |
| Offline full-frame replay | Required | Not established | Required | Implemented for retained captured frames; case-bound |
| Offline multi-frame replay | Required | Not established | Required | Implemented for retained sequences; case-bound |
| Live differential replay | Required | Partial/diagnostic: live capture plus offline GL control; no general live differential mode | Required | Partial/diagnostic: dual-process alignment and live capture; no general live differential mode |
| Live shadow execution | Required | Not implemented | Required | Scoped implementation through the Metal shadow bridge |
| Live renderer replacement | Required | Not implemented; permanent target | Required | Not implemented; future objective |

The current values are summaries only. [Status](status.md) and the
[renderer knowledge index](renderer/README.md) own the exact evidence and
qualification scope.

The operator has selected faithful OpenGL live replacement as a permanent
target. It provides an additional fidelity check before Metal migration. It is
supported through the shared execution architecture rather than a separate
OpenGL-only infrastructure. Complete renderer replacement is a future
scientific objective; its full engine semantics are outside the current
capability-level LOC budget.

### 6.3 Live differential execution

A running original EU4 instance may produce observations while corresponding
operations execute against one or more comparison backends:

```text
Original EU4   vs. Reconstructed OpenGL
Original EU4   vs. Metal
Faithful GL    vs. Metal
Faithful Metal vs. Optimized Metal
```

The architecture permits function, operation, draw and frame granularity and
stopping or narrowing at the first divergence. Live observation, asynchronous
shadow execution and synchronized comparison remain distinct. Backends need
not execute simultaneously in one process or share graphics resources.
Context, synchronization, resource lifetime, observation ordering and capture
perturbation follow the actual scientific requirement. Production Metal must
not depend on OpenGL/Metal interoperation.

Live capture remains bounded and operator-authorized. It uses a fresh output
destination, the host/GPU lease, an explicit deadline and cancellation, and
terminates only processes it owns. Offline qualification cannot launch original
EU4.

### 6.4 Common representation

A small canonical representation covers:

- Rendering operations.
- Resource identities and contents.
- Relevant state.
- Execution ordering.
- Initial conditions and checkpoints.
- Expected and actual observations.
- Evidence provenance.

Existing typed structures and serialization formats are reused where suitable
(current frame traces, sequences, case manifests, observation records and
receipts). Straightforward typed structures and established formats are
preferred. The architecture does not introduce a generalized event-processing
platform, experiment language, speculative schema abstraction, plugin framework,
multiple intermediate representations without demonstrated need, or a
dataflow/orchestration engine.

Schema ownership and exact evolution are implementation decisions. This
document establishes the principles: one owner for each representation, no
duplicate intermediate representation, and explicit evidence provenance.

## 7. Functional ownership, naming and simplicity

- One permanent capability has one canonical maintained owner.
- Overlapping implementations are consolidated before new layers are added.
- New functionality first reuses an existing function, extends it, generalizes
  it, consolidates implementations, or expresses the requirement as data or
  configuration. A new primitive requires a concrete justification.
- Maintained modules, tests, tool operations, execution modes, runtime schemas,
  receipt formats, output-directory conventions, environment variables,
  internal dispatch identifiers, configuration keys and diagnostics are named
  by permanent responsibility, never by historical milestone, refactoring
  phase, investigation or campaign.
- Historical identifiers belong in evidence, provenance, protected case
  identities, archived reproduction instructions, Git references and planning
  records.
- Generalization is not an excuse for a speculative framework. A small amount
  of straightforward duplication is preferable to an abstraction without a
  demonstrated second use.
- The repository is not a general-purpose agent platform, experiment
  orchestration framework, evidence database, workflow engine, generic renderer
  framework, build system or test framework.

The [architecture budget](architecture-budget.md) assigns each current
implementation a functional owner and disposition and defines the contraction
target. [AGENTS.md](../AGENTS.md) binds these principles for development.

## 8. Document relationships

```text
AGENTS.md
    ├── docs/architecture.md
    ├── docs/architecture-budget.md
    ├── docs/status.md
    └── docs/renderer/README.md
```

- `AGENTS.md`: binding development and operating principles.
- Architecture: permanent functionality, tool boundaries and target design.
- Architecture budget: measurable ownership, current census, contraction
  targets, dispositions and trade-offs.
- Status: current implementation and qualification state.
- Renderer knowledge: established scientific findings and evidence.
- Decision records: immutable architecture decisions. [0005](decisions/0005-faithful-gl-reference-and-live-replacement.md)
  clarifies and partly supersedes [0001](decisions/0001-semantic-gfx-then-metal.md)
  while retaining its production-interoperation prohibition.
- Strategy: near-term ordering and priorities; it defers permanent
  architecture decisions to this document.

Historical refactoring plans and investigation reports remain historical
records. They are not rewritten to eliminate milestone terminology, and they do
not govern current architecture.
