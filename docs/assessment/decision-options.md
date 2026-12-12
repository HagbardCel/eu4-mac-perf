# Choices for native Metal migration

[PR #362](https://github.com/HagbardCel/eu4-mac-perf/pull/362) recorded [six approvals](realignment-roadmap.md#3-approved-operator-decisions-2026-12-12). The following amendments are proposed for operator review. The [permanent mission](realignment-roadmap.md#1-permanent-mission) replaces the sequence of preparatory phases and the function-specific starting assignment.

## Where should the migration boundary sit?

| Architecture | What it preserves | Consequence |
| --- | --- | --- |
| A. OpenGL compatibility layer on Metal | The GL call interface, implicit state machine and object model | Makes Metal maintain GL abstractions even when the game needs only their effects. Reject as the production architecture. |
| **B. Selective engine-level migration** | Compatible engine behavior and the interfaces used by retained callers | **Recommended.** Choose the boundary from dependencies and ownership. Metal can use native representations and scheduling without duplicating scene orchestration. |
| C. Comprehensive graphics-engine reconstruction | Interfaces above the graphics engine | Widens the reconstruction and validation burden to compatible engine behavior. Reject without a demonstrated need. |

The choice within B belongs to the autonomous agent. A retained function can be inexpensive when one conversion serves all its consumers. Replacing a larger unit can be simpler when retention would require synchronized copies of implicit state. Count the resulting code and obligations on both sides of the boundary. A count of untouched functions misses those maintenance costs.

## Proposed changes to D1–D6

| Decision | Refined direction | Why change the earlier proposal? |
| --- | --- | --- |
| D1 | **Authorize scientific investigation and tool development by default** inside the agreed envelope. Extend checkpoint eligibility to diagnostic work. | Trusted verdicts can run from a pinned checkout while the agent improves its instruments. Requiring a trusted change for each diagnostic would interrupt ordinary investigation. |
| D2 | **Develop native Metal shader compilation as authentic requirements emerge.** Keep one implementation for applicable live and replay use. | Compiler linkage alone cannot establish engine-visible linkage or sampled-resource behavior. The [recorded shader gaps](architecture-and-scope-gaps.md#4-native-translation-has-three-distinct-proof-obligations) constrain claims without prescribing a program order or a universal solution. |
| D3 | **Adopt B.** Share recovered engine semantics and the typed contract. Give GL and Metal control of their own internals. | Mandatory O/G, G/M and O/M comparisons test consequential behavior. Identical resource layouts, shader representations and pass schedules would restrict native design without proving equivalence. |
| D4 | **Retire obsolete responsibilities end to end.** Keep evidence and independently useful controls. | A historical case, host and comparator can justify each other indefinitely. [Evaluate their purpose together](component-audit-and-consolidation.md#1-decide-which-responsibilities-still-matter). |
| D5 | **Keep scientific independence proportionate.** Remove historical obligations that no longer protect current claims through an approved change to the gate. | Reproducible references and meaningful failures justify controls. A hypothetical adversarial agent alone does not justify expanding them. |
| D6 | **Remove the legacy runtime dependency through minimal consolidation.** Allow other migration work to proceed concurrently. | Preserving safe launch and restoration matters. A particular module name, line estimate or prerequisite runner rewrite does not. |

## What adoption changes

- [Engine preservation policy](../../AGENTS.md#preservation-of-the-original-engine) currently favors the smallest local intervention. Apply that preference to total maintained complexity across the affected capability. Require evidence for both compatibility and the chosen replacement scope.
- [Checkpoint policy](../../dsh/plugin/session.js) currently gates changes by path. A diagnostic comparator using admitted observations should be editable and checkpointable even when it lives alongside trusted code. Its candidate version cannot change which inputs the independent validator admits or what it calls exact.
- The operator set [zero net growth](realignment-roadmap.md#aggregate-source-allowance) across the realignment. A cumulative ceiling lets the agent choose what to consolidate and where to reinvest the savings. Existing approvals for enabling infrastructure still apply.
- The [independent gate](component-audit-and-consolidation.md#3-qualification-boundaries) remains binding until the operator approves changes to its scope. The agent can investigate and propose retirements in parallel with ordinary migration work.

## Disposition of the independent feedback

| Request | Assessment | Rationale |
| --- | --- | --- |
| R01 | Agree with a limit | [Hybrid G](../architecture.md#reconstruction-methodology) can reuse compatible original services. It must execute the claimed substitution itself. |
| R02 | Agree in part | Preserve consequential effects. Raw memory equality alone cannot prove pointer roles, preservation or dispatch. |
| R03 | Agree on capability | Keep targeted dynamic investigation and original GL observation available where needed. Retire dedicated workflows when smaller tools cover the remaining need. |
| R04 | Agree | [Retained programs](../knowledge/renderer/e0b-shader-discovery.md#retained-source-and-interface-inventory) show a real array-bound refusal and no within-pair orientation switch. |
| R05 | Amend | A necessary capability needs coverage before its old implementation disappears. An obsolete capability can retire with its dependent chain. |
| R06 | Agree on independence | Preserve protected compilation, execution and meaningful controls. Reassess the scientific question behind each historical obligation. |
| R07 | Agree | Establish faithful representative rendering before optimizing scheduling. Address actual correctness or capacity failures as encountered. |
| R08 | Go further | Neither a runner rewrite nor a prescribed first investigation belongs in the standing mission. |
| R09 | Agree | The [component ranges](component-audit-and-consolidation.md#4-how-to-read-the-size-target) sum correctly. Realizable savings remain unknown. |
| R10 | Agree | Describe the actual coverage. A [small lifecycle case](architecture-and-scope-gaps.md#5-what-the-independent-gate-proves) detects an error absent from the final image. |
| R11 | Strengthen | Exclude primary-checkout cleanup. Merged branches and prunable worktree labels cannot establish whether untracked research is disposable. |

## Separate maintenance decision

Any broader workspace cleanup needs separate authorization. Establish ownership, active worktrees, unmerged changes, unique evidence and recovery before relocation or removal. The [pilot contract](../knowledge/functions/_GfxSetConstantBuffer/contract.md) links a receipt that the [evidence guide](../evidence.md) identifies as emulated-original. Preserve its identity and classification. Routine cleanup is limited to disposable outputs owned by the designated worktree.
