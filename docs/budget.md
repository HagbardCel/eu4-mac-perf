# Source budget

The architectural target is 29,500 maintained physical lines, including tests.
The consolidated redevelopment closure was independently qualified at 24,174
lines under an exceptional 24,175 maximum on 2026-12-04. PR #337 then expanded
the workbench; PR #338's review head (`fc098d7b`, 2026-12-05) is the combined
starting implementation for this branch and measures **32,322** lines. This
branch is **not** independently qualified.

## Current census: consolidation branch (2026-12-05)

**Measured current total: 32,169** (22,949 implementation/enabling and 9,220
tests) at the branch head, a net of **-153** from the `fc098d7b` start. The
branch remains 2,669 above the 29,500 architectural target and 1,069 above the
proposed 31,100 foundation ceiling. Neither the exceptional foundation ceiling
nor the 35,000 workbench ceiling is claimed as authorized; any increase requires
operator approval.

| Responsibility | `fc098d7b` | Current | Net | Work package |
| --- | ---: | ---: | ---: | --- |
| Tests | 9,030 | 9,220 | +190 | lifecycle control +216, other test changes -26 |
| Reverse engineering | 1,841 | 1,603 | -238 | S1 |
| Acquisition and replay (incl. `workload_view.py`) | 6,228 | 6,298 | +70 | S4/S5 Python boundary and inspection |
| Engine reconstruction | 761 | 593 | -168 | S2 |
| Qualification | 2,828 | 2,843 | +15 | S2 +53, S4 +11, S3 -49 |
| Workload contract | 3,109 | 2,981 | -128 | S4 native conversion removal |
| Metal | 3,624 | 3,675 | +51 | backend liveness |
| OpenGL | 1,562 | 1,617 | +55 | backend liveness |
| Shared primitives | 866 | 866 | 0 | — |
| Shader translation | 1,303 | 1,303 | 0 | — |
| Agent integration | 1,091 | 1,091 | 0 | — |
| Build | 79 | 79 | 0 | — |
| **Total** | **32,322** | **32,169** | **-153** | |

Category mapping: `tests/` and `dsh/plugin/tests/` are tests; qualification is
`validation/`; acquisition and replay include `renderer/adapter*`,
`renderer/workload_io.h`, `tools/capture*`, `tools/replay.py`, `tools/trace*`,
`tools/original_process.py`, `tools/process.py`, `tools/window_probe.mm` and
`tools/workload_view.py`; shared primitives are `tools/evidence.py`,
`tools/compare.py` and `renderer/sha256.h`; reverse engineering is
`tools/research.py`, `tools/emulate.py` and `tools/ghidra/`.

### Work-package deltas (this branch, from `605b350b`)

| Work package | Commit | Added | Removed | Prod net | Test net | Total | Target | Status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| S1 — emulation | `b25b2ca3` | 295 | 554 | -238 | -21 | -259 | 500-800 | Partial; remainder is required observations and controls |
| S4/S5 — workload boundary and inspection | `77e7792b` | 327 | 353 | -36 | +10 | -26 | 150-250 / 100-200 | S4 complete, S5 partial; Python boundary reproduces native refusals |
| S2 — function observation | `3912abf1` | 671 | 857 | -128 | -19 | -147 | 250-450 | Complete; -15 is a knowledge note outside the source census |
| S3 — qualification | `5085aab1` | 493 | 541 | -49 | +1 | -48 | 400-700 | Partial; one runner per backend, shared routines |
| Corrected backend liveness | `45a22262` | 345 | 23 | +106 | +216 | +322 | local correction | Complete; supersedes the earlier pre-rebase correction, which duplicated PR #338 |
| Rebase reconciliations | `28f0557c`, `775a1806` | 9 | 5 | +2 | +1 | +3 | — | Controls and the single traversal aligned with the PR #338 review |
| S6 — tests | — | — | — | — | — | 0 | 400-700 | Not implemented; no low-risk duplicate identified without dropping scientific controls |
| S7 — orchestration | — | — | — | — | — | 0 | 100-200 | No change required offline; rendering acquisition belongs to Phase D |

The consolidation objective of 1,900-3,300 lines was **not met**: the source net
is -153, of which consolidation packages contribute -480 and the corrected
backend-liveness control adds +322 (its tests add +216). The estimate assumed
more removable duplication than the code contained; the remaining bulk is
pinned evidence/case data, required observation reporting, and retained
scientific controls. No formatting was compressed and no check was deleted to
reach a target.

