# Metal function observation authorization and reconciliation

**Recorded 2026-12-10; reconciled 2026-12-11.**

## Prior execution

The operator directed the phase *"Next phase: Complete the first autonomous
O/G/M reconstruction cycle"* and supplied the bounded work order for A3a
completion and the first A4 cycle. The extension was implemented and the
authentic campaign was executed on 2026-12-10.

The earlier version of this record treated that work-order directive, combined
with the session's disabled per-action approval, as authorization for the whole
extension. **That was not correct.** `AGENTS.md` requires explicit approval for
trusted-infrastructure changes, more than 200 net enabling lines and a live
session; the work order itself described the source budget and 45-minute window
as proposals; and the recorded A2a authorization explicitly excluded Metal
observation. The prior execution therefore had **no recorded prior approval**
for the trusted boundary, source growth or live campaign. Disabling individual
tool-approval prompts is an operational setting, not scientific, budget or
infrastructure approval.

## Operator decision (2026-12-11)

The technical review of PR #357 (head `4f5715b3`) recommended retrospective
approval. **A technical-review recommendation is not an operator decision.** On
2026-12-11 the operator issued an explicit decision:

1. **Scope and trusted boundary.** Retrospective acceptance of the bounded
   `metal-live` function-observation extension is approved, subject to
   completion and verification of the final localized corrections (X01–X04,
   now applied in `c08800d9`).
2. **Two-window campaign.** The documented two-window DSH campaign is accepted
   as an operational exception within the original 45-minute absolute deadline.
3. **Scientific acceptance.** The demonstrated **L5** result for the scoped
   authentic O/G/M `_GfxCreateDepthStencilState` differential is accepted,
   including the deliberate-defect experiment, restored agreement and
   independent qualification.
4. **Prior authorization.** The operator acknowledges that the original
   implementation and campaign lacked recorded prior approval. This decision is
   retrospective acceptance, not attribution of prior authorization.
5. **Source budget.** The operator approved the measured implementation of
   **+401** maintained lines (**+218 enabling**, **+183 tests**), subject to
   final census reconciliation. The final reconciled census is **+400**
   (**+215 enabling**, **+185 tests**): enabling is **+30** over the +185 cap
   and total is **+95** over the +305 proposal. This record reconciles the
   approval to the final +400 implementation; the arithmetic correction is in
   [budget.md](../budget-history.md#a3a-metal-function-observation-census).
6. **Scope limit.** No additional reconstruction capabilities, infrastructure
   expansion or relaxed acceptance criteria are authorized.

**Final integration authorization has not been granted.** Obtain it before
merging into `redevelopment`. The PR remains open.

## Session chronology and W06

| Window | Session | Start (UTC) | End (UTC) | Configured deadline | Role |
| --- | --- | --- | --- | --- | --- |
| 1 | `session-26635486…` | 22:11:32.050 | 22:25:21.637 | 22:56:31Z | O/G/M and the refused preferred defect; ended after the restored M acquisition |
| 2 | `session-fbf073a3…` | 22:26:34.554 | 22:33:45.820 | 22:54:33Z | Fallback defect, restore, cold comparisons and qualification |

Both windows ended before the original `22:56:31Z` absolute deadline; the second
window's configured deadline (`22:54:33Z`) is also before it. The split is not
merely a sum of active durations.

**Cause of the first termination.** The headless agent ended its turn after the
restored acquisition so that the bounded session could checkpoint before
qualification. The session recorded `turn_end: completed` and the launcher
process exited; the goal created during that turn did not produce a
continuation in the same process. This is a DSH headless continuation
limitation, not a scientific refusal. No parallel continuation mechanism was
added. The operating instruction is corrected: when HEAD is already the settled
clean checkpoint and the worktree is clean, run qualification in the same
round rather than ending the turn.

## Applied corrections

The W01–W06 corrections are at `bcba2c3a`; X01–X04 are at `c08800d9`.

| Finding | Disposition |
| --- | --- |
| W01 narrow M scope | Trusted `metal-live` observation is refused unless the function is `_GfxCreateDepthStencilState`, RVA `0x15e9d61` and replacement `eu4_metal_live_create_depth_stencil_state`; the same predicate runs before launch and during retained admission. |
| W02 duplicate report admission | The immediate and cold paths now use one retained admission; the confined report bytes are hashed, parsed and semantically evaluated once, and the shared `original_process.metal_report_identity` is reused. Diagnostic observations use the same applicable validation without becoming trusted evidence. |
| W03 mode/role admission | The comparator admits exactly O/G, O/M and G/M with mode/tier agreement, without the candidate-evidence → `gl-live` fallback. The M request shape is checked before nested access. Duplicate G/M artifact verification is merged. |
| W04 scoped evidence | The initialization report, installed dispatch, wrapper preconditions, observed return and retained effects remain the evidence combination; no continuous monitoring or second observer was added. |
| W05 authorization/budget | Prior approval was absent and is not claimed; the operator decision above is retrospective. |
| W06 session split | Chronology above; no continuation mechanism added. |
| X01 authorization record | This decision: prior approval absent; retrospective acceptance recorded; integration still pending. |
| X02 request-shape refusal | Effective Metal request fields (configuration, environment, snapshot identity) are checked before nested access; missing/malformed fields refuse precisely. The shared effective-request derivation remains the submitted-shape authority. |
| X03 redundant controls | Removed the standalone G/M exactness test now covered by the explicit pair matrix; removed the synthetic request/observation digests and path left by the deleted same-acquisition check. |
| X04 mode controls | The parameterized effect controls now exercise O/G and O/M; the cold Metal scope matrix includes the incorrect RVA. |

## Not covered

- Merging or promoting the branch.
- A2b/A3b, additional renderers, additional `_Gfx*` replacements or a second
  reconstruction capability.
- Relaxing correspondence, exactness or qualification requirements, or adding
  tolerances or ignored bytes.
- Extending any future session beyond its recorded deadline.
