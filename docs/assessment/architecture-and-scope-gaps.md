# Deep Technical Assessment: Architecture, Scientific Method, and Autonomy Gaps

This document presents the empirical code-level evidence behind the structural deviations summarized in [README.md](README.md). Every claim cites verified file paths, line ranges, symbols, and measured line counts on `origin/redevelopment` @ `e251536e` (51,490 maintained source LOC).

---

## 1. Code Distribution vs. Actual Live Execution

Cross-referencing the verified `origin/redevelopment` LOC census (`51,490` maintained source LOC) against `CMakeLists.txt` and live execution paths exposes a severe structural inversion between **offline/ceremonial harness code** and **live EU4 migration code**:

| Domain | Maintained LOC | Linked into `libeu4-metal-live.dylib`? | Actually Executed in Live EU4 Today? |
| --- | ---: | --- | --- |
| `tests/` + `dsh/plugin/tests/` | 13,922 | No | No (<1% touches authentic EU4 offline) |
| `validation/` | 6,591 | No | **0% qualified** (`qualify.py` never compiles/tests `E.3`/`A1–A4.2`); `live_host.mm` (1,728) & `trace_*.cpp` (124) are unit controls; `function_compare.py` (905) runs bespoke per-fn trace diffs |
| `tools/capture*` + `adapter*` + `tools/replay.py` | 6,232 | Only `adapter_metal_common.{h,mm}` (465 LOC) | `capture.py` (1,410) mixes ~250 LOC live Metal/association verify with ~1,160 LOC offline GL scraping; `adapter_metal_common.mm` (403) loads offline shader associations |
| `renderer/metal/` | 4,432 | Yes (`backend.mm`, `internal.h`, `shaders.metal`) | Only empty seed, buffer/texture/target create, clear, readback reachable (~800–900 LOC); ~3,200+ LOC unreached in live |
| `renderer/live/` | 3,852 | `eu4_metal_live.mm` (2,185), `metal_live_adapter.mm` (962), `live_patch.*` (301), `readable_range.h` (60) | Startup patching through loading-screen `_GfxClear` and `_GfxSetVertexBuffers`, stopping at `_GfxSetPrimitiveType` (`0` live draws); `eu4_gl_live.cpp` (145) is a separate 1-site CPU-only dylib |
| `renderer/workload*` + `tools/workload_view.py` | 3,692 | `workload.mm` (2,358), `workload.h` (517), `workload_io.h` (187) | Only `admit_{seed,target,texture,operation}` (~800 LOC); **1,069-LOC JSON file loader + ordered temporal simulator linked as dead code** |
| `tools/` static RE, emulation, trace, fn-diff | 3,379 | No | Static Ghidra (`~745` LOC) useful on demand; `trace.py` (1,029) + `function_trace.py` (350) + Ghidra emulation (765) + `function_differential.py` (397) bloat |
| `tools/` shared (`original_process`, `candidate`, `live_session`, `compare`, `evidence`, `process*`, `window_probe`) + `draw_semantics` + `sha256` | 2,956 | `process_identity.h` (194), `draw_semantics.h` (266), `sha256.h` (26) | `original_process.py` (1,121) + `candidate.py` (232) + `live_session.py` (99) + `window_probe.mm` (173) run live EU4; ~400+ LOC of `original_process.py` are hardcoded E.3/A4.1b stage oracles + separate LLDB runner |
| `renderer/gl/` | 1,917 | **No** (nor linked into `eu4-gl-live`!) | **0%** (offline serialized-workload replay only) |
| `renderer/engine/` | 1,785 | Only `gfx_init_metal`, `gfx_state`, `gfx_clear`, `gfx_set_vertex_buffers` (**768 LOC**) | **1,015 LOC** (`gfx_draw`, `gfx_set_constant_buffer`, `gfx_force_wireframe`, `function_adapters.*`, `function_experiments.py`) completely unlinked from live |
| `tools/shader_translate.py` | 1,303 | **No** | **0%** (offline Python regex CLI; unusable live at `BuildGLSL`) |
| `dsh/` | 1,190 | No | Bounded DSH wrapper; candidate commit allowlist blocks edits to `tools/` and `validation/` |
| `CMakeLists.txt` + DSH config | 239 | Build definition | **7+ native test/validation binaries**; links `-framework OpenGL` into `eu4-metal-live` solely for 44 trap symbols |

### Chronic Budget Overruns & Non-Scaling Per-Function Cost

