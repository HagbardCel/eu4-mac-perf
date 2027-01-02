# Shader inputs for the first live Metal checkpoint

The retained offscreen producer is the initial shader-dependent checkpoint
candidate for E.3b. It is the `glDrawArrays(5, 0, 4)` draw from caller
`0xed7ba9` to native texture 447. The isolated draw is documented in the
[first-draw ABI](../gfx/e0a-draw-abi.md). The continuous confirmation
starts with the same producer, then clears and draws into texture 443 using
texture 447 as input. These observations establish an offline artifact scope.
The actual first reachable shader-dependent operation after live takeover is
still unobserved.

## Retained source and interface inventory

The baseline is `9aa31e18`. The modern capture verifies original executable
SHA-256 `b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d`.
Workload paths below are relative to `$EU4_EVIDENCE_ROOT`.

| Evidence | Workload SHA-256 | Programs and draws run through the translator |
| --- | --- | --- |
| `original/rendering/offscreen-isolated-capture` | `4ca5a49d72b5ad17935e96d06c4eab6465bfdf4a818e844127e209106fbe2b7d` | 1 program, 1 draw translated |
| `research/continuous-frame-runs-7k8xaw0f/offscreen-confirmation` | `dd32d30b2173b4686edc94ea9dd59d095d361a401b16cd09e7ee4e367b007189` | 2 programs, 2 draws translated |
| `research/g2/menu-frame/input` | `95710e4aeda7e9d0a67c9e1627e58f484954f7109d4e545f138e36865a273e1e` | 15 programs and 310 draws translated. 2 programs and 7 draws refused. |

