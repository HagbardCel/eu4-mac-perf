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

## Operator reconciliation

The operator reviewed PR #357 (implementation `bba84cda`, documentation head
`ccc77e5e`) and issued the W01–W06 corrective work order. That review is the
retrospective reconciliation for the completed bounded work:

1. **Scope and trusted boundary.** The `metal-live` function-observation
   extension, its retained admission and the G/M comparison pair are accepted
   retrospectively, conditional on W01–W06 being applied and re-verified. They
   are now applied in `bcba2c3a`.
2. **Source budget.** The measured implementation is **+401** maintained lines
   (**+218 enabling**, **+183 tests**) against 49,830. The pre-correction
   implementation was +327. The correction adds **+74** net after 56 lines of
   consolidation, and enabling is 32 lines above the work order's +185 cap.
   This is recorded as the final measured exception, not as prior approval of
   the proposed +305 allocation; see
   [budget.md](../budget.md#a3a-metal-function-observation-census).
3. **Live campaign.** The two-window campaign is accepted as a documented
   operational exception: both windows lie inside the original absolute
   45-minute deadline (below), and all seven comparisons re-admit
   independently. The campaign was not pre-authorized; the exception is
   retrospective.
4. **Independent qualification.** The corrected implementation is re-qualified
   at the qualified source revision `232ed1c0` by the approved validator `951c4e45`: `pass`, independent,
   14/14 `exact`. The earlier `bba84cda` qualification is retained.

This record does **not** claim prior authorization for the original execution,
and it does not authorize a merge. The PR remains open for the operator's final
decision.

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

| Finding | Disposition |
| --- | --- |
| W01 narrow M scope | Trusted `metal-live` observation is refused unless the function is `_GfxCreateDepthStencilState`, RVA `0x15e9d61` and replacement `eu4_metal_live_create_depth_stencil_state`; the same predicate runs before launch and during retained admission. |
| W02 duplicate report admission | The immediate and cold paths now use one retained admission; the confined report bytes are hashed, parsed and semantically evaluated once, and the shared `original_process.metal_report_identity` is reused. Diagnostic observations use the same applicable validation without becoming trusted evidence. |
| W03 mode/role admission | The comparator admits exactly O/G, O/M and G/M with mode/tier agreement, without the candidate-evidence → `gl-live` fallback. The M request shape is checked before nested access. Duplicate G/M artifact verification is merged. |
| W04 scoped evidence | The initialization report, installed dispatch, wrapper preconditions, observed return and retained effects remain the evidence combination; no continuous monitoring or second observer was added. |
| W05 authorization/budget | This record; prior approval was absent and is not claimed. |
| W06 session split | Chronology above; no continuation mechanism added. |

## Not covered

- Merging or promoting the branch.
- A2b/A3b, additional renderers, additional `_Gfx*` replacements or a second
  reconstruction capability.
- Relaxing correspondence, exactness or qualification requirements, or adding
  tolerances or ignored bytes.
- Extending any future session beyond its recorded deadline.