Every stage from Phase C through A4.2 overran its planned LOC envelope by **3×–6.7×** (`docs/plans/review-reconciliation-pr341.md`, `docs/plans/autonomous-reconstruction-handover.md`, `docs/budget.md`):

| Stage / PR | Planned Net LOC | Actual Net LOC | Overrun Factor | Delivered Live EU4 Advancement |
| --- | ---: | ---: | ---: | --- |
| Phase C (Incremental) | +600–900 | +3,189 | **3.5×–5.3×** | Offline synthetic incremental APIs only |
| Stage E.1 (`_GfxDraw` seam) | +410–575 | +2,079 | **3.6×–5.1×** | Synthetic 4×4 fixture only; **not linked into live** |
| Stage E.2a (Dynamic Metal) | +445–650 | +610 | 1.0× | Synthetic lifecycle + empty seed |
| Stage E.3a (Exclusive Init) | +610–870 | +4,061 | **4.7×–6.7×** | Live startup through `_GfxInit` |
| Stage E.3b (Checkpoint — partial) | +330–480 | +2,025 | **4.2×–6.1×** | Reached `_GfxBuildAndAddVertexShader` (later passed via offline shader association in PR #353) |
| A1 + A2a + A3a (PRs #355–#357) | +340–710 | **+3,000+** *(A2a +2,208, A3a +400, plus A1)* | **>4×** | Single-function CPU-only LLDB O/G/M differential for `_GfxCreateDepthStencilState` |
| A4.1b (Clear default fix, PR #359) | +100–200 | **+353** (+15 sci, +97 enab, +241 tests) | **1.8×–3.5×** | Fixed one 4-float clear color `(0,0,1,0)→(0,0,0,1)` + continued to `_GfxSetVertexBuffers` (4 review rounds) |
| A4.2 (`_GfxSetVertexBuffers`, PR #360) | +687–722 *(revised)* | **+907** (+123 eng, +156 live, +125 trace, +228 qual, +247 tests) | Over even revised cap | Reconstructed **one** 125-insn pointer setter (narrowed to null-shader only); 15 commits, 3 review rounds, 6 qual receipts; reached `_GfxSetPrimitiveType` |
| **Cumulative E.1 → A4.2** | — | **+15,460** (`36,030 → 51,490`) | — | **Still 0 live draws executed, 0 frames presented** |

**The scaling math is untenable:** Adding ~900 LOC, 15 commits, and bespoke Python byte-offset comparators in `validation/function_compare.py` (+228 LOC for `_GfxSetVertexBuffers` alone!) per `_Gfx*` function would drive the repository past **85,000+ LOC** before EU4 even renders its first playable map frame.

---

## 2. Scientific Method Deviation: Live Reconstructed GL vs. Per-Function LLDB Tracing

`AGENTS.md §1` (PR #361) states the intended scientific method clearly:
- **O/G** (Authentic EU4 vs. Reconstructed OpenGL) isolates reverse-engineering and ABI errors.
- **G/M** (Reconstructed OpenGL vs. Exclusive Metal) isolates Metal migration errors.
- *"Do not impose a separate work order, session or PR for every function."*

### What the Code Actually Implements Today

1. **`renderer/gl/backend.c` (1,917 LOC) is still 0% linked into live EU4.**  
   `CMakeLists.txt` compiles `renderer/gl/backend.c` *only* into offline `eu4-gl-host` and synthetic `eu4-direct-workload`. Its incremental API (`gl/backend.c:1466-1699`, ~234 LOC) refuses empty seeds (`:1691`), refuses `EU4_OP_CLEAR` (`:1631`), and lacks dynamic target/program creation — making it unusable as a live differential twin to `renderer/metal/backend.mm`.
2. **`renderer/live/eu4_gl_live.cpp` (145 LOC) links no renderer and runs only ONE function at a time.**  
   `CMakeLists.txt:130` explicitly notes: *"One reconstructed engine entry, the shared patcher and the shared state reconstruction; no renderer is linked."* `eu4_gl_live.cpp:1-14` selects either `_GfxCreateDepthStencilState` (default) or narrowed null-shader `_GfxSetVertexBuffers` (`EU4_GL_LIVE_SITE=vertex_buffers`) — both pure CPU struct writes performing zero OpenGL work.
3. **23 of 25 Metal-replaced `_Gfx*` functions have NO live reconstructed-GL counterpart:**

| Function Group in `eu4_metal_live.mm` (25 `_Gfx*` + 3 `destroy_guard`) | Live Metal (`eu4_metal_live.mm`) | Live Reconstructed GL (`eu4_gl_live.cpp`) | Differential Evidence |
| --- | :---: | :---: | --- |
| `_GfxCreateDepthStencilState` (`0x15e9d61`) | Yes (`engine/gfx_state.cpp`) | Yes (default site) | Authentic LLDB O/G/M (`native_depth_state`) |
| `_GfxSetVertexBuffers` (`0x15ebf41`) | Yes (`engine/gfx_set_vertex_buffers.cpp`) | Yes (null-shader only, via `EU4_GL_LIVE_SITE`) | Authentic LLDB O/G/M (`native_set_vertex_buffers`) |
| `_GfxGetGraphicsSettings`, `_GfxInit`, `_GfxShutdown`, `_GfxReset`, `_GfxOnResetMasterContext` | Yes (`engine/gfx_init_metal.cpp` + `metal_live_adapter.mm`) | **None** | Static RE + synthetic `live_host.mm` |
| `_GfxSet{Blend,DepthStencil,Rasterizer}State` | Yes (default-only `memcmp` stub in `gfx_init_metal.cpp`) | **None** | Static RE + synthetic `live_host.mm` |
| `_GfxCreate{Blend,Rasterizer}State` | Yes (`engine/gfx_state.cpp`) | **None** | Static RE + synthetic `live_host.mm` |
| `_GfxDestroy{Blend,DepthStencil,Rasterizer}State` | Patched as `destroy_guard` (original is 8-insn `operator delete`, `retain-original`!) | **None** | Unnecessarily patched; tracks headers in fixed `g_created_states[32]` |
| `_GfxCreateVertexBuffer`, `_GfxDestroyVertexBuffer`, `_GfxSetViewPort`, `_GfxInitializeTexture` (BGR24-only), `_GfxCreateSampler`, `_GfxCreateShader`, `_GfxAddVertexLayout`, `_GfxAddVertexShader`, `_GfxAddPixelShader`, `_GfxLinkShader`, `_GfxBeginScene`, `_GfxSetRenderTarget` | **All 12 implemented inline in `eu4_metal_live.mm` / `metal_live_adapter.mm`** | **None** | Static RE + synthetic `live_host.mm` (no O/G/M differential) |
| `_GfxClear` (`0x15ea552`) | Yes (`engine/gfx_clear.cpp`, null-color default `(0,0,0,1)` only) | **None** (`gl/backend.c:1631` refuses incremental clear!) | Integration clear image only; no G/M rendering diff |
| `_GfxDraw` (`0x15ea789`) | **Guarded** (`engine/gfx_draw.cpp` is NOT linked into live!) | **None** | Synthetic 4×4 `engine-seam-gfx-draw` offline only |
| `_GfxSetConstantBuffer`, `_GfxForceWireframe` | **Unpatched (`retain-original`)**; `.cpp` NOT linked into live | N/A (`retain-original`) | ~1,984 LOC offline function-diff + Ghidra emulation spent on two functions that never needed replacement |

4. **Per-function Python comparators (`validation/function_compare.py`, 905 LOC) break both leanness and autonomy:**  
   `function_compare.py` hand-codes `native_depth_state` + `compare_depth_state` (`L516-829`, ~135 LOC) and `native_set_vertex_buffers` + `compare_set_vertex_buffers` (`L598-742`, ~145 LOC) alongside the legacy 414-row `constant-buffer` corpus (`L348-495`). For stateful GPU functions (`_GfxClear`, `_GfxDraw`, `_GfxDrawIndexed`, `_GfxSetTextures`, `_GfxInitializeRenderTargetTexture`, `_GfxResolve`, `_GfxPresent`), LLDB register scraping at function exit cannot even observe GPU side effects — **rendering/checkpoint-level O/G/M image comparison** over one shared `renderer/engine/` layer feeding both `renderer/gl/` and `renderer/metal/` is required.
5. **Unnecessary replacement of GL-free original code & accidental `OpenGL.framework` load:**  
   - `_GfxDestroy{Blend,DepthStencil,Rasterizer}State` are 8-instruction `operator delete` wrappers marked `retain-original`, yet `eu4_metal_live.mm` patches them and caps created states at `kCreatedStateCap = 32` (`L135`). Likewise `_GfxCreate*State` and `_GfxCreateSampler` make zero GL calls; verifying whether `InitOpenGLConversionTables` is pure CPU could allow retaining all of them unmodified.
   - `CMakeLists.txt:144-146` links `-framework OpenGL` into `libeu4-metal-live.dylib` solely to resolve the 44 `__DATA,__interpose` GL trap symbol addresses (`eu4_metal_live.mm:1715-1763`), causing `dyld` to unconditionally load `OpenGL.framework` into EU4 even while `wrapper_sdl_create_window` sets `SDL_VIDEO_EXTERNAL_CONTEXT=1` to stop SDL from loading it.

---

## 3. Remaining Autonomy Blockers (`dsh/`, `tools/`, `validation/`)

PRs #355–#357 (`A1`–`A3a`) fixed two early blockers from Stage E.3 (adding `eu4_capture` and `eu4_live_compare` to `FOREGROUND_TOOLS` in `dsh/plugin/session.js:23-27`, and adding `--live-candidate-metal` / `--live-candidate-gl` + `tools/candidate.py` so DSH can snapshot and run candidate-built dylibs). **However, three deeper structural blockers still prevent continuous unattended autonomous migration:**

1. **Per-function / per-stage trusted Python oracles block autonomous progression:**  
   - `dsh/plugin/session.js:18-20` restricts candidate commits to `renderer/`, `tests/`, `docs/knowledge/`, `CMakeLists.txt`, `requirements.txt`, and `tools/shader_translate.py`. The agent **cannot** modify `tools/original_process.py`, `tools/trace.py`, `tools/capture.py`, or `validation/function_compare.py`.
   - Yet `tools/original_process.py` (`1,121` LOC) hardcodes `ADMITTED_METAL_BOUNDARIES` (`L240`), `_DEFAULT_DESCRIPTORS` (`L675`), `_checkpoint_evidence` (`L708`, including a 4-digest historical blue-clear exception list), and `validation/function_compare.py` (`905` LOC) requires a bespoke Python function parser/comparator per `_Gfx*` function. Every frontier step therefore still forces a manual trusted-tool PR.
2. **Offline shader associations block unattended shader-dependent progress (`A5`):**  
   - `docs/plans/autonomous-reconstruction-handover.md:376` explicitly states: *"there is no maintained association builder; the historical `build_association.py` is retired... This does not block a CPU-side pilot, **but it blocks unattended progress through arbitrary shader-dependent Metal paths**."*
   - PR #353 only pre-baked an offline association for the single loading-screen shader; as soon as EU4 advances into main-menu and map effects (`CreateEffectFromFileNew` → `BuildGLSL`), autonomous execution stops dead.
3. **Runtime dependency on external legacy checkout `23e8b99c` violates `AGENTS.md §5`:**  
   - `tools/live_session.py:48` inserts `binding["procedure"]` (enforced by `dsh/run.py:331` to be a clean checkout of historical commit `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`) onto `sys.path` and runs `from automation import gfx_display, launch_lease`.
   - Furthermore, `tools/live_session.py:72-95` and `tools/original_process.py` still perform nested duplicate `settings.txt` backup/restoration, and `tools/candidate.py:22,85` rejects any non-system dynamic library dependency (`SYSTEM_DEPENDENCIES = ("/System/Library/", "/usr/lib/", "/Library/Apple/")`), which must be accounted for when linking native shader compilers (`D2`: static link `libglslang.a` + `libspirv-cross-*.a` or explicitly admit pinned libraries).

---

## 4. The Shader Translation Architectural Dead-End

`tools/shader_translate.py` (**1,303 LOC** + **597 LOC** in `tests/test_shader_translation.py`) cannot solve live EU4 shader creation:
- **Offline subprocess pipeline:** Shells out 4 times per program (`glslangValidator` validate, `-E` preprocess, `-V` SPIR-V, `spirv-cross --msl`, bypassing `tools.process`) on disk `workload.json` directories.
- **Wrong information boundary:** Requires both stages simultaneously, post-link GL driver reflection (`glGetActiveUniform` active array lengths, `glGetAttribLocation`), and draw-time render-target provenance (`flipped_samplers`) to statically rewrite `texture2D` calls and thread synthetic `bool <name>_flip` parameters through user helper functions (`L639-730`).
- **Incompatible with EU4's live `BuildGLSL`:** EU4 compiles shaders stage-by-stage (`_GfxAddVertexShader`, `_GfxAddPixelShader`, `_GfxAddVertexLayout`, `_GfxLinkShader`) across dozens/hundreds of runtime `.fx`/`.fxh` permutations and expects `SShaderOpenGL` uniform/sampler locations (`+0x1c..+0x74`) at link time without OpenGL present.
- **Brittle even offline:** Regex-based unreachable-function stripping (`L297-318`) still refuses 2 of 17 retained menu-frame programs (`prog-262`, `prog-346`, 7 draws), and `renderer/metal/backend.mm` spends **310 LOC** (`L1145-1454`) auditing SPIRV-Cross padding names (`_m<N>_pad`) to police untrusted offline JSON artifacts. Contains dead code (`_DERIVATIVE` `L79`, `_read_call` `L480-492`, `_split_arguments` `L494-507`, dead `reachable` branch `L333-337`).

**Native C++ replacement (`D2`):** Linking `glslang` + `SPIRV-Cross` directly in-process (~400–600 LOC C++) at `_GfxAdd*Shader`/`_GfxLinkShader` reflects active uniforms, attributes, and samplers directly from SPIR-V to populate `SShaderOpenGL`, and replaces draw-time `flip_v` shader recompilation with a **16-bit runtime `flip_v_mask` uniform** (one bit per sampler unit `0..15`). One native translator then serves both live EU4 and offline replay.

---

## 5. Qualification Theater & Native Host Sprawl (`validation/` 6,591 LOC)

`validation/qualify.py` (**2,212 LOC**) was not updated once across PRs #351–#361 and remains disconnected from live EU4 migration:

- **14 mandatory cases (`qualify.py:98-333`):**
  - **7 of 14 (50%)** are **4×4 (16-pixel) synthetic toys** (`synthetic-gl`, `translated-geometry`, `translated-bindings`, `ordered-gl`, `ordered-metal`, `incremental-metal-lifecycle`, `engine-seam-gfx-draw`).
  - **1 of 14 (7%)** is an emulated-original test of a 15-instruction `retain-original` CPU setter (`constant-buffer`).
  - **5 of the 6 `original-eu4` cases** (`offscreen`, `offscreen-isolated-capture`, `offscreen-metal-translated`, `incremental-metal-draw-{x86_64,arm64}`) all execute **the exact same single draw call** (`0xed7ba9`, 864×558).
  - **The 6th (`sprite`)** uses a handwritten Metal shader (`shaders.metal`) with an unknown original cull mode.
  - **0 of 14** qualify any live Metal or live reconstructed-GL code (`E.3`/`A1–A4.2`).
- **Governance & fragility overhead:**
  - **Seatbelt theater (`288` LOC):** `validation/worker.py` (131 LOC) + `qualify.py:1243-1340` (`otool -L` closure, 98 LOC) + `tests/test_qualification.py:270-328` (59 LOC) maintain deprecated `/usr/bin/sandbox-exec` rules with private Apple IOKit names even though `docs/architecture.md` concedes agent-wide read isolation is not established and trusted/candidate code share an address space.
  - **Self-referential file hashing & C-source scraping (`qualify.py:65-96, 664-798`):** `TYPED_FIXTURE_SOURCES` hardcodes SHA-256 hashes of sibling files `validation/lifecycle_fixture.h` and `validation/host.mm` inside `qualify.py` (redundant under `--validator-commit`), and `_extract_c_shader` parses C++ literals via `ast.literal_eval`.
  - **CMake duplication (`qualify.py:381-398, 430-527`, 116 LOC):** Hand-rolls `clang++` commands that drift from `CMakeLists.txt`.
  - **Host-specific pins (`qualify.py:112-113, 128-130, 145-148`):** Hardcodes `"macos_build": "26A434"` and `"Apple M5 Max"` / `"2.1 Metal - 91.7"`.
- **7+ native test/validation binaries (`CMakeLists.txt`), violating `AGENTS.md §11`:**
  1. `validation/host.mm` (988 LOC: **696 LOC = 70.4%** are embedded synthetic 4×4 C++ unit tests duplicating `direct_workload.mm`)
  2. `validation/live_host.mm` (**1,728 LOC**: misplaced in `validation/`, never called by `qualify.py`)
  3. `tests/direct_workload.mm` (**2,652 LOC**: includes a 9-fn-ptr `IncrementalAdapter` virtual dispatch violating `docs/architecture.md:195`; 0% authentic EU4)
  4. `validation/function_host.cpp` (11 LOC + 233 LOC `function_adapters.cpp`)
  5. `validation/trace_host.cpp` (58 LOC, built twice: release + `-debug`) + `validation/trace_fixture.cpp` (63 LOC, built twice) + `validation/trace_display.cpp` (3 LOC)
  6. Ad-hoc runtime `clang++` compilation of `live_probe.cpp` inside `tests/test_live.py` on every test run.

---

## 6. Latent Live Performance & Scalability Bottlenecks

Even after shaders and remaining `_Gfx*` functions are unblocked, `renderer/metal/backend.mm` (4,097 LOC) and `renderer/live/` carry structural bottlenecks inherited from 1-draw offline replay:

| Location | Current Behavior | Impact on Real EU4 Frames (~300+ draws/frame) |
| --- | --- | --- |
| `renderer/live/eu4_metal_live.mm:135` | Fixed `kCreatedStateCap = 32` for created state headers | **Hard fail-stop** as soon as EU4 creates >32 blend/depth/raster states |
| `renderer/metal/backend.mm:2843-2968` | Creates and ends a **new `MTLRenderCommandEncoder` per single draw** | Severe Apple Silicon TBDR load/store tile churn (~300+ render passes/frame) |
| `renderer/metal/backend.mm:2982-3038` | Splits combined color + depth/stencil clear into **2 render passes** | Unnecessary extra render pass per clear |
| `renderer/metal/backend.mm:2010-2039, 2406-2425` | Allocates uncached `MTLSamplerState` and `MTLDepthStencilState` **on every draw** (while `adapter->depth_state` created in `_GfxInit` is never bound!) | Heavy per-draw driver allocation churn |
| `renderer/metal/backend.mm:2238-2243` | Linear O(N) scan of `std::vector<Eu4MetalPipelineEntry>` comparing nested vectors | Scales poorly across hundreds of PSOs |
| `renderer/metal/backend.mm:3844-3978` | Constructs a temporary `Eu4Workload synthetic` struct and re-runs full validation + `NSMutableData` alloc on every draw | Heavy per-draw CPU/heap overhead |
| `renderer/live/metal_live_adapter.mm` | Linear O(N) `std::vector` scans on buffer/texture/shader handle lookups | O(N²) lookup overhead with thousands of EU4 resources |

---

## 7. Documentation Drift and Workspace Decay

- **Self-contradicting & stale documentation (15+ verified contradictions on `origin/redevelopment`):**
  - `docs/status.md` (`2,066` lines) contradicts itself on the same page: `L1879` and `L2048` still claim *"No incremental clear and no general dynamic program or target creation"* despite E.2a/E.3b/A4.1b at the top of the file; `L1970` still names Stage E.1 (`0032129b`) as the authoritative 14-case qualification instead of E.2a (`b7d1ade3`) / `951c4e45`.
  - `README.md:254` still claims *"the ten cases in `validation/qualify.py`"* instead of 14.
  - `docs/workload.md:204` claims *"Metal refuses [cube resources]"* (contradicting `architecture.md` and `metal/backend.mm:1753`); `L218-219` (*"RGBA8 scope"*) contradicts `L646-647` (*"RGBA8/BGRA8, RGBA16F or BC3"*); `L367, 377-382` contradict `shader_translate.py`'s actual cube/explicit-LOD/derivative support.
  - `docs/knowledge/renderer/README.md:21` cites a withdrawn DXT5-bug finding that `compressed_textures.md` explicitly retracted; `docs/knowledge/renderer/metal.md` contradicts itself between `L103-105`/`L257-262` and `L144-166`.
  - `docs/knowledge/gfx/README.md:11`, `_GfxSetConstantBuffer.md:35`, and `historical_coverage.md:7-8` contain broken relative links.
- **Tracked legacy payload & template bloat:** `docs/knowledge/functions/_GfxSetConstantBuffer/pilot/observations-2026-10-18.json` (`2,707` lines, 68 KB) is still tracked in Git with zero code/test references, violating `docs/evidence.md:643` (*"never payloads"*). 80 of 92 `_Gfx*` dossiers remain identical 34-line generated scaffolds.
- **~137 GB of untracked/ignored legacy clutter in the primary checkout:** `.local/` (134 GB, 357,613 files, un-gitignored), `results/` (1.2 GB), `analysis/` (651 MB), `artifacts/`, `fixtures/`, `oracle/`, `campaigns/`, hidden legacy `__pycache__` directories (`benchmark/`, `automation/`, `reverse_engineering/`, `reconstruction_trace/`, `tooling/`, `tests_agent/`), untracked `tests/border_loop_*`, a zero-byte stray file `./-l`, **408 local branches** (326 merged), **339 remote branches**, and **162 registered git worktrees** (76 prunable, 68 under `.local/worktrees/` consuming 11.73 GiB).