## Historical budgets

The sections below retain earlier approved states and are not current.

## Historical localized closure census

This pinned table records the earlier localized closure state, not the current
capability. The authoritative current census is the foundation-closure table
under "Workbench expansion census".

| Responsibility | Baseline `296f7be6` | Current | Net | Corrective-pass change |
| --- | ---: | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 | 0 |
| Canonical workload contract | 2,765 | 2,795 | +30 | +15 |
| OpenGL backend | 1,453 | 1,455 | +2 | 0 |
| Metal backend | 3,141 | 3,121 | −20 | −68 |
| Acquisition, adapters and replay | 3,924 | 3,982 | +58 | +12 |
| Independent qualification | 2,923 | 2,898 | −25 | +17 |
| Static reverse engineering | 810 | 810 | 0 | 0 |
| Shader translation | 932 | 921 | −11 | 0 |
| Native agent integration | 793 | 793 | 0 | 0 |
| Shared enabling primitives | 835 | 884 | +49 | +20 |
| Build and configuration | 163 | 163 | 0 | 0 |
| Tests | 5,912 | 6,204 | +292 | +168 |
| **Total** | **23,801** | **24,174** | **+373** | **+164** |

The localized closure reduced the Metal backend by 68 lines. Tests grew because
the requested defect controls added coverage: the partial-content initialization
regression, untouched-output readback, mixed comparison modes, missing historical
collections, negative mip levels, invalid mip limits, readback association and
sticky failure, and the canonical view contract. The localized pass changed
24,010 to 24,174 (+164): Metal −68, acquisition +12, qualification +17, shared
primitives +20, canonical workload +15 and tests +168. The shared ordered
constructors and helper merges offset part of the test growth but not all of it;
the final review-mandated sticky/association/assertion controls account for the
remaining increase.

## Workbench expansion census

This development pass implements the approved work packages for native tools,
evidence inspection, shader translation and the complete-frame capability work.
The census is measured from `dac6b496` to the current development revision.

| Responsibility | Baseline `dac6b496` | Reviewed `e8b48c44` | Corrected | Net vs baseline | Corrected change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Engine reconstruction (typed semantics, candidate experiment adapters) | 150 | 426 | 661 | +511 | +235 |
| Canonical workload contract (canonical inspection, frame boundaries) | 2,795 | 3,110 | 3,135 | +340 | +25 |
| OpenGL backend | 1,453 | 1,455 | 1,455 | +2 | 0 |
| Metal backend (association invariant, observation scheduling, state) | 3,121 | 3,414 | 3,439 | +318 | +25 |
| Acquisition, adapters and replay | 3,982 | 4,050 | 4,055 | +73 | +5 |
| Independent qualification (trusted observation adapter boundary) | 2,898 | 2,930 | 2,825 | −73 | −105 |
| Reverse engineering (emulation, native trace, differential) | 810 | 2,307 | 2,539 | +1,729 | +232 |
| Shader translation (array-alias admission, semantics) | 921 | 1,299 | 1,303 | +382 | +4 |
| Native agent integration (tools, bounded emulation result) | 793 | 908 | 911 | +118 | +3 |
| Shared enabling primitives (discovery, comparison, process, window probe) | 884 | 1,218 | 1,540 | +656 | +322 |
| Build and configuration | 163 | 168 | 168 | +5 | 0 |
| Tests | 6,204 | 7,812 | 8,205 | +2,001 | +393 |
| **Total** | **24,174** | **29,097** | **30,236** | **+6,062** | **+1,139** |

Localized closure P01–P12 (`e2ee261f` → this boundary):

| Responsibility | Before | After | Change |
| --- | ---: | ---: | ---: |
| Engine reconstruction (protocol/accounting) | 661 | 730 | +69 |
| Metal backend (encodability residual) | 3,439 | 3,446 | +7 |
| Independent qualification | 2,825 | 2,827 | +2 |
| Reverse engineering (whole-function invocation, trace) | 2,539 | 2,555 | +16 |
| Shared enabling primitives (lifecycle, trace, comparison, emulation) | 1,540 | 1,639 | +99 |
| Tests (mandated controls) | 8,205 | 8,467 | +262 |
| **Total** | **30,236** | **30,691** | **+455** |
| **Architectural target** | | **29,500** | **over by 1,191** |

