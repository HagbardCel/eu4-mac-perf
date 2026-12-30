# Live shadow replay for reconstructed OpenGL

## Objective and proposed scope

Drive reconstructed GL from the same authentic EU4 function invocations used
to observe original GL. Compare all admitted engine state and rendering
effects. Stop admission at the first established mismatch and retain the
ordered prefix through that boundary for offline reproduction. The next
authentic slice is a gameplay vertex-buffer update, an indexed draw and a later
consumer. Expand from the observed call path through the agreed G lifecycle
before beginning more Metal migration. Existing Metal work serves as the prior
baseline.

The current vertex-buffer, indexed-draw and presentation witnesses live in
different acquisitions. Independent Venice launches can render different
inputs. A single source execution and a persistent G state address both
limitations. A capture of GL commands alone exercises the graphics backend.
The function-entry witness also exercises the recovered engine behavior.

## Owners and reuse

| Responsibility | Existing owner and proposed extension |
| --- | --- |
| Original call order, entry and return | Extend the bounded native trace with typed call witnesses, thread and graphics owner, stable region identities, and paired effect observations. Reuse LLDB and existing call-site and return validation. |
| Original GL state, resources and presentation | Reuse the GL observer and capture admission, including share-group and resource generation evidence. Bind selected observations to the same authentic invocation. |
| Shadow execution | Extend the existing native function-host and OpenGL adapter seam. Reuse the reconstructed functions and the typed workload for GPU state. Maintain a persistent shadow memory view and independent GL context across the admitted calls. |
| Comparison | Extend the existing live contract and pixel witnesses. Compare complete declared engine regions after resolving typed identities, and exact observed backend state and resource bytes. |
| Case retention and offline replay | Extend existing evidence admission and replay. Retain the source inputs, initial state and ordered prefix separately from the expected observations and failure report. |
| Launch and settlement | Use the existing original-process and live-session owners. Keep host isolation, process cleanup and evidence retention under their established controls. |

Use the existing instrumentation and native test hosts. Separate original
and reconstructed launches cannot supply the shared inputs. Replaying only
the lower-level workload cannot validate reconstructed function semantics.
A second scheduler, generic binary checkpointing, and a per-backend
comparison framework would add more machinery than the first slice needs.
The shadow worker is diagnostic typed replay. The live G replacement still
uses the original engine's active context when running inside EU4.

## Behavior and verification

1. Establish independently comparable initial state. Observe the actual
   update payload and ABI inputs. Keep resource and pointer relocation
   information explicit. Compare defined bytes across all declared engine
   regions, including unchanged bytes. Missing relevant state makes the
   observation incomparable.
2. Execute the reconstructed call against persistent G state. A subsequent
   G call consumes earlier G output. Include return values and allocations
   where applicable. Track graphics owners across presentation boundaries.
   Refuse an observed context or thread change whose ordering is unproven.
3. Check GPU resource bytes and applicable GL state at the scope's effect
   boundaries. Pair drawable observations on the same source presentation.
   Keep backend-private state outside the common interface. A future Metal
   adapter can supply comparable engine and logical resource effects.
4. Acknowledge one matched top-level call before admitting the next in the
   initial live mode. On mismatch, preserve the first failing observation and
   settle through the existing launch owner. Missing evidence, unsupported
   scope and operational failure have separate dispositions.
5. Replay the case offline through the same G entry and observation paths.
   Verify stable reproduction of an engine-byte mutation, an omitted upload
   and a changed draw argument. Check normal sequential execution, retained
   resource continuity, missing observations, and settlement at the first
   mismatching boundary. Build both Release architectures and run the
   focused native host, trace, capture and replay regressions. Use a
   separately admitted original EU4 session for the Venice pilot.

## Source budget and approval

The census at `f8a2dc54` is 88,456 maintained lines, comprising 74,174 harness
and 14,282 migration lines. The approved ceiling is 74,176 harness lines.
The proposed first slice estimates up to 1,850 enabling and 750 test lines,
with zero expected migration growth, removals or temporary overlap. The
proposed ceiling is 76,774 harness lines. Record actuals before review.
The existing independent qualifier and its corpus retain distinct owners and
acceptance authority. The implementation and evidence remain subject to the
normal review and live-admission requirements.

## Native pilot and protocol

The pilot runs an independent native GL control and a persistent G worker on
separate legacy GL contexts. G executes the existing reconstructed vertex
update and indexed draw entries. A canonical single-draw workload supplies
the initial GL state, index and vertex bytes, shader, and offscreen target.
Subsequent G draws use the buffer G produced. The fixture carries it across
two presentation markers. The admitted domain is one populated vertex slot
with one floating-point attribute, one unsigned-short index buffer, a
textureless shader without uniforms, and one single-sample color target
without depth or stencil.

