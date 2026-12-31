# `_GfxLinkShader`

entry_rva: `0x00000000015eb884`
name: `_GfxLinkShader`
instruction_count: 5
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The [startup shader audit](../../renderer/e0b-shader-discovery.md#original-link-postconditions) verifies the object register, the caller’s use of the boolean return, and the location writes and their readers.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `SShaderOpenGL::LinkProgram`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 5 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. The tail jump to `SShaderOpenGL::LinkProgram` is at instruction `0x00000000015eb88c`. Non-logging calls, in first-seen order: `SShaderOpenGL::LinkProgram`.
- `static-verified`: Moves the shader pointer from `rsi` to `rdi` and tail-jumps to `SShaderOpenGL::LinkProgram`.
- `unknown`: Startup link lifetimes and branch coverage under live Metal takeover remain unobserved.

## Recovered lifecycle and translation findings

The original program name, two stage names and engine attribute records
are link inputs. Preserve the active and absent location fields consumed
by the engine, including the vertex sampler assigned unit 15. The
[link postconditions](../../renderer/e0b-shader-discovery.md#original-link-postconditions)
identify the fields, failure return and retained readers. Link should publish
the derived program only after both live stages and their interface are
accepted. The Metal pipeline is a later decision that also depends on vertex
layout and render target and state. A failed stage or link must never expose
a usable new program. Stage replacement, relink, failed relink and destruction
need explicit lifetime coverage before they are reusable.

The archived shader implementation at `23e8b99c`
(`renderer/metal/eu4_gfx_shader.mm`) recorded a shader becoming current
before link. It stored the current pointer and dirty flags, while submission
refused an unlinked program. Treat that ordering as a historical candidate
lead. Its link stub left the GL name zero and omitted the original
location-table updates. Its global registry, cache and source admission
shortcuts do not establish original linkage semantics.

The current offline translator accepts 15 of 17 retained menu programs,
covering 310 of 317 draws. It translates base Sprite `prog-22` and the
vertex-offset Sprite `prog-43`. The latter declares seven `UNIFORM0`
elements, with six captured. Its proven executable bound is within the six
captured elements. The older archived five-program
`translation-inventory.json` note reflects an earlier translator (it is not an
`eu4_inspect` input; use `evidence:g2/menu-frame/input` below).
Programs `prog-262` and `prog-346` still lack proof of bounded accesses.
Use `eu4_inspect` with `evidence:g2/menu-frame/input` and program
`prog-43` to locate the retained operations. Offline translation alone
supplies no live link or rendering verdict. See the [retained inventory](../../renderer/e0b-shader-discovery.md#retained-source-and-interface-inventory).

## Phase 7 experimental Sprite links

In the unmerged candidate retained at `5ef6735d`, the live backend compiled
and linked several manually translated Sprite pairs before refusing the next
unsupported interface. The normal vertex stage begins with digest
`ec699d5f`. The offset vertex stage begins with `c58d2509` and adds
`UNIFORM0[5].xy` to texture coordinates. Both use a position and UV at
locations 0 and 1, with three and two fetched components. The shader multiplies
the sampled colour by `UNIFORM0[4]`. Variants change only the sampled RGB
before that multiply. Keep these identities as evidence for a general live
translator.

| Fragment behavior | Fragment digest prefix | Original stage evidence | Candidate Metal continuation |
| --- | --- | --- | --- |
| Base sample | `117a1a69` | `prog-22` | `dsh-metal-uhgz8a73` |
| Subtract 0.1 from RGB | `ecffd879` | `dsh-trace-3tx0pqxi` and `dsh-trace-skm4dsni` | `dsh-metal-zjnjwwuq` |
| Greyscale with weights 0.212671, 0.715160, 0.072169 | `82cad2bd` | `dsh-trace-3g8hzbwn` | `dsh-metal-dwldd7ja` |
| Add 0.1 to RGB | `2fc2c4a9` | `dsh-trace-jx337dx5` | `dsh-metal-niyy30it` |
| Greyscale then add 0.1 | `766f112e` | `dsh-trace-ee9q5quf` | `dsh-metal-h_bo6kjr` |
| Base sample, offset vertex | `116299e1` | `prog-43`, vertex checked in `dsh-trace-f257526f` | `dsh-metal-t7xonav4` |
| Subtract 0.1 from RGB, offset vertex | `18350b3e` | `dsh-trace-55ce4olu` | `dsh-metal-vvz4rnab` |

The live experiment packed six ordinary vec4 uniforms per submission, using
binding 30. The current isolated Sprite replay uses binding 1 and a 112-byte
constant block with 96 bytes consumed. Retain the distinct input interfaces
when deriving a shared program. The experiment also hit a fixed eight-record
shader capacity and a fixed 32-record created-state capacity. Both were
candidate limits without an engine basis. Exercise growth, cancellation and
cleanup with stable resource identities if recovering the implementation.

The last capture refused fragment
`8337868353c9083fae01f7bfcedd5d46027ce0769c7edd0178b9ffa9d4b5345c`.
The comparisons needed to establish original-to-reconstructed GL link effects
were not run for these variants. Matching stage bytes and Metal continuation
establish neither corresponding link behavior nor the first Sprite draw,
runtime uniform values or pixel equality. Use the current O/G method before
reusing the Metal work. The [historical Sprite draw](../draw/_GfxDraw.md#historical-sprite-draw)
separates shader output from prior framebuffer contents.

## Current worktree round 7 O/G evidence (2026-12-19)

`_GfxLinkShader` (`0x15eb884`, 5 instructions) pushes `rbp`, moves `rsi` to
`rdi`, pops `rbp`, and tail-jumps to `SShaderOpenGL::LinkProgram`
(`0x15eb892`). `LinkProgram` requires both stage object names at `+0x04` and
`+0x08` to be nonzero; otherwise it returns false without linking. It attaches
the program at `+0` to stage `+0x04` then `+0x08`, iterates attribute records
from count-1 down to 0 using pointer `+0x10` and count `+0x18` (record stride
`0x28`: format pointer `+0x00`, semantic index `+0x08`, location `+0x0c`), and
formats each retained engine name format with `%d` using the semantic index
before `BindAttribLocation`. It then calls `LinkProgram` operation, reads
`GL_LINK_STATUS` (`0x8b82`), and on success calls `SetUniformLocations`:
`UNIFORM0`..`UNIFORM5` locations at `+0x1c`..`+0x30`, `tex0`..`tex15` at
`+0x34`..`+0x70`, and `vertextex0` at `+0x74`. Success leaves the
caller-visible boolean `AL` true (the static path writes `al=1`); failure sets
zero and logs. `CreateEffectFromFileNew` tests `AL` after the call at
`0x1511f71`.

G replacement `eu4_gl_live_link_shader` (`renderer/live/eu4_gl_live.cpp`,
selector `link_shader`, 7-byte prologue
`55 48 89 e5 48 89 f7`) validates the `0x78` header, attaches both stages via
direct `glAttachShader`, binds attributes in reverse record order through
`glBindAttribLocation` with bounded format validation, calls `glLinkProgram`
and `glGetProgramiv(..., 0x8b82)`, and on success writes the 6/16/1 locations
from `glGetUniformLocation` (`UNIFORM0`..`UNIFORM5`, `tex%d`, `vertextex0`).
Failure returns false; metadata remains untouched. `validation/function_compare.py`
adds `native_link_shader` / `compare_link_shader` at `LINK_SHADER_ENTRY`,
checking metadata preservation, exit location tuples, attribute/interface
roles and the caller-visible boolean; `LinkShaderContractTests` covers exact,
mutations and incomplete admission (3 tests pass).

- Invocation 1 (first loading-screen shader): O `dsh-trace-8e6b91i0`, G
  `dsh-trace-1_t56jqw` (`gl-live`, artifact SHA-256
  `e1906a2e531a34d7ecc4c42f7b9cf3f04b461b6dfc7d07873fbdb2c227500de2`,
  dirty worktree), comparison `.build/r7-compare-link-og` is `exact`.
  Both observe program/stages `(1,2,3)` and attribute count 3 preserved,
  uniform locations `(1,-1,-1,-1,-1,-1)`, texture locations
  `(0,-1,...,-1)`, vertex sampler `-1`, and true return.
- Invocation 8 (reached post-present Sprite pair after M capture): O
  `dsh-trace-fw2al3q_` (caller `0x1511f76`, program/stages `(22,23,24)`,
  attribute count 2), G `dsh-trace-8g8d1xro` (`gl-live`, same artifact),
  comparison `.build/r7-compare-link-og8` is `exact`, with the same location
  pattern and true return. The stage digests retained by M at this invocation
  are vertex `ec699d5ff0c9a9cd8b512dccd0ed8b3c5e4eb88130e53a03dd2e21eedeb5485f`
  and fragment `117a1a697ece90d45ae072216e4a16d7a9f461ef8e25caa8ed5e1d73b8f5aa53`.

M has not yet been extended for this frontier. The current prepared-association
wrapper stops at invocation 8 (`dsh-metal-ejz41vwr`, artifact SHA-256
`8958c61ea1f030858c2698186edcef93eae9a21bace208772509f096ffeb03d2`) with
`expected_unsupported_engine_boundary` / "no prepared program matches the
reached interface". Continuing exclusive Metal across an unprepared reached
interface needs runtime GLSL-to-MSL translation: x86-64 static
`glslang`+`SPIRV-Cross` linkage is absent on this host (installed Homebrew
glslang 16.7.0 dylibs and SPIRV-Cross static archives are arm64 only; no
x86-64 copies in `/usr/local` or the workspace). This is the recorded
prerequisite blocker for dynamic M translation. The existing prepared path
also writes marker values (active uniform `0`, absent `-1`, stage readiness
`1`) rather than the original numeric link fields; its O/M contract remains
open pending faithful admission.

## Round 8 prepared Metal link evidence and translator blocker (2026-12-19)

The Metal replacement is now exported as
`eu4_metal_live_link_shader` from `renderer/live/eu4_metal_live.mm` (default
visibility; the former internal wrapper body is unchanged and the site table
points to the export). Both architectures built; `eu4-live-host` passed
(260 arm64 / 264 x86_64 checks) and both direct engine-draw controls exited 0.
The rebuilt Metal artifact SHA-256 is
`06fdd4c8cc99c0a9d891ceb969e78f4c14c902e14375e97869be0fb0bc400bc6`
(both architectures).

Authentic M trace invocation 1 is `dsh-trace-l2crabgr` (`metal-live`,
replacement `eu4_metal_live_link_shader`, prepared association
`d3e347143812540e4436569faecc25859d86dbd443c34d6199d9ad5a8e4bef34`,
artifact SHA-256 `06fdd4c8...`, dirty worktree at HEAD `258d7d8` + round-8
edits). It observes entry program 1, stage fields `0,0`, attribute allocation
and count 3; exit program 1 preserved, stage fields readiness `1,1`, attribute
metadata preserved, uniform locations `(0,-1,-1,-1,-1,-1)`, texture locations
`(0,-1,...,-1)`, vertex sampler `-1`, and `true` return.

The pre-normalization O/M run `.build/r8-link-om-inv1-pre` reported the known
representation differences (`vertex_stage_nonzero`,
`fragment_stage_nonzero`, `metadata_preserved`, `uniform_locations` 1 vs 0).
The comparator now applies the admitted E.3b replacement semantics:
GL/gl-live pairs retain exact numeric GL locations and full stage-name
preservation, while cross-Metal pairs require preserved program/core metadata
(`+0..+4` and `+0xc..+0x1c`), nonzero exit stage readiness, and equal
active/absent location activity. This is not a weakened O/G contract:
O/G inv1 `.build/r8-link-og-inv1-recheck` and inv8
`.build/r8-link-og-inv8-recheck` remain `exact`, as do the new O/M inv1
`.build/r8-link-om-inv1` and G/M inv1 `.build/r8-link-gm-inv1`. The four
`LinkShaderContractTests` pass; full `tests.test_trace` retains its known
environmental failures (99 tests: 27 failures, 52 errors, 9 skipped).

A fresh exclusive Metal capture `dsh-metal-ucj9m6m3/metal-live` with artifact
`06fdd4c8...` still stops at the same unprepared invocation-8 boundary
(`expected_unsupported_engine_boundary`, `_GfxLinkShader`, caller `0x1511f76`,
"no prepared program matches the reached interface", 61 events, 2 ops,
context active). The prerequisite blocker remains unchanged and now includes
local dependency evidence: x86-64 static `glslang`+`SPIRV-Cross` linkage is
absent (installed Homebrew glslang/SPIRV-Cross are arm64 only), no local
sources or x86-64 copies exist, the Homebrew downloads cache is empty, and
network resolution is unavailable (`github.com` could not resolve). Per AGENTS,
no per-shader MSL variants are hardcoded for this boundary.

Trace-acquisition limit: the count=7 attempts O `dsh-trace-5sa9rxm4` and G
`dsh-trace-_uaesq71` were not admitted (`the traced invocation did not return
to the expected boundary`; all `.build/r8-link-og-inv*` comparisons are
`incomplete`), as was single-invocation-5 G `dsh-trace-v1s1w3mg` (same
scientific problem, null memory). These are retained only as acquisition
diagnostics and support no comparison claim.

### Reader basis for the Metal normalization

The cross-Metal contract above is grounded in the admitted replacement
readers, not merely in a convenient marker match:

- Program/stage identity at `+0x00/+0x04/+0x08`: the Metal adapter resolves a
  header through its registry and `eu4_live_metal_shader_link` /
  `eu4_live_metal_shader_program`, not through a numeric GL program or stage
  name. After link, shared `renderer/engine/gfx_draw.cpp:71-73` and the
  Metal draw seam only require the two stage fields to be nonzero; the
  original GL consumers that use them as GL names remain guarded. The M
  header preserves program identity at `+0x00` and attribute metadata at
  `+0x10/+0x18` (verified by the trace), while the exit readiness `1,1`
  supplies the nonzero fields required by those readers. Original entry stage
  names were `2,3`; the replacement's entry `0,0` reflects that readiness is
  held in the owned adapter record before link, so comparing raw entry bytes
  across O/M would compare unlike representations.
- Uniform/sampler locations at `+0x1c..+0x30`, `+0x34..+0x70`, `+0x74`:
  `renderer/live/eu4_metal_live.mm:1727-1747` reads the six entries only as
  signed activity (`location < 0` inactive), enforces exactly one active
  slot, copies the active value into `GfxUniformBinding.location`, and
  `renderer/engine/gfx_draw.cpp:76-97` checks the same one-active invariant
  and equality with that copied value. Metal backend code consumes vertex
  attribute `.location` but does not consume `uniform.location`; the Metal
  `_GfxSetShader` wrapper passes `effects=nullptr` to `gfx_set_shader`
  (`eu4_metal_live.mm:2228-2229`), so it never reads the location table.
  The reconstructed GL reader (`eu4_gl_live.cpp:189-192,205`) does submit
  numeric locations to GL, which is why O/G pairs retain exact numeric
  equality. The M marker `0` for active `UNIFORM0` and `tex0` with `-1` for
  inactive entries therefore preserves exactly the activity and sole-slot
  invariant its readers consume; numeric value `1` is not observable in M.
- `vertextex0` at `+0x74`: both traces observe `-1` (inactive); the original
  unit-15 rule remains open for any later admitted active vertex sampler
  interface and is not claimed here.

### Universal static shader translator prefix provisioned (2026-12-19)

The host prerequisite blocker recorded in rounds 7–8 is resolved on this host:
universal (`arm64` + `x86_64`) static libraries and headers for `glslang`
`16.7.0` (`d1af4663be4afac702c852479b233a93272165b9`) and `SPIRV-Cross`
`vulkan-sdk-1.4.370.0` (`9386697ee5848b5244ebd39009568822a9d915bb`) are
installed outside the repository at `~/.local/share/eu4-shader-deps`
(`provenance.json`, `include/{glslang,spirv_cross}`, `lib/lib*.a`,
`lib/cmake/glslang`, `share/spirv_cross_*/cmake`). `dsh/run.py` exports
`EU4_SHADER_DEPS_PREFIX` read-only inside Seatbelt (refusing any overlap with
operator/validator/evidence/home paths) and `CMakeLists.txt` prepends it to
`CMAKE_PREFIX_PATH` on both architectures, unblocking dynamic live GLSL→MSL
translation in `_GfxLinkShader`.

### Dynamic translation candidate review (2026-12-20)

The retained O/G pair `dsh-trace-fw2al3q_` and `dsh-trace-8g8d1xro` still
compares exact for invocation 8 at RVA `0x15eb884`, caller `0x1511f76`,
using `validation.function_compare.compare_retained`. It observes program 22,
stage identities 23/24 and two attributes. Its trace selectors are `rdi`,
`rsi`, `rax` and `shader=rsi:0:120`.

Checkpoint `67099bc9` adds a dynamic translation path after a prepared
association miss. The dirty capture `dsh-metal-pg75uqfe` reports
`translated_program_admitted` for the reached stage pair and then hits the
eight-record shader limit in `_GfxCreateShader`. This is execution evidence.
Before integrating the link capability, trace the clean review build at
`eu4_metal_live_link_shader` with the same selectors and identify the
corresponding invocation by caller and stage identity. Use explicit
invocation pairing if initialization shifts the index. Compare both
G/M and O/M for return, metadata preservation and active locations, then
verify stage interfaces and the corresponding draw. Exercise the dynamic
path without prepared associations for the claimed production scope.

The later checkpoint `5fbfe5bc` grows the shader-record table and clears
stage storage at destruction. Review Metal program and pipeline lifetime
independently of header-slot reuse. In that checkpoint the live translation
call passes a zero-filled orientation mask. Establish target-backed sampling
orientation and same-unit sampler use across stages before extending the
claim. See the [candidate review](../../../status-history.md#december-20-autonomous-candidate-review).

### Dynamic translation invocation 8 M verification and integration (2026-12-20)

Session `eu4-mac-perf-link8-next` (`review/phase7-link8-next`, `bcfc1ed4` on
seed `4b4712ef`) verified dynamic runtime GLSL 1.20 → MSL translation on
`_GfxLinkShader` invocation 8 (`0x15eb884`, caller `0x1511f76`), removed the
fixed 8-shader (`EU4_LIVE_MAX_SHADERS`) and 64-created-state (`kCreatedStateCap`)
caps in favor of vector growth, and integrated cleanly onto `redevelopment`
with dead `spirv_bytes()` removed, strict CMake missing-dep refusal, and
offline dynamic-translation controls in `validation/live_host.mm`.

- Clean seed trace `dsh-trace-bssma63d` (`4b4712ef`, `worktree_dirty: false`)
  and updated candidate trace `dsh-trace-58uo1to2` (`e3e2e401...`, dirty)
  both captured `_GfxLinkShader` invocation 8 (`rdi,rsi,rax`, `shader=rsi:0:120`,
  `complete=true`, caller `0x1511f76`, `rax=1`) with event
  `shader_linked: translated_program_admitted` for vertex digest
  `ec699d5ff0c9a9cd8b512dccd0ed8b3c5e4eb88130e53a03dd2e21eedeb5485f` and
  fragment digest `117a1a697ece90d45ae072216e4a16d7a9f461ef8e25caa8ed5e1d73b8f5aa53`
  (absent from `e3b-consolidated-association`, confirming runtime translation).
- Explicit invocation-8 comparisons are **`exact`** with zero findings and zero
  excluded offsets: G/M (`dsh-trace-8g8d1xro` ↔ `dsh-trace-58uo1to2`) and O/M
  (`dsh-trace-fw2al3q_` ↔ `dsh-trace-58uo1to2`).
- Candidate capture `dsh-metal-e8r0kt6v` preserved byte-exact first-frame
  presentation (`checkpoint-present.bgra` SHA-256 `c668b054...`) and advanced
  to `_GfxInitializeTexture` invocation 124 (`w=2460 h=308 fmt=5`, BC3/DXT5).
- **Clean-build integrated confirmation (`a86fc4ab`, `worktree_dirty: false`):**
  Clean trace `dsh-trace-3eda13sr` (`ec5606e7...`, `ops_executed: 2`,
  `events: 61`, `translated_program_admitted`, `caller: 0x1511f76`, `rax: 1`)
  reconfirmed **`exact`** G/M (`dsh-trace-8g8d1xro` ↔ `dsh-trace-3eda13sr`) and
  O/M (`dsh-trace-fw2al3q_` ↔ `dsh-trace-3eda13sr`) with zero findings and zero
  excluded offsets; clean capture `dsh-metal-gysakbvo` (`5bc0a187`,
  `worktree_dirty: false`) preserved exact first-frame presentation
  (`checkpoint-present.bgra` SHA-256 `c668b054...`, 0 / 1,930,176 mismatched
  pixels vs `dsh-capture-jl8vap8q/acquisition/frame-0-pre.bgra`) and advanced to
  `_GfxInitializeTexture` M invocation 124 (`w=2460 h=308 fmt=5`, BC3/DXT5).
- **Open caveats:** The translated link-8 program's consuming draw is not yet
  verified live (blocked on format-5 texture admission), and live translation
  currently passes a zero-filled `flip_v` orientation mask (no target-backed
  sampling orientation claim yet).

### Round 9 dynamic link invocation 68 (2026-12-20)

The current uncommitted candidate extended dynamic translation to the next
loading-screen shader pair. Authentic traces: O `dsh-trace-666020o5`, G
`dsh-trace-tjgqnvqw`, M `dsh-trace-ahd8yim9` (artifact SHA-256
`6e786f1b...`, invocation 68). Comparisons `.build/r9-link-og68`,
`.build/r9-link-om68`, and `.build/r9-link-gm68` are all `exact`; M capture
`dsh-metal-dp6c3ud7/metal-live` reported `translated_program_admitted` and
continued past the link. Cleanup debt retained from diagnosis: the temporary
`translation_refused` diagnostic event and the verbose failure suffix in the
M link-shader boundary report remain in the worktree pending removal.

### Round 11 active sampler live translation (2026-12-20)

- **Reached frontier and O/G:** after the font draw fix, M capture
  `evidence:dsh-metal-0_kru5zl/metal-live` (artifact SHA-256 `054ad3c6...`)
  advanced to 104 ops and stopped at `_GfxLinkShader` invocation 101 (caller
  `0x1511f76`) because the live translator rejected `samplers tex15 and
  vertextex0 share one unit`. O `dsh-trace-canw3jb_` ↔ G
  `dsh-trace-0b4nix1t` (artifact SHA-256
  `90acbcdf...`) are `exact` (`.build/r11-link-og101`): program 301, stages
  302/303, 2 engine attributes, uniform locations `(1,30,-1,-1,-1,-1)`,
  texture locations `tex0..tex15` active except `tex6`, and `vertextex0`
  location `-1` (inactive), with return `1`. The O vertex stage source is
  retained by `dsh-trace-wlqzkz4f`.
- **Fix and M verification:** declaration-only sampler unit ownership was
  overly broad because GL activity is determined by the compiled executable.
  `renderer/metal/shader_translate.mm` now compiles the probe stages first,
  filters sampler resources through SPIR-V-Cross
  `get_active_interface_variables()`, assigns metadata/binding units only to
  active declarations, and rejects a unit collision only when two active names
  claim it. Inactive declarations are emitted at the inactive binding so they
  occupy no engine unit. M trace `dsh-trace-zryn8jr8` (artifact SHA-256
  `41569d78...`, returned true) matches O/G in
  `.build/r11-link-om101` and `.build/r11-link-gm101`, both `exact`.
  - The temporary `translation_refused` event and `[link invocation ...]`
    suffix were removed; the prepared-miss reason is retained when dynamic
    translation subsequently refuses, because the live-host negative controls
    require that context.
- **Continuation:** M capture `evidence:dsh-metal-zbew1rt4/metal-live`
  (artifact SHA-256 `41569d78...`) advanced to 710 ops, then
  `evidence:dsh-metal-kojger9w/metal-live` (artifact SHA-256 `60770496...`)
  advanced to 744 ops after `_GfxUpdateIndexBuffer`; the next guard is
  `_GfxDestroyShader` (`0x15ebb1c`, caller `0x1511e7d`).

### Target-backed sampler orientation rewrite fix (2026-12-22)

`renderer/metal/shader_translate.mm::rewrite_sampler_orientation` previously
required the function-body `{` on the same line as `)` (`\)[ \t]*([;{])`), so
Allman-style GLSL helper functions (notably program 43's `glsl_main`, used by
the target-backed `CTextSprite` menu label draw) were skipped even when the
flip-V orientation mask was set. The generated MSL then sampled
`tex0.sample(tex0Smplr, v.vTexCoord)` unflipped. The regex now uses
`\)\s*([;{])`, matching the offline Python translator, and standalone
re-translation emits the `eu4_target_uv` helper and
`tex0.sample(tex0Smplr, eu4_target_uv(param))`
(`.build/r17-menu/diag-prog43-fixed.metal`). `validation/live_host.mm` adds an
Allman-style fragment control requiring `eu4_target_uv` in flipped MSL and its
absence in linked MSL (arm64 329 checks / x86_64 333 checks, 0 failures).
Clean post-fix M capture `evidence:dsh-metal-1lp4u2fl/metal-live` (library
`ead8d394...`, `build_current: true`) renders upright Credits/Options labels
(button label-region MAE vs authentic O menu frame 8.94/7.80 vs pre-fix
25.99/23.05; no exact main-menu pixel claim). See `_GfxDraw.md` for the trace
acquisition blocker at caller `0x15048ba` and related evidence.

### Target-backed nearest boundary nudge (2026-12-24)

Both the live C++ translator (`renderer/metal/shader_translate.mm`) and the
offline Python translator (`tools/shader_translate.py`) initially emitted
fixed-constant nudges (`- 0.000001`, then `- 0.00000003`). GPU characterization
(2026-12-24; see [`_GfxDraw.md`](../draw/_GfxDraw.md#target-backed-consumer-boundary-sampling-fix-2026-12-24))
showed `1e-6` perturbed `H = 2048/4096` `GL_LINEAR` filtering and degraded
authentic replays, while `3e-8` disappeared below half-ULP at wrapped
coordinates (`|1 - v| >= 1.5`) and regressed `GL_REPEAT` integers
`v ∈ {-2, -1, 2, 3}` and `GL_MIRRORED_REPEAT` `v ∈ {-0.5, -1/64}`. Both
translators then emitted Knuth `TwoDiff` (`precise`) plus an IEEE-754 1-ULP step
toward `−∞` (`intBitsToFloat(floatBitsToInt(y) + (y > 0.0 ? -1 : 1))`, with
`0.0 -> -5.9604645e-8` = `-2^-24` for `GL_REPEAT` `fract`), with `eu4_orient_uv`
calling `eu4_target_uv`. Permanent GPU regressions verify both translators
across wrapped `GL_REPEAT` (`-2..3 ± 1 ULP`), `GL_MIRRORED_REPEAT`,
`GL_CLAMP_TO_EDGE`, and `H = 2048/4096` `GL_LINEAR`
(`tests/test_shader_translation.py`,
`tests/test_rendering.py::test_target_orientation_and_standalone_nearest_boundaries`,
`validation/live_host.mm::control_incremental_msaa_and_standalone_transfer`).
The mixed-filter admission and shared live/offline replacement are described
under [large wrapped target coordinates](../draw/_GfxDraw.md#large-wrapped-target-coordinates).
The earlier exploratory M menu capture `dsh-trace-a9ykyxxj` (dirty candidate
`21679cb`, library `1a8e4551...`) established the boundary-shift diagnosis
under `1e-6`; live Credits/Options re-verification awaits the next live
capture.

### Overload-aware reachability for uniform-prefix admission (2026-12-24)

Translating the complete authentic two-frame workload
(`evidence:dsh-capture-wmqm7sic/acquisition`, programs 8 and 9 = historical
programs 262 and 346) previously refused because GLSL declares
`uniform vec4 UNIFORM0[23]`, the active captured interface has 19/18 elements,
and a name-only reachability pass retained every overload with the same name.
The executable calls only the two-argument `ApplyDistanceFog(vColor, vPos)`,
which reads `[17]` and `[18]`; an uncalled four-argument overload reaches
`GetFoW`, which reads `[22]`. The subsequent prefix scan therefore saw index
22 outside the captured 19-element active prefix and rejected a faithful
translation.

Both `tools/shader_translate.py` and `renderer/metal/shader_translate.mm` now
resolve the called arity and remove dead individual overloads conservatively:
the reachability closure is keyed to function header positions, same-arity
overloads or any call whose arity cannot be resolved conservatively keep all
same-named definitions, and the uniform-array access scan only includes
reachable definitions. The Python translator records `parameter_count` per
definition and returns reachable `header_start` positions; the C++ translator
mirrors this with `FunctionSpan.parameter_count`, `count_parameters`,
`call_arity` and header-position filtering. No shader digest or program
identity is special-cased.

Controls: `tests/test_shader_translation.py` accepts a dead four-argument
overload beside a called two-argument overload, still refuses an ambiguous
same-arity case conservatively, and updates the authentic inventory expectation
from `(310, 7)` refusals for programs 262/346 to `(317, 0)` accepted draws
(17 programs, all executable draws admitted). The offline authentic translation
artifact is `.build/translate-auth-2frame-v2/program.json` (SHA-256
`99f314b58d18dcd013db98fd466e1f16797752895ec583764d3b0572d99fe9e1`);
`tests.test_shader_translation` and `tests.test_trace` pass (155 tests,
10 skipped). The shared Metal replay using this translation is recorded in
`../init/_GfxPresent.md#native-metal-replay-of-the-complete-authentic-two-frame-workload-2026-12-24`.

## Window 19 current-artifact reviewed link invocation 68 refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), caller `0x1511f76` invocation 68 was
  re-established on current artifacts: O `dsh-trace-666020o5` (reused authentic
  O), fresh G `dsh-trace-ogtz6jig` (library `00235f76…`, `rax=1`),
  fresh M `dsh-trace-lthin2aq` (artifact `77362b8c…`, `ops_executed:3`,
  `events:64`, `status:"initialized"`, `boundary:null`, `rax=1`), selectors
  `registers:["rdi","rsi","rax"]`, `memory:["shader=rsi:0:120"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `c673c041-273c-4450-9628-c38487235582`, G/M
  `a0160b31-bbe2-485c-ad58-532e8b0643eb`, O/M
  `58047246-e7ef-4b11-a3b8-ea4feb0f50f4`, all effect
  `["shader-link-cpu-transition"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `83aa03e7-8f1f-4e5e-bea5-ef517bec051b` full
  reviewed `ogm`; CPU link state/shader header only (GPU consuming draw remains
  separately tracked).
