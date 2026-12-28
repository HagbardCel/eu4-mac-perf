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

`validation/function_compare.py` owns the shared mechanisms. The offline
differential uses one host serializer, one observation parser and one
normalized comparison. Live observation comparison uses one canonical identity
check, one `Invocation`/`RegionPair` observation view, one set of semantic
primitives and one bounded `LiveContract` registry. A new live function
declares its semantics and reuses those primitives rather than creating
another comparison framework.

### Live semantic contracts

`LIVE_CONTRACTS` is keyed by the canonical hexadecimal function-entry RVA and
each value is a small immutable `LiveContract` record:

| Field | Meaning |
| --- | --- |
| `function` | Canonical recovered function identity |
| `effects` | Existing CPU effects directly established by the contract |
| `normalize` | Function-specific semantic extraction over an `Invocation` |
| `evaluate` | Required semantic comparison, including `failed_effects` |
| `diagnose_inputs` | Optional established incoming-input diagnostics |
| `gpu_effect` | Supplemental GPU observation kind and effect name, if any |

`Invocation` owns admission checks, entry/exit register access, image base,
caller RVA, exact region extents and the common provenance metadata, so a
normalizer returns only semantic fields. `RegionPair` exposes
`entry_address`, `exit_address`, `pre`, `post`, `same_address` and
`same_bytes` independently: address identity is an admission or preservation
classification chosen by the contract, not automatically an incomplete
observation. Exit-only returned-object observations use `Invocation.region()`
directly.

Shared primitives cover typed decoding (`u32`, `u64`, `i32`, `s32`), register
and address checks, `changed_offsets`, `unexpected_changes`,
`consequential_bytes`, `project_identity_words`, `field_findings`,
`snapshot_values` (master snapshot extraction, copy correctness, outside
preservation and explicitly excluded cross-run padding), `effective_count` and
the shared shader-header layout and location arrays. Backend representation
policies remain explicit: numeric identity is compared for GL/GL pairs, omitted
across Metal where declared, compared by presence/absence where required, and
shader locations compare numeric values for GL/GL and activity across Metal.

`compare_live(entry, reference, candidate)` is the one live comparison path.
It selects the explicit entry's contract, applies the canonical identity and
offered mode-pair checks, builds the common normalized metadata, checks
provenance, executable, invocation and caller correspondence, then runs the
contract evaluator, which uses `field_findings()` for field equality where
applicable. `compare_retained()` selects
the entry, calls `compare_live()` and attaches receipt identity, effects and
input diagnostics. `effects` come only from the selected contract and only on
an exact result; `GPU_EFFECTS` is derived from the same registry, but GPU
effect evidence keeps its separate witnesses and pixel authority. Input
diagnostics are contract-declared via `diagnose_inputs` and never change the
local disposition or scientific progression rule.

To extend a live contract, use one of these ordinary patterns rather than a new
subsystem:

1. **State setter with shared snapshot semantics.** `_GfxSetDepthStencilState`
   normalizes its handle/master/state pairs with `Invocation.region_pair()`,
   calls `snapshot_values()` for the `master+0x30` `0x24`-byte snapshot and
   reports the five constructor padding bytes only as cross-run exclusions.
   Its evaluator checks preservation and copy correctness before comparing
   fields. A new setter adds a `LiveContract` record with its own `partial`
   normalizer/evaluator parameters and fixtures built from `make_live_state`.
2. **Function requiring a small semantic callback.**
   `_GfxSetRenderTarget` keeps its explicit expected-master construction in the
   normalizer (target dimensions or observed window defaults, stored target
   pointer and cleared viewport fields), then uses the shared address,
   preservation, field and result helpers. `_GfxClearTexture` similarly keeps
   its conditional flag transformation and uses `project_identity_words()` for
   the cross-Metal presence policy. These are function-specific callbacks, not
   configuration languages or generic memory patchers.

Tests use the shared builders in `tests/test_trace.py`: `memory_region`,
`patch_memory` and `make_live_state` own the common request/observation/record
envelope, image base, return address, tier, executable fingerprint and copies
of supplied state while still permitting deliberately inconsistent provenance.
Function fixtures retain only addresses, registers, memory contents, ABI
offsets and behavioral cases. The central registry test checks the 25-entry
inventory, exact effects, the three supplemental GPU associations and positive
O/G, G/M and O/M directions; common admission and identity controls are
parameterized centrally, while distinct semantic mutations remain per family.

| Mechanism | Owner |
| --- | --- |
| Host-input serialization | `protocol_text` over the declared per-function protocol fields |
| Offline observation parsing | `host_observation` (candidate) and `original_observation` (emulated or authentic-translated), including function identity, payload decoding, memory extents and completion checks |
| Offline effect comparison | `compare_observation`: normalized pre-state, post-state, return values and pointer roles, plus declared-change containment |
| Live observation access and semantic comparison | `Invocation`, `RegionPair`, shared primitives, `LiveContract`, `compare_live` and `compare_retained` |
| Rendering and pixel comparison | `tools/compare.py`; GPU-effect witnesses remain separate from CPU contracts |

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
  comparison table centralizes all 25 migrated contracts (including depth and
  blend creation, the shared snapshot setters, draw operations, resource,
  texture and shader lifecycle, and scene boundaries). A new live function uses
  the same ordinary O → G → M workflow: implement or reuse the reconstructed
  entry, add one bounded row to the existing GL live registration table
  (`renderer/live/eu4_gl_live.cpp`), export the Metal replacement symbol in
  `renderer/live/eu4_metal_live.mm`, add one `LiveContract` record to
  `LIVE_CONTRACTS` in `validation/function_compare.py` using the shared
  primitives, add independently authored positive/material-negative fixtures
  through the shared test helpers, and reacquire authentic observations after
  consequential source changes. Live observations report the observed artifact
  and unverified source association separately from the current candidate and
  durable checkpoint. A new function adds its typed ABI contract and
  regression data, not another serializer, parser, observer, comparator or
  fixture framework.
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
