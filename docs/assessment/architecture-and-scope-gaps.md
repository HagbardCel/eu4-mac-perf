# Where live migration stops

This audit separates the code at `e251536e` from the experiments reported in [status](../status.md). A linked symbol establishes availability. Only execution evidence can establish which path ran and what it did.

## 1. Cost of extending the current approach

The [budget history](../budget.md) gives several different units of work.

| Change | Net maintained lines | Scope established or enabled |
| --- | ---: | --- |
| Phase C | +3,189 | Incremental backend operations |
| E.1 | +2,079 | Synthetic engine-to-draw seam |
| E.2a | +610 | Dynamic Metal lifecycle and empty seed |
| E.3a | +4,061 | Exclusive live initialization |
| E.3b through #350 | +2,025 | Intermediate startup boundary |
| #351–354 | +1,819 | Completion through the integration clear and associated controls |
| A1 | +998 | Candidate artifacts within the live session |
| A2a and A3a | +2,208 and +400 | Reconstructed GL substitution and first authentic three-way function comparison |
| A4.1b | +353 | Correct clear and continuation, including 241 lines of controls |
| A4.2 | +907 | Vertex binding in a narrow domain, trusted observation and controls |

E.2a fit its estimate. E.3a cost 4,061 against 610–870. A4.2 exceeded the revised 722 ceiling by 185.
Of the [907 lines](../budget.md#a42-_gfxsetvertexbuffers-census), 279 went to engine and live code, 381 to other responsibilities and 247 to tests.
Adding 907 lines 35 or 40 more times gives 83,235 or 87,770 total. These are sensitivity examples. They assume no consolidation, identical effort and a replacement count that authentic execution has yet to establish.

## 2. Live coverage and the next decision

[O, G and M](../architecture.md#reconstruction-methodology) mean original EU4 with original GL, authentic EU4 with selected reconstructed GL functions, and authentic EU4 with exclusive Metal.

| Boundary | Code evidence | Limit |
| --- | --- | --- |
| Live G | [CMake targets](../../CMakeLists.txt) and [site installer](../../renderer/live/eu4_gl_live.cpp) select depth-state creation or vertex binding with a null current shader. | These are CPU effects. Neither needs a GL draw. The live target omits `renderer/gl/backend.c`. |
| GL rendering | [`gl_prepare_incremental` and operation admission](../../renderer/gl/backend.c) require a seeded target and reject incremental clear. | The backend handles replay and direct typed tests. A live rendering substitution still needs active-context resource binding and the specific missing operation. |
| Live M | [`eu4_live_sites`](../../renderer/live/eu4_metal_live.mm) has 24 direct `_Gfx*` replacement entries and one `_GfxAddVertexLayout` **callsite** intervention. The three state destruction guards are separate. | Only two direct entries have live G substitutions. Counting all 25 interventions as whole-function reconstructions would overstate coverage. |
| Draw | CMake includes `gfx_draw.cpp` in the Metal host and direct workload tests. Live M guards `_GfxDraw` and `_GfxPresent`. | The [offscreen seam](../knowledge/gfx/e0a-draw-abi.md) uses slot 1. [Loading-screen observations](../status.md#a41a-authentic-frontier-research-2026-12-11) select slot 0. Transfer of the original engine's inputs into the first live draw remains open. |

**The current guard may be removable without replacing the setter.**
The [setter dossier](../knowledge/gfx/buffers/_GfxSetPrimitiveType.md) identifies a 12-instruction entry and a call to `GetOpenGLPrimitiveType`.
[Static analysis of the callee](../knowledge/functions/_GfxForceWireframe/contract.md) identifies a table at `0x1a79600` and a store to master `+0x8`.
Verify how the table becomes valid, the actual selector, the stored value, any consequential return and the draw's interpretation. A GL mode token alone does not imply a GL call. The selector from the offscreen caller cannot fill a missing loading-screen observation.

**Retention requires an ownership proof.**
The [Metal shim](../../renderer/live/eu4_metal_live.mm) registers created state headers and removes an entry on destruction. The cap is 32 **simultaneously tracked** headers.
The destruction hooks release slots and reject foreign and master-owned default headers. Removing only those hooks would lose both protections. Check creation, conversion tables, original allocator and matching release, downstream layout and shutdown together. The [sampler dossier](../knowledge/gfx/textures/_GfxCreateSampler.md) also identifies an atomic ID operation and conversion helpers. A static call list cannot establish their initialized values under M.

## 3. Where autonomy actually needs trusted changes

1. [DSH checkpoint policy](../../dsh/plugin/session.js) admits `renderer/`, `tests/`, `docs/knowledge/`, `CMakeLists.txt`, `requirements.txt` and `tools/shader_translate.py`. The [tool bindings](../../dsh/plugin/tools.js) run capture, trace and live comparison from trusted infrastructure. Checkpoint eligibility and trusted execution are separate.
2. [`evaluate_metal_acceptance`](../../tools/original_process.py) checks more than process success. It verifies initialization descriptors, expected name/RVA pairs, committed-event order, witness and image digests, and the admitted clear. Several later guards are already listed. A continued run can reach a different listed stop without adding a comparator. New GPU work can still invalidate the current checkpoint's operation-count assumption.
3. [`tools/trace.py`](../../tools/trace.py) already accepts register and memory selectors, but `GL_SCOPES` and `METAL_SCOPES` admit only two replacement triples each. [`compare_set_vertex_buffers`](../../validation/function_compare.py) checks caller, invocation, domain, pointer role and preserved inputs. Raw byte comparison alone would lose those checks. A GL name must be nonzero here while canonical Metal buffer index zero is valid.
4. [`observe_present` and `capture_submission`](../../tools/capture/gl_interpose.mm) already observe original GL before swap and around selected submissions. Diagnostic regions can be smaller than a replayable drawable. The DSH `eu4_capture` route covers O and M. G is available through function tracing. A matched live G rendering observation still needs demonstration.
5. [`bounded`](../../tools/live_session.py) imports the pinned external display and lease code via `sys.path`, enforced by [`dsh/run.py`](../../dsh/run.py). [§14](../../AGENTS.md#14-execution-discipline) explicitly provides for that operator procedure. Importing it in the runtime creates tension with [§5](../../AGENTS.md#5-legacy-repository-policy). Extraction resolves both requirements. The outer envelope protects standard and alternate GOG settings, while direct and LLDB paths also snapshot the selected file. Preserve both paths' original contents and existence when consolidating.

## 4. Native translation has three distinct proof obligations

**Source and linkage.** [`wrapper_link_shader`](../../renderer/live/eu4_metal_live.mm) currently requires a prepared match for stage identities and the decoded layout. Without one it stops. [The handover](../plans/autonomous-reconstruction-handover.md#a5--shader-dependent-preparation-and-expansion) records the missing builder.
The wrapper initializes location fields to −1 and marks selected uniforms and fragment samplers with zero. These markers cannot establish original numeric locations. The [link contract](../knowledge/renderer/e0b-shader-discovery.md#original-link-postconditions) shows which readers skip negative values, how `vertextex0` maps to unit 15 and why link failure is observable. Preserve the observed attribute locations and widths even where engine format names differ from source names.

**Executable bounds.** The [retained menu inventory](../knowledge/renderer/e0b-shader-discovery.md#retained-source-and-interface-inventory) reports 15 translated programs and 310 draws. Programs 262 and 346 account for seven refusals. Their declared 23-element array has only 19 captured elements and reachable accesses were insufficiently bounded. A compiler change supplies no missing values. Preserve refusal until the required extent is established.

**Orientation.** [`_rewrite_sampling`](../../tools/shader_translate.py) propagates sampler orientation through helper parameters. [Metal admission](../../renderer/metal/backend.mm) checks a fixed per-program `flip_v` against the sampled texture's owner. Each retained stage pair had one observed orientation vector. A per-draw mask would change both the translator and this check. Switching one linked program between uploaded and target-backed resources remains a test to perform.

## 5. What the independent gate proves

[`MANDATORY`](../../validation/qualify.py) selects 14 cases. Seven synthetic cases exercise GL, translation, ordered resource continuity, incremental lifecycle and the draw seam. One emulated-original case covers 414 constant-buffer scenarios. Six use original EU4 evidence.

- The [offscreen](../evidence.md#offscreen-authentic-eu4-selected-draw) and [isolated](../evidence.md#offscreen-isolated-capture-authentic-eu4-betterdisplay) acquisitions differ in provenance and RGBA/BGRA layout. Translated Metal and incremental Metal on x86-64 and arm64 reuse the isolated input through different execution paths. Counting five cases as five independent original draws would exaggerate coverage. Collapsing them to one execution would lose checks.
- Sprite has a scoped culling assumption. Reproducing it leaves the original cull mode unknown.
- The [lifecycle control](../../validation/qualify.py) expects `result.bgra` to be red in both normal and omitted-update runs. The intermediate `texture-updated.bgra` changes from green to blue. This is a concrete case where final color alone misses a causal error.
- [`materialise`](../../validation/qualify.py) checks a clean candidate commit, allowlisted sources and trusted ABI equality. [`worker.compile` and `worker.run`](../../validation/worker.py) restrict the compiler and candidate processes. [Denial controls](../../tests/test_qualification.py) exercise a readable file, an out-of-scope include and interpreted execution. These protections are distinct from agent-wide visibility and the limitations of an in-process observer.

The [root acceptance list](../../README.md#qualify) still describes ten cases. Use the approved validator's actual mandatory set. Its regression verdict cannot certify the live path.

## 6. Performance questions for later measurement

[`renderer/metal/backend.mm`](../../renderer/metal/backend.mm) starts and ends a render encoder for a draw, separates depth/stencil and color in `execute_clear_op`, creates sampler and depth-stencil objects on draw preparation paths, and scans pipeline entries. [The live adapter](../../renderer/live/metal_live_adapter.mm) also searches resource vectors.
These are candidate costs. Neither live draw frequency nor time saved by caching or combining passes follows from static inspection.
The [roadmap](realignment-roadmap.md#measure-before-optimizing) specifies the comparison needed before changing scheduling.