Inspect `research/g2/menu-frame/input` under the evidence root with the
[workload inspection](../../../dsh/README.md#scientific-tools). The old five-program
`translation-inventory.json` in that collection predates the current
translator and is retained for provenance. In the current translator
`prog-43` succeeds because the reachable uniform accesses fit within the
captured six-element prefix. The authentic menu-frame inventory test
guards this coverage and both refusals.

Across these inputs there are 20 workload-local program entries and 17
distinct original-stage digest pairs. The isolated program repeats
`prog-352`, and the two confirmation programs repeat `prog-352` and
`prog-349` in the historical menu input. Each digest pair has one observed
orientation vector and consistent canonical attribute, sampler and ordinary
uniform metadata across its retained uses. Fifteen distinct digest-pair variants translated. The retained inputs
carry no stable cross-capture engine pointer or link generation, so they
cannot establish a count of actual engine shader lifetimes.

| Menu program IDs | Target-backed sampler units (`flip_v`) | Result |
| --- | --- | --- |
| 310, 340, 352, 22, 7, 103, 43 | none | translated |
| 367, 370, 349 | 0 | translated |
| 301 | 12 | translated |
| 331 | 9 | translated |
| 316, 343 | 5 and 10 | translated |
| 358 | 1 | translated |
| 262, 346 | none | refused. `UNIFORM0` declares 23 vec4 elements and the 19-element payload lacks proof that executable accesses stay within the prefix. |

All 20 entries supplied enough captured metadata for the translator's
interface check. The seven refusals came from executable array reachability.
The separate 618-event two-frame diagnostic interval has no admitted
executable workload or complete per-draw shader inventory. The count above
also excludes any unobserved startup shader lifetimes.

## Source ownership and artifact lookup

The observer in `tools/capture/gl_observation.c` reads each stage with
`glGetShaderSource` and retains the returned bytes excluding the trailing
NUL. `tools/evidence.py:workload_resource` verified byte lengths and SHA-256
against the resource declarations before translation. The modern observation
ties these digests and the uniform locations to each submitted GL program.
Its `observation.json` digest is
`1f901a3050269c526cea0a12486953fcb7ba29450d27aba4a4627a5123c8221b`.

Both original `_GfxAddVertexShader` (`0x15eafae`) and
`_GfxAddPixelShader` (`0x15eb425`) take the shader pointer in `rsi`
and a source pointer in `rdx`. Their source calls at `0x15eb015` and
`0x15eb48c` pass one string with a null lengths pointer. The live seam
owns the final source bytes at this boundary. The build-and-add wrappers
forward the result after releasing any temporary source storage
(`0x15eb3e0`, `0x15eb83f`). The original add functions return 1 in
`al` after compilation and 0 on failure (`0x15eb057`, `0x15eb1be`,
`0x15eb4ce`, `0x15eb757`). `CreateEffectFromFileNew` tests the wrapper
results in `al` at `0x1511eba` and `0x1511f1d`.

Stage-add admission checks the registered shader and readable source
extent, copies the bounded NUL-terminated source, and hashes exactly the
owned bytes excluding the NUL. Publish readiness only for an admitted stage
digest. Link requires both ready stages and a unique verified interface.
Publish the linked registration only after canonical program and artifact
admission.

Internal helpers return `Eu4Status` and a diagnostic reason. Engine-facing
stage-add and link wrappers return `al=1` only after admission succeeds.
Unknown source, ambiguous interface, unsupported lifecycle, allocation or
terminal failure passes the actual status and reason to the existing bounded
live fail-stop, before returning to engine code or dispatching GL. Repeated
stage adds, replacements, relinks and destruction stop before mutation.
The original `al=0` recovery path can be used only after its behavior is
established and admitted separately.

| Confirmation entry | Original stage bytes and SHA-256 | Existing artifact under `prepared_program_dir` |
| --- | --- | --- |
| `program-0`, index 0, `submissions[0].interface`, GL 352, unit 0 uploaded | Vertex 18,623 bytes `daa5cc914bf99d3d648b406df66944008f094d039f29352302344a871f95e7c2` and fragment 18,226 bytes `4b21816285bcd71041a2c52b8e9b2cc86db71947e6201d455a54b38863c6d4eb` | `program-0/program.json`, SHA-256 `749cf09877faf3932cd6324add1bab1884956f01801cb035e6680778665c631a` |
| `program-1`, index 1, `submissions[2].interface`, GL 349, unit 0 target-backed | Vertex 20,130 bytes `50eeb829570a0562ae64aed98479e9125bcbb58c10c28c7f5fc5916bd9d539fc` and fragment 19,128 bytes `28961ed049562b4726a2b5f46a17e328d32cc0f243e33edf11ec6b8229742c8f` | `program-1/program.json`, SHA-256 `bc860d749d7df7304d4b029e1718b3c7876f61c463e5c9600503fe6f3cdfd21c` |

Both rows use the confirmation workload and observation digests above.
Join by the observed submission's workload-local program identity and
operation range (producer `[0,1)`, consumer `[2,3)`). The workload
program-table position selects the artifact in the existing version-1
root index (SHA-256
`15e0e0745b7b37928bb40dc84d91847a3c901115ce86727892f28a082a8547f7`).
Verify both original stage digests across the workload's byte records,
the submission interface and the version-2 artifact. The hashed
artifacts also bind their recorded translation options and toolchain.
Both record glslang 16.7.0 (binary SHA-256
`dad48eafa1d4f62334a7c6e7a1aabad00a65dbd3d207ca177b98173299bb2173`)
and SPIRV-Cross (binary SHA-256
`d9dc197f061b42a575d589fefc9dc236cad78bb0a0db307f007fe4389050a4f4`),
generated by `tools/shader_translate.py` at `9aa31e18`.

For an E.3b run that needs a shader-dependent path, offline preparation
verifies the original workload and
observation, joins the selected program, draw and submission records
with the artifact, and supplies those existing records and confined
artifacts without reference images or expected outputs. Bind the actual
prepared input and referenced artifacts by digest to the existing live
configuration and run provenance. The E.3a/E.3b protocol gate settles
the configuration fields. The adapter verifies the binding and owns the
associations before admitting the first shader-dependent path. E.3a and any
earlier shader-independent checkpoint need no prepared shader input,
shader artifact loading or shader registry. Choose the loading point
from the admitted path. The original interface
supplies locations, types, extents and sampler units. The artifact supplies
the executable layout, sampler stages and orientation, and stage paths and
digests. At link, look up a unique association by the owned stage digests
and checked engine attribute-link inputs. Numeric GL program names and
workload indices are provenance and offline lookup keys only.

Both programs have active `in_POSITION` at location 0 (the retained
attribute binding supplies four shorts, the artifact consumes two
components), `tex0` at GL location and unit 0, and a single ordinary
vertex-stage `UNIFORM1[0]` vec4 array of extent 9 (GL locations 1–9).
The Metal artifact uses ordinary-uniform binding 30 and 144 payload bytes.
It has no native constant block. This gives
`load_program_document(..., uniform_bound = 1, ...)` for each of the two
admitted programs. This is a per-interface ordinary member count. Exact
array extent and payload validation still apply. The corrected loading-screen
path applies the same rule per prepared entry; it does not assume that six
engine ordinary slots imply six ordinary members. Engine CB slot count
and native constant blocks are separate quantities. Derive the bound
for any newly admitted program from its demonstrated interface and
reuse the existing loader validation.

The producer and consumer use different digest pairs. One variant per
admitted shader pointer and link generation suffices for this scope.
During draw preflight, resolve that identity, obtain the actual textures
bound to its active sampler units, and derive the orientation vector
from their canonical resource origins. Compare it with the admitted
artifact. An incompatible orientation returns `EU4_UNSUPPORTED` before
encoding, committing effective uniforms or changing engine state.

## Original link postconditions

`_GfxLinkShader` (`0x15eb884`) moves the object from `rsi` to `rdi`
and tail-jumps to `SShaderOpenGL::LinkProgram`. The original checks the
stage names at `+0x04` and `+0x08`, uses the program name at `+0`,
and reads attribute records through `+0x10` and count `+0x18`
(`0x15eb8e9`–`0x15eb93f`, stride `0x28`). Those are link inputs.
Missing stages or GL link failure return false. Success calls
`SetUniformLocations` at `0x15eb971` before setting `al=1`.
`CreateEffectFromFileNew` tests `al` immediately after its call at
`0x1511f71`.

| Link-time write in the `0x78`-byte object | Subsequent original reader |
| --- | --- |
| Six signed ordinary locations at `+0x1c` through `+0x30`. The lookup loop begins at `0x15eda32`. | `_GfxDraw` and `_GfxDrawIndexed` read them at `0x15ea7e5` and `0x15eaad3` respectively. A negative location skips the upload. |
| Sixteen signed `tex0`–`tex15` locations at `+0x34` through `+0x70`, store at `0x15eda79`. | `SShaderOpenGL::SetAll` reads these at `0x15ebc71` and assigns the matching units. |
| Signed location of `vertextex0` at `+0x74`, store at `0x15edaac`. | `SetAll` reads it at `0x15ebc86` and assigns unit 15. |

### Live shader header and retained readers

The [shader object layout](../gfx/types.md#other-objects) remains the layout
authority. The engine seam reserves one unlinked adapter record, obtains
the `0x78`-byte header with the same scalar engine allocator as
[`_GfxCreateShader`](../gfx/shaders/_GfxCreateShader.md), and initializes
the fields used by admitted readers and the retained layout writer. Publish
the registration before returning the header pointer in `rax`, which
the caller stores at `0x1511e8d`. The header owns its layout array.
The retained [layout writer](../gfx/buffers/_GfxAddVertexLayout.md) uses
`operator new[]` and stores the array at `+0x10`. Admit the original
writer only once per unlinked header, before it can overwrite an owned
array. The retained
disassembly binds the release at `0x15ebb91` to `operator delete[]`
and [shader destruction](../gfx/shaders/_GfxDestroyShader.md) at
`0x15ebb38` to scalar `operator delete`. The engine seam uses these
matching releases directly at a verified safe teardown boundary, array
before header. The original GL-dependent `UnloadAll` stays guarded.

Partial create rolls back unpublished allocations and the reservation.
Failed link releases uncommitted temporaries and leaves any published
header and its layout intact up to fail-stop. The live adapter owns stage
bytes, linked metadata and registration. The canonical program and native
resources follow existing workload and backend lifetimes. Teardown must
end engine and backend use before releasing their inputs. E.3b verifies that
boundary and records explicit in-process releases separately from memory
reclaimed at process exit. If no safe in-process boundary is established,
the bounded process stops with those engine allocations still owned by it.

| Fields | E.3b disposition |
| --- | --- |
| `+0x00` GL program and `+0x04/+0x08` GL stages | Replace with admitted program identity and owned stage readiness for replacement readers. Guard original GL consumers before access. If a reader of those names remains reachable, its admission is unresolved and the path stops. |
| `+0x10/+0x18` attribute pointer and count | Preserve engine ownership and the verified record extent for the retained layout writer and checked typed inputs. `CreateEffectFromFileNew` calls `_GfxAddVertexLayout` at `0x1511f65` before link. The exact observed layout-to-link correspondence must pass the E.3b gate. |
| `+0x1c–+0x30` ordinary uniform locations | Use admitted activity, slot and exact extent for replacement draw readers. For this pair slot 1 is active. Preserve the effective value and commit semantics in the first-draw contract. |
| `+0x34–+0x70` fragment locations and `+0x74` vertex location | Use canonical sampler metadata. Replace or guard `SetAll` and other GL consumers. Preserve the original unit-15 rule for any later admitted `vertextex0` interface. This pair uses `tex0` at unit 0. |

The [E.0a draw seam](../gfx/e0a-draw-abi.md#e1-host-interface-and-acceptance)
continues to qualify engine-owned original-layout interpretation, including
the readable shader range, both stage fields, all six signed locations,
the sole active slot's metadata, shader/program identity and dirty/clean
retained values. E.3b may separate original-layout decoding from typed live
registration once E.1 exists. Preserve the candidate checks and their
discriminating controls in the qualified path. Trusted fixtures supply
raw inputs. Both paths converge before effective-uniform selection,
canonical draw construction and post-encoding state commit.

## Loading-screen startup effect (E.3b acceptance)

The first authentic live frontier after exclusive-Metal takeover is
`CEU3Graphics::LoadLoadingScreens` -> `CreateEffectFromFileNew`. The reached
startup sequence creates seven stage pairs (five unique digest pairs) before the
first `_GfxClear`:

| Stage pair | Vertex SHA-256 | Fragment SHA-256 |
| --- | --- | --- |
| 0, 1 | `6fd4571850c84f4f2bca5b5a4e59d08937a4921c7f6e51a3a9544ae99257d5c7` | `8ce8faade4834e09f9536c98d41d09bf9c2a5836ad1b68c8bfec104ef5005376` |
| 2, 3 | `8434bf50354d0937dcc51ca19e464fd56be7007e714592a0fb7b2058704ff24b` | `a343df2219486fc9eb215ca63b6a9b343aed29e0c463df2c36bc68ca80588ba5` |
| 4 | `4b61a48934c80c5252ee8facf3b6b86e5f5cc548b0b6c575bade7bc929eeb82b` | `21b15ee195c1b7cb4b3bef6cf7fb6bddaa2c3337bfa87e4c07dcbad11f8a037c` |
| 5 | `4b61a48934c80c5252ee8facf3b6b86e5f5cc548b0b6c575bade7bc929eeb82b` | `654a1a1455df84b9f3d1d9f920e98384dfa6edc202ce8e43813ced1220299687` |
| 6 | `4b61a48934c80c5252ee8facf3b6b86e5f5cc548b0b6c575bade7bc929eeb82b` | `800ac9e9f675b6c31285d74270e9a58abb1b7b31c29891f0fcf5483515e8226f` |

The observation is retained at
`$EU4_EVIDENCE_ROOT/research/dsh-metal-28jo5l6w/metal-live` (report SHA-256
`05779f44b9fa69843a49e6247bde13513b799efd2f57e544d1c8f3292d20f361`), with
the exact sources and engine attribute-link records under `shader-0` through
`shader-6`.

The historical observation produced a v1 prepared index
(`.../prepared-programs/index.json`, SHA-256
`259a6e62ece71e15a0acd6b6c4d95fd12c166019f57a625e3bf151560eb7df14`). That
index remains scoped to the historical run. The consolidated implementation
retires the maintained observation/preparation/verification pipeline: there is
no maintained shader observation writer or `prepare_shaders` builder. A minimal
`tools.capture._verify_association_closure` verifies the prepared executable
closure. The historical observation was reused through a retained research
script to build the prepared association; run `dsh-metal-jf2potu8` matched its
stage and engine-interface identities and accepted `_GfxClear`. The research
receipt (`e3b-consolidated-association/research-receipt.json`, SHA-256
`5507e17a…`) records the joins; local verification of the receipt, builder,
historical links, stage/MSL digests, canonical interface and association
passed 48 checks (`research-receipt-verification.json`, SHA-256
`4f07b784…`). A fresh observation was not required for this loading-screen
clear; the final V01–V06 artifact `31fbbc9b` confirmed the same association and
clear in run `dsh-metal-08_85t3f`. Shader translation semantics and draw
execution remain unqualified.

The runtime consumes only a digest-bound prepared association: the exact
program document, stage identities, the checked engine-interface identity and
a storage bound. The document is read through `eu4_io_read_file`; the adapter
owns the stage copies; link admits one exact stage/interface pair through the
existing Metal program path. Numeric GL program names are never read. The
storage bound is not a claim about the original uniform interface; original
interface properties remain unqualified for this clear-only scope.

The retained engine link name is a format/convention string, not the translated
source name: `in_TEXCOORD%d` and `in_COLOR` appear in the engine record while
the source declares `in_TEXCOORD0` and `in_PDX_COLOR`. The record does not carry
the format argument, and several locations legitimately share the format
string. The canonical engine interface therefore preserves the raw name, and
live matching uses the established location/components ABI. Exact source-name
equality and `%d`-by-shared-index expansion would reject the authentic
loading-screen interface; the native fixture and the authentic
`dsh-metal-ok2jck14` run exercise this difference.

The first effect declares `in_POSITION` (location 0, three supplied
components), `in_TEXCOORD0` (location 1, two), `in_PDX_COLOR` (location 2,
four, unsigned-byte normalized), one vertex-stage `UNIFORM0[4]` ordinary
uniform and one fragment-stage `tex0` sampler at unit 0. `BuildGLSL` reads
`glGetString(GL_VENDOR)` to choose `GL_ARB_shader_texture_lod` versus
`NO_SHADER_TEXTURE_LOD`; the retained context reports `Apple`, and the init
capability byte selects the extension. The shim supplies only that established
vendor value and traps every other GL string query.

Startup textures use format `9` (`GL_RGB`/`GL_BGR`) and format `11`
(`GL_RGBA8`/`GL_BGRA`), both expanded to BGRA8. The `1024x1024` texture has
an 11-level chain; the incremental backend admits single-level 2-D storage, so
the retained runtime projects it to its base level and keeps an explicit
incomplete-storage status; the sampleable lookup refuses it. No operation
sampled that resource before the historical clear.

The historical accepted checkpoint at `_GfxClear` is an **integration checkpoint**: the
default back buffer is undefined before the clear, no draw was reached, and the
shader/texture admissions are not causally qualified. Exact draw semantics,
sampler orientation, mip-chain sampling and causal omission remain open.

## Limits of prepared linkage at `e251536e`

The [live link wrapper](../../../renderer/live/eu4_metal_live.mm) matches
stage identities and decoded layout against a prepared association. It
initializes location fields to −1 and marks selected uniforms and fragment
samplers with zero. Those markers establish no original numeric locations.
Whether a different representation is equivalent depends on the
[engine readers](#original-link-postconditions), including the unit-15 rule
for `vertextex0`, absent locations and observable link failures.

[Sampling translation](../../../tools/shader_translate.py) propagates
orientation through helper parameters. [Metal admission](../../../renderer/metal/backend.mm)
checks a fixed `flip_v` per program and sampled unit against texture ownership.
The [retained inventory](#retained-source-and-interface-inventory) supplies
one orientation vector per observed pair. It leaves switching one linked
program between uploaded and target-backed resources untested. A runtime
mask would change both translation and admission. Its correctness depends
on the sampled resource and preservation of each draw's bindings.

## Consolidated runtime association and research procedure

The runtime does not know how a shader was discovered. It consumes one
digest-bound association produced by the research workflow:

```json
{
  "format_version": 1,
  "synthetic": false,
  "observation": {"directory": "<retained observation>",
                  "report_sha256": "<observation report>"},
  "programs": [{
    "program": 0,
    "artifact": "program-0/program.json",
    "document_sha256": "<exact program document>",
    "vertex_sha256": "<original vertex source>",
    "fragment_sha256": "<original fragment source>",
    "engine_attributes_sha256": "<canonical engine interface>",
    "storage_uniform_bound": 1
  }]
}
```

The association `artifact` names the **individual version-2 program document**
(`program-0/program.json`) consumed by `eu4_metal_load_program_document()`. The
translator root index is a separate version-1 ordered collection
(`program.json`); it is offline preparation metadata and is not consumed by the
runtime. The runtime does not accept a root index as a program document. The
canonical engine-interface encoding, sorted by location, is
`name|index|location|components|gl_type|element_offset|slot|divisor|normalized`
followed by a newline, with `divisor` and `normalized` as `0` or `1`. The
runtime verifies each document with `eu4_io_read_file`, loads the exact bytes
through the shared parser, matches the reached stage/interface pair, and admits
the canonical Metal program. It ignores the observation history; `synthetic`
associations are refused live. `storage_uniform_bound` is a storage admission
bound, not a claim about the original uniform interface.

### Research work order: loading-screen shader association

| Step | Input | Tool/owner | Output | Verification / stop |
| --- | --- | --- | --- | --- |
| 1 | Authorized live startup | Temporary agent-generated Add/Link instrumentation (retained with the research evidence) | Exact vertex/fragment bytes, layout records, reached identities | Stop at first unsupported boundary; retain request/library identities |
| 2 | Retained stage + interface bytes | Existing `tools.shader_translate.translate_program` API or translator CLI | Individual version-2 `program-N/program.json` and MSL files | Translator refusal is terminal; no retry policy in maintained source |
| 3 | Program document, observation report | Retained research script (`build_association.py`, SHA-256 `ba2bbdd5…`) | `association.json` (schema above) | Source names retained in the document; engine raw names/ location-components ABI; `synthetic: false` |
| 4 | Prepared root | `python3.14 -m tools.capture prepare --metal --checkpoint clear --prepared-programs <root> --out <request>` | Bound checkpoint request | Association closure verifier runs; missing/changed document, MSL or report refuses |
| 5 | Authorized bounded session | `python3.14 -m tools.capture acquire <request> '<operator-binding>'`, then `verify --current` | Authentic checkpoint receipt | Only operator-authorized; cold closure required |

The native prepared-admission controls construct the same association shape with
a synthetic program document and exercise **structural admission** (positive
admission, wrong document/stage/interface, duplicate and synthetic refusal).
They do not compile a Metal pipeline or execute a draw. The historical evidence
is never rewritten; its use is recorded in the research receipt and the
authentic `dsh-metal-jf2potu8` confirmation.

## Verification and remaining boundary

The existing translator schema and tools were reused. The probe ran each
program individually through `_program_interface` and `translate_program`
using glslang 16.7.0 and SPIRV-Cross. The confirmation pair also passed
the normal translator CLI and the native offline Metal loader. Both arm64
and x86-64 Metal replay compiled and executed the two artifacts, with
zero pixel differences at the retained observation (operation 2, target 1,
482,112 pixels after interpreting the declared row origins). The prior
operations lack selected comparison images in that manifest.

| File relative to `$EU4_EVIDENCE_ROOT` | Identity |
| --- | --- |
| `research/continuous-frame-runs-7k8xaw0f/offscreen-confirmation/observation.json` | Modern submission witness, digest above |
| `research/live-metal-feasibility.hGpWSu/shader/confirmation-cli/program.json` | Prepared root index, digest above |
| `research/continuous-frame-runs-7k8xaw0f/offscreen-confirmation/observed-2-post.bgra` | Reference payload SHA-256 `840fdc490be591911b9c90bac04992207c91b16a78ee4d00de18b0136278eb06` |
| `research/live-metal-feasibility.hGpWSu/shader/comparison-arm64.json` and `research/live-metal-feasibility.hGpWSu/shader/comparison-x86_64.json` | Separate development comparison reports with byte-identical contents, SHA-256 `f4f90f44dfed58485596c85484832766cd716225ec06ec22064fc01901852377`. The same directory retains execution receipts as `observed-metal-arm64/execution.json` and `observed-metal-x86_64/execution.json`. |

| Evidence scope | Translation | Structural admission | Native Metal execution | Independently qualified |
| --- | --- | --- | --- | --- |
| 15 supported source pairs | Yes | Not established for all | Not established for all | Not established by this study |
| Programs 262 and 346 | Refused | No new evidence | No new evidence | No new evidence |
| Confirmation producer and consumer | Yes | Yes, existing loader | Both arm64 and Rosetta x86-64, exact at the selected final observation | Not established for this interval |

Live link matching and startup reachability remain open.

The full inventory, tool and artifact identities, and native comparisons
are retained under
`$EU4_EVIDENCE_ROOT/research/live-metal-feasibility.hGpWSu/shader/`.
`review/observed-programs.tsv` (SHA-256
`f18da9847d087962649db24f534cd425375ab51ab8a76a9b27f93e94fbf3e5fc`)
maps each of the 20 workload-local entries to the workload path and digest,
program ID, stage pair, canonical observed attribute/sampler/uniform metadata,
orientation vector and original translation outcome. The mapping reuses
the existing workload and interface readers with the retained results.
Only the modern confirmation's submission witness supplies the original
locations cited for this pair. The original inventory text digest is
`6bec163b1690273455a3c56b42490ebf7b989b6fcbc8389afb7153d133ad82a5`.
If E.3 bring-up reaches an earlier shader-dependent call outside this
inventory, stop on its first missing input. That specific source or
link-input gap can define a narrow authorized observation. No new capture
is needed to prepare the retained pair.
