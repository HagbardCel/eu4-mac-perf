# Status

## Qualified revision

| Record | Value |
| --- | --- |
| Candidate commit | `329b45ff3271e2d2fc143a43eeec9d61254b3eec` |
| Validator commit | `329b45ff3271e2d2fc143a43eeec9d61254b3eec`, clean, distinct checkout |
| Report | `$EU4_EVIDENCE_ROOT/qualification/final-acceptance-329b45ff/qualification.json` |
| Verdict | `pass`, all four mandatory cases `exact` |

The report retains the per-case build recipes, candidate source digests,
compiler and SDK identities, executable digests, evidence and import-record
identities and the native observations that were compared, so the result can be
reviewed without re-running it.

The qualified source closure is the candidate `ALLOWLIST` **plus** the trusted
validator implementation: the workload contract and loader
(`renderer/workload.h`, `renderer/workload.mm`), the native adapter headers and
implementations (`renderer/adapter*.h`, `renderer/adapter_*.mm`), the trusted
observer (`validation/gl_observer.c`) and the shared observation primitives it
uses (`tools/capture/gl_observation.c`, `tools/capture/gl_observation.h`), the
validator implementation in `validation/`, and `tools/compare.py` with
`tools/evidence.py`. The approved
validator commit identifies these sources; a change to any of them requires
requalification exactly as a change to candidate rendering code does. Documentation-only commits leave the closure
byte-identical; any change to it requires a new run and a new row here.

> **Requalification required.** The shared observation extraction changed the
> trusted observation source. The row above records the last independently
> qualified revision and remains the authority for that revision only; it does
> not cover this change. A new full four-case qualification from an approved
> validator revision remains mandatory before merge.

## Acceptance workflow

Two commands, in this order:

1. `python3.14 -m unittest discover -s tests` — the development behavioural
   regression suite. It does not run the four-case qualification.
2. One full independent qualification from a clean candidate checkout and a
   distinct, clean, explicitly approved validator checkout (see README). This is
   the only authoritative scientific acceptance run.

## Implemented capabilities

| Capability | Implementation | Qualification scope |
| --- | --- | --- |
| Typed rendering workload | `renderer/workload.h`, `renderer/workload.mm` | One non-indexed, single-instance draw against one colour attachment. `eu4_workload_validate()` is the authoritative contract for both serialized and directly constructed state; the format is documented in [docs/workload.md](workload.md). |
| Context, submission, readback | `renderer/adapter_gl.mm`, `renderer/adapter_metal.mm` | One implementation shared by development replay, the trusted hosts and the direct-native control; qualification compiles it from the validator revision. |
| Development replay | `validation/host.mm` (one source, one backend per build) | The development hosts are the trusted hosts, so there is one execution path; the OpenGL host always runs the trusted observer. |
| Direct native input | `tests/direct_workload.mm` | Builds the typed workload in memory without the serialized loader, exercises the native validator's refusal paths on shallow copies, and must render the same bytes as the serialized execution of the same fixture. |
| Faithful OpenGL execution | `renderer/gl/backend.c` | The selected draws below. Refuses instancing, indexed draws, float or compressed texture layouts, and seed images whose origin it cannot represent. |
| Metal execution | `renderer/metal/backend.mm`, `renderer/metal/shaders.metal` | The reconstructed Sprite program only; colour-only, single-sample, non-indexed. Its binding contract is explicit: one `MapSampler` sampler on unit 0, one single-level texture on unit 0, and the constant block at buffer 1; additional or conflicting named bindings are refused. |
| Reconstructed engine function | `renderer/engine/gfx_set_constant_buffer.*` | `_GfxSetConstantBuffer` at RVA `0x15ec36a`, window `[0x15ec36a,0x15ec3b5)`, against the frozen 414-row emulated-original corpus. |
| Comparison | `tools/compare.py` | Exact, layout- and origin-normalising, alpha preserving. No tolerance. |
| Independent qualification | `validation/` | The four mandatory cases, confined compilation and execution, retained observations. |
| Native single-draw observation | `tools/capture/gl_observation.c` | One texture-backed RGBA8 colour attachment, one linked vertex/fragment program, float-vector uniforms, 2D RGBA8 textures and buffer-backed attributes. Shared by the trusted observer and the capture adapter; a pre-existing or observation-induced GL error fails the observation. |
| Original-process interception | `tools/capture/gl_interpose.c` | One `glDrawArrays` import, one bounded selected transaction, process-wide one-shot claim, exactly-once forwarding, restoration of every GL value it modifies. Exercised only by an injected x86-64 synthetic fixture. |
| Capture preparation and verification | `tools/capture.py` | Bounded request, target and library identity, fresh output admission, artifact verification. No application launcher. |

## Scientific results of the qualified revision

