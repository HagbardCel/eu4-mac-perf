# Source budget

## Definition

Count every tracked authored source path once, including blank lines and comments:

`.c .cpp .h .hpp .m .mm .metal .vert .frag .glsl .msl .py .js .sh .S .def .cmake`, plus `CMakeLists.txt`.

Authored shader sources are executable rendering input and are counted wherever
they live, including fixtures additionally to their test host.

Excluded: documentation (`*.md`, `docs/`), immutable evidence, generated outputs, and declarative test data.

Executable logic must not be moved into JSON, Markdown, generated code or external scripts to avoid counting it.

## Targets

| Scope                    | Budget  |
| ------------------------ | ------- |
| Pilot implementation     | ~6,500  |
| Review above             | 7,000   |
| Current-capability target| 29,500  |

## Growth policy

- Any new maintained enabling subsystem requires prior design review.
- More than 200 net enabling LOC in one change requires prior justification and approval.
- More than 500 net total LOC in one change requires prior complexity review.
- Net test growth requires the unique behavioural coverage to be named.
- Exceeding 7,000 pilot LOC stops scope expansion until the operator approves.
- Repeated sub-threshold changes are evaluated cumulatively.

The budget is a design constraint, not a quota. Never compress formatting, drop useful comments, weaken validation or displace maintained code into uncounted artifacts to meet it.

## Measurement

`git ls-files` over the extension set above, counting physical lines. No census framework is maintained.

## Measured pilot (final acceptance)

| Responsibility | Budget | Actual | Difference |
| --- | --- | --- | --- |
| OpenGL backend and adapter | 1 250 | 646 | −604 |
| Metal backend, adapter and shader | 900 | 764 | −136 |
| Shared workload and native adapters | 750 | 1 477 | **+727** |
| Engine reconstruction | 150 | 150 | ±0 |
| Trusted GL observation | 350 | 323 | −27 |
| Independent qualification | 1 150 | 1 515 | **+365** |
| Function execution host | 180 | 180 | ±0 |
| Evidence and CLI | 450 | 225 | −225 |
| Migration utilities | 300 | 0 | −300 |
| Build and configuration | 120 | 59 | −61 |
| Tests | 850 | 1 048 | **+198** |
| **Total** | **6 450** | **6 387** | **−63** |

The total is inside the approved allocation. It is 37 lines (0.6 %) above the
final-acceptance guideline of 6 350; that difference is the regression controls
this change was required to add, and it was not resolved by deleting them.

Change from the previous accepted revision (6 250 → 6 387, +137):

| Domain | Change | Cause |
| --- | --- | --- |
| Shared workload | +73 | authoritative native validation: extent arithmetic, byte-view predicates, collection and identity checks |
| Tests | +74 | direct-native refusal controls, serialized mistyped-collection cases, restored qualification refusals |
| Qualification | −13 | simplified protected-output guard, explicit runner interface, merged helpers |
| Metal / evidence | +3 | scissor-domain refusal, evidence-root owner |

## Reconciliation

Earlier figures in this repository were measured with an extension set that
omitted authored shader sources and before the final correction:

| Stage | Lines | Note |
| --- | --- | --- |
| Clean-baseline pilot | 5 890 | excluded `.vert`/`.frag`; no direct-native control |
| After the first correction | 6 204 | still excluded shader sources |
| Correction revision | 6 250 | counts shader sources; adds the direct-native control and the qualification requirements |
| Final acceptance | 6 387 | authoritative native validator, refusal controls, simplified qualification details |

The 6 387 figure is the authoritative maintained-source count for this revision.