The compared engine regions are the declared master, shader, buffer header
and attribute record. The worker compares every byte in those regions after
relocating the declared identities. It also observes the vertex and index
stores, color attachment, native bindings, attribute state, buffer usage,
and shared raster witness. A presentation marker reads the held target in
this domain. Actual drawable presentation, the full engine allocation graph,
and broader GPU state require the authentic producer and extended admission.
The native control has diagnostic scope.

A live producer uses a duplex socket inherited by
`python3.14 -m validation.function_shadow compare --seed SEED --out OUTPUT --source-fd FD`.
Send one JSON line per boundary with `input`, `before`, `after` and
`boundary`. An input has `sequence` and `call`. The first call is `begin`
and supplies the normalized engine regions. The remaining call inputs are
`_GfxUpdateVertexBuffer` with `count`, `offset`, `mode` and base64 `data`;
`_GfxDrawIndexed` with `count` and `base_vertex`; and `_GfxPresent`.
Each boundary identifies the original thread, logical graphics owner and
presentation ordinal. Present advances the ordinal by one. The first
`before` is null. Later `before` observations must establish continuous
input state. Each observation contains the `engine`, `state` and
`resources` witnesses returned by the native adapter.

The producer waits for `{"status":"continue","sequence":N}` before issuing the
next call. A stop receipt follows case retention on a mismatch. A closed
channel or deadline also ends producer admission. The producer's launch
owner settles the source process. Leave out `--source-fd` to compare a retained
NDJSON stream supplied on standard input.

Reproduce a retained mismatch using the recorded worker binary with
`python3.14 -m validation.function_shadow replay --case OUTPUT/case.json`.
The verifier requires the worker digest and seed closure from the case, and
re-executes only the retained calls through the mismatch. Expected source
state stays in the supervisor process. The worker receives the initial seed
and individual call inputs.

## Authentic vertex-buffer acquisition

`python3.14 -m validation.function_shadow acquire-upload --operator OPERATOR.json
--presentation 3001 --out OUTPUT` uses the existing display lease, bound
capture library and launch/restore owner. The operator binding names the
pinned save, `--continuelastsave` argument, executable, capture library,
window probe, display libraries and wall-clock deadline. The original
observer verifies its image and an exact entry prologue, then uses the
same current-context Cocoa swap count as the original frame acquisition.
It retains the authentic pre-swap image, records the engine presentation
count separately, and admits the first supported `_GfxUpdateVertexBuffer`
on that context and main thread. In upload shadow mode other draw calls
forward before the capture observer walks their stacks.

The original call runs once. Its engine inputs and buffer contents seed the
independent G context. Each side observes the handle association, declared
master, vertex header, shader header and attribute array, array-buffer
binding, applicable attribute enables, buffer usage, and the complete named
vertex store before and after the same call. The comparison normalizes a
small set of typed relationships and preserves other declared bytes.
Launch receipts bind the source rows, selected frame, executable, observer,
and pinned save to the diagnostic. This scope covers one upload, with wider
allocation closure, rendering effects and cumulative near-frame correctness
still open.

`--perturb-upload` flips one byte of the payload supplied to G. The original
receives the original payload. A sealed case records the control and repeats
it offline through the same G entry and observation path. The shared input
and engine witnesses remain applicable to a later Metal adapter. GL names,
bindings and attribute enables are observations specific to the G comparison
contract.

### Upload-to-draw extension

Pass `--consumer` to `acquire-upload` to follow the observed upload to the
first draw that reads it within the selected presentation interval. The
observer uses the same native allocation and checks its post-upload bytes
against the draw's enabled attribute source or index binding. It refuses a
tracked write, reallocation or delete between the upload and consumer.
The canonical operation carries the draw's other resources and state. G
borrows the actual buffer created and populated by its upload entry.
The workload defines the ordered initialization and contents of the
multisample target. For a drawable G uses an offscreen attachment with
the recorded extent and sample count.

The original waits after the draw while the native worker runs the prefix
and reads resolved color before and after the consumer. The comparison
checks each observation byte for byte, reports the earliest differing
boundary, and separately counts discrepancies within the pixels changed
by either draw. The process owner settles a parked original after the
supervisor retains the case and sends stop. The case retains the source
rows, workload and blobs, the two original readbacks, and the G
observation digests. The sibling `draw-observed/` directory holds G's
readbacks for inspection. Cold replay uses the same G worker with a new
context. Use `--skip-draw` with `--consumer` for the omission control.

The verified 80-byte Venice upload leads to `glDrawArrays`. The draw contract
uses the native buffer dependency and the canonical draw description, covering
both indexed and array draws. A frame capture alone loses the live G buffer.
A second debugger or standalone render runner would duplicate existing process
and replay ownership. The extension reuses the GL backend and the existing
dependencies. The pre-change estimate was +1,400–2,150 harness LOC including
tests. The [source census](../budget.md#native-gl-shadow-replay-pilot-2026-12-30-approved)
records the measured change, and the
[Venice evidence](../knowledge/gfx/buffers/_GfxUpdateVertexBuffer.md#same-run-upload-consumer-and-target-in-venice)
records the unmodified and skipped-draw acquisitions.
