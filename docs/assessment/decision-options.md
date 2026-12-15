# Decisions for native Metal migration

## Final operator decisions

The operator chose **one interactive native DSH `/goal` submission per authorized session** with retained native history. Only the browser route requires demonstration. Headless activation is optional and requires no engineering for adoption. The [mission](realignment-roadmap.md#1-permanent-mission) and decisions below supersede conflicting recommendations in [#362](https://github.com/HagbardCel/eu4-mac-perf/pull/362) and earlier drafts of #363. The [historical approvals](realignment-roadmap.md#3-approved-operator-decisions-2026-12-12) remain intact.

| Decision | Approved direction | What changes and why |
| --- | --- | --- |
| D1 | Give the agent scientific and diagnostic discretion within one bounded native `/goal`. | Permit acquisition and comparator changes across the workspace. Separate operational protection and verdict authority from authorship. Checkpoint eligibility alone cannot select the executing revision. |
| D2 | Production must compile and translate shaders dynamically during authentic EU4 execution without depending on offline prepared associations. Native `glslang` and `SPIRV-Cross` remain approved. | [Existing linkage](architecture-and-scope-gaps.md#5-native-translation-has-three-distinct-proof-obligations) covers selected pairs. The agent chooses the implementation boundary, linkage representation, orientation handling and validation within the scientific standard. |
| D3 | Adopt selective engine-level migration and mandatory live O/G, G/M and O/M for replaced behavior. | Share recovered semantics. Allow hybrid G and native Metal internals. Production Metal must have no operational GL dependency. |
| D4 | Retire obsolete responsibilities end to end. Preserve evidence and distinct controls for continuing claims. | A historical consumer can itself be obsolete. The agent determines the scope and timing of [retirement](component-audit-and-consolidation.md#1-decide-which-responsibilities-still-matter). |
| D5 | Preserve independent qualification and authorize proportionate verification, reference inspection and ordinary regression retirement. | Unnecessary adversarial properties may retire outright. Group validator updates. Protect the meaning and strength of continuing claims. |
| D6 | Removal of the external `23e8b99c` runtime dependency is binding. Favor minimal consolidation of the existing helpers. | Preserve safeguards and restoration. A general runner rewrite is unnecessary. Unrelated migration can proceed independently. |

**Superseded restrictions.** [Zero net growth with redistribution](realignment-roadmap.md#aggregate-source-allowance) replaces routine growth approvals. Retiring an unnecessary secrecy requirement needs no equivalent denial test. Ordinary regression consolidation needs no per-case approval.

**D4 clarification approved by the operator.** Reject general backwards compatibility. [Preserve scientific knowledge](component-audit-and-consolidation.md#scientific-continuity) independently of old interfaces. This supersedes any expectation that current tools must verify old receipts. Compare fresh and retained results from the same current acquisition.

**Approved budget amendment.** The operator authorized [500 LOC of shared temporary overlap](realignment-roadmap.md#aggregate-source-allowance) for adoption and justified replacements. The interim maximum is 51,990 LOC. Reconcile on retirement, normally by session close. No promotion or merge above 51,490 LOC.

**Implementation review.** These decisions supersede the [P01–P08 review notes](https://github.com/HagbardCel/eu4-mac-perf/blob/7576d2bde7bd3a0cf0d800cf3b4fbab313ee6334/docs/assessment/implementation/plan_feedback.md). No higher allowance or mandatory deletions were approved. Include protected G routing, bounded Metal execution and safe final settlement in adoption. Leave capability-specific observations, D2 linkage and consolidation to demonstrated needs. The offline check is optional.

## Where should the migration boundary sit?

| Architecture | Decision and rationale |
| --- | --- |
| A. GL compatibility layer on Metal | Reject. Reproducing implicit state and the GL object model adds permanent machinery. |
| **B. Selective engine-level migration** | **Approved.** The agent chooses the simplest faithful boundary across retained callers and native resource ownership. |
| C. Comprehensive graphics-engine reconstruction | Reject. Rebuilding compatible scene orchestration widens implementation and proof obligations without a demonstrated benefit. |

## Minimum adoption requirements

The [implementation plans](realignment-roadmap.md#implementation-plans) map these conditions to changes in the existing authorities, focused verification and the evidence required before claiming readiness.

| Current constraint | Minimum change and evidence of adoption |
| --- | --- |
| [AGENTS.md §1](../../AGENTS.md#1-objective) and [§4](../../AGENTS.md#preservation-of-the-original-engine) prefer the smallest local intervention. [Architecture](../architecture.md#reconstruction-methodology) already supports hybrid G. | Put the mission in AGENTS.md. Clarify total complexity, coherent evidence, backend freedom and final GL independence in the architecture. Retain the three comparisons. |
| [§3](../../AGENTS.md#3-functionality-driven-development) allows narrow adapters for immutable evidence. | Require a continuing consumer, functional need and retirement condition. Evidence retention alone cannot justify an adapter. Preserve required engine and host contracts. |
| [§§7–8](../../AGENTS.md#8-growth-approval) and [§12](../../AGENTS.md#authorization-envelope) require advance approval for cumulative growth and new representations. [Budget history](../budget.md) contains prior exceptions. | Record the baseline, interim bound and promotion ceiling in the budget. Make thresholds reporting triggers. Let the agent choose internal representations within budget. Retain approval for substantial dependencies, new enabling subsystems, significant execution-model changes and excess growth. |
| [§10](../../AGENTS.md#10-independent-qualification) bans protected reads during compilation and execution. [Architecture](../architecture.md#qualification) assigns all of `validation/` to the qualifier. [Scientific tools](../../dsh/README.md#scientific-tools) restrict reference paths even though [agent-wide secrecy](../architecture.md#reference-corpus-limitations-accepted) is absent. [§14](../../AGENTS.md#14-execution-discipline) calls for the full gate. | Permit scientific reference inspection and diagnostic editing while protecting evidence writes and independent verdicts. Align §§10–12 and 14–15 with [risk-based verification](component-audit-and-consolidation.md#proportionate-verification). Settle [retirement authority](component-audit-and-consolidation.md#3-qualification-boundaries) independently of the old corpus. |
| [§12](../../AGENTS.md#permissions-versus-admission) protects observation boundaries. [Checkpoint rules](../../dsh/plugin/session.js) exclude most tools. [Bindings](../../dsh/plugin/tools.js) determine which revision runs. | Align checkpoints and execution with the [three roles](realignment-roadmap.md#authority-within-the-envelope). Allow candidate tooling and policy proposals while keeping approved launch, active instructions and verdicts under separate control. |
| [Fixed inventories and modes](architecture-and-scope-gaps.md#3-current-limits-on-scientific-tooling) constrain acquisition. | [Admit bound G capture and remove milestone controls](implementation/03-scientific-tools-and-checkpoints.md#exercise-the-acquisition-boundary). Verify routing and identities at adoption. Demonstrate a new scope during useful work without a protected edit. Report only demonstrated routes. |
| The [current example](../../dsh/README.md#canonical-live-enabled-session) passes a headless task. | Make the web profile canonical in the operating guide. Extend [launcher output](realignment-roadmap.md#one-native-dsh-goal) with the bound session details, resolved locations, browser instructions and copyable command. Direct the operator to DSH’s own URL announcement. |
| [Native history](architecture-and-scope-gaps.md#retained-session-traces) may lack the envelope, commit mapping or reason for disarm. | Correlate the actual launch, session, goal, Git and receipts. Verify recovery after completion, expiry, cancellation, failed settlement and recoverable abnormal termination. Report gaps and crash limits. |

**Demonstrate the interactive route.** Use a separately authorized offline check or [authorized migration](implementation/07-autonomous-migration.md) to verify that the [same goal continues across a changed checkpoint](implementation/05-native-continuation.md). Combine native observations with existing controls to establish [cancellation, expiry, cleanup and recovery](implementation/06-termination-and-traces.md). Live claims require live evidence.

## Disposition of the independent feedback

These IDs refer to the original review of #362. The [seven plans](realignment-roadmap.md#implementation-plans) incorporate the subsequent implementation review.

| Request | Assessment | Rationale |
| --- | --- | --- |
| R01 | Agree with a limit | [Hybrid G](../architecture.md#reconstruction-methodology) can reuse compatible original services. It must execute the claimed substitution itself. |
| R02 | Agree in part | Preserve consequential effects. Raw memory equality alone cannot prove pointer roles, preservation or dispatch. |
| R03 | Agree on capability | Keep targeted dynamic investigation and original GL observation available where needed. Retire dedicated workflows when smaller tools cover the remaining need. |
| R04 | Agree | [Retained programs](../knowledge/renderer/e0b-shader-discovery.md#retained-source-and-interface-inventory) show a real array-bound refusal and no within-pair orientation switch. |
| R05 | Amend | Test whether the underlying capability is necessary. A continuing claim needs coverage. An obsolete capability can retire with its dependent chain. |
| R06 | Agree on independence | Keep reproducible builds, independent decisions and meaningful controls. Retire secrecy requirements that serve no continuing purpose. |
| R07 | Agree | Establish faithful representative rendering before optimizing scheduling. Address actual correctness or capacity failures as encountered. |
| R08 | Go further | Neither a runner rewrite nor a prescribed first investigation belongs in the standing mission. |
| R09 | Agree | The [component ranges](component-audit-and-consolidation.md#4-how-to-read-the-size-target) sum correctly. Realizable savings remain unknown. |
| R10 | Agree | Describe the actual coverage. A [small lifecycle case](architecture-and-scope-gaps.md#6-what-the-independent-gate-proves) detects an error absent from the final image. |
| R11 | Strengthen | Exclude primary-checkout cleanup. Merged branches and prunable worktree labels cannot establish whether untracked research is disposable. |

## Separate maintenance decision

Any broader workspace cleanup needs separate authorization. Establish ownership, active worktrees, unmerged changes, unique evidence and recovery before relocation or removal. Preserve the [tracked pilot evidence](component-audit-and-consolidation.md#baseline-findings). Routine cleanup is limited to disposable outputs owned by the designated worktree.