| Case | Evidence tier | Result |
| --- | --- | --- |
| synthetic OpenGL draw | synthetic fixture | exact, 0 / 16 pixels differ |
| authentic selected OpenGL draw | original-eu4 | exact, 0 / 482 112 pixels differ, alpha included |
| OpenGL omission control | original-eu4 | seed restored exactly, omission preserves it, omission differs from the observation at exactly the draw's 482 112-pixel contribution, zero submitted draws |
| GL readback agreement | original-eu4 | the candidate's own readback equals the trusted observer's post-draw attachment bytes for normal and omission execution |
| authentic Sprite draw (Metal) | original-eu4 | exact, 0 / 1 930 176 pixels differ, alpha included; contribution 157 254 pixels; two independent executions byte-identical |
| `_GfxSetConstantBuffer` | emulated-original | 414 / 414 rows |

Applicable scope:

- The authentic OpenGL claim covers the observed attachment only (texture 447
  level 0, RGBA8, 864 × 558, no depth or stencil attachment), the recorded legacy
  CGL profile, the recorded macOS build and exactly one submitted draw.
- The Metal claim covers the seeded isolated Sprite draw on the captured
  pre-draw image; it is not live-frame equivalence.
- The engine-function claim is emulated-original, not 414 native EU4
  executions; the historical capture-time reference validator was not
  reimplemented.
- The reconstructed initial colour keeps its recorded RGBA8 byte order; the
  historical candidate compared against a red/blue-swapped copy of the
  reference instead. Rendered colours are identical and the original
  observation identity is preserved.

## Supported and unsupported behaviour

Refused with a precise unsupported result, never approximated:

- indexed draws and instancing (their accessed vertex ranges are not validated)
- compressed and floating-point texture levels
- depth or stencil attachments without their captured clear values
- culling in the Metal backend: no culling is implemented, so an enabled cull
  state is refused unless the workload carries the recorded diagnostic
  assumption that rendering with culling disabled reproduces its captured
  observation exactly; the original cull mode remains unknown and rendering
  never selects behaviour by workload identity
- sRGB targets, polygon offset, alpha test, logic operations, depth and stencil
  testing in the Metal backend
- duplicate texture units, duplicate mipmap levels, duplicate or empty binding
  names, and a sampler sharing a uniform's name (authoritative workload validation)
- seed images whose declared layout or origin a backend cannot represent
- scissor rectangles outside the Metal target domain
- GL_CLAMP, sampled-texture settings the Metal backend ignores, constant blocks
  shorter than the reconstructed program's 96-byte prefix

## Known limitations

- The trusted observer and the candidate backend share an address space. The
  worker fence and the distinct validator checkout establish practical
  independence, not protection against arbitrary malicious code.
- For this pinned isolated Sprite workload, rendering with culling disabled
  reproduces the captured reference exactly. The original cull mode remains
  unknown. Equivalence is not established for changed geometry or state. The
  workload records this assumption explicitly and the qualification report
  repeats it as one descriptive field.
- The OpenGL backend's depth and stencil seeds are the captured clear values,
  not arbitrary pre-draw contents; non-uniform observations remain unsupported.
- Multi-operation workloads, resource-lifetime reuse and externally owned render
  targets are not implemented.
- Observation consumes pending GL errors through `glGetError()`. A pre-existing
  error therefore fails the observation; observation-induced errors invalidate
  it. Unselected submissions perform no diagnostic GL query, but universal
  transparency is not claimed.
- The capture adapter supports one selected non-indexed `glDrawArrays`, one
  texture-backed single-sample RGBA8 colour attachment without depth or stencil,
  one level per 2D RGBA8 texture, float-vector uniforms and buffer-backed
  attributes. Anything outside that subset is refused with the first failed
  check recorded.
- The capture adapter's optional target-extent selector is verified from the
  pre-submission observation, after the one-shot claim, because evaluating it
  before selection would require diagnostic GL queries on every draw.
- The maintained interceptor has been exercised only through an injected
  x86-64 synthetic fixture. Its original-process caller identity, its
  applicability to the pinned EU4 executable and any authentic original
  acquisition using it are **not established**. No EU4 launch or capture was
  performed.
- A raw capture directory is an acquisition artifact. Workload materialisation,
  evidence publication and promotion, full-frame recording, indexed/instanced
  capture and asynchronous capture are not implemented.
- The general shader translator, live engine adapters, multi-frame replay,
  profiling and native DSH integration are not implemented.

## Outstanding functionality

| Capability | State |
| --- | --- |
| Ghidra / offline RE tooling | not implemented |
| General shader translation | not implemented |
| Multi-operation rendering and resource lifetimes | not implemented |
| Complete menu-frame replay | not implemented |
| Native single-draw observation and interception | implemented and exercised through an injected x86-64 synthetic fixture; original-EU4 capture not established |
| Full-frame acquisition, workload materialisation, live engine capture | not implemented |
| Live engine adapters over this workload contract | not implemented |
| Profiling and performance work | not implemented |
| Native DSH integration and autonomous sessions | not implemented |