Foundation closure Q01–Q08 (`4ea0404c` → this boundary):

| Responsibility | Before | After | Change |
| --- | ---: | ---: | ---: |
| Engine reconstruction (scope metadata) | 730 | 732 | +2 |
| Reverse engineering (differential, trace) | 2,555 | 2,594 | +39 |
| Shared enabling primitives (process identity, compare, evidence) | 1,639 | 1,756 | +117 |
| Tests (scope, lifecycle, provenance controls) | 8,467 | 8,619 | +152 |
| **Total** | **30,691** | **31,001** | **+310** |
| **Foundation acceptance** | **31,001** | **31,033** | **+32** |
| **Phase A simplification** | **31,033** | **30,896** | **−137** |
| **Phase B authentic reference** | **30,896** | **31,248** | **+352** |
| **Proposed foundation ceiling** | | **31,100** | **within by 204** |

The functional allocation above is regenerated by the census script below; the
new emulation and trace files are classified under reverse engineering. The
largest net growth is tests (+1,152), reverse engineering (+843), shader
translation (+378), workload inspection (+322) and the Metal backend (+293).
The corrective pass added the constrained frame transition, the captured-array
access proof, the attribute-default correction, the sampler-overload fix,
structured emulator exit results and the explicit multi-region emulation memory
contract with undeclared-access classification and the `_GfxSetConstantBuffer`
emulated-original observation, the original-versus-candidate function
differential entry point and the corrected native trace with one shared
original-process launch/cleanup owner, loaded-library identity and an observed
window-placement probe and the unified read-only evidence input admission for
inspection, comparison, replay and translation. It also withdrew the superseded
complete-frame execution claim: the corrected admission refuses seven draws.
The inspection pass rejects malformed records and contradictory target owners,
returns the canonical constant-attribute/cube-face fields, follows consumers of
the selected operation's output rather than its inputs, and shares one workload
summary derived from one parsed payload with the evidence inventory. Evidence
discovery is now a bounded, pageable listing of declared metadata with explicit
missing collections; it no longer scans or sorts the complete research subtree
or recognises historical diagnostic filenames. Observation manifests now carry
the workload identity, and the comparator classifies matched, declared-only,
undeclared and mismatched correspondence; pixel diagnostics take an exactness
fast path and collect at most eight selected pixels without allocating
coordinates for every mismatch. The function-specific typed execution adapters now live in the
candidate-admitted engine scope; the trusted host is a generic entry point and
the qualification source closure names the adapter explicitly. The inspection
returns canonical program, target, texture and resource records instead of
maintaining a second field projection; the removed projections account for the
49-line reduction. Inspection lists are now pageable through limit/offset and
continuation for workload operations, resources and programs. The test census
includes the new native-tool, inspection, discovery, diagnostic,
sampler-parameter, explicit-LOD, stage-scope, cube, derivative,
authentic-inventory, attribute conversion, persistent multi-frame and frame
transition controls.

No scientific control was removed and no source was artificially compressed.

## Foundation budget decision and remaining workbench

The N01–Q08 corrective and foundation passes and the Phase A process
simplification are committed. The authoritative current budget is the measured
table above; the earlier corrective-boundary figures are pinned history and do
not request recovery of any particular line count. The proposed exceptional
foundation ceiling is **31,100** maintained lines, subject to operator approval.
The current boundary is **30,896**, within the proposal by 204 lines and below
the prior 31,033 boundary.

The concrete decisions required:

1. **Budget.** Approve the proposed 31,100 exceptional foundation ceiling before
   acceptance. The remaining workbench target is 34,000 with an exceptional
   maximum of 35,000, subject to operator approval; the current estimate below
   is explicitly included and is not covered by a prior approval.
2. **Reference corpus.** Additional agent-wide read isolation is not a completion
   requirement (operator-accepted limitation). The corpus is a regression and
   independent-execution reference, not a blinded holdout; the validator
   boundary, protected-evidence write restrictions, trusted worker confinement
   and path-admission rules remain.
3. **Validation.** The boundary remains a trusted self-test, not independent
   qualification. No merge, independent qualification or autonomous migration
   session is authorized by this document.

### Remaining workbench allocation (not implemented)

