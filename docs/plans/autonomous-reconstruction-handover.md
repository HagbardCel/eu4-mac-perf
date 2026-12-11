# Autonomous reconstruction handover (A0 → A5)

**Status:** Handover plan; authorizes no implementation, live session, budget
increase or validator revision. Within a recorded reconstruction envelope
(scope, permitted configurations, deadline and aggregate budget) individual
capabilities are selected and validated autonomously. Trusted-infrastructure
changes, budget increases, acceptance-policy changes, session extension and
promotion require explicit approval
([AGENTS.md](../../AGENTS.md#authorization-envelope)).

**Baseline:** `origin/redevelopment` at `7327d712` (PR #356), census **49,830**. The
preserved Metal-live acceptance and its limits are in
[status.md](../status.md#a0-baseline-and-autonomous-reconstruction-preparation-2026-12-09).
The permanent loop and O/G/M definitions are in
[architecture.md](../architecture.md#reconstruction-methodology); recovery
dispositions are in
[knowledge/historical_coverage.md](../knowledge/historical_coverage.md#a0-historical-capability-recovery-inventory-2026-12-09).

## Tooling (verified)

Native tools are DSH definitions in `dsh/plugin/tools.js` over existing Python
CLIs; there are no separate `eu4_*` binaries.

| Tool | Evidence | Gap |
| --- | --- | --- |
| `eu4_research`, `eu4_emulate` | static / original emulation | — |
| `eu4_replay` | offline replay | live typed path (A2), not a second replay engine |
| `eu4_compare` | original + candidate | correspondence admission (A3) |
| `eu4_translate` | 15/17 authentic programs | programs 262/346 refused, not a tooling gap |
| `eu4_inspect` | both | — |
| `eu4_capture` | original-live and Metal-live candidate | per-run artifact closure (A1) |
| `eu4_qualify` | independent regression corpus | not a live correspondence authority (A3) |
| `eu4_trace` | original-live, reconstructed-GL and exclusive-Metal | observes an installed replacement in all three configurations (A3a) |
| `eu4_live_compare` | two retained traces | authentic O/G, O/M and G/M correspondence established (L5); one pairwise contract |
| `eu4_function_compare` | two functions | development diagnostic; not the trusted owner |

`eu4_capture` has been dispatched through the bounded native session (A1).
`eu4_trace` and `eu4_live_compare` have since been dispatched through the
bounded native session for O, G and M; the first G session established that
`tools/trace.py` observes the installed replacement with correct provenance,
and the Metal extension reuses the same observer and
`native-function-observation/v3` records. No separate observation emitter was
added.

## A1 — Autonomous live execution

**Gap.** `dsh/run.py` binds one `--live-capture-lib` and one
`--live-capture-mode` at launch; `dsh/plugin/tools.js` forwards that binding;
`tools/capture.py:_acquire` re-hashes the bound `(executable, library)` pair and
refuses a changed request. A rebuilt library or a second configuration is not
representable.

### Per-run experimental artifact closure

| Artifact | Treatment |
| --- | --- |
| Original executable, observation instrumentation, display/placement/isolation libraries, window probe, process owner, display procedure | Immutable, operator-pinned |
| Candidate renderer dylib | Mutable between experiments; admitted as an immutable per-run snapshot |
| Prepared shader association and its referenced documents/MSL | Verified and bound by the existing association-closure admission |
| Candidate-dependent launch configuration and other candidate executable inputs | Explicitly admitted or excluded; retained in per-run provenance |
| Approved validator | Immutable, separately approved |

The authentic invocation must load the admitted snapshot, not the mutable build
artifact. Placing mutable executable inputs in a candidate-nonwritable per-run
location and recording their identities is the simplest adequate approach.
Rehashing a mutable file immediately before loading is **not** by itself an
immutability guarantee: mutation between verification and use must be prevented
by the snapshot, or detected from the bytes actually mapped and failed closed.
Do **not** require the source build directory to become non-executable; it must
remain usable for later builds and offline tests. Reuse the existing
association/shader closure verification; do not build a generic artifact
manager.

Candidate source/build identity is recorded separately from the binary digest:
a Git commit and a dylib SHA-256 recorded independently do not prove the dylib
was built from that commit. Candidate-generated observations are **candidate
evidence** and must never be stored or referenced as original evidence.

### Smallest complete change

Replace the fixed identity with an operator-bound admission set: permitted
candidate build roots, permitted modes, and the pinned artifacts. The agent
prepares requests for builds it produced; `_acquire` admits the per-run
closure. The change is in `dsh/run.py`, `dsh/plugin/tools.js` and
`tools/capture.py`; model-supplied absolute paths, arbitrary executables and
unbound modes remain refused.

**Acceptance.** Through native DSH dispatch in one authorized bounded session,
using the actual provisioned profile and the existing **O and M**
configurations (G does not exist yet): original acquisition → candidate A build
→ prepare request → authentic acquisition → candidate B build (meaningful
change) → authentic acquisition → inspect retained evidence → distinct bound
identities → clean settlement and restoration. Demonstrate the ordinary
build → prepare → execute → inspect workflow, not just a CLI invocation.
Negative controls: mutation between admission and use; unauthorized mode;
escaping the admitted roots; candidate evidence misclassified as original.

**Status (2026-12-10).** Implemented and accepted in one bounded native DSH
session through the maintained `--headless` route: original GL acquisition,
candidate A, diagnostic change, candidate B, distinct admitted snapshots,
retained-A cold verification and clean settlement. The S01–S10 consolidation
keeps one validated prepared-association traversal, requires complete
snapshot provenance, inspects the executing Mach-O dependency closure, records
unverified source context, reuses the bounded process runner, protects the
retained research destination, and uses one common DSH policy for web and
headless. The operator binding is `--live-candidate-metal`; per-run snapshot,
closure, effective request and provenance behaviour are documented in
[dsh/README.md](../../dsh/README.md#scientific-tools). The acceptance record and
the pending source-budget/boundary approval are in
[status.md](../status.md#a1-autonomous-live-execution) and
[budget.md](../budget.md#a1-autonomous-live-execution-census).

### Operational limitation

The DSH checkpoint allowlist (`dsh/plugin/session.js`: `renderer/`, `tests/`,
`docs/knowledge/`, `CMakeLists.txt`, `requirements.txt`,
`tools/shader_translate.py`) and the separately approved validator closure are
deliberate boundaries.

| Situation | Behaviour |
| --- | --- |
| Capability fits the existing contract and approved qualification closure | Continue autonomously |
| Capability requires extending the trusted workload contract, observer, validator or acceptance criteria | Retain evidence and request a bounded infrastructure approval; do not silently change or weaken the validator |

A missing trusted extension is a blocker for the affected qualification claim,
not a reason to discard unrelated permitted work.

**Budget.** +120…+250 enabling, +40…+80 tests (+160…+330), minus the
launch-prologue consolidation (−10…−15). Approval is required before crossing
the 200-line enabling threshold.

## A2 — Live reconstructed OpenGL (A2a / A2b)

**Gap at A0.** No live reconstructed-GL deployment existed. `renderer/gl/backend.c`
has offline execution and native test consumers, but it was not an adoption
interface for engine-owned objects: the legacy `gl_bind` is an ordered
single-draw entry that refuses incremental resources, `gl_prepare` allocates and
owns GL objects and `gl_release` deletes them. That gap is unchanged for
rendering-affecting replacement; a CPU-side entry needs no GL adoption at all.

**A2a — minimal CPU-side replacement.** Reuse `renderer/live/live_patch.*` and
the engine-semantics implementation. No GL context, prepared workload, resource
registry or rendering path is introduced. Verify the replacement installs at
the reached callsite, preserves the **selected function's verified ABI**
(`_GfxSetConstantBuffer` specifically has the six-position interface provided
by `gfx_set_constant_buffer_abi`; other functions require their own verified
ABI), produces the same register/memory effects, and does not call the original
for the claimed behaviour.

**A2b — rendering-affecting replacement, joined with A3b.** Only for a reached
capability, and only the needed part: authentic active GL context (no competing
context), verified engine resource-identity mapping, owned/borrowed lifetimes,
state restoration, direct typed incremental submission. Do not route through
`gl_bind` or a synthetic ordered workload, and do not mirror all engine
resources into a second registry by default.

**Pilot selection.** Reachability and consequential effects decide the first
capability; there is no CPU-only prerequisite. `_GfxSetConstantBuffer` is usable
only if reachable in M (otherwise a smoke test). Also assess the already
live-replaced `_GfxCreateBlendState`, `_GfxCreateDepthStencilState` and
`_GfxCreateRasterizerState` against their `renderer/engine/gfx_state.cpp`
implementations: object layout, allocation identity and state initialization
can be compared without a draw submission. `_GfxSetViewPort`/`_GfxClear` are
candidates only when the smallest required A2b/A3b part is pulled forward.
These are candidates, not claims of existing equivalence.

**Status (2026-12-10).** A2a is implemented and has executed in authentic EU4.
`libeu4-gl-live.dylib` installs `_GfxCreateDepthStencilState` through the
existing patcher, links no renderer, is inert without the operator-admitted
executable digest and terminates on any failed precondition. The corrective
passes consolidated candidate admission into one shared owner
(`tools/candidate.py`) and the launch envelope into one owner
(`tools/live_session.py`), both used by rendering capture and function
observation. One operator-authorized bounded session then executed the authentic
O/G differential: the reconstructed entry ran in authentic EU4 (dispatch to the
admitted snapshot observed), the clean candidate matched the original exactly, a
deliberate conversion defect was detected as `divergent`, and the restored
candidate matched exactly again (acceptance **L3**; retained record
`research/a2a-authentic-20261210/`). The Metal observation path is now implemented and exercised for the
same function (see A3a below); the complete O/G/M cycle reaches **L5**. The
change is **+2,208**
maintained lines (**+1,115** enabling, **+1,093** tests and controls) against
47,622; its trusted observation-admission extension is approved in
[knowledge/a2a-integration-authorization.md](../knowledge/a2a-integration-authorization.md).
Metal observation is implemented and exercised for the same function (A3a).
A2b is unchanged and remains deferred.

**Budget.** A2a +80…+160 enabling, +30…+60 tests. A2b +250…+500 enabling,
+80…+150 tests; it is a new execution configuration and is approved only with
the concrete capability that requires it.

## A3 — Correspondence admission and differential (A3a / A3b)

**Gap.** `tools/compare.py:compare_observations` matches `(operation, target)`,
compares declared `input_sha256` and pixels, and accepts `established: bool`.
That flag is a caller assertion; the function can return `exact` with
provenance `unestablished`. The live Metal checkpoint witness has no
input/operation/target correspondence. The existing offline qualifier
establishes correspondence over a shared admitted workload selected by the
validator; it does **not** establish cross-process live correspondence.

### Ownership

| Responsibility | Owner to extend |
| --- | --- |
| Live rendering acquisition/admission | `tools/capture.py` |
| Native function observation/admission | `tools/trace.py` |
| Normalized function-effect comparison | `validation/function_compare.py` |
| Image and ordered-observation comparison | `tools/compare.py` |
| Independent regression qualification | `validation/qualify.py` |
| Tool dispatch | existing DSH bindings |

The smallest natural owner of live cross-run correspondence admission should be
chosen in A3, reusing these owners. Do not add a second qualifier, make the
offline runner mandatory for every development experiment, or introduce
`tools/correspondence.py` or a universal witness.

### Trusted admission

Inherit the Phase F requirements
([E.4 §2.1–2.2](stage-e4-representative-scope-expansion-and-phase-f.md)):
verified CPU inputs/pre-state, semantic resource identities, consumed resource
and shader payloads, effective constants/uniforms/state, prior colour/depth/
stencil where consumed, ordered producer→consumer dependencies, equivalent
observation boundaries and original/candidate provenance. Results are
**established**, **incomplete**, **incomparable** or **unsupported**. A
candidate boolean, a shared digest alone or a matching index is insufficient.

Required controls:

| Condition | Required result |
| --- | --- |
| Identical images, different effective inputs | incomparable |
| Declared digest agreement, unestablished provenance | no scientific pass |
| Same invocation ordinal, different semantic invocation | incomparable |
| Missing observation in a required interval | incomplete |
| Different native addresses, equivalent semantic pointer roles | comparable |
| Nondeterministic inputs with demonstrated correspondence | comparable |
| Corresponding inputs, incorrect relevant output | divergent |

Nondeterminism is not inherently disqualifying; unestablished correspondence
is. Output comparison remains `compare_pixels`/`compare_observations` and
`validation/function_compare.py`; `exact` requires established correspondence.

**A3a — minimal live function differential.** Observe one installed
replacement and compare effects using `native-function-observation/v3` and
`validation/function_compare.py`; reuse `tools/trace.py` if it can attach to
the replacement module, otherwise add the minimum emitter.

**Status (2026-12-10, corrected).** The minimum is implemented without a second
emitter or format. `tools/trace.py` retains each observation as an acquisition
under the external research destination: the admitted executable, the execution
configuration, the candidate snapshot and its provenance, the launch lifecycle
and the restoration. The observer breaks at the exact replacement entry after a
post-load gate (never in the patched original entry), records the resolved
module identity, independently resolves the installed original entry to that
observed address, and reads the returned object at exit. The trusted comparison
admits only those acquisitions — a candidate-workspace document is a diagnostic
— and `compare_depth_state` then establishes correspondence before effects,
including descriptor preservation and the `RSI`/`RAX` bindings, and returns
`exact`/`divergent`/`incomparable`/`incomplete`/`unsupported`. It is reachable
only from the trusted checkout (`eu4_live_compare`, admitted by the bounded
session guard). The real observer is exercised against a native host in Release
and Debug, and one composed offline control now runs the real producer for O and
G, the real retained admission and the real comparator over the unmodified
retained output (`exact`, with a mutated effect `divergent`, a null return
`divergent` and a missing payload `incomplete`). It has since been exercised
through the native DSH route: authentic O/G (`exact`), O/M and G/M (`exact` for
the clean cycle), a meaningful temporary M defect (`divergent` in both pairs)
and byte-identical restoration (`exact` again). Trusted M observation is
limited to the verified depth-state wrapper and entry. The Metal extension and
the W01–W06 corrective pass are recorded in
[status.md](../status.md#a3a-completion--first-autonomous-ogm-cycle-2026-12-10),
reconciled in
[knowledge/metal-function-observation-authorization.md](../knowledge/metal-function-observation-authorization.md),
and the L5 claim has the applicable independent qualification gate at the
corrected commit.

**A3b — live rendering differential.** Extend the shared observation manifest
(input identity, operation, target, prior attachment, selected readback,
producer chain) and run admission before comparison. Develop it **jointly with
A2b** for the first reached rendering-affecting capability; neither is a
general prerequisite for the first function-level cycle.

**Budget.** The original A3a estimate was +40…+100 enabling and +30…+60 tests.
The separate Metal-extension work order proposed +95…+185 enabling and
+65…+120 tests (target +220, upper +305). The pre-correction implementation
measured +177/+150 (+327); the W01–W06 and X01–X04 corrective passes
measured +215/+185 (+400 total). The measured allocation and the deviation are in
[budget.md](../budget.md#a3a-metal-function-observation-census). A3b +200…+400
enabling, +80…+150 tests, approved jointly with A2b.

## Execution order

```
A1  autonomous live execution
  → A2a + A3a  minimal function replacement and observation
  → first complete autonomous O/G/M cycle   (counts as A4's first cycle)
  → A2b + A3b  only the part the reached capability requires
  → A4  a new capability, reconstructed autonomously
  → A5  permanent autonomous reconstruction
```

The first complete autonomous O/G/M proof is not repeated: it satisfies A4's
first-cycle requirement. If the selected capability requires rendering state or
resources, pull forward only the required A2b/A3b part. Do not complete a
general resource-adoption or rendering-correspondence system before the first
concrete experiment needs it.

## A4 — Autonomous reconstruction cycle

Each completed capability has its own original, live reconstructed-GL and live
Metal differential evidence for the same capability; OpenGL on one function and
Metal on another does not count.

1. Select a reached capability by authentic evidence, not by an unimplemented
   function inventory.
2. Observe the original and establish its consequential effects.
3. Implement the minimum GL replacement/internal seam; compare live O/G. The G
   run must demonstrably execute the reconstructed implementation.
4. Reuse or extend Metal; compare live O/M and G/M within the A3 admission
   scope. The M run must also demonstrably execute the reconstructed
   implementation: observing the unchanged original function inside a
   Metal-enabled EU4 process is **not** migration evidence. Backend-independent
   CPU-side semantics use the same reconstructed implementation in both G and
   M; do not write separate Metal code just to satisfy the gate.
5. Retain evidence, detect a deliberate defect, keep a regression control, and
   record the scoped result.
6. At settled candidate checkpoints, run the applicable regression controls and
   independent `eu4_qualify` qualification. Do not require full qualification
   after every intermediate edit or failed experiment; an unsupported trusted
   qualification scope remains an explicit limitation, not an automatic pass.

The first cycle under A1–A3 is the first A4 cycle. After it, select a **new**
capability from the authentic frontier; new evidence of the next reached
`_Gfx*` boundary is required. `_GfxBuildAndAddVertexShader` is not automatically
next: PR #353 already established scoped structural shader admission.

**Status (2026-12-11).** A4.1a authentic research selected
`_GfxSetConstantBuffer` as the next reached draw-state dependency
(acquisition `dsh-trace-m1u3ff6q`; caller `ShowBasicLoadText`, return
`0xedfc67`; slot 0, selector -1). The first clear's authentic caller is
`ShowBasicLoadText` through tail-called `CGraphics::ClearScene`, and its
effective null-colour default is `(0,0,0,1)`; the reconstructed `(0,0,1,0)`
and the retained checkpoint witness are not original evidence. The clear is
not the selected capability: the trusted observer refuses the `0x4500` mask,
undefined pre-state blocks a causal omission, and no G rendering capture route
exists. A4.1b/c require the approved `metal-live` trace scope for the new
function and a live differential contract in `validation/function_compare.py`;
both are trusted changes awaiting operator approval. A4.1a added no maintained
source (census 50,230).

## A5 — Shader-dependent preparation and expansion

The runtime consumes a digest-bound prepared shader association; the specialized
assembly pipeline is retired. The current research procedure is documented in
[E.0b](../knowledge/renderer/e0b-shader-discovery.md#research-work-order-loading-screen-shader-association).
Autonomous shader-dependent advancement needs:

1. observe the original shader sources and linked interface;
2. investigate/verify the original GL semantics;
3. translate with `tools/shader_translate.py`;
4. prepare the association (program documents, observation report, digests);
5. verify the closure with `tools/capture.py:_verify_association_closure`;
6. execute in authentic EU4 through the native parser/admission and retain
   live differential evidence.

**Known gap:** there is no maintained association builder; the historical
`build_association.py` is retired, and the observation report/step is
research-owned (the historical work order used temporary Add/Link
instrumentation). The association is ordinary digested data and the closure
verifier is maintained, so a documented one-off research step may suffice. If
the operation recurs, add one bounded preparation operation to an existing
owner — not a restored pipeline or a second translator. This does not block A1 or a CPU-side pilot, but it blocks
unattended progress through arbitrary shader-dependent Metal paths.

Capability expansion remains demand-driven, bounded by the reached frontier and
independent regression qualification. It is not a mandate to port the
92-function inventory or the historical Metal renderer.

## Provisional budget

Provisional, not approved. The implementation work order states the actual
per-file budget.

| Package | Scientific/enabling | Tests | Total |
| --- | ---: | ---: | ---: |
| A1 | +120…+250 | +40…+80 | +160…+330 |
| A2a | +80…+160 | +30…+60 | +110…+220 |
| A3a | +40…+100 | +30…+60 | +70…+160 |
| **First minimal slice (A1+A2a+A3a)** | **+240…+510** | **+100…+200** | **+340…+710** |
| A2b + A3b (joint, only when required) | +450…+900 | +160…+300 | +610…+1,200 |
| **Full provisional envelope** | **+690…+1,410** | **+260…+500** | **+950…+1,910** |

Approve the **340…+710** first slice before implementation; approve A2b/A3b
only for the concrete capability that requires them. The full envelope exceeds
the 500-total and 200-enabling thresholds and adds a new execution model and
correspondence obligation. The E.3a exception remains outstanding.

## Non-goals

- No second renderer, replay engine, comparison framework or artifact manager.
- No live serialization to reuse offline replay; no fake process for replay.
- No parallel agent runtime; DSH owns continuation.
- No OpenGL/Metal interoperability; M remains exclusive.
- No historical subsystem restoration.
