# Architecture

One canonical owner per responsibility. Nothing else is authorised to implement the same semantics.

## Reconstruction methodology

There is **one original executable oracle** and **one reconstructed
engine-semantics implementation**, executed in three configurations:

| Configuration | Meaning |
| --- | --- |
| **O** | Authentic EU4 with original OpenGL rendering and trusted observation instrumentation. |
| **G** | Authentic EU4 with selected reconstructed OpenGL graphics functions. |
| **M** | Authentic EU4 with exclusive reconstructed Metal execution. No OpenGL fallback or interoperation. |

Final production M must start, render and shut down without an operational
OpenGL dependency. Exclusive M must never rely on original GL rendering,
fallback or interoperability. Temporary GL linkage, interception, observation
and traps remain permissible migration instruments, and separate reconstructed
GL and diagnostic artifacts may retain OpenGL dependencies. Removing temporary
dependencies follows demonstrated need and does not gate unrelated work.

The permanent mission and its execution-driven loop are in
[AGENTS.md](../AGENTS.md#1-objective). For each replaced function or coherent
replaced portion of a mixed function, the ordinary chronological workflow is
**O → G → M**: identify the relevant boundary from authentic M execution,
recover original semantics, decide retention or replacement, establish faithful
reconstructed G behavior and actual G dispatch, establish applicable O/G
correspondence, implement or reuse corresponding native M behavior and actual M
dispatch, establish applicable G/M and direct O/M correspondence, record scope
and limitations, then continue execution. Exploratory M execution before G
completion is permitted only for a concrete scientific or architectural question
where the normal order is unsuitable (for example discovering an unknown
boundary or dependency); state the reason, keep the implementation and evidence
explicitly experimental, and return to missing G reconstruction and comparisons
before treating the capability as complete. Related functions may form one
coherent capability. Temporary substitutions remain scoped, limited, experimental
and subject to the applicable comparisons before any correctness claim.

Equivalence is defined by the applicable consequential effects: ABI, state,
resource identity and effective contents, update and submission order, earlier
in-flight reads, restoration, intermediate rendering and presentation. Exact
comparison applies to every applicable effect. An incomparable observation is
not an exact result, a synthetic pass is not authentic equivalence, and a
matching final image does not establish an unobserved consequential update.

Cumulative G installs the reconstructed entries together as a migration
instrument. At rendering-affecting reconstruction checkpoints, compare
corresponding authentic O and G framebuffer and intermediate observations.
Use repeated O when animation or startup state makes correspondence uncertain.
A verified transaction establishes the installed set. An authenticated trace
establishes execution of its observed replacement. Rendering and state
comparisons establish combined behavior within their observed scope.
Continue strengthening G across sessions when relevant combined effects
still require investigation. Settlement of migrated effects requires all
applicable O/G, G/M and O/M observations.

The differentials isolate causes and require positive evidence:

- **O/G** detects reverse-engineering and original-semantics errors. It requires
  authentic O and actual reconstructed dispatch in G with compatible ownership
  and no delegation of the claimed effect. For rendering effects G uses the
  maintained GL backend on the active context; CPU effects need no artificial
  draw.
- **G/M** detects backend translation and Metal implementation errors. It
  requires established G effects and corresponding M effects under verified
  exclusive initialization and dispatch. G has independent authority only where
  qualified.
- **O/M** compares Metal directly against O over the same scope. Shared
  reconstruction errors can survive a G/M comparison.

The detailed positive evidence and disagreement consequences are in
[Autonomous migration](assessment/implementation/07-autonomous-migration.md#decide-what-the-observations-establish).

### Original-function research method

Use retained Ghidra pseudocode as the default interface for understanding original EU4 functions: resolve the function's identity and retrieve its pseudocode through `eu4_research`, inspect relevant callers and callees, and establish control flow, state mutations, dependencies and consequential OpenGL effects before deciding retention or replacement. Resolve material decompiler warnings and ambiguous operations with targeted disassembly of the pinned executable, and reserve direct disassembly for concrete uncertainties — ABI and calling conventions, register-level behavior, patch prefixes and trampolines, ambiguous branches or indirect calls, exact widths and offsets, lookup tables and constants, and static/runtime discrepancies. Emulation is a controlled supplementary experiment. Pseudocode is static evidence, not runtime authority; authentic execution remains the final authority. The binding operating instructions are in [AGENTS.md](../AGENTS.md#12-agent-integration-and-autonomy).

Authentic observations of the running original executable remain the primary
authority. Offline replay, emulation and static analysis support investigation
and regression testing; they do not establish live equivalence on their own.
Static research resolves exact function entries and recorded callsites; it does
not guess containing functions from nearby entries without reliable extent
information. Live function identity is bound to the verified executable, exact
entry RVA, observed frame and replacement/module identity. Parsed spelling
preserves explicit signatures and trailing qualifiers: an absent signature and
an explicit empty parameter list are distinct (`Foo` vs `Foo()`), different
parameter lists or qualifiers never match, and different namespaces/overloads
are refused. Observed extraction returns the raw LLDB spelling and comparison
normalizes exactly one Mach-O leading underscore once. A same-base observed
explicit signature can reconcile a requested short name; an explicitly
requested signature requires an established observed or compatible explicit
corpus alias and is never inferred solely from signature-less aliases. A
differing original spelling is reconciled through aliases from the pinned
exact-entry retained corpus, and a known explicit alias signature that
contradicts the request refuses even where a short alias also matches; a
required unavailable or identity-mismatched corpus is an operational
prerequisite failure rather than a successful identity resolution or ordinary
scientific mismatch. Static research also gives exact full-signature matches
precedence over potential name-only candidates. Replacement exports require exact normalized symbol identity. The
same canonical identity governs admitted comparison and selection of the
function-specific comparison contract: when an authentic original observation
exists its admitted identity is the evidence; otherwise declared request labels
are compared through exact-entry corpus aliases and each signed declaration
requires independent explicit signature support, so neither label gains
observation standing; effect-exclusion metadata belongs only to the comparison
contract that applied it. Prepared association references use the
existing authorized evidence-root conventions. Observations remain bound to the
artifact and source association actually observed; a later source change does
not retroactively attach earlier evidence to a new candidate build.
A capability is claimed only within the tier that actually demonstrated it.
Report exploratory reach, diagnostic findings, unavailable observations and
independent qualification separately. Optimize measured bottlenecks on
representative faithful workloads.

Live reconstructed OpenGL may use narrowly scoped hybrid substitution:
compatible original services may remain while selected entries are replaced.
A replaced function or capability must not delegate the behaviour it claims to
have reconstructed to the original implementation, and compatible context,
resource and presentation ownership must be demonstrated. Replacement is
scoped to the reached engine boundary, never selected by a case identity, scene
or expected image.

**O executes the pinned original EU4 graphics implementation** and supplies
authoritative observations. **G and M share recovered engine semantics and the
applicable typed contract**; each backend may represent state, own native
storage, compile programs and schedule work differently. M executes through the
maintained Metal backend, which owns native GPU storage and lifetime, shader
translation and compilation, pipelines, submission, synchronization and render
passes. Authentic execution translates and compiles shaders dynamically from
live stage data without offline prepared associations. G keeps the original
OpenGL renderer while executing selected reconstructed entries. A G replacement
whose effect is CPU-side owns only the engine-semantics implementation and must
satisfy the original entry's verified ABI, allocation and lifetime contract; it
introduces no context, no resource registry and no rendering path. A
rendering-affecting replacement additionally executes through the maintained
OpenGL backend's operations against the engine's active context, never a
competing context, and never through the serialized workload. The three
configurations share scientific observation, process ownership and comparison
tooling where applicable; they do not share a renderer implementation. They
differ in context creation, resource acquisition, presentation, synchronization
and observation. The serialized workload remains an interchange artifact for
offline replay; it is not the live rendering interface. A live adapter
constructs typed state and supplies backend-owned resources directly, never
through a serialized round trip. Live execution and retained replay share each
backend's implementation.

The permanent division is by responsibility:

- **Authentic acquisition and admission.** The existing function-observation
  adapter (`tools/trace.py`) and capture/admission path (`tools/capture.py`)
  observe all three configurations, own process ownership, dispatch and exact
  invocation selection, and retain the request/observation provenance. They do
  not decide semantic equivalence.
- **Live semantic contracts.** `validation/function_compare.py` owns
  `Invocation`/`RegionPair` observation access, the shared comparison
  primitives, `LiveContract` declarations and `compare_live`; `compare_retained`
  is the public retained-evidence entry point. All live contract declarations
  and comparison semantics remain in that file so the existing contract SHA
  covers the acceptance criteria. CPU effects, input diagnostics and
  supplemental GPU effect identity are declared there; a CPU agreement never
  creates GPU-effect credit.
- **Rendering and pixel comparison.** `tools/compare.py` owns image decoding,
  pixel comparison and the frame/resolve/clear witnesses' pixel authority.
  `validation/function_compare.py` retains the distinct GPU effect evaluation
  and progress admission rules, which are not interchangeable with CPU
  contracts.
- **Comparator regression fixtures.** Shared builders and tests under
  `tests/` construct synthetic observations and semantic mutations. Native
  acquisition controls remain separate and are not replaced by synthetic
  fixtures.
- **Independent qualification.** The approved clean validator owns references,
  trusted execution, the frozen corpus, rules and verdicts. The offline
  function differential host and corpus keep their separate continuing role and
  are not merged with live observation comparison.

Live functional equivalence and independent regression qualification are
distinct requirements. One function-observation adapter (`tools/trace.py`)
observes all three configurations, and one pairwise contract
(`validation/function_compare.py`) evaluates O/G, O/M and G/M through shared
live-pair admission and one bounded contract table; a reconstructed
GL reference is admitted only against the exclusive-Metal candidate. An M
observation requires admitted exclusive-Metal initialization evidence in
addition to the observed replacement dispatch, so a breakpoint inside a
candidate dylib is not by itself migration evidence. The trusted M observation
is scoped to the verified replacement and entry; arbitrary wrappers are
refused. A live O/G or O/M result
establishes equivalence only within its established correspondence scope. Independent regression
qualification remains necessary where applicable and is not replaced by live
equivalence; conversely, the offline qualification corpus does not establish
live equivalence.

## Owners

| Responsibility                       | Owner                |
| ------------------------------------ | -------------------- |
| Reconstructed EU4 function semantics | `renderer/engine/`   |
| Rendering input representation       | `renderer/workload.*`|
| Metal native GPU storage and lifetime, shader translation and compilation, derived program description, pipelines, submission, synchronization and render passes | `renderer/metal/` (`backend.h`, `backend.mm`) |
| Incremental seed admission and runtime allocation lifecycle | `renderer/gl/backend.c`, `renderer/metal/backend.mm`, `eu4_workload_admit_seed`/`eu4_workload_admit_texture` in `renderer/workload.mm` |
| Context, submission and readback     | `renderer/adapter_*.mm` |
| Live execution configurations, replacement tables and patching | `renderer/live/` |
| Live process ownership and shared launch envelope | `tools/original_process.py` owns process execution, cleanup and its standalone receipts; `tools/live_session.py` is the sole owner of the shared host lease, display isolation and windowed-settings preparation/restoration for envelope-managed launches |
| Autonomous session, continuation and tool dispatch | DSH runtime; `dsh/` supplies only the bound session and CLI mappings |
| Authentic function observation acquisition and admission | `tools/trace.py`, `tools/capture.py` |
| Live function semantic contracts and comparison | `validation/function_compare.py` |
| Rendering, pixel and GPU witness comparison | `tools/compare.py` (pixels and witnesses); `validation/function_compare.py` (GPU effect correspondence and progression admission) |
| Shared comparator regression fixtures | `tests/test_trace.py` and existing test helpers |
| Faithful OpenGL execution            | `renderer/gl/`       |
| Metal execution                      | `renderer/metal/`    |
| Shader translation                   | Metal owns dynamic translation during authentic execution; `tools/shader_translate.py` is the current offline preparation path until replaced |
| Evidence discovery and inspection    | `tools/evidence.py`, `tools/workload_view.py` |
| Evidence and offline execution       | `tools/`             |
| Static reverse engineering           | `tools/research.py` (indexed retrieval and bounded emulation), `tools/ghidra/` |
| Independent qualification            | Approved clean validator revision (`validation/` in that checkout); candidate copies are diagnostics |

One owner per recovered semantic rule. Live execution and retained replay share
each backend's implementation; typed live operations never require a serialized
round trip. The original engine remains the owner of compatible original
functionality; `renderer/engine/` owns only the recovered semantics necessary
for scientific reconstruction and replacement. The production architectural
objective is a minimal, faithful replacement of the OpenGL dependency, not a
replacement graphics engine.

### Infrastructure and domain data

Domain adapters depend on shared mechanics. Shared mechanics consume typed
descriptors, opaque identifiers, byte ranges with explicit bounds, and direct
callbacks for domain operations. Keep these boundaries with their existing
functional owners.

| Responsibility | Content |
| --- | --- |
| Shared mechanics | Patch transactions, invocation sequencing, resource lifetime and identity tracking, bounded evidence transport, and structural verification. These operate on supplied sites, lifetimes, values and dispositions. Platform and instruction-set handling stays with the patcher. |
| Pinned binary binding | Executable identity, hook and entry addresses, exact instruction prefixes, calling convention and ABI, admitted startup ranges, and the paths that establish parent-owned calls. Use the existing live registration owner. The trusted reader takes the declarations from its pinned revision. |
| Engine and function contracts | EU4 layouts, ownership and lifetimes, count and null rules, consumed inputs, and normalized comparison fields. Use data for simple facts such as offsets and extents. Keep rules that interpret engine state in ordinary typed functions. |
| Backends and shader inputs | Backends own context, API state, resource formats, compilation, submission and readback. Live shader source, stages and actual bindings supply the program. Keep shader-specific observations and regression inputs with their dossiers or fixtures. |

Keep shared mechanics free of `_Gfx*` names, build addresses, site prefix byte
sequences, backend handle types and hard-coded shader hashes. The native
installer applies the pinned binding. Independently validate the admitted
image, compiled inventory, installed hooks and retained observations against
trusted inputs.
Candidate rows, labels and declared success carry no verification authority.
Keep authentic shader translation driven by source, stage and actual resource
bindings. Use program identities for provenance and caching.

When adding a function or shader, review where new knowledge lands. A new
entry with an already supported operation should change its binding, adapter
and controls. Change shared mechanics only when a new invariant genuinely
belongs there. Use existing data representations and direct calls. For the
Phase 0 application, see the [consolidation audit](plans/live-shadow-outer-loop.md#consolidation-audit-for-pr-396).

## Layers

1. **Serialized workload** — portable input artifacts (`workload.json` plus blobs). An interchange format only.
2. **Typed native workload** — in-memory descriptors and byte views (`renderer/workload.h`), shared by both backends.
3. **Backend resources** — GL objects or Metal textures, buffers and pipelines, owned by the backend that created them.

Backwards compatibility is not a project objective. Obsolete internal contracts
are replaced outright and continuing consumers are updated together. Frozen
serialized inputs are immutable evidence, not a continuing interface: a frozen
record is converted once into a separate canonical artifact with recorded
source and transformation where a continuing consumer needs it. A compatibility
mechanism requires a named continuing consumer, a necessary functional effect
and an explicit retirement condition; retaining evidence alone does not justify
an adapter. Preserve original calling conventions, object layout, resource
identity and observable behavior required by retained engine code, and preserve
shared host lease identity while any independent execution path depends on it.

The serialized layer never becomes the renderer's execution interface. A live
adapter constructs typed state and supplies backend-owned resources directly; it
does not serialize engine state to disk and does not reconstruct a fake process.

The typed workload has exactly one form: resource tables (buffers, textures,
programs, targets) and an ordered array of draw, clear and buffer-update
operations that reference them by workload-local index. A workload that draws
once is a one-operation workload; there is no embedded single-draw descriptor
set, compatibility accessor or backend branch. The frozen serialized single-draw
records remain byte-identical input and are converted once by
`tools/workload_view.prepare()` into a canonical artifact; the native loader
admits only that canonical representation. The typed contract contains exactly
the executed kinds.
Serialized operation names without an admitted execution record — a framebuffer
transfer — are refused explicitly by the loader rather than carried as
placeholder descriptors. `texture_update` is an admitted operation for a
whole-level uncompressed 2-D update.

## Representation, validity and capability

Three questions have three owners:

| Question | Owner |
| --- | --- |
| What can the contract represent? | `renderer/workload.h`, and the deserialization rules in `renderer/workload.mm` |
| Is the represented operation structurally and semantically valid? | `eu4_workload_validate()` in `renderer/workload.mm` |
| Can this backend execute it faithfully? | `check_supported_workload()` in each backend |

Captured original rendering state belongs to `Eu4Workload`. A derived executable
implementation (Metal sources, entry points and Metal binding indices) belongs
to the typed program description in `renderer/metal/backend.h`; it is not part
of the workload and never becomes immutable evidence. For retained replay, the
native adapter loads the prepared derivation and hands the backend typed program
data; the backend never opens workload files, evidence artifacts or discovers
prepared associations. For authentic execution, the Metal backend owns dynamic
shader translation and compilation from live stage data at link time, without
relying on offline prepared associations. Offline translation is preparation,
not a draw step.

The common validator does not encode current backend limitations. A valid
indexed draw therefore reaches the backend, which refuses it with
`EU4_UNSUPPORTED` until its submission path exists. A malformed or contradictory
one is `EU4_INVALID_INPUT` before any backend sees it. Backend admission runs
before allocating GPU resources.

Buffer identity is explicit: attributes and the draw reference workload-local
buffer-table indices, not embedded byte views. One declared resource is uploaded
once even when several attributes consume it at different offsets and strides;
two declared identities stay distinct even when their payloads match.

Texture images, texture bindings and sampler state are separate descriptors;
`Eu4SamplerBinding` only associates a shader-visible sampler name with a bound
unit. OpenGL allocates one texture object per canonical texture resource and
binds it per unit, mirroring the buffer identity rule; a resource bound to
several units must use compatible sampler state. Metal likewise uploads each
canonical texture identity once and prepares one sampler state per unit; two
identities with identical bytes remain distinct resources. Metal owns one
persistent buffer, texture, target and compiled program per canonical identity,
and one pipeline per distinct required configuration. Each operation receives
its own immutable ordinary-uniform values, so advancing to the next draw never
re-uploads a buffer, reallocates an attachment or recompiles a program. The
derived program table is indexed by canonical program-table index; a translated
program is compiled once and reused across its draws. Only completely seeded or
completely cleared attachments are
admitted. A partially written attachment is not treated as initialized, and
`EU4_ATTACHMENT_EXISTING` — which would require tracking which regions a
preceding operation covered — is refused in both forms rather than guessed.
Ordinary translated uniforms belong to the typed program description as a
derived layout (canonical name, element width, stage scope, offset and array
extent); their captured values stay in the workload and are packed into one
prepared buffer. A non-array member occupies one 16-byte slot and an array
occupies one slot per element, so the derived offset is the cumulative extent of
the preceding members. Declared uniforms that the captured active interface
omits are inactive: they stay outside the executable interface and cannot be
read by the translated program. Deriving different layouts in the translator
and in the Metal backend is deliberate independent admission across a trust
boundary; both use the same capture-domain bound and refuse disagreement.

The translator validates and preprocesses the original stages with the existing
GLSL compiler before scanning them. Preprocessing therefore supplies the
effective interface; it does not become a way to admit a different program.

## Observation and acquisition boundary

One implementation observes OpenGL state and resources in
`tools/capture/gl_observation.c`. Each observation constructs effective
typed descriptors and native witnesses for one submission. The trusted
qualification consumer observes applicable state before and after each draw.
The original-process consumer observes input state, attachment continuity
and selected readbacks. Both use the same descriptor and raster-state
projection in `tools/capture/gl_serialize.mm`.

The original interposer owns one bounded transaction. Its native names and
observed allocation generations map to canonical resource identities. Shader
and resource payloads are immutable once declared. Effective buffer and
sampled texture changes are projected as ordered updates. A witnessed CPU
upload supports an effective-state projection. Proven causal attribution
also requires producer-route coverage for the acquisition scope. Target-backed
textures retain their identity across producing and sampling draws. A
presentation observation comes from the back buffer before the Cocoa swap.
The witness tracks presentation separately from the workload projection so an
unsupported operation can leave usable diagnostic evidence. When CGL reports
no backing extent, a matching 1x Cocoa content view and viewport can bound a
diagnostic pre-swap readback. The capture records this region and window
identity separately from canonical drawable admission.

The acquisition verifies the executable and loaded interposer identities
against the request and creates artifacts exclusively through the admitted
directory descriptor. Python reconciles the evidence and invokes the
existing native workload loader without opening a graphics context.
`tools/original_process.py` owns process observation and cleanup under the
operator-held display lease. [Acquisition evidence](evidence.md#raw-acquisition-artifacts).

Native function observation follows the same boundary.
`tools/trace.py` records one invocation of a declared function against the
admitted executable; for a reconstructed entry it breaks at the exact
replacement symbol and independently resolves the installed original entry to
that observed address, and it retains the acquisition together with the
candidate artifact identity under the external research destination. The
diagnostic comparison (`validation/function_compare.py`) admits only those
retained acquisitions, never a candidate-writable document, and establishes
semantic correspondence before comparing effects. Execution provenance,
dispatch and lifecycle settlement belong to the observer's admission, not to
the comparison.

An unsupported submission can end the canonical projection while observation
continues for diagnostic presentation boundaries. Verification admits the
established prefix through the same loader and keeps its incomplete status.
The 16 MiB metadata budget counts each individually serialized submission
or lifecycle record plus one byte per record. The full receipt, temporary GL
allocations and resource payloads are outside that metadata budget. Resource
and image retention use the payload budget, and the external process deadline
bounds observation and finalization.

The renderer exposes the shared bind-before-submit operation (`gl_bind`) and the
legacy context helper, so the native capture fixture reuses ordinary prepared
resources instead of implementing a second renderer.

## Capture and replay capability parity

OpenGL and Metal must provide equivalent observation and execution capabilities
throughout the supported rendering domain. Shared selection, workload and
evidence semantics have one implementation. Each backend owns its API
operations, synchronization and submission strategy.

| Experiment | OpenGL at `8d5653a` | Metal at `8d5653a` | Shared contract |
| --- | --- | --- | --- |
| Full replay | Canonical ordered workload | Same workload, with a derived program artifact when needed | One validated workload and input identity |
| Bounded replay | Retained prefix can be replayed as a workload | Same, plus a narrow incremental draw/omit control | A prefix of the original stream, with predecessor state, for either backend |
| Intermediate observation | Scheduled render targets | Scheduled render targets, copied in command order | One schedule and manifest |
| Frame observations | Live consecutive windows and individual engine-index selection | First frame and one additional selected frame | One bounded list of engine presentations. Frame boundaries also belong in the replay schedule |
| Texture observations | Live copy into a standalone texture level | Existing GPU resolve path | Select a readable texture level or the logical destination of an admitted transfer |
| Transfer observations | Live copy and blit color destinations | Resolve executes but lacks the equivalent live readback | Compare the effect at the matched engine invocation. Record API operations as witnesses |
| Live images | Receipt-bound frame and transfer payloads | Receipt-bound presentation payloads | Verify native witnesses, extent, format, layout and digest before common comparison |
| Executable live workload | Replayable projection from admitted native state | Incremental typed execution with no retained workload | Explicit workload intent. Retain the initial resources and ordered operations needed by replay |
| Evidence and comparison | Authentic O and candidate G | Candidate M | One verifier-facing observation identity. Separate verified acquisition, boundary pairing, scene/input correspondence and pixel results |

For live observation, the same selection works with mode `gl`, `gl-live`,
or `metal-live`:

- `{"present_indices":[1,302,613]}` retains only those engine presentations.
- `{"present_indices":[1,2],"intent":"workload"}` retains a consecutive
  startup stream and the selected images. `max_operations` bounds that stream.
- `{"function":"_GfxResolve","caller_rva":"0xed7926","occurrence":2,"resource":"destination","phase":"after"}`
  retains the destination at the second completed resolve effect at that
  caller. An entry that produces no transfer consumes no occurrence.

An engine caller and ordinal establish a logical boundary. A verified shared
scene and input still require independent evidence. Missing selected boundaries
are reported as incomplete. `duration_ms` and `max_bytes` bound acquisition.

Replayable acquisition retains the dependency closure, initial resource
contents and ordered operations. OpenGL projects observed state; Metal records
admitted typed descriptors and operations. Original shader stages carry their
own identities alongside derived artifacts. Metal workloads are candidate
evidence. Metal uses its existing ordered copy path for full-size resolves
into a standalone 2D color texture. Capture refuses
unrepresented resource transitions, including live Metal target retirement
during the requested workload.

## Ordered observation selection

`eu4_replay` accepts `stop_after` with an inclusive, zero-based operation
index. Both backends execute every predecessor with the same initial input.
Use the selected observations as prefix evidence. An implicit final image is
only retained for full replay.
Use `operation:target` for render targets, `operation:texture:index:level`
for standalone texture levels, or `operation:destination` for the logical
destination of a transfer. At frame boundaries, the drawable is observed
before swap or reuse. Both backends retain images with their logical resource
identity, layout, origin and SHA-256 digest in `observations.json`.
OpenGL reads at the selected boundary and Metal orders readback in the native
command stream. The shared comparator verifies and normalizes the results.

The typed contract additionally represents a generic constant vertex-attribute
value and cube textures with six faces per level. Both are required by the
retained authentic frame; neither introduces a second renderer or a case-specific
branch. Target-backed attachment storage remains 2D-only. OpenGL admits RGB8
attachments for the retained terrain prepass; Metal admits normalized and
constant vertex attributes, cube textures with captured LOD limits, and
single-sample RGB8 and RGBA8 colour attachments, while other target internal
formats remain refused precisely.

Evidence discovery (`tools/evidence.inventory`) reads the root's existing
records; it writes no index and reads no payload. Bounded workload inspection
(`tools/workload_view.inspect`) normalizes through the canonical view and reads
declared metadata only. The bounded migration agent uses admitted diagnostic
observations and inputs. Operator review can inspect protected references
and admit a provenance-bound extract for diagnostics. Candidate execution
receives admitted inputs and a bounded output destination. Keep behavior
driven by engine state and resources when using observations.

Evidence staging (`tools/capture.py`) is the one boundary between a verified raw
acquisition and the protected input/reference layout. It copies the canonical
manifest and every declared input resource unchanged, separates the authentic
post-draw observation as the validator-only reference, and writes an import
record that is not marked verified. It never writes protected evidence; operator
review and publication remain outside candidate execution.

## Boundaries

- The backend consumes typed rendering state. It does not read workload files, evidence layouts, expected outputs, comparison code or qualification policy.
- Rendering behaviour follows verified engine state, shader semantics and resource state. It never branches on a case identity, caller RVA, scene name, historical milestone or expected image.
- Context creation, presentation, synchronization and observation are adapter responsibilities, not `draw` responsibilities. `renderer/adapter_*.mm` is the single implementation of that orchestration; the approved validator revision compiles the same files from its own revision and links them with the candidate backend.
- `gl_prepare` allocates and initializes every declared resource and links every used program once; `gl_execute_operation` applies one operation in workload order. Live execution cannot re-upload every buffer per draw, recreate an attachment per operation or create or switch the context.
- Prepared resources belong to the validated workload object that produced them and are the execution handle: execution and readback take the resource object, not a second workload pointer. Callers keep the workload and referenced descriptors immutable until release. The same persistence covers attachments, so a target keeps its contents across framebuffer switches and recorded clears execute at their declared position in the order.
- Attachment allocation and attachment initialization are distinct. `seed` uploads the authorized image once, `clear` establishes known contents without inheriting a preceding operation's write masks or scissor, and a recorded clear reproduces an actual captured clear with its own captured state.
- One OpenGL backend, one Metal backend. No generic backend class, factory or virtual dispatch layer.
- Both backends execute the same lifecycle: validate the immutable workload, prepare persistent resources and programs once, execute operations in order, read the declared output attachment, release. The incremental form shares the validation, admission and operation implementation; only preparation, allocation and readback are entered through the seed-based interface.
- A backend must preserve resource identity and effective resource contents across ordered operations and frame boundaries. A `frame` operation declares a submission boundary without resetting resources, targets or programs. Reinitializing a resource from captured intermediate data is not faithful execution.
- GPU-visible updates preserve execution order, including values consumed by previously encoded but not yet completed commands. A buffer update is a GPU-ordered copy into the persistent allocation, never a CPU write interleaved with pending reads.
- The ordered workload's resource slots are temporal, not generation-safe. A resource-table reference resolves the allocation occupying its slot at the operation's position in the sequence; alive/dead validation establishes use within the sequence, not the identity of a native allocation across a destroy/recreate. Distinct canonical allocation identities are required when live execution or authentic acquisition reuses native object names.
- Resource-coordinate conversions are derived from the native resource representation and the executable interface, never from a case identity or an expected image. A render-target texture sampled as a shader input carries its required orientation in the derived program interface and is validated against the actual binding.
- Shared mathematical draw semantics live in `renderer/draw_semantics.h`: index decoding, signed base-vertex addition, accessed-vertex and attribute ranges, topology mapping and colour-write masks. There are no separate capture, GL, Metal and replay variants.
- Shared helpers live with their natural functional owner. There is no `common/`, `core/`, `utils/` or `framework/` layer.
- Ghidra is an external research dependency, not part of the rendering or
  qualification runtime. Routine static research is indexed read-only retrieval
  from the retained corpus through `tools/research.py` and requires neither
  Java nor Ghidra. The persistent project stays outside the repository and the
  evidence root; `tools/ghidra/EmulateFunction.java` both supplies exact body
  ranges for the supplementary emulation scope check and performs the bounded
  emulation. No renderer, adapter, validator or DSH tool reimplements either
  path.

## Incremental execution

The ordered form is one workload with a finite operation array. The incremental
form is the same typed contract without a future operation array: preparation
admits a seed of programs, targets and target-owned attachment storage only, and
newly supplied typed operations execute against live runtime tables. The mode is
fixed at preparation; the ordered entry refuses an incremental context and the
incremental entry refuses an ordered context.

- `gl_prepare_incremental` and `metal_prepare_incremental` call
  `eu4_workload_admit_seed` before native preparation. A refused seed leaves the
  output handle null. The seed declares no operations, no initial buffer
  payloads and no independently owned initial sampled textures.
- Every operation is admitted by the shared `eu4_workload_admit_operation`
  against the current runtime buffers, textures and liveness. Native
  allocations earn distinct, non-recycled indices; a destroyed identity stays
  dead.
- Created sampled textures are two-dimensional, uncompressed, exactly one level
  with base and maximum level zero, a valid level descriptor and a fully backed
  tight-row payload. The level descriptor is checked before level lookup; native
  allocation begins only after admission.
- Metal reuses the ordered `required_mip_depth` check for incremental sampled
  bindings, so the prepared allocation must support the sampler's required
  depth. Mipmapped target-backed sampling remains refused.
- Sampler capability admission and Metal's required mip depth happen before the
  submission is associated. An unsupported incremental clear is an ordinary
  refusal before association and does not fail an otherwise valid context.
  Ordinary common and backend preflight refusals are nonterminal. Failures
  during native preparation may be terminal: the first-use native program
  preparation failure is terminal on both backends, and some unsupported
  vertex-binding allocation conditions are discovered during preparation rather
  than preflight. No recovery machinery is provided for that accepted
  limitation.
- The incremental acceptance compares independent known-pixel observations and
  compares the ordered workload only at the final durable targets. It does not
  establish intermediate ordered/incremental equivalence. The domain and scope
  are recorded in
  [incremental execution](knowledge/renderer/incremental_execution.md).

## Capability contract

The single production objective is faithful, exclusive Metal execution. Static
and dynamic reverse engineering, faithful OpenGL reconstruction and
qualification, live differential observation, multi-operation and multi-frame
replay, authentic capture and measured optimization are supporting scientific
and engineering mechanisms for that objective.

The current implementation covers a strict subset of that scope, recorded with
its demonstrated evidence tier in [docs/status.md](status.md). Exploratory
execution, development verification, authentic differential correctness and
independent qualification are distinct. Implemented functionality without
independent qualification is reported at its demonstrated tier, not as
unimplemented; unsupported behavior is refused precisely rather than
approximated. New functionality is introduced because a demonstrated
requirement needs it, not because the contract lists it.

The [autonomous reconstruction handover](plans/autonomous-reconstruction-handover.md)
established the initial infrastructure and scientific proof of concept.
Remaining capability gaps are addressed when authentic execution and
investigation demonstrate their necessity. Historical functional milestones
describe capabilities and acceptance requirements, not a prescribed migration
sequence or standing work order. Dynamic shader translation follows demonstrated
need and does not gate unrelated work.

## Native agent integration

One persistent isolated candidate accumulates migration work. Its linked
worktree, linear Git history, dossiers and external evidence references survive
session boundaries and independent harness changes. Follow the
[between-window procedure](../dsh/README.md#between-windows) for reconciliation.
Every authorized session pursues the same permanent objective
defined in [AGENTS.md](../AGENTS.md#1-objective) within its bounded envelope;
the agent determines scientific scope dynamically, and session expiry is an
operational interruption rather than scientific completion. DSH owns model
interaction, the continuous autonomous migration loop, goal
continuation, session persistence, retained history and the standard tools. The
normal autonomous model is one interactive native DSH goal per authorized
session: the operator supplies the bounded envelope and submits the standing
goal once in a fresh browser session, and DSH owns continuation thereafter.
Retries, reconnects, submissions or new goals never renew the deadline. The
browser route is canonical and retains native history. Continue across
individual successes, failed experiments,
guards, reconstructions, rendering milestones, tooling fixes and completed
consolidations. Only envelope exhaustion, explicit operator cancellation, a
genuine mission-wide blocker or actual mission completion ends work normally;
report operational interruptions separately. Routine live execution is an
agent-selected scientific operation subject to the existing technical
admission and operational constraints
([AGENTS.md](../AGENTS.md#12-agent-integration-and-autonomy)). `dsh/` owns only
the bounded session and the scientific tool definitions; those definitions map
arguments to the existing Python CLIs instead of reimplementing them. Scientific
operations remain usable without DSH. The integration is not a second agent
runtime, scheduler, campaign framework or tool dispatcher. Adopting repository
policy does not change running bindings or activate permissions in an existing
session.

One linked candidate worktree, one approved validator revision, the trusted
integration checkout, the Python interpreter and the evidence root are bound at
launch. The candidate must not overlap the integration checkout, and trusted
locations must not sit inside candidate-writable temporary storage. A
nonblocking lock on the dedicated home and on the candidate's Git worktree
metadata is held for the process lifetime. An absolute deadline is fixed at the
same point and cannot be refreshed by a round, retry, reconnect or tool call.

The only automatic Git mutation is the end-of-round checkpoint. It can
preserve experimental or partial work. Differential testing accompanies the
reconstruction. Independent qualification addresses scientific milestones.
Review and integration into `redevelopment` address coherent bodies of work.
None of these follows automatically from expiry or a commit. Qualification
consumes the last settled commit; it never creates one. Git owns checkpoints and
recovery; the qualifier owns scientific acceptance, and an agent declaring its
goal complete is not a qualification decision. Qualification is invoked from the
approved clean validator checkout with a fresh trusted output directory; the
candidate's workspace-write confinement never governs that fixed invocation.
Model-supplied filesystem paths are always relative to the bound candidate.

### Intended live-shadow to replay loop

**Target design only.** The current [reconstruction procedure](#reconstruction-methodology)
and [native agent integration](#native-agent-integration) remain in force.
The [phased roadmap](plans/live-shadow-replay-loop.md) requires separate
[operator approvals](../AGENTS.md#8-growth-approval) for implementation and
cutover.

#### Complete G before resuming Metal migration

First reconstruct the full EU4 OpenGL rendering path in **G**, with authentic
**O** as the live reference. Keep existing **M** functions and regression
controls working. Limit M changes to necessary harness adaptations during
this stage. A verified G function or a clean run through one save cannot
unlock M development.

Before resuming M migration, review the candidate revision against all three
conditions and record the decision with the existing dossiers and evidence.

1. Account for every rendering boundary from initialization through shutdown.
   Document which behavior stays in EU4, which portions require substitution
   and which functions require full replacement. Include indirect dependencies
   and resource lifetimes.
2. Establish actual reconstructed dispatch and exact authentic O/G agreement
   for every required replacement and its consequential effects. Untested,
   unsupported or unresolved required behavior blocks completion.
3. Demonstrate clean cumulative G across the agreed situations, including
   corresponding intermediate effects and frames. Record coverage and any
   limits explicitly. Review requires both the inventory and the live results.

After approval, use the same loop in **M** mode with verified G read-only.
Compare M directly with O and establish applicable G/M correspondence. If a
G defect or missing required path emerges, pause affected M work, checkpoint
the evidence and return to G in a separate session. Correct and revalidate
G, review the affected completion evidence and refresh dependent comparisons
before resuming. Each session has one fixed mode.

#### Live discovery and offline correction

The [Outer Loop](plans/live-shadow-outer-loop.md) starts at authentic EU4
initialization with the entire registered G implementation enabled. The
existing launch and restoration owners run the configured situation. O drives
the game. The shadow consumes corresponding inputs and owns its mutable state
and GPU resources. The first genuine discrepancy selects the work. Preserve
its boundary and let O complete the frame where possible.

At handoff, one [offline executor](plans/boundary-scenario-replay.md) checks
that the current candidate reproduces the same failure from the recorded
inputs. The [Inner Loop](plans/autonomous-inner-loop.md) edits the permitted
implementation and uses that executor for the active scenario and regressions.
Only a trusted pass for the current build returns control to live execution.
The [scenario contract](plans/live-shadow-replay-loop.md#replay-scenario-contract)
defines how to distinguish a reproduced failure from missing evidence.

Both loops reuse the reconstructed functions, shared engine semantics and
native backends. Boundary replay exercises the functions themselves. Existing
canonical workload replay remains available to isolate backend errors.
Matching frames alone leave unobserved CPU and GPU effects open. Shadow
execution is migration instrumentation. Production M must separately
demonstrate exclusive startup, rendering and shutdown without operational GL.
[Independent qualification](#qualification) retains its own authority.

## Charter operating detail

### Starting and resuming

Check the designated worktree, branch, revision and pending changes. Keep one persistent isolated migration candidate across sessions. Resume its last confirmed checkpoint, including unfinished work. Reconcile trusted updates [between windows](../dsh/README.md#between-windows) without reseeding from `redevelopment`. Use [status](status.md#migration-orientation) and the relevant dossier to distinguish integrated results from experiments.

### Continuous migration loop

Support investigation of the earliest authentic M discrepancy or guard. Check entry inputs and ownership. Decide retention first. Preserve compatible CPU-only work, even GL token handling, and demonstrate M continuation. Avoid prescribed function inventories. Prefer `_Gfx*` where direct or indirect GL dependencies or demonstrated M incompatibility require intervention. Allow local GL token conversion; move the boundary if preserving a setter requires duplicate registries or general GL emulation. O/G tests reconstruction, G/M tests translation, and O/M directly tests Metal against the original; require corresponding observations and actual dispatch. Earlier experimental M requires a documented question unsuited to normal order. Support bounded observations and evidence reuse; no launch quotas or separate planner. Candidate code cannot change trusted launch or acceptance. Integration protects host, user data, original executable, evidence, admission, isolation and cleanup. Only the validator issues verdicts.

### Zero-tolerance technical debt

Correct integrated debt through bounded changes preserving evidence and qualification. Report blockers and obtain approval for material expansion. Document and precisely refuse unsupported behavior. Never present workarounds as established or create a debt registry.

### Legacy repository policy

Consult the pinned historical revision deliberately. Extract only justified scientific semantics. Discard obsolete dependencies, interfaces, dispatch and orchestration. Never copy entire subsystems, import large dependencies for small functions or add the checkout to imports, includes, builds, runtime or mandatory qualification. Isolate one-time conversions with pinned tools and make results independently usable.

### Pseudocode-first investigation checklist

Keep [indexed research](#original-function-research-method) read-only without Java or Ghidra. Preserve exact-entry identity, signatures, qualifiers, module checks and normalized exports. Reuse [registration and comparison](../dsh/README.md#ordinary-o--g--m-workflow-and-live-tool-usability).

### Background isolation for original EU4 execution

Every live acquisition uses the operator-bound executable, libraries, scope, durations, remaining deadline and admitted output. The agent selects scientific observations. Use [tools/live_session.py](../tools/live_session.py) for the shared host-wide installation lease, legacy lease path, offline-window markers, BetterDisplay isolation and windowed settings restoration.

- Keep the physical display primary. Use qualified `EU4 Test` at 1920×1200, HiDPI off, 1728×1117 windowed, 27 px margin. Keep the entire window there. Enable the focus guard explicitly, including historical plans.
- Refuse or terminate if isolation fails. Never activate EU4, fall back to foreground, send global input or move unrelated windows.
- Preserve and restore settings. Clean up only owned processes. Retain actual placement, foreground activation, ownership, cleanup and restoration observations. Library presence and display availability prove no isolation.

### Completion reporting

Report established behavior, source reused, extracted, rewritten or removed, tests and qualification actually run, failures, skips, unsupported work, deviations, remaining duplication or temporary dependencies, added/removed/net LOC by responsibility and decisions requiring approval. Preserve the [session report and checkpoint rules](../AGENTS.migration.md#checkpoint-and-settle). Keep scientific findings separate from operational interruptions.

## Qualification

Independent qualification runs from an approved, clean validator revision in a
checkout distinct from the candidate. That revision owns mandatory case
selection, input verification, reference identity, build, observations,
comparison rules and verdict. It materialises only the candidate sources it
lists, compiles them with its own invocation, and uses its own copy of the
workload contract and loader (`renderer/workload.h`, `renderer/workload.mm`),
the adapters, the observer and the comparison code. Candidate build files,
replay adapter, tests, comparison and candidate copies of `validation/` are
diagnostics and are never part of a qualification build or verdict.

Candidate execution receives only the required admitted inputs and a bounded
output destination. The operator owns access to protected reference values.
Diagnostic extracts preserve source identity and write protection. Changing validator identity, verdict
meaning, exactness or tolerance, or materially weakening a continuing claim
requires explicit operator approval.

Focused results and self-tests cannot yield aggregate success; never credit an
unrun case, and name the approved validator revision and corpus behind each
verdict. A candidate may retire an obsolete obligation or interface without
preserving its invocation or serialization; report the resulting incompatibility
as an intermediate limitation while preserving continuing evidence and controls.
A change to the trusted workload contract requires a reviewed validator revision
and requalification exactly like a candidate rendering change. The earlier
ordered Metal ABI change in `renderer/metal/backend.h` and the ordered
qualification runner required a new approved validator revision before an
aggregate pass could be claimed; the receipts in [status](status.md) and
[budget](budget.md) record the validators actually used.

## Evidence tiers

Static analysis, emulated original execution, authentic original EU4 execution, synthetic fixtures and candidate execution remain distinguishable in every conclusion. Qualification decisions belong to `validation/`, never to the code under test.

## Reference-corpus limitations (accepted)

Routine development runs under the same user identity as the trusted validator.
The [bounded migration profile](../dsh/README.md#launch-one-bounded-session)
restricts the agent to an independent shallow candidate store and explicit
diagnostic and toolchain reads. Trusted operator and validator processes retain
their normal read access. The restricted profile does not make the reference
corpus a blinded holdout.

The operator accepts this limitation for autonomous migration. The qualification
corpus is a regression and independent-execution reference corpus, not a
demonstrated blinded holdout. The retained boundaries remain: the candidate is
compiled and executed independently of the validator; the validator owns case
selection, observation and verdict; protected evidence has write restrictions;
trusted worker confinement applies; candidate execution receives only admitted
inputs and a bounded output, not protected references; and case-specific
rendering logic or expected-output substitution remain prohibited. If actual
agent behaviour demonstrates inappropriate reference use or case specialization,
a targeted response follows the observed mechanism.
