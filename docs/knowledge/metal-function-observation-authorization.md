# Metal function observation authorization

**Recorded 2026-12-10.** The operator directed the phase *"Next phase: Complete
the first autonomous O/G/M reconstruction cycle"* and supplied the bounded work
order for A3a completion and the first A4 cycle. This session runs with
per-action approval disabled, so that directive is the authorization basis for
the scope below. The work order's own estimates and limits are adopted as the
envelope because the operator supplied and directed them; they are not a
separate pre-authorization document.

## Authorized scope

1. **Trusted boundary**: the `metal-live` function-observation mode, the shared
   Metal launch configuration and report admission, the stable exported Metal
   depth-state replacement identity, and the G/M pair in the retained
   differential. This extends — and does not replace — the L3 O/G boundary
   approved in [a2a-integration-authorization.md](a2a-integration-authorization.md).
2. **Source budget**: bounded by the work order at **+305** maintained lines
   (baseline 49,830), including no more than **+185** enabling lines. The
   measured result is recorded in [budget.md](../budget.md).
3. **Live session**: one bounded native DSH session with the work order's
   proposed 45-minute deadline and 120-second per-experiment limit, using the
   established operator identities (pinned EU4 executable, original observer,
   display procedure, display libraries, window probe and background display).
4. **Scientific objective**: five authentic acquisitions (clean O, clean G,
   clean M, deliberate-defect M, restored M) and the seven required
   comparison dispositions, followed by independent qualification at the clean
   settled candidate checkpoint.

## Not covered

- Merging or promoting the candidate; the PR remains open for operator review.
- A2b/A3b, additional renderers, additional `_Gfx*` replacements or a second
  reconstruction capability.
- Relaxing any correspondence, exactness or qualification requirement, or
  adding tolerances or ignored bytes.
- Extending the session deadline or per-experiment limit.

## Result (2026-12-10)

The extension and one authentic campaign were executed. The first bounded
window acquired clean O/G/M and restored M, then ended before the continuation
was armed; a second bounded window (28-minute configured limit) completed the
fallback defect and independent qualification. Combined acquisition and
qualification wall time remained within the 45-minute envelope. The campaign
reached **L5**: clean O/G, O/M and G/M `exact`; a meaningful temporary M defect
`divergent` in both pairs; the byte-identical restored artifact `exact` again;
and the approved validator returned `pass` at `bba84cda` under `951c4e45`.
Evidence: `$EU4_EVIDENCE_ROOT/research/a3a-authentic-20261210/`.

The measured maintained growth is **+327** lines (**+177** enabling, **+150**
tests) against 49,830. Enabling is within the +185 cap; the total is 22 lines
above the proposed +305 target and is reported for operator acceptance in
[budget.md](../budget.md#a3a-metal-function-observation-census). The
acquisition used the recorded scope; no acceptance rule was relaxed.

**Not authorized by this record:** merging the branch; the PR remains open for
operator review.
