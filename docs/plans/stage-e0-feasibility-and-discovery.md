# Stage E.0 — Decoupled Feasibility and Discovery

**Status:** E.0a–E.0d research complete within the scopes below. Downstream implementation and live execution require their existing approvals.

- [E.0a](../knowledge/gfx/e0a-draw-abi.md) establishes the retained first-draw ABI and scoped offline draw-seam contract for E.1.
- [E.0b](../knowledge/renderer/e0b-shader-discovery.md) establishes the initial shader admission design for the retained interfaces, artifact joins and per-program loader bound. E.3b still verifies the first live shader path and header readers.
- [E.0c](../knowledge/renderer/e0c-profiler-availability.md) verifies Rosetta profiler and timestamp signal. Representative performance measurements, timing coverage and observer overhead remain Step 2 work.
- [E.0d](../knowledge/gfx/e0d-live-patching-abi.md) establishes static patching and dispatch feasibility for the pinned startup scope. E.3a still verifies runtime Rosetta enforcement and operational teardown.

**Roadmap base:** `dd523c37`. PR #341 accepted the roadmap at merge
`8110e76b`. PR #342 accepted E.0a at merge `9aa31e18`, the shared E.0b–E.0d research code baseline. The diff between the roadmap base and the research baseline changes documentation only.

Bounded live-session authorization under `AGENTS.md` §12 applies to any original-EU4 observation run.

---

## 1. Four Decoupled Discovery Tracks (Resolves S01, S04, S16)

Each track blocks **only** the specific downstream milestone that consumes its output:

| Track | Question Answered | Consumed By / Blocks |
| --- | --- | --- |
| **E.0a** | Select one admitted authentic draw (starting from `offscreen-isolated-capture`, caller `0xed7ba9`, `glDrawArrays(5, 0, 4)`, 864×558 RGBA8 texture 447). Establish every `Eu4DrawOperation` field source, vertex-layout-to-engine-slot mapping (T02), constant-buffer vs. ordinary-uniform vs. `Eu4Program.constants` semantics, retained-uniform requirements (S06, T03), and deliver the **finalized E.1 interface and acceptance scope** (restricting scope honestly or reporting a blocker where evidence is insufficient). | **Stage E.1** (sole E.1 prerequisite; read-only from retained evidence) |
| **E.0b** | Iteratively inventory shader sources, linked interfaces, and draw-time texture-origin (`flip_v`) bindings for the first live shader-dependent checkpoint, starting from **retained acquisition evidence** (S01). Explicitly establish all four E.3b live shader prerequisites (U09): (1) original GLSL source byte ownership & digest verification for `Eu4Program`, (2) linked-interface metadata & `_GfxLinkShader` postconditions (`0x78`-byte shader object — S02), (3) offline artifact lookup inventory inside `prepared_program_dir`, and (4) explicit admitted `uniform_bound` for extracted `load_program_document` (replacing offline future-op scanning). Also check draw-time orientation switches (S03). | **Stage E.3b** (does **not** block E.1 or E.3a) |
| **E.0c** | Verify which host profiling tools (`sample`, `xctrace`, Metal GPU timestamps, `mach_absolute_time()`) yield usable signal on an x86-64 process under Rosetta on the current host. | **Step 2** (does **not** block E.1–E.3) |
| **E.0d** | Establish the static live ABI and x86-64 patching/trampoline design for the E.3a patch set (`_GfxGetGraphicsSettings`, `_GfxInit`, `_GfxSet*State`, `_GfxShutdown`, `_GfxReset`, `_GfxOnResetMasterContext`) plus dispatch-form classification (direct GL imports, SDL-GL imports, resolver pointers, unreplaced `_Gfx*` entries) for the fail-stop boundary (S15, S16). Static verification does not prove runtime execution under Rosetta—that requires E.3a's authorized execution control. | **Stage E.3a** (does **not** block E.1 or E.2) |

---

## 2. E.0b Shader Acquisition Limits and Live Interface Strategy (Resolves S01, S02, S03)

