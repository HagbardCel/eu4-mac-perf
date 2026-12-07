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

The Metal shader-create replacement makes one owned unlinked record.
During stage add the engine seam checks the registered object and the
source's readable, bounded extent before looking for its NUL. The initial
admitted lengths are in the table below. The adapter copies the complete
stage before the caller can release it, hashes exactly the copied bytes
excluding the NUL, and publishes readiness only for an admitted stage
digest. The wrapper returns 1 for that success and 0 on failure. Link
requires both ready stages and a unique verified interface. It commits
the owned registration only after canonical program and artifact
admission. Refuse repeated stage adds, replacements, relinks and
destruction before mutation or original GL dispatch. The bounded adapter
shutdown releases the remaining records and source buffers once. The
canonical validator already checks the bytes against `Eu4Program`
identities.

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

For E.3b, prepare only the bounded retained workload and observation
metadata needed for those two joins, plus the existing artifact directory.
Use the existing workload program and draw attribute records and the
existing submission interface records. Validate the original documents and
their association during preparation and admit the selected records with
the prepared inputs. The adapter uses the admitted in-memory association
and confined artifact paths. The original interface supplies observed
uniform locations, type, extent and sampler unit. The translated document
supplies executable attributes, sampler stages and orientation, the
Metal uniform layout and generated stage paths and digests. Reference
images and expected outputs stay outside the prepared live inputs. The
live join uses the owned source pair and validated engine attribute-link
inputs to select a unique admitted association. Numeric GL program names
and workload indices are provenance and offline lookup keys only.

Both programs have active `in_POSITION` at location 0 (the retained
attribute binding supplies four shorts, the artifact consumes two
components), `tex0` at GL location and unit 0, and a single ordinary
vertex-stage `UNIFORM1[0]` vec4 array of extent 9 (GL locations 1–9).
The Metal artifact uses ordinary-uniform binding 30 and 144 payload bytes.
It has no native constant block. This gives
`load_program_document(..., uniform_bound = 1, ...)` for each of the two
admitted programs. This is a per-interface ordinary member count. Exact
array extent and payload validation still apply. Engine CB slot count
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
authority. The initial live path uses these field dispositions.

| Fields | E.3b disposition |
| --- | --- |
| `+0x00` GL program and `+0x04/+0x08` GL stages | Replace with admitted program identity and owned stage readiness for replacement readers. Guard original GL consumers before access. If a reader of those names remains reachable, its admission is unresolved and the path stops. |
| `+0x10/+0x18` attribute pointer and count | Preserve engine ownership and the verified record extent for the retained layout writer and checked typed inputs. `CreateEffectFromFileNew` calls `_GfxAddVertexLayout` at `0x1511f65` before link. The exact observed layout-to-link correspondence must pass the E.3b gate. |
| `+0x1c–+0x30` ordinary uniform locations | Use admitted activity, slot and exact extent for replacement draw readers. For this pair slot 1 is active. Preserve the effective value and commit semantics in the first-draw contract. |
| `+0x34–+0x70` fragment locations and `+0x74` vertex location | Use canonical sampler metadata. Replace or guard `SetAll` and other GL consumers. Preserve the original unit-15 rule for any later admitted `vertextex0` interface. This pair uses `tex0` at unit 0. |

The [E.0a draw seam](../gfx/e0a-draw-abi.md#e1-host-interface-and-acceptance)
and [E.1 plan](../../plans/stage-e1-minimal-engine-seam-and-incremental-qualification.md)
verify stage flags and locations in an original-layout fixture. E.3b
must keep that fixture admission and feed the same draw preparation
semantics from typed live registration. If necessary, move raw fixture
field checks to the fixture boundary when adding live input. Keep one
implementation of effective uniform selection and commit. Live readiness
comes from registered stages. Fabricated GL names would leave retained
original readers unsafe.

## Verification and remaining boundary

The existing translator schema and tools were reused. The probe ran each
program individually through `_program_interface` and `translate_program`
using glslang 16.7.0 and SPIRV-Cross. The confirmation pair also passed
the normal translator CLI and the native offline Metal loader. Both arm64
and x86-64 Metal replay compiled and executed the two artifacts, with
zero pixel differences at the retained observation (operation 2, target 1,
482,112 pixels after interpreting the declared row origins). The prior
operations lack selected comparison images in that manifest. The retained reference payload at that position has SHA-256
`840fdc490be591911b9c90bac04992207c91b16a78ee4d00de18b0136278eb06`.
The two development comparison receipts have SHA-256
`f4f90f44dfed58485596c85484832766cd716225ec06ec22064fc01901852377`.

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
