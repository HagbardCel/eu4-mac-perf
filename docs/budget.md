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

## Measured pilot

| Responsibility | Budget | Actual | Difference |
| --- | --- | --- | --- |
| OpenGL backend and adapter | 1 250 | 646 | −604 |
| Metal backend, adapter and shader | 900 | 762 | −138 |
| Shared workload and native adapters | 750 | 1 404 | **+654** |
| Engine reconstruction | 150 | 150 | ±0 |
| Trusted GL observation | 350 | 323 | −27 |
| Independent qualification | 1 150 | 1 528 | **+378** |
| Function execution host | 180 | 180 | ±0 |
| Evidence and CLI | 450 | 224 | −226 |
| Migration utilities | 300 | 0 | −300 |
| Build and configuration | 120 | 59 | −61 |
| Tests | 850 | 974 | **+124** |
| **Total** | **6 450** | **6 250** | **−200** |

The total stays 200 lines inside the approved allocation and below the 7 000
review threshold. It is 50 lines above the most recent guideline of 6 100–6 200
(0.8 %), which is reported rather than resolved by deleting scientific controls.

Deviations:

- **Shared workload and adapters (+654).** The serialized-contract validator and
  the typed invariants are one implementation, and the context/submission/
  readback adapter is now shared by development replay, the trusted hosts and
  the direct-native control instead of being duplicated per consumer.
- **Independent qualification (+378).** Confined compilation and per-row
  execution, validator identity, macOS applicability, unified restoration and
  omission verification, import-record binding, compiler and SDK identities,
  and retained observations, recipes and per-row results.
- **Tests (+124).** The direct-native workload control, ABI-compatibility
  controls, confinement controls with a successful positive compilation,
  execution-failure classification, scissor and unsupported-state refusals.
  Test growth is covered by unique behavioural coverage, not by duplicated
  cases.

No framework, registry or new runtime dependency was introduced.

## Reconciliation

Earlier figures in this repository were measured with an extension set that
omitted authored shader sources and before the final correction:

| Stage | Lines | Note |
| --- | --- | --- |
| Clean-baseline pilot | 5 890 | excluded `.vert`/`.frag`; no direct-native control |
| After the first correction | 6 204 | still excluded shader sources |
| This revision | 6 250 | counts shader sources; adds the direct-native control and the qualification requirements |

The 6 250 figure is the authoritative maintained-source count for this revision.