### 2.1 Honest Scope of Existing Acquisition (`docs/status.md`)
Per `docs/status.md`, continuous acquisition at `dd523c37` has incomplete startup capture (a texture allocation reached a different CGL context before the first captured submission, and program link lifetimes across context transitions remain unestablished). E.0b therefore separates three distinct outcomes:

| Discovery Outcome | Support at `dd523c37` | E.0b Action |
| --- | --- | --- |
| Inventory shader sources & linked interfaces from retained captured draws | **Established** within captured scope | Run first; reuse `tools/shader_translate.py` directly. |
| Observe additional shader variants during bounded rendering | **Partially established** | Use only if retained draws do not cover E.3b's selected checkpoint. |
| Establish complete startup shader creation/link lifetimes | **Not established** | Do **not** expand into a broad acquisition project; propose a narrow capture extension only if live bring-up proves it necessary. |

### 2.2 Live Linked Shader Interface Without Original GL Reflection (S02)
`_GfxLinkShader` (`0x15eb884`) delegates to `SShaderOpenGL::LinkProgram`, which cannot run after exclusive Metal takeover.
- **Lean live strategy:** Resolve observed shader source digests (`vertex_sha256`, `fragment_sha256`, plus any proven engine-visible link inputs) against offline-prepared translated artifacts carrying verified original active-interface metadata. Refuse unseen or ambiguous interfaces; do **not** embed a runtime GLSL reflection engine.
- **Engine-visible postconditions:** E.0b must confirm which fields of the `0x78`-byte shader object (`docs/knowledge/gfx/types.md`) and return values of `_GfxLinkShader` are read by subsequent engine code so E.3b reproduces them faithfully.

### 2.3 Two-Tier Identity and Multi-Variant Shader Lifecycle (S03)
Because `tools/shader_translate.py:_program_interface` derives `flip_v` sampler orientation from draw-time texture bindings, and `Eu4MetalProgram` (`renderer/metal/backend.h`) stores one orientation per canonical program index:
- **Linked engine shader identity** (at `_GfxLinkShader`): `(engine_shader_ptr, link_generation, vertex_sha256, fragment_sha256)`.
- **Executable translated variant identity** (checked at draw time whenever bound texture origins change, not solely once per shader lifetime): `linked_identity + flip_v_units + canonical translator options/toolchain`.
- **Canonical mapping:** `(engine_shader_ptr, link_generation, flip_v_units) -> canonical_program_index` in `renderer/metal/backend.h`.
  - If E.0b confirms that the E.3b/E.3c scope never switches a shader between uploaded and render-target textures on the same sampler unit, E.3 initially enforces **one variant per `(engine_shader_ptr, link_generation)` and explicitly refuses any orientation switch** (`EU4_UNSUPPORTED`). Multi-variant registration (`N` canonical program indices owned by one engine shader object, all retired together on relink or shader destroy) is activated only when an observed scope actually switches orientations.
- **Four distinct artifact states (never conflated):** (1) offline translation succeeded, (2) structural admission passed, (3) native Metal compilation verified, (4) rendering behavior independently qualified.

---

## 3. Function / Capability Classification & LOC Accounting

| Item | Classification | Location / Owner |
| --- | --- | --- |
| `tools/shader_translate.py` (`_program_interface`) | **Existing verified** | `tools/shader_translate.py` (reused verbatim; no new dataclasses) |
| Static dossiers & contracts | **Existing verified** | `docs/knowledge/gfx/*`, `docs/knowledge/functions/*` |

**LOC & retirement accounting (`AGENTS.md` §8):**
- **Added:** `0` production, enabling, or test source LOC (Markdown knowledge notes only; no permanent Python research schemas).
- **Removed:** `0` LOC. **Net:** `0` LOC. **Deployment closure impact:** `0` LOC.

---

## 4. Original discovery work orders

