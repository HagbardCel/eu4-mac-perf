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

## Allocation and measured size (residual correction)

The allocation is the approved pilot budget and is unchanged. The narrower
number beside it is the consolidation target, not a replacement allocation.

| Responsibility | Allocation | Consolidation target | Actual |
| --- | --- | --- | --- |
| OpenGL backend | 1 250 | — | 631 |
| Metal backend | 900 | — | 750 |
| Workload and adapters | 750 | — | 1 457 |
| Engine reconstruction | 150 | — | 150 |
| Trusted GL observation | 350 | — | 326 |
| Independent qualification | 1 150 | — | 1 513 |
| Function execution host | 180 | — | 180 |
| Evidence and CLI | 450 | — | 214 |
| Migration utilities | 300 | — | 0 |
| Build and configuration | 120 | — | 59 |
| Tests | 850 | ~700 | 785 |
| **Total** | **6 450** | **~6 000** | **6 065** |

The total is 385 lines inside the allocation and 15 lines (0.25 %) above the
6 050 consolidation upper target; test source is 35 lines (4.7 %) above the
preferred 750 figure. The residual is code mandated by this correction:
diagnostic retention for unsuccessful GL executions, the five-pair native
status control, exact reason fragments on the ten native validation controls,
the Metal attribute-domain refusal, the typed-context execution-error control,
specific protected-evidence reasons from both public entry points, and the
clean-checkout guard on the end-to-end refusal. Reaching 750 would require
deleting one of those controls, so the deviation is reported rather than
resolved by weakening a check.

### Test source by file

| File | Lines | Purpose |
| --- | --- | --- |
| `tests/test_qualification.py` | 229 | verdict scope, native status pairs, admission, provenance, confinement, trusted interfaces, output policy |
| `tests/direct_workload.mm` | 185 | direct native construction, ten status-and-reason validation controls, non-owning release, unchanged rendering |
| `tests/test_rendering.py` | 110 | fixture execution, sampled-texture sensitivity, five Metal refusals, comparator contract |
| `tests/test_function.py` | 99 | one genuine observation with three mutations, byte-identity refusal, execution-error classification |
| `tests/test_workload.py` | 98 | 18-case serialized contract table |
| `tests/support.py` | 55 | scratch directories, fixture copies, native host resolution |

### Duplicated implementations removed in this change

- Shared adapter result writing (`renderer/adapter_io.h`), previously identical
  in both adapters; the readback buffer is written without a copy.
- One diagnostic formatter per module: the typed workload uses one
  status-aware `NSString` formatter, the OpenGL backend one variadic C
  formatter.
- One loader ownership container and one loader-owned release authority.
- One authoritative draw validation (indexed, instanced, rebased, mode, count,
  instance count) instead of duplicate loader and validator rules; the Metal
  backend no longer repeats common refusals.
- One evidence-root resolution, hashing implementation and output-admission
  policy (`tools/evidence.py`) shared by replay and qualification, including
  absolute path normalisation before native invocation.
- One function-corpus identity authority and one scenario-protocol conversion.
- Redundant comparator field checks already covered by the complete common-region
  comparison.
- The second full qualification execution in the unittest suite; the mandatory
  run is the separate acceptance command.
- The weaker development reference resolver (`tools.evidence.reference`).

### Deliberately removed recurring coverage

- Duplicate frozen rendering comparisons: retained qualification performs them
  against protected references from a distinct checkout; the suite keeps the
  corrupted-texture control and the exact comparator contract.
- Duplicate function corpus executions and the source-transformation mutant
  executables: the mandatory function case runs all 414 rows, and the direct
  comparator control establishes per-row sensitivity. The historical mutation
  findings (48 rows for signed division on the buffer-length path, 168 for the
  missing wrapped addition on the selector path) remain recorded in
  `docs/knowledge/functions/_GfxSetConstantBuffer/differential/`.
- The duplicate compiler-confinement control and low-value parser/unsupported
  permutations that were already covered by parameterized tables.

## Reconciliation

Earlier figures in this repository were measured with an extension set that
omitted authored shader sources and before the final correction:

| Stage | Lines | Note |
| --- | --- | --- |
| Clean-baseline pilot | 5 890 | excluded `.vert`/`.frag`; no direct-native control |
| After the first correction | 6 204 | still excluded shader sources |
| Correction revision | 6 250 | counts shader sources; adds the direct-native control and the qualification requirements |
| Correction revision | 6 387 | authoritative native validator, refusal controls, simplified qualification details |
| Test consolidation | 6 172 | consolidated tests, readback agreement, defect corrections |
| Final consolidation | 6 031 | shared responsibilities removed, tests consolidated; qualification is the separate acceptance run |
| Residual correction | 6 065 | diagnostics retention, status-pair and reason controls, Metal attribute domain, typed-context classification |

The 6 065 figure is the authoritative maintained-source count for this revision.
