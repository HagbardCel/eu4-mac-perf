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

## Measured pilot (corrected)

| Responsibility | Budget | Actual | Difference |
| --- | --- | --- | --- |
| OpenGL backend and adapter | 1 250 | 649 | −601 |
| Metal backend, adapter and shader | 900 | 754 | −146 |
| Shared workload and native adapters | 750 | 1 634 | **+884** |
| Engine reconstruction | 150 | 150 | ±0 |
| Trusted GL observation | 350 | 323 | −27 |
| Independent qualification | 1 150 | 1 480 | **+330** |
| Function execution host | 180 | 180 | ±0 |
| Evidence and CLI | 450 | 223 | −227 |
| Migration utilities | 300 | 0 | −300 |
| Build and configuration | 120 | 39 | −81 |
| Tests | 850 | 772 | −78 |
| **Total** | **6 450** | **6 204** | **−246** |

The total is inside the approved allocation and below the 7 000 review
threshold. It is 104 lines above the follow-up review's preferred 6 100.

Deviations, in order of size:

- **Shared workload and adapters (+884).** The serialized-contract validator
  and the typed invariants now live in one place, and the deep copy that lets a
  workload execute without its loader backing store is part of the maintained
  contract. The OpenGL and Metal adapters, previously duplicated between
  development replay and the trusted hosts, are now single implementations
  counted here.
- **Independent qualification (+330).** Confined compilation and per-row
  confined execution, validator identity enforcement, macOS applicability,
  unified restoration/omission verification, and retained observations and
  recipes.
- **OpenGL (−601) and Metal (−146)** are smaller because the shared adapters
  moved out of the backend domain and unsupported branches were deleted.

No new framework or runtime dependency was introduced. Test source remains
below its allocation.

