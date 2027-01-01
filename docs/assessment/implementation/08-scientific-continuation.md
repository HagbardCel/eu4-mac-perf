# Scientific continuation in native DSH

## Approval assessment

The persistent candidate reached 897,948 operations in an experimental capture. Its first presented frame has retained comparison evidence. Later frames and the effects of several intervening operations remain open. The latest inspected session completed 716 tool calls across three working rounds. One round ran four captures without a live differential. The current tool lifecycle settles launches and checkpoints source, but a successful diagnostic comparison has no bearing on the next scientific decision. See [migration status](../../status.md), [native continuation](../../../dsh/README.md#native-continuation) and [authority and growth rules](../../../AGENTS.md#4-budget-and-approval).

Use the existing goal, plugin, comparison CLI and launch record. One agent-facing action should answer whether the current evidence supports progression and expose the specific missing observation. A dossier-only workflow is smaller, but offers no immediate check on a mismatched invocation or a comparison that covers only part of the effect. Native DSH goals and checkpoints already supply scheduling and durability. Git already supplies revision and ancestry checks. An external workflow engine, separate validation agent, or repository write policy adds a second owner without establishing any graphics effect.

The work extends the following existing owners.

| Owner | Change |
| --- | --- |
| DSH tool routing | Register `eu4_progress`, bind results to the active question, and use the existing diagnostic worker for reviewed and candidate comparisons. |
| DSH session and launcher | Carry one active question and its parents through native continuation. Store the handoff in the existing launch record, using existing workspace identity and settlement checks. |
| Live function comparison | Report compared effects from the existing contracts and reuse the canonical admission and comparison in the reviewed route. |
| Acquisition | Use the existing trace mode and the mode parsed by the capture worker to distinguish normal and exploratory Metal requests before launch. |
| Knowledge | Keep observations, causal reasoning, limits and historical settlements in the existing dossiers. |

The migration brief and operating guide retire the Metal source-reading restriction and the instruction to checkpoint O/G and M separately. Reuse shared request validation, worker decoding, retained acquisition admission and the DSH integration fixtures. The estimate credits zero source deletions.

## Implementation after approval

### Progression and state

Keep the native goal and its deadline. Permit transitions during a round. Persist a versioned scientific field in the launch record using the existing atomic update. It contains the active question and parent chain, plus the latest settlement needed for handoff. Each question has a plugin-assigned identity, a human-readable scope, the relevant entry, caller and invocation correspondence where applicable, required effect identifiers, stage and evidence references. Keep exclusions, unresolved observations and reviewed obligations attached to the question. Historical settlements and their references belong in the dossier.

| Action | Required input and effect |
| --- | --- |
| `open` | Question, scope and material effects. Create an O/G investigation when none is active. To revisit a settled question, supply its dossier reference and the reason its evidence is stale. Refuse replacement of an open question. |
| `depend` | Parent identity, proposed scope and effects, and the retained observation or research reference explaining the causal need. Push an O/G investigation and preserve the parent. Refuse an ancestor scope already under investigation. If a cycle emerges, add its unresolved effects to the current scope and investigate a smaller observable effect. |
| `advance` | Active identity, required effects added since opening, and references to qualifying O/G comparisons. Grant the normal M stage only for the applicable O/G effects. Preserve prior obligations. |
| `settle` | Active identity, required effects added since advancement, evidence for the applicable O/G, G/M and direct O/M effects, and the dossier reference containing findings and limitations. Return to the parent or permit another question. Label any closure that relies on candidate-developed contracts provisional. |

Every action returns the current question and outstanding obligations. A refusal leaves the native goal active. New effects augment the scope keyed by its original identity. If the additions require O/G work, return to that stage. Match completions to the question active when the tool was invoked. Parallel completions from a previous question cannot advance its successor. Persist the transition before reporting success.

Use the existing `agent/pre-step` hook to append concise context to an admitted model step at round entry and after a state change or compaction. Preserve the native terminal wrap-up. Use the existing tool guard for an agent's `update_goal` request with action `complete` while a question is open. Leave operator commands, operational failure and native settlement on their existing paths.

### Scientific tool boundaries

Keep ordinary editing, subprocesses, builds and tests available. The migration brief places normal M implementation after `advance`. Direct M traces and captures require either an active M stage or an explicit exploratory question. For prepared captures, pass the scientific constraint in the existing plugin-to-worker binding and apply it to the request already parsed by the trusted worker. A scientific refusal uses the settled, not-started request result and precedes evidence allocation and game launch. The operator's modes remain the upper bound. Tag successfully completed exploratory acquisitions using the result's admitted mode. Exploratory reach alone earns no progression credit.

Keep the current candidate comparison invocation as the default. Add an explicit reviewed invocation of the same Python module, from the trusted integration root with the approved interpreter and the existing retained-reference resolver. It accepts the existing pair and invocation arguments and returns JSON on stdout. It receives no candidate output path and imports no candidate code. Pin and record the clean integration revision for this route. Record provenance from trusted routing rather than accepting a provenance label supplied by the candidate.

Read the request and observation identities through the existing admission flow. Include the executable, entry, caller, selected invocations, roles, observation digests and observed candidate library identity in the comparison result or its existing references. Record precisely which contract-local effects were checked. Add this metadata to the existing contracts, starting with tests for resolve and texture initialization. Resolve header agreement and texture initialization metadata receive credit only within their observed scope. Missing effect metadata leaves that effect uncredited. Keep comparison dispositions and tolerances intact.

Use actual results from the comparison tool, keyed to the question, tested effect and invocation. A relevant reviewed divergence remains open until an applicable reviewed result resolves it. An unrelated exact result cannot replace it. A scientifically justified mismatch of observations remains recorded and requires corresponding evidence for the underlying effect. Candidate-developed contracts may add scoped provisional evidence. The agent links its positive and material negative controls to the tested contract revision in the dossier and reports their executed results. This is diagnostic evidence from the candidate. Existing reviewed checks still run for the same scope where available. Skeleton contracts, absent controls and unobserved effects earn no credit.

### Recovery and evidence applicability

Use the launcher under its existing workspace and home locks. Select the most recent prior launch with scientific state for the same workspace, branch and isolated anchor whose confirmed settled SHA is an ancestor of admitted HEAD. Preserve the question and open discrepancies when the launch was interrupted. Verify the saved references through the existing admission and comparison paths before relying on them. A missing artifact, changed digest, unavailable comparator revision or uncertain implementation association reopens the affected stage, with a precise diagnostic. A launch record created before this feature supplies no recovered scientific state. Start from the existing dossier in that case.

The agent reports consequential edits when requesting progression and when reopening a settlement. A consequential G edit invalidates affected O/G and dependent comparisons. A consequential M edit invalidates affected M comparisons. Rerun a changed comparator against still-applicable retained inputs. Carry earlier observations with their observed library identities. A Git checkpoint or documentation edit alone preserves their meaning. Source context marked unverified stays unverified. If a rebuilt library or consequential source change affects the claim, reacquire affected observations before crediting the current implementation. Use acquisition references, existing digests and Git. A new source dependency analyzer or history index would require more code and still leave semantic applicability to the investigator.

## Verification and rollout

- Extend existing DSH tests for an unrelated `open`, parent recovery after `depend`, missing, divergent or unrelated O/G, provisional closure, reviewed discrepancies, concurrent late results, multiple progressions in one round and agent mission completion with an open question.
- Exercise the normal and exploratory direct, prepared and trace request paths. Verify that a scientific refusal starts no acquisition, and retain the current deadline, settlement, cancellation and ownership controls.
- Test recovery from a confirmed ancestor, pre-feature records, missing or replaced evidence, changed comparator identity, consequential implementation changes and documentation-only changes. Exercise the installed DSH continuation and compaction hooks offline before relying on them live.
- Reuse the retained texture and resolve trace pairs to verify scoped comparison metadata. Confirm that CPU-only resolve exactness cannot satisfy a copy obligation and that the reviewed comparison route accepts only admitted research references. Use the existing verification matrix. [Proportionate verification](../component-audit-and-consolidation.md#proportionate-verification)
- Reconcile the persistent candidate through the existing between-window procedure. Use later-frame comparison to choose the first consequential gap as soon as the required observation is available. The Metal adapter currently reads back the first presentation. A later-frame change should reuse its readback and the original GL presentation selector, with bounded output and explicit correspondence. Protected observation changes require their own assessed authorization. [Between windows](../../../dsh/README.md#between-windows)
- In a separately authorized normal-duration window, inspect existing native history, diffs and dossiers for useful applications of `eu4_progress`, resolved discrepancies, justified dependencies, evidence reuse and the rate at which established effects grow. Obtain actual GPU copy evidence for a resolve claim and show the applicable controls detect an omitted copy, wrong source, wrong region or mip and wrong destination contents even when headers match.

### Baseline checks completed

`redevelopment` is at `1c216aa1`. Its Git-blob census is 58,562 harness LOC and 12,473 migration LOC, totaling 71,035. The approved ceiling of 58,600 leaves 38 lines. The persistent candidate is at `d524f42` with pre-existing reconciliation edits. The DSH integration suite passed 28 tests. The focused Python texture and resolve suites passed seven. Four read-only retained comparisons returned scoped exact results, including the selected texture 125↔124 pairs with the approved cross-backend name exclusions, and the resolve O/G header comparison. These checks supply a baseline for implementation and measure no new scientific effect.

## Bounded allowance and protected changes

The estimate groups shared implementation and tests by ownership. It includes the full progression mechanism, reviewed routing, launch-record recovery and the scientific request boundary for Metal. Dedicated later-frame acquisition and new function-specific effects are separately costed when their observed scope is known. Report their cumulative deltas alongside this work. The initial renderer and function-specific comparison scope adds only effect descriptions and focused controls using existing observations.

| Responsibility | Estimated added | Estimated removed | Estimated net |
| --- | ---: | ---: | ---: |
| Harness enabling · tool, stage and evidence association | 110–155 | 0 | 110–155 |
| Harness enabling · native context and launch-record recovery | 55–85 | 0 | 55–85 |
| Harness enabling · reviewed comparison route and scientific request checks | 65–100 | 0 | 65–100 |
| Harness tests · progression, routing, native recovery and refusal controls | 105–150 | 0 | 105–150 |
| **Harness total** | **335–490** | **0** | **335–490** |
| Migration science · effect descriptions in existing contracts | 30–55 | 0 | 30–55 |
| Migration tests · effect-specific controls | 12–25 | 0 | 12–25 |
| **Migration total, informational** | **42–80** | **0** | **42–80** |

The upper estimate projects 59,052 harness LOC, 12,553 migration LOC and 71,605 total LOC. Completing this package requires prior approval to raise the permanent harness ceiling from **58,600 to 59,052** and to change the cooperative scientific request boundary, add scientific state to the launch record and route reviewed comparisons through the trusted integration checkout. The request covers scientific progression and its offline verification. Later-frame protected observation, live execution, validator changes, promotion and merge retain their existing approval requirements. Report the actual two-role census, retained coverage and deviations before integration. See the [source budget](../../budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18).

## Implementation verification

The operator approved the ceiling and protected changes for this package. The working-tree census records +403 harness LOC and +12 migration LOC. The brief now uses scientific progression in place of separate stage checkpoints and source-reading restrictions. Cross-window recovery reopens the most recent applicable question for comparison replay. Shared evidence admission verifies the retained inputs during replay. Progression also checks the observed G and M library digests against the current bound libraries.

Both architecture builds were current. The DSH integration suite passed 30 tests. The trace suite ran 141 tests with nine skips and zero failures. The broader capture run in the workspace sandbox hit the legacy OpenGL context limitation. The capture suite then passed all 23 tests outside the sandbox. A recovery exercise refused the newest fixture launch record on the wrong history and selected a confirmed ancestor. The retained texture and resolve differentials reproduced scoped exact results. The stdout-only resolve comparison reported argument and header coverage. A destination copy, later-frame correspondence and autonomous behavior over a live window remain to be established.

## Review corrections

The follow-up to `59ec3252` keeps materially distinct comparison results, supports justified invocation corrections and retains completed dependency evidence. It checks each effect against corresponding observations across the three pairs. Explicit supersession records the new comparison and its rationale. Candidate comparison output includes the reviewed result when it blocks progression. Provisional coverage cites the retained divergent control executed under the same comparator digest.

Normal Metal admission checks the active O/G evidence again. Recovery rechecks retained observation and request digests, comparator identity, the bound libraries and relevant source contents. It reopens affected findings when those checks fail. A source change can invalidate a result even when a library has yet to be rebuilt. Acquisition source context remains visible and the source-to-binary association remains unverified. Effect metadata now describes the observed scope of all 25 live function contracts. Generic image comparisons still serve as diagnostics. Scientific credit for a GPU effect requires corresponding admitted observations of that effect.

The follow-up adds 69 net harness LOC and 24 net migration LOC. The two architecture builds were current. DSH integration passed all 30 tests. The combined trace and capture routing run passed 144 tests with nine skips. Four retained differentials reproduced their scoped outcomes.

## Causal validity corrections

Supersession now depends on the continuing applicability of the named resolving comparison for the same question, mode pair and review tier. Completed dependencies carry flat, scope-specific obligations back to their parent; parent effects require observations of the parent's own question, expired dependency proof prevents closure, and revisiting a dependency preserves sibling and nested dependencies without duplicating results. Candidate control credit requires a retained divergent candidate comparison with non-empty `findings`, matching function entry across both reference and candidate observations, matching comparator contract digest, and matching `failed_effects`.

The candidate artifact snapshot records the configured Ninja target's dry-run freshness result alongside existing source context. Progression rechecks freshness and digest for the bound output. The target's own build graph determines input relevance. This replaces the JavaScript source exclusion rules. The recorded association between source and binary remains unverified. Historical acquisitions without the freshness observation remain usable for diagnosis.

The reviewed comparison worker (`validation.function_compare --progress`) imports `admitted_output_file`, checks clean integration `tools/` and `validation/` state along with the pinned commit and comparator digest, and reuses `trace.admit_acquisition` (verifying mode pair, function entry, request/observation digests and library identity) for both credited and negative-control observations. This replaces partial revalidation in JavaScript. Consolidating repeated test helpers in `tests/test_trace.py` funded the persisted Python `progress_proof` / Ninja regression test and expanded Node regressions at +13 net harness LOC from `89b46e5e` (59,047 harness LOC, 5 below the approved 59,052 ceiling; 0 migration LOC).

Both architecture builds (`arm64` and `x86_64`) were current. The DSH integration suite passed all 30 tests, covering the three incorrect progression decisions from the review plus parent effect isolation, cross-question supersession refusal, nested dependency revisit and malformed control refusal. The Python trace suite ran 137 tests (0 failures, 9 skips), including a persisted Ninja-backed `progress_proof` test exercising target-specific freshness, source modification without rebuild, rebuilt library digest mismatch, stale acquisition snapshot, refused lifecycle admission, dirty integration dependencies and negative-control validation. The capture suite passed all 23 tests (outside the sandbox for legacy OpenGL), the launcher suite passed all 4 tests including the real Seatbelt control (outside the sandbox), and the evidence suite passed all 10 tests. The live autonomous window remains the behavioral acceptance check.