| Package | Scope | Estimated maintained LOC |
| --- | --- | ---: |
| Shared incremental execution (C) | Resource creation, mutation, observation, destruction and generation-safe recreation on the shared backend path | 600–900 |
| Authentic function experimentation (B) | Authentic original-side reference admission, selection generalization, comparison reuse and thin native `eu4_trace`/`eu4_function_compare` tools | 400–700 |
| Authentic rendering acquisition (D) | Bounded interval, frame, consecutive pair and startup through the existing interposer, observer and serializer, including the missing uniform-interface evidence | 900–1,400 |
| Thin live `_Gfx*` integration (E) | Existing reconstructed semantics through the shared backend primitives | 400–700 |
| Three-way differential (F) | Original/GL/Metal through one observation-comparison mechanism | 300–500 |
| Final qualification and consolidation | Regression, architecture consolidation, independently approved qualification | 400–700 |
| **Total remaining** | | **3,000–4,900** |

The revised whole-workbench range implied by the current boundary (30,896) and
the remaining allocation is approximately **33,896–35,796** maintained lines.
The preferred target 34,000 is within this range; the upper bound exceeds the
proposed exceptional 35,000 by 796 and is not automatically authorized. It is
submitted for operator review; it is not approved by this document.

### Phase A process simplification (committed)

The process-generation identity machinery (`libproc` executable query, formatted
start-time observation, PID/start reconciliation and repeated pre-signal
identity checks) was removed. The owner now terminates only through the actual
launch path: a completed debugger is the termination owner and is not signalled
again; an interrupted or timed-out launch receives bounded emergency PID cleanup
from the positive acquired receipt. The associated lifecycle tests were
consolidated and reduced. Measured effect: **−137** maintained lines (shared
−78, tests −45, research −14); total 31,033 → **30,896**.

### Reproducing the census

The census script below runs against the working tree; pass a revision to
`git show` instead of reading files to reproduce the reviewed or baseline
columns. Every maintained source file is assigned to exactly one responsibility
(`tools/function_differential.py` is reverse engineering; `renderer/__init__.py`
is engine; `tools/window_probe.mm` is shared). Documentation, immutable evidence
and declarative fixture payloads are outside the census.

```python
import re
import subprocess
from pathlib import Path

source = re.compile(
    r"(^|/)(CMakeLists\.txt|package\.json)$|"
    r"\.(c|cpp|h|hpp|m|mm|metal|vert|frag|glsl|msl|java|py|js|sh|S|def|cmake|yml|yaml)$"
)
groups = {
    "engine": lambda p: p.startswith("renderer/engine/")
        or p == "renderer/__init__.py",
    "workload": lambda p: p in ("renderer/workload.h", "renderer/workload.mm",
                                "renderer/workload_io.h",
                                "tools/workload_view.py"),
    "gl": lambda p: p.startswith("renderer/gl/"),
    "metal": lambda p: p.startswith("renderer/metal/"),
    "acquisition": lambda p: p.startswith("renderer/adapter")
        or p.startswith("tools/capture") or p == "tools/replay.py",
    "qualification": lambda p: p.startswith("validation/"),
    "research": lambda p: p.startswith("tools/research.py")
        or p.startswith("tools/ghidra/") or p in ("tools/emulate.py",
                                                   "tools/trace.py",
                                                   "tools/function_differential.py")
        or p.startswith("tools/trace/"),
    "shader": lambda p: p == "tools/shader_translate.py",
    "agent": lambda p: p in ("dsh/run.py", "dsh/__init__.py",
                             "dsh/plugin/index.js", "dsh/plugin/session.js",
                             "dsh/plugin/tools.js"),
    "shared": lambda p: p in ("tools/compare.py", "tools/evidence.py",
                              "tools/process.py", "tools/original_process.py",
                              "tools/window_probe.mm",
                              "renderer/draw_semantics.h", "renderer/sha256.h"),
    "build": lambda p: p in ("CMakeLists.txt", "dsh/provision.sh",
                             "dsh/plugin/package.json",
                             "dsh/profile/cordis.patch.yml"),
    "tests": lambda p: p.startswith("tests/") or p.startswith("dsh/plugin/tests/"),
}
counts = {}
for path in subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"):
    if not path or path.startswith("docs/") or not source.search(path):
        continue
    matches = [name for name, match in groups.items() if match(path)]
    if len(matches) != 1:
        raise SystemExit(
            f"census assignment error: {path} matches {matches or 'no component'}")
    count = len(Path(path).read_bytes().splitlines())
    counts[matches[0]] = counts.get(matches[0], 0) + count
print(counts, sum(counts.values()))
```
