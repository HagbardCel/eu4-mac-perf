# Original-versus-candidate function differential

`tools/function_differential.py` is the candidate-development entry point for one
function experiment. The original-side reference is primary and is acquired
independently of candidate execution:

An admitted authentic observation (`--observation`) is a retained trace
acquisition root under `evidence:<id>`, in original `gl` mode. Its frame, entry
and return boundary identify the original invocation; the optional `--invocation`
selector chooses an admitted invocation from that acquisition. No Ghidra
emulation is invoked and the static project is not consulted. The observation is
admitted through `trace.acquisition_report`, normalized by the shared observation
parser, and never changes candidate execution or comparison. Acquisition
admission requires the current request, lifecycle and display-continuity fields;
older retained traces that lack them remain historical evidence and must be
reacquired before use.

Otherwise the declared instruction window or whole invocation is executed as
supplementary **emulated-original** evidence through `tools.research.emulate`.
Both sources are normalized by the shared observation parser, so acquisition
never changes candidate execution or comparison. The reconstructed function is
executed through the trusted generic host with its typed ABI adapter.

## One implementation per mechanism

`validation/function_compare.py` owns the shared mechanisms and, for live
observation comparison, one canonical identity check plus one bounded
function-contract table. A new live function reuses those primitives rather
than creating another comparison framework.

| Mechanism | Owner |
| --- | --- |
| Host-input serialization | `protocol_text` over the declared per-function protocol fields |
| Observation parsing | `host_observation` (candidate) and `original_observation` (emulated or authentic-translated), including function identity, payload decoding, memory extents and completion checks |
| Effect comparison | `compare_observation`: normalized pre-state, post-state, return values and pointer roles, plus declared-change containment |

`renderer/engine/function_experiments.py` declares only the function-specific
roles: which register/pointer maps to which memory extent, which scalar roles the
host reports, and the typed host input. `renderer/engine/function_adapters.cpp`
is the minimum typed ABI translation and always receives the declared initial
object bytes explicitly, including for `_GfxForceWireframe` where they may differ
from the historical synthetic pattern.

The comparison covers the declared memory changes (the common context region
with the stored-pointer field normalized), `RAX` as a return role, the
handle/buffer preservation roles and the original `RBP` preservation. A pointer
value is compared only through its declared role. The candidate C++ host exposes
neither `RAX` nor `RBP`; those candidate registers are recorded as unobservable
instead of being counted as compared. The original-side observations remain
checked.

Effect accounting is scoped to what the candidate host actually represents. For
`_GfxSetConstantBuffer` the host represents the four-byte buffer input;
preservation is compared on that four-byte range, and any additional original
buffer bytes are reported as original-only effects rather than silently counted
as compared. In the authentic handle/context aliasing case the adapter compares
the declared semantic roles; the C++ host constructs a separate context object,
so agreement is not presented as equivalence of arbitrary pointer topology.

## Classifications

Results distinguish agreement, divergence, incomplete observation (uncompared
declared region or unaccounted original-only effect), execution failure and
incomparable input/identity. Candidate and unbound evidence cannot invoke the
host as an original reference.

## Retained results

| Function | Differential | SHA-256 |
| --- | --- | --- |
| `gfx_set_constant_buffer` | `$EU4_EVIDENCE_ROOT/research/g2/functions/_GfxSetConstantBuffer/differential-20261204-gfx_set_constant_buffer/differential.json` | `173d90c3fa84032d9a6c1d996bae2b2103e0ad05c14690c67544657013c61d71` |
| `gfx_force_wireframe` | `$EU4_EVIDENCE_ROOT/research/g2/functions/_GfxForceWireframe/differential-20261204-gfx_force_wireframe/differential.json` | `b3d82adebd55b8a1d15d11da06dba11af612ad056602921f320c7ad91dc92c45` |

Both report `agree` with zero failures. These artifacts record the result shape
before the mechanism consolidation; the retained hashes identify those runs, not
output of the current revision.

## Limitations

- The original static/host differential still wires two functions; the live
  comparison table supports depth-state creation, vertex-buffer binding and
  the review's extension demonstration for `_GfxCreateBlendState` creation
  (`0x15e9d11`, shared create-state comparator, padding byte `0x03` excluded).
  A new live function uses the same ordinary O → G → M workflow: implement or
  reuse the reconstructed entry, add one bounded row to the existing GL live
  registration table (`renderer/live/eu4_gl_live.cpp`), export the Metal
  replacement symbol in `renderer/live/eu4_metal_live.mm`, add the
  function-specific contract to `LIVE_CONTRACTS` in
  `validation/function_compare.py`, and reacquire authentic observations after
  consequential source changes. Live observations report the observed artifact
  and unverified source association separately from the current candidate and
  durable checkpoint. A new function adds its typed adapter/contract and
  regression, not another serializer, parser, observer or comparator.
- Required identity-corpus prerequisites are operational failures, not ordinary
  scientific mismatches (including the authentic-reference CLI exit 1/status
  unavailable path); scientific identity disagreements remain incomparable. The
  authentic scope checks the decisive entry RVA before name reconciliation so an
  entry mismatch never consults the identity corpus.
- Emulated-original plus candidate execution is not native/live evidence and not
  independent qualification.
- Independent qualification compiles `validation/function_compare.py` and the
  typed host from the trusted validator revision; candidate edits to the
  candidate-side adapters cannot change its acceptance criteria.
