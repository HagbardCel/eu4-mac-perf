# PR #341 Architectural Review Reconciliation (R01–R34, S01–S27, T01–T18)

**Base revision:** `origin/redevelopment` at `dd523c37`  
**Review 1 head:** `661b68362a08c6bfc14b271685b803db2501d72d` (`R01–R34`)  
**Review 2 head:** `267a35a6218dfe960b8b6cf28580ae8e758bbe9c` (`S01–S27`)  
**Review 3 head:** `8749b52fb4601d1139976444d2610bb4942e552f` (`T01–T18`)

## Convergence Status: Full Agreement Reached Across All Reviews

- **Overall architecture, scientific methodology, demand-driven sequencing, and previous rationales (`R31`, `R34`):** Approved.
- **Third review localized findings (`T01–T18`):** **All 18 of 18 findings verified against `dd523c37` and fully incorporated.** No unresolved disagreements remain.

---

## 1. Third Review Reconciliation Table (T01–T18)

| ID | Stage | Disposition | Exact Corrected Section | Remaining Evidence Dependency | First Affected Milestone | LOC / Build-Closure Impact |
| --- | --- | --- | --- | --- | --- | --- |
| **T01** | E.1 | **Agreed** | `stage-e1` §2.1, §2.2, §3.1 (removed `../metal/backend.h` include; pure-C++ capacities) | E.0a confirms uniform count/byte bounds | Stage E.1 | Removes Metal framework dep from `renderer/engine/` (`0` LOC). |
| **T02** | E.1 | **Agreed** | `stage-e0` §1, `stage-e1` §2.1 & §3.1 (`GfxAttributeLayout` slot + element offset; slot-0 initial domain) | E.0a establishes slot/stride/offset mapping for selected draw | Stage E.1 | No change to estimate (keeps scope single-slot if supported). |
| **T03** | E.1 | **Agreed** | `stage-e1` §2.1 & §3.1 (`GfxRetainedUniforms` engine-owned state updated in `commit_state`; headers marked **Provisional**) | E.0a settles whether effective uniforms persist past CPU source mutation | Stage E.1 | Finalized post-E.0a. |
| **T04** | E.1 | **Agreed** | `stage-e1` §2.1 & §4 (ordinary-uniform fixture, not mutable `Eu4Program.constants`; conditional 5-step mutable-source control) | E.0a confirms ordinary-uniform vs. constant-block usage | Stage E.1 | Avoids unbudgeted constant-block backend changes. |
| **T05** | E.1 | **Agreed** | `stage-e1` §4 (4 concrete single-arch mandatory cases, `COMPILERS` + mode dispatch, trusted `compare_pixels()` verification) | Operator approval of validator revision | Stage E.1 | `+10` LOC in `qualify.py`; avoids multi-arch framework. |
| **T06** | E.1 | **Agreed** | `stage-e1` §1, §3.2, §4, §5 (omitted `eu4_replay_gl_incremental` & GL build changes until consumed) | None | Stage E.1 | **Reduces** E.1 net estimate from `+440–610` to `+410–575` LOC. |
| **T07** | E.2 | **Agreed** | `stage-e2` §2.2, §3, §4 (explicit `EU4_ATTACHMENT_UNDEFINED` with independent color/depth/stencil flags; conservative clear-first rule) | None | Stage E.2a-dyn | Included in E.2a-dyn (`+335–480` net LOC). |
| **T08** | E.2 | **Agreed** | `stage-e2` §2.1, §2.2, §3; `stage-e3` §2.5 (adapter owns persistent empty seed; deep-copy all nested program pointers; extract allocation from `prepare_targets`) | None | E.2a-seed / E.2a-dyn / E.3a | Reuses `prepare_targets` logic; avoids duplicate allocator. |
| **T09** | E.2 | **Agreed** | `stage-e2` §2.2 & §3 (`target->color_texture == -1` precondition + explicit `bool sampleable` + `INT32_MAX` & `uint32_t` bounds) | None | Stage E.2a-dyn | No LOC change. |
| **T10** | E.2/E.3 | **Agreed** | `stage-e2` §2.2, `stage-e3` §2.4 & §3 (`eu4_live_metal_register_linked_shader`; explicit initial refusal of shader destroy/relink until demanded) | E.0b confirms `0x78` shader fields & whether E.3b/E.3c relinks | Stage E.3b | Avoids speculative `destroy_program` until needed. |
| **T11** | E.3 | **Agreed** | `stage-e3` §2.4 & §3 (replaced 10-ptr vtable with ordinary direct transactional C functions returning `Eu4Status`) | None | Stage E.3a | **Reduces** `metal_live_adapter` by ~`30–40` LOC. |
| **T12** | E.3 | **Agreed** | `stage-e3` §2.1 (bounded 4-row dispatch table; no blanket `dlsym` trap; zero observed trapped calls vs. proven exclusion) | E.0d audits reached dispatch forms | Stage E.3a | No LOC change. |
| **T13** | E.3 | **Agreed** | `stage-e3` §2.3 & §3 (corrected ownership of `eu4_io_read_file`, `metal_prepare_readback`, `eu4_workload_load`; added `adapter_metal_common.mm` to `CMakeLists.txt` & `qualify.py`) | Operator approval of validator `compile_metal` update | Stage E.3a | Repo relocation `0` net; live deployment closure explicitly tracks newly linked shared units. |
| **T14** | E.3 | **Agreed** | `stage-e3` §2.2, §3, §4, §5 (separated reusable BetterDisplay process owner from GL `tools/capture.py`; thin live-Metal launch wrapper) | None | Stage E.3a | Adds honest `+80–120` enabling LOC in `tools/`. |
| **T15** | E.3 | **Agreed** | `stage-e3` §2.6 & §3 (`Eu4LiveCheckpointSelector` matching reached op + `omit_selected_op`; explicit transfer contract + locked `addPresentedHandler:` & bounded shutdown drain) | None | Stage E.3b / E.3c | Included in E.3b/E.3c envelopes. |
| **T16** | E.3/E.4/F | **Agreed** | `stage-e3` §4, `stage-e4` §2.1 & §4 (payload-level input equivalence table; single witness built in E.3b & reused in Phase F; live present != faithful frame) | Deterministic/matched-input scene selection | Stage E.3b / Phase F | **Eliminates** `+90–150` LOC double-counting between E.3b and Phase F. |
| **T17** | Step 2 | **Agreed** | `stage-step2` §2.2, §3, §5 (`ExperimentContract`, receipt-derived `aa_calibration_blocks`, consistent acceptance rule, external profilers evidence-dependent) | E.0c host profiler verification | Step 2 | Deferred until first optimization experiment (`0` LOC now). |
| **T18** | Overall | **Agreed** | `README.md`, `stage-e2` §1/§4/§5, `stage-e3` §4, `stage-e4` §4 (split E.2a-seed from E.2a-dyn; deduplicated witness; removed GL adapter & vtable; separated repo net vs. live deployment closure) | Linker map measurement at E.3a | Stage E.2a-seed / E.3a | Reconciled total envelope (`+1,985–2,925` incl. live launcher; E.2a-seed only `+60–90` before E.3a). |

