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

## Allocation and measured size (native observation foundation)

The allocation is the approved pilot budget and is unchanged. The narrower
number beside it is the consolidation target, not a replacement allocation.

| Responsibility | Allocation | Consolidation target | Actual |
| --- | --- | --- | --- |
| OpenGL backend | 1 250 | — | 648 |
| Metal backend | 900 | — | 709 |
| Workload and adapters | 750 | — | 1 509 |
| Engine reconstruction | 150 | — | 150 |
| Shared GL observation | — | — | 949 |
| Original-process interception | — | — | 768 |
| Trusted GL observation | 350 | — | 136 |
| Independent qualification | 1 150 | — | 1 844 |
| Function execution host | 180 | — | 180 |
| Evidence and CLI | 450 | — | 214 |
| Capture preparation and verification | — | — | 204 |
| Migration utilities | 300 | — | 0 |
| Build and configuration | 120 | — | 69 |
| Tests | 850 | ~700 | 1 337 |
| **Total** | **6 450** | **~6 000** | **8 463** |

The total is now 2 013 lines above the 6 450 allocation and 1 463 lines above
the 7 000 review threshold. The new enabling responsibilities have no approved
allocation; they are recorded here pending operator approval and are not
authorised retroactively by this document.

## Native observation and capture growth

The approved design targeted +815 net source lines with a +1 000 review
ceiling. The measured change is larger:

| Responsibility | Estimate | Actual added | Actual removed | Net |
| --- | --- | --- | --- | --- |
| Shared observation extraction and generalisation, including the trusted consumer | +280 | 1 035 | 276 | +759 |
| Original native interception | +160 | 768 | 0 | +768 |
| Capture preparation and reporting | +125 | 204 | 0 | +204 |
| Build and qualification integration | +35 | 31 | 10 | +21 |
| Tests | +215 | 500 | 10 | +490 |
| **Total** | **+815** | **2 538** | **296** | **+2 242** |

The whole-repository measurement is 6 221 → 8 463 lines (+2 242), consistent
with the per-file measurement above. Split by account: scientific production 0,
enabling infrastructure +1 752, tests +490.

Why the existing infrastructure could not be generalised further without
sacrificing the acceptance criteria:

- The shared observation source must retain program sources, uniform values,
  vertex-buffer bytes and texture level-0 bytes for the capture consumer while
  producing the identical qualification record. Retaining bytes and serialising
  one record shape is most of the extraction cost; it is not separable from the
  required capture deliverable.
- The interception adapter's required deliverables include process and
  executable identity, image-base resolution under Rosetta, exactly-once
  forwarding, bounded selection, resource-representability refusal, exclusive
  artifact writing and the complete/failed report envelope. The +160 estimate
  covered the interposition call itself, not those required behaviours.
- The command-line estimate did not include target/library identity resolution,
  fresh-output admission and artifact re-verification, which the acceptance
  criteria require.
- The test estimate did not anticipate the native scene needed to distinguish
  zero, one and two submissions with a non-idempotent blend while asserting the
  complete GL-state round trip.

No standard API replaces any of these mechanisms: the observation uses OpenGL
queries and CommonCrypto, the adapter uses Darwin's documented `__interpose`
section, and the CLI uses `argparse`, `hashlib` and the existing
`tools.evidence` admission policy. Removing any listed behaviour would remove a
specified acceptance criterion, so the forecast, not the scope, was wrong.

This growth needs explicit operator approval before merge; the review ceiling is
not authorisation.


The total stays 226 lines inside the allocation but is 174 lines (2.9 %) above
the 6 050 consolidation upper target, and test source is 99 lines above the
preferred 750 figure. The net change from the previous revision
(6 217 → 6 224, +7) is the contract correction below:

| Area | Delta | Cause |
| --- | --- | --- | --- |
| Workload and adapters | +8 | bounded NUL-free UTF-8 name parsing, invalid-name refusal for supplied attribute names, native attribute-name termination, removal of the serialized texture-target branch |
| Tests | −1 | base-descriptor copies replace repeated fixtures; two sampler refusals and independent protected-root checks added |
| Qualification | 0 | status interpretation consolidated into `native_status()`; caller-side duplicate calls removed |
| Metal / OpenGL / other | 0 | — |

No scientific, safety or regression coverage was removed to offset the
increase.

### Test source by file

| File | Lines | Purpose |
| --- | --- | --- |
| `tests/direct_workload.mm` | 229 | direct native construction, sixteen status-and-reason validation controls, non-owning release, unchanged rendering |
| `tests/test_qualification.py` | 229 | verdict scope, native status pairs, admission, provenance, confinement, trusted interfaces, output policy |
| `tests/test_workload.py` | 111 | 20-case serialized contract table |
| `tests/test_rendering.py` | 117 | fixture execution, sampled-texture sensitivity, eight Metal refusals, comparator contract |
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
| Source correction | 6 224 | bounded name parsing, attribute-name termination, consolidated native status, refined controls |

The 6 224 figure is the authoritative maintained-source count for this revision.
