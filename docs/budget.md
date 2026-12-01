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

## Allocation and measured size (final pilot correction)

The allocation is the approved pilot budget and is unchanged. The narrower
number beside it is the consolidation target, not a replacement allocation.

| Responsibility | Allocation | Consolidation target | Actual |
| --- | --- | --- | --- |
| OpenGL backend | 1 250 | — | 649 |
| Metal backend | 900 | — | 769 |
| Workload and adapters | 750 | — | 1 502 |
| Engine reconstruction | 150 | — | 150 |
| Trusted GL observation | 350 | — | 326 |
| Independent qualification | 1 150 | — | 1 518 |
| Function execution host | 180 | — | 180 |
| Evidence and CLI | 450 | — | 214 |
| Migration utilities | 300 | — | 0 |
| Build and configuration | 120 | — | 59 |
| Tests | 850 | ~700 | 850 |
| **Total** | **6 450** | **~6 000** | **6 217** |

The total stays 233 lines inside the allocation but is 167 lines (2.8 %) above
the 6 050 consolidation upper target, and test source is 100 lines above the
preferred 750 figure. The increase relative to the previous revision
(6 065 → 6 217, +152) is attributable to the binding invariants required in the
final correction:

| Area | Delta | Cause |
| --- | --- | --- |
| Workload and adapters | +45 | duplicate level/name validation, name termination checks, shared integer conversion that rejects JSON booleans, removal of the type-width wrapper |
| Metal | +19 | explicit sampler/constant binding contract, diagnostic culling note |
| OpenGL | +18 | identical-byte-view vertex-buffer reuse and unique release |
| Qualification | +5 | one diagnostic-retention helper shared by both backends, annotated unreadable reports |
| Tests | +65 | five native duplicate/binding controls, two serialized cases (boolean field, symlinked resource), one Metal additional-binding refusal, trusted-interface membership |
| Other | 0 | — |

No scientific, safety or regression coverage was removed to offset the
increase.

### Test source by file

| File | Lines | Purpose |
| --- | --- | --- |
| `tests/direct_workload.mm` | 231 | direct native construction, fifteen status-and-reason validation controls, non-owning release, unchanged rendering |
| `tests/test_qualification.py` | 230 | verdict scope, native status pairs, admission, provenance, confinement, trusted interfaces, output policy |
| `tests/test_workload.py` | 113 | 20-case serialized contract table |
| `tests/test_rendering.py` | 113 | fixture execution, sampled-texture sensitivity, six Metal refusals, comparator contract |
| `tests/test_function.py` | 99 | one genuine observation with three mutations, byte-identity refusal, execution-error classification |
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
| Final pilot correction | 6 217 | binding invariants, GL buffer reuse, unified native diagnostics, expanded controls |

The 6 217 figure is the authoritative maintained-source count for this revision.
