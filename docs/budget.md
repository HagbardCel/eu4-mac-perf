# Source budget

## Definition

Count every tracked authored source path once, including blank lines and comments:

`.c .cpp .h .hpp .m .mm .metal .py .js .sh .S .def .cmake`, plus `CMakeLists.txt`.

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

## Measured pilot

| Responsibility | Budget | Actual | Difference |
| --- | --- | --- | --- |
| OpenGL backend and context | 1 250 | 794 | −456 |
| Metal backend and shader | 900 | 838 | −62 |
| Shared workload and replay | 750 | 1 271 | **+521** |
| Engine reconstruction | 150 | 150 | ±0 |
| Trusted GL observation | 350 | 323 | −27 |
| Independent qualification | 1 150 | 1 345 | **+195** |
| Function execution host | 180 | 322 | **+142** |
| Evidence and CLI | 450 | 223 | −227 |
| Migration utilities | 300 | 0 | −300 |
| Build and configuration | 120 | 38 | −82 |
| Tests | 850 | 586 | −264 |
| **Total** | **6 450** | **5 890** | **−560** |

The pilot is below the review threshold, so no scope expansion was required.
Three individual domains exceeded their allocation:

- **Shared workload and replay (+521).** The serialized-contract validator is
  the largest single file. Its checks are behavioural and separately tested;
  the growth buys explicit rejection rather than silent defaulting.
- **Independent qualification (+195).** Recomputing the restored-state
  contract from the verified input, and running a per-run environmental
  applicability check, is code the historical qualifier also carried.
- **Function execution host (+142).** The six-position ABI adapter, the guard
  page for the explicit-selector path and the pointer-role checks cannot be
  shortened without weakening the observation.

Migration utilities were kept outside the maintained tree as intended, and the
historical test suite was not carried over.
