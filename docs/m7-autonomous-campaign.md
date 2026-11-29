# Historical M7 autonomous campaign

The governed experiment demonstrated a two-round correction of a seeded fault
using retained evidence. The result was scoped to that controlled case.
The [pinned original report](https://github.com/HagbardCel/eu4-mac-perf/blob/10afc9ab3e1aebd3dddde37edac9526744de3c8f/docs/m7-autonomous-campaign.md)
contains its operating contract. Use [historical recovery](dsh-native-goal.md)
for the retired workflow and [native DSH](../dsh/README.md) for new goals.

## Offline demonstration

`tests.test_campaign_guard` covers mode immutability, stop and expiration,
fail-closed host activation and a stop between launch preflight and spawn.
`tests.test_governance_entrypoints` proves the agent-facing replay paths refuse
without a rationale, both launchers require campaign state and validate its mode
via `ensure`, and a stopped/expired campaign refuses a replay. `tests.test_dsh_bridge` proves the attempt lifecycle remains an
audit trail without an allowance, the operator deadline is the only time
refusal, and the trusted checker/identity anchors still fail closed.
`tests.test_correction_accept` proves corrections are evidence-gated rather than
counted. `tests.test_m7_event20_prefix` proves trusted execution is not budgeted
and a safety stop still refuses it. The `dsh/campaigns/multiround` smoke
campaign exercises native rounds and a checker pass when started from the
Web/TUI profile.

## Unresolved limits

- The headless profile cannot continue a goal; only the Web/TUI profile can.
- The genuine two-round correction used a controlled seeded fault; an authentic
  renderer correction is still not demonstrated. The authentic difference is
  localized to `[14, 17]` in the bounded pilot, rendering-state coverage remains
  partial, and the renderer root cause is not established.
- A fresh `eu4-web` launcher-to-goal session has not been demonstrated end to
  end; creating that goal remains an operator step.
- A multi-round campaign needs a provider credential. The headless profile
  cannot read the credential service on `0.2.2-rc.1`; the Web profile can.
