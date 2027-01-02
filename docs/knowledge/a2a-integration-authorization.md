# A2a/A3a bounded O/G integration authorization

**Recorded 2026-12-10.** The operator approved the bounded A2a/A3a implementation
in PR #356 for integration into `redevelopment`, after the final localized
lifecycle settlement guard. The reviewed head was
`ec5b2196fc277b6b00c8a26362789bcf3c58b13e`; this record is committed with the
guard and the reconciled census.

## Approved scope

1. **Source budget**: the exact measured implementation, **+2,208** maintained
   lines against the integrated A1 baseline `8749848a` (**49,830** total):
   **+1,115** enabling and **+1,093** tests and controls. See
   [budget.md](../budget-history.md#a2a-live-reconstructed-opengl-census).
2. **Trusted boundary**: the new bounded G execution configuration and the live
   function-observation boundary, including retained acquisition admission and
   the A3a differential.
3. **Scientific acceptance**: the demonstrated **L3** authentic O/G
   `_GfxCreateDepthStencilState` differential — `exact` for the clean
   reconstruction, `divergent` for the deliberate depth-comparison defect at
   consequential object byte `0x04` (`0x203`→`0x207`), `exact` again after a
   byte-identical restore.
4. **Integration**: merge into `redevelopment` with a normal merge commit after
   the final regression verification.

Retained evidence: `research/a2a-authentic-20261210/` (identities, launch
command, session record, cold re-comparisons); the acquisitions are
`dsh-trace-yx6oh_le` (O), `dsh-trace-4igy448d` (clean G),
`dsh-trace-3a7q0fm6` (defective G) and `dsh-trace-n1fxig0k` (restored G).

## Not covered by this authorization

- Additional enabling infrastructure growth or a new reconstruction capability.
- A2b/A3b implementation.
- Metal function observation, and therefore the complete O/G/M cycle and L4/L5.
- Authentic downstream consumption and destruction of the constructed object.
- Any relaxation of the eventual O/G/M scientific acceptance requirements.

Operational limitations acknowledged with the approval: the LLDB launch lease is
inherited by LLDB but debugserver/debuggee inheritance is unproven; display
placement is verified before launch and observed at the deferred stop rather
than continuously; a cold first launch can exceed the per-experiment budget and
is retried.
