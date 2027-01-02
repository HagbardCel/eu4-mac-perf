# 7. Activate continuous autonomous migration

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1–D6 · Permanent objective across bounded, operator-authorized sessions

**Activation.** Phase 7 activates continuous autonomous migration as the normal development environment. There is one permanent scientific objective, defined in [AGENTS.md](../../../AGENTS.md#1-mission-and-authority) and the [permanent mission](../realignment-roadmap.md#1-permanent-mission). Every authorized session pursues that same objective within its own bounded envelope; no session, campaign or authorization defines a separate scientific scope. The autonomous agent determines the current authentic execution frontier, the consequential limitations and the scientific scope dynamically from the repository, [status](../../status.md), knowledge and retained evidence.

Session expiry, cancellation or an operational interruption ends only the authorized execution session. It does not complete or replace the permanent objective; later authorized sessions resume the same mission from accumulated source, knowledge, evidence and Git checkpoints. Operational acceptance of the Phase 4–6 infrastructure is an external evaluation of normal autonomous work, not an additional objective or demonstration task for the autonomous agent.

**Entry.** Use the [adopted mission](01-mission-and-architecture.md), the configured [web route](04-interactive-launch.md) and an unexpired operator envelope with safeguards in force. Start from the actual candidate, [status](../../status.md), knowledge entries and retained receipts. Identify how far exclusive Metal ran and which behavior the evidence actually establishes. Recheck changed assumptions before reusing a result. The agent chooses what to investigate and in what order. Useful work here can provide the first [continuation demonstration](05-native-continuation.md), but no session is assigned a separate scientific package.

## Work from an observed limitation

The ordinary chronological workflow for each function or coherent capability is O → G → M. The agent may choose experiment order only within that workflow or under an explicit exploratory exception for a concrete scientific or architectural question (for example unknown boundary/dependency discovery); record the reason, keep the work experimental, and return to missing G reconstruction and comparisons before treating the capability as complete. Do not accumulate unrelated exploratory replacements. Label temporary substitutions and their limits. Require all applicable comparisons below before claiming migrated correctness.

1. Identify a consequential unknown, discrepancy, blocked execution or unnecessary cost. Make the question, configuration, expected observation and stopping condition clear through ordinary session work, existing receipts or concise knowledge updates. No separate per-experiment plan or report is required. Use existing evidence, static analysis and targeted LLDB where sufficient. Do not repeat an unchanged failed run without a reason.
2. Select the [intervention boundary](01-mission-and-architecture.md#decide-the-intervention-boundary). Demonstrate compatibility for consequential retained behavior. For every replacement, including a replaced portion of a mixed function, recover the original semantics and establish a faithful G implementation. Reuse native ABI, state and ownership checks. Introduce a dedicated workflow only for an effect simpler observations cannot establish.
3. Exercise the corresponding native Metal implementation. Preserve resource identity, effective contents, update order, earlier in-flight reads and destruction. Refuse unsupported domains precisely. Retain the last valid result when exploration advances into unknown territory.
4. Use the comparisons below, isolate discrepancies, correct and repeat the affected observations. Apply [proportionate checks](../component-audit-and-consolidation.md#proportionate-verification), consolidate and let the next native round continue. A blocked experiment redirects work. It ends the goal only if no meaningful authorized work remains.

## Decide what the observations establish

Before comparison, establish corresponding inputs, invocation or submission, resource roles and initial contents, target, order and observation point. Record executable and artifact identities, environment, assumptions and omissions. Pointer values and backend handles alone cannot identify corresponding resources.

For rendering use the [bound G capture route](03-scientific-tools-and-checkpoints.md#route-reconstructed-gl-capture-during-adoption) on the active context. An original caller RVA may locate O while G issues the corresponding call from a candidate image. Retain the actual context and match the semantic operation, dispatch, resource effects and applicable presentation boundaries. Reuse submission and pre-swap observations. Index equality alone cannot establish correspondence. Preserve applicable caller checks at retained engine boundaries.

| Comparison | Required positive evidence | Consequence of disagreement |
| --- | --- | --- |
| O/G | Authentic O and actual reconstructed dispatch in authentic G. Verify no delegation of the claimed effect. For rendering use the maintained GL backend on the active context. Hybrid ownership must be compatible. | Recheck correspondence and reconstruction. G cannot establish the disputed behavior for M. |
| G/M | Established G effects and corresponding native M effects under verified exclusive initialization and dispatch. | Investigate translation, lifetime, state and submission differences. Preserve both observations. |
| O/M | Direct comparison against authentic O over the same scope. | Withhold equivalence even if G and M agree. Check shared assumptions. |

Compare all consequential ABI, state, resource, restoration, intermediate rendering and presentation effects exactly where applicable. A CPU-only effect needs no artificial draw. Identical pixels with a missing update fail the affected claim. Missing correspondence, an unsupported operation or absent evidence cannot become an exact result. Use negative controls that actually perturb the claimed effect. Report execution progress, diagnostic agreement and unavailable observations separately from an [independent verdict](02-authority-and-source-budget.md#verify-the-decisions).

## Apply the production constraints when relevant

### Dynamic shader compilation

D2 requires removing production reliance on precomputed program directories. The current [adapter](../../../renderer/live/metal_live_adapter.mm) retains source bytes per shader in `eu4_live_metal_shader_add_stage`. [`wrapper_link_shader`](../../../renderer/live/eu4_metal_live.mm) currently selects a prepared program before `eu4_live_metal_shader_link` can publish the backend index. Preserve the stage data and the link effects required by verified consumers. The agent chooses the implementation boundary, linkage representation, orientation handling and tests.

**Before integrating D2**, inspect [CMake](../../../CMakeLists.txt) and [provisioning](../../../agent/provision.sh). Verify an offline compile and link with the approved `glslang` and `SPIRV-Cross` headers and transitive libraries for x86-64 EU4 under Rosetta. Prefer pinned static archives in an existing external location or minimal operator-managed prefix. Record upstream versions or commits. Check arm64 only for continuing native consumers that need it. Inspect the final live dylib’s actual slice and [dependency closure](../../../tools/candidate.py). Reject incompatible or unapproved dependencies.

Change provisioning, launcher bindings or permitted build inputs only for demonstrated access gaps. Avoid session downloads, vendoring and new package infrastructure. Missing dependencies limit D2 integration alone.

- Use the actual stage bytes, order and engine layout. Preserve the [retained readers](../../knowledge/renderer/e0b-shader-discovery.md#original-link-postconditions), active and absent locations, array bounds, sampler units and observable failure behavior. A failed translation or backend admission must never publish a usable program. Preserve ownership on failure and destruction.
- Follow the sampled resource through helpers and changes of binding. Preserve earlier draws. Do not invent missing array values.
- Permit reuse of valid runtime-derived shaders and pipelines. Reject stale entries when compilation or binding inputs invalidate them. Demonstrate a fresh compilation from authentic stage sources, link effects and resulting rendering without a prepared association. If caching is used, exercise a cache miss. A cache hit alone cannot establish D2. Verify a meaningful failure path. Retire superseded translation code when continuing uses are covered.

### Consolidation and performance

- **Consolidation.** Use the [whole-responsibility test](../component-audit-and-consolidation.md#1-decide-which-responsibilities-still-matter). Preserve provenance, conclusions, limitations and distinct controls for continuing claims. Apply [the compatibility rule](../component-audit-and-consolidation.md#scientific-continuity) to each change. Move continuing consumers to the current contract together and remove superseded representations, readers and execution paths. Preserve required original-engine semantics. Check headless utility and new P-code uses independently of frozen replay. Neither is a mandatory deletion. Track [D6](06-termination-and-traces.md#remove-the-legacy-runtime-dependency) without blocking unrelated work.
- **Production and performance.** Prove startup, representative rendering, presentation and shutdown without operational GL, fallback or interoperability before claiming production independence. Keep diagnostic artifacts separate. Compare measured bottlenecks on corresponding faithful workloads and repeat affected differentials after optimization. Guessed savings and a faster divergent run establish no improvement.

Distinguish verified effects, representative multi-frame execution and GL independence over the demonstrated lifecycle. Broader production readiness requires evidence across relevant workloads and an account of outstanding limitations. A loading screen or menu sequence can establish progress while leaving substantial paths unobserved. Continue until the [permanent mission](../realignment-roadmap.md#1-permanent-mission) is supported by evidence or another authorized stopping condition applies.

## Operational acceptance evidence

The first substantive normal autonomous sessions retain evidence for each dimension below using native history and existing scientific receipts. This is an external evaluation of normal autonomous work, not an additional objective for the autonomous agent, a separately scoped campaign or a mandated demonstration. Do not interrupt productive work, require artificial source changes or force unnecessary live experiments merely to populate a row; no additional instrumentation is required.

| Dimension | Required evidence |
| --- | --- |
| Interactive launch | Actual browser submission, correct session and bound launch facts |
| Native continuation | Automatic subsequent goal round under unchanged goal identity and revision |
| Checkpointing | Useful executed change, settled commit, correct ancestry and subsequent reuse |
| Scientific tool usability | Actual discovery and invocation of required capabilities |
| Scientific progress | Meaningful reverse-engineering or native Metal migration results |
| Termination | Actual disposition, worker settlement and applicable cleanup |
| Trace recovery | Recoverable native behavioral history and correlation with scientific and Git evidence |
| Execution economics | Native usage, timing and cost information where exposed |

## Close and learn

Use the [session report](../../../AGENTS.md#8-execution-documentation-and-completion) and [retained history](06-termination-and-traces.md#recover-the-behavioral-record). Identify initial and final reach, demonstrated correctness, evidence, retained and replaced behavior, unresolved limitations, Git state, informational source deltas, decisions needed and termination reason. Harness-development source growth remains numerically budgeted; migration growth is informational. Preserve incomplete work. Never promote automatically.

Before substantial harness changes, compare representative sessions for repeated investigation, missed knowledge, excess qualification, tool refusals, duplicated infrastructure and lost continuation. Compare verified progress and maintained complexity against elapsed wall time. Overlapping tool durations cannot be summed as elapsed effort. Vary instructions, model or tools only where observations support an improvement. Raw activity counts establish no progress.

## Completion states

Distinguish three states. **Activation complete** means the permanent operating model is adopted, the existing execution environment is verified and normal autonomous migration is activated. **Operational acceptance complete** means the deferred Phase 4–6 native launch, productive continuation, checkpointing, termination, history recovery and D6 requirements are supported by actual evidence from normal autonomous work. **Permanent mission complete** means authentic EU4 operates faithfully and efficiently through native Metal over the relevant production lifecycle and workloads.

Phase 7 activation does not imply operational acceptance, and operational acceptance does not imply completion of the permanent scientific mission. Incomplete operational acceptance in an initial session does not replace normal autonomous development with a separately planned scientific work package. Promotion and merge remain explicit operator decisions.
