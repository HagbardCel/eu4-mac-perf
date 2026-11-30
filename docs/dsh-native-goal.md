# Historical agent recovery

Use [the native DSH launch workflow](../dsh/README.md) for new investigations.
The governed implementations and their configurations are available at
`10afc9ab3e1aebd3dddde37edac9526744de3c8f`. Build a separate checkout at that
revision when recovering these experiments. Use Python 3.14 with repository
dependencies, macOS with the relevant Metal or CGL prerequisite, and the
original evidence paths described in each runbook.

| Historical workflow | Evidence and recovery |
| --- | --- |
| M7 event-20 | The authentic `47590918…` observation matches event 0. Event 1 differs by 23 RGB pixels at maximum error 1 in the R0 replay. The historical checker is `campaigns/eu4-m7-event20/accept.py` and recovery requires the sealed frame, expected attachment artifacts and the original checker configuration. Use `automation.gfx_prefix_check` for current diagnosis and `eu4_qualify` for protected revision checks. [Prefix record](../analysis/m7/m7-exact-prefix-report.md) |
| M7 event-3 | Recover the goal, sidecar and operator setup with `dsh/scripts/m7-event3.sh preflight` at the pin, after restoring its archived checkout and configured evidence roots. The distinct authentic and synthetic scopes remain in the [operator runbook](../analysis/m7/m7-operator-runbook.md#c-authentic-event-3-migration-milestone). |
| M7 autonomous offline | Recover `dsh/campaigns/m7-autonomy-offline.json` and its acceptance wrapper at the pin. The experiment processed retained evidence under a bounded campaign and reported a scoped defect, with independent review of the retained revision. [Historical experiment](m7-autonomous-campaign.md) |
| Review and candidate records | Historical `automation.dsh_bridge context --sidecar <sidecar>` resolves the anchored campaign. Archived reviewer records require the original state, run roots and receipts. Use ordinary review of an immutable Git revision for current work. [Pinned runtime and review instructions](https://github.com/HagbardCel/eu4-mac-perf/blob/10afc9ab3e1aebd3dddde37edac9526744de3c8f/docs/dsh-native-goal.md) |
| OpenCode campaign runner | Recover `python3 -m automation.cli`, pinned campaign configs and the original OpenCode version at the pin. [Pinned operator manual](https://github.com/HagbardCel/eu4-mac-perf/blob/10afc9ab3e1aebd3dddde37edac9526744de3c8f/automation/README.md) |
| Oracle P3 and function agent | [Published receipts, verification pins and limits](oracle/README.md#historical-agent-experiments) |

The pinned M7 and reviewer tests can be exercised offline:

```sh
python3.14 -m automation.test_runner run --profile offline \
  --module tests.test_m7_event20_prefix --module tests.test_m7_event3_launcher \
  --module tests.test_offline_campaign --module tests.test_dsh_review
```

The published L3.2b round-two record binds candidate `8f154e4a…` to oracle
manifest `f3c87a4a…`. Recover the historical `campaigns/eu4-l32b-reviewer/accept.py` at the
L3.2b pin to re-check the recorded identities and review schema. [Retained review](../analysis/gfx-draw/v0/l32b/effective-state/review.json)
· [Original recovery sequence](https://github.com/HagbardCel/eu4-mac-perf/blob/8f154e4a810b93c03d8a8d35ac7d97ea0ab6ae18/campaigns/eu4-l32b-effective-state/REVIEW.md)

Record review findings against the tested commit. Review, scientific
qualification and DSH goal completion are independent operations. Use
[retained evidence records](evidence-retention.md) for missing captures and
reference recovery. Historical session replay requires the original artifacts
and does not reproduce an agent's exact trajectory.