---

## 2. Prior Review Closure (`R01–R34` and `S01–S27`)

- **Review 1 (`R01–R34`):** All 34 findings resolved; both disagreement rationales (`R31` deferred timing probe + GPU span vs. sum distinction; `R34` 6-point function-header completeness standard) accepted.
- **Review 2 (`S01–S27`):** All 27 findings agreed and incorporated in `8749b52`, with remaining concrete interface implications closed by `T01–T18` above.

---

## 3. Remaining Evidence-Dependent Unknowns (Gated by Planned Investigations)

| Unknown | Investigation | First Affected Milestone |
| --- | --- | --- |
| Selected draw's vertex-slot mapping, CB vs. ordinary-uniform representation, and effective-uniform retention | **E.0a** (ready now, `0` source LOC) | Stage E.1 (`gfx_draw.hpp` provisional until E.0a) |
| `_GfxClear` flag/mask/depth-stencil source & `_GfxSetViewPort` dword order | Sealed instruction check | Stage E.2b |
| E.3a patch-set entry bytes, prologues, call-through need, fallback texture format, sample-record fields, and reached GL dispatch routes | **E.0d** (ready now, `0` source LOC) | Stage E.3a |
| Whether E.3b/E.3c switches texture origin per shader & `_GfxLinkShader` `0x78` object postconditions | **E.0b** (retained evidence first, `0` source LOC) | Stage E.3b |
| Whether host `sample`/`xctrace` yield automated per-frame Rosetta metrics | **E.0c** (ready now, `0` source LOC) | Step 2 |