### E.0a — First Draw & `_GfxDraw` ABI (Complete)
```text
Base and objective:
  origin/redevelopment at dd523c37. Produce docs/knowledge/gfx/e0a-draw-abi.md
  selecting one admitted authentic draw for E.1, mapping every Eu4DrawOperation
  field to its verified source or explicit fixture input, and resolving CB-slot
  vs ordinary-uniform vs constant-block & retained-value semantics (S06).
Scope and owner:
  Read-only inspection of docs/knowledge/gfx/*, renderer/workload.h,
  renderer/metal/backend.mm, renderer/engine/gfx_set_constant_buffer.hpp, and
  retained offscreen-isolated-capture / sprite workloads. 0 source LOC.
Evidence and resources:
  Retained repository evidence and static dossiers only. No live launch needed.
Verification:
  Cross-check every Eu4DrawOperation field against renderer/workload.h and
  metal draw preparation; mark any unverified binary field explicitly unknown.
Stop/report:
  Report confirmed base SHA, selected draw, complete field-provenance & CB
  semantics table, finalized E.1 interface & acceptance scope, or exact blocker.
```

### E.0b — Scoped Shader & Variant Discovery (Parallel; E.3b Prerequisite)
```text
Base and objective:
  origin/redevelopment at dd523c37. Produce docs/knowledge/renderer/e0b-shader-discovery.md
  inventorying shader sources, linked interfaces, draw-time flip_v orientation
  switches, and _GfxLinkShader engine-visible postconditions for E.3b's scope.
Scope and owner:
  Start strictly from retained acquisition evidence + tools/shader_translate.py
  + docs/knowledge/gfx/shaders/_GfxLinkShader.md. 0 maintained source LOC.
Evidence and resources:
  Retained captures first; request narrow acquisition extension only if retained
  evidence cannot cover the first E.3b draw.
Verification:
  Test every observed program through tools/shader_translate.py; classify each
  into translated / refused / interface-incomplete; record orientation switches.
Stop/report:
  Report unique linked shaders vs flip_v variants, original GLSL source-byte
  ownership, offline artifact lookup format, admitted live uniform_bound,
  whether single-variant refusal suffices for E.3b, and _GfxLinkShader postconditions.
```

### E.0c — Rosetta Profiler Availability (Parallel; Step 2 Prerequisite; Ready Now)
```text
Base and objective:
  origin/redevelopment at dd523c37. Produce docs/knowledge/renderer/e0c-profiler-availability.md
  verifying actual usable signal from sample, xctrace, Metal GPU timestamps,
  and mach_absolute_time() on an x86-64 process under Rosetta on this host.
Scope and owner:
  Read-only host verification using existing OS commands against an x86-64 test
  process (or authorized EU4 process). 0 maintained source LOC; no installs.
Evidence and resources:
  Current host OS/Xcode tools and an x86-64 Rosetta process.
Verification:
  Capture actual sample/xctrace output or exact OS/permission failure messages;
  never report binary presence as verified Rosetta signal.
Stop/report:
  Report tool paths, verified signal vs errors, observer overhead notes, and
  whether external tools suffice for Step 2 A/B/A trials.
```

### E.0d — Live ABI & x86-64 Patching Verification (Parallel; E.3a Prerequisite)
```text
Base and objective:
  origin/redevelopment at dd523c37. Produce docs/knowledge/gfx/e0d-live-patching-abi.md
  verifying pinned entry bytes, image-base/RVA resolution, System V ABI
  registers/returns, trampoline/icache/mprotect rules for the E.3a patch set,
  and GL dispatch-form classification (direct, SDL-GL, resolver, unreplaced _Gfx*).
Scope and owner:
  Read-only inspection of docs/knowledge/gfx/metal-init-interface.md,
  inventory.md, sealed binary dossiers, and historical bootstrap evidence.
  0 maintained source LOC.
Evidence and resources:
  Pinned EU4 executable metadata and existing static/historical dossiers.
Verification:
  Confirm exact instruction lengths/prologues, stack alignment, whether call-
  through is needed, and concrete fail-stop coverage per GL dispatch form.
Stop/report:
  Stop if any E.3a entry prologue or indirect-call site cannot be safely
  patched or trapped; report exact RVAs, ABI contracts, and E.3a readiness.
```
