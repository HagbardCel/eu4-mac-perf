# PR #341 Architectural Review Reconciliation (R01–R34, S01–S27, T01–T18, U01–U15)

**Base revision:** `origin/redevelopment` at `dd523c37` (`36,030` maintained LOC; historical architectural complexity target `29,500` LOC retained for visibility alongside operator-approved scientific exceptions)  
**Review history:** `661b6836` (`R01–R34`) → `267a35a6` (`S01–S27`) → `8749b52f` (`T01–T18`) → `a51083ca` (`U01–U15`)

## Convergence Status: Full Agreement Reached — Ready for Approval & E.0 Execution

- **Overall architecture, scientific philosophy, E.0 discovery tracks, E.4/F architecture, Step 2 architecture, and earlier rationales (`R31`, `R34`):** Approved.
- **Fourth review findings (`U01–U15`):** **All 15 of 15 findings verified against `dd523c37` and incorporated locally.** No unresolved disagreements remain.

---

## 1. Fourth Review Reconciliation Table (U01–U15)

| ID | Stage | Disposition | Exact Corrected Location | Implementation Owner | Affected Milestone | Remaining Evidence Dependency |
| --- | --- | --- | --- | --- | --- | --- |
| **U01** | E.1 | **Agreed** | `stage-e1` §4 & §6 (`CMakeLists.txt` `eu4-metal-host`, `COMPILERS` + `RUNNERS`, pinned expected images) | `CMakeLists.txt`, `validation/qualify.py` | Stage E.1 | Operator approval of validator revision |
| **U02** | E.1 | **Agreed** | `stage-e1` §3.2 (reuse `adapter_metal.mm` helpers; single-draw incremental replay scope) | `renderer/adapter_metal.mm` | Stage E.1 | None |
| **U03** | E.2 | **Agreed** | `stage-e2` §1, §2.1, §4, §5 (audit `metal_prepare` null/0 ranges; verify empty-context sampled-texture create/retire) | `renderer/workload.{h,mm}`, `renderer/metal/backend.mm` | Stage E.2a-seed | Operator approval of validator revision |
| **U04** | E.2 | **Agreed** | `README.md`, `stage-e2` §1, §2.3, §4, §5 (moved native canonical incremental clear `prepare_clear_op`/`execute_clear_op` into **E.2a-dyn**; kept sealed `_GfxClear` ABI in **E.2b**) | `renderer/metal/backend.mm` | Stage E.2a-dyn / E.2b | Sealed `_GfxClear` ABI only gates E.2b |
| **U05** | E.2 | **Agreed** | `stage-e2` §2.1 & §4 (authoritative runtime descriptor accessors across all consumers + pointer-stable owned program records) | `renderer/metal/backend.mm` | Stage E.2a-dyn | None |
| **U06** | E.2 | **Agreed** | `stage-e2` §2.2 & §3 (exposed shared `eu4_workload_admit_{program,target}`; `EU4_ATTACHMENT_UNDEFINED` incremental-only; creation vs. post-upload runtime metadata) | `renderer/workload.{h,mm}`, `renderer/metal/backend.mm` | Stage E.2a-dyn | Operator approval of validator revision |
| **U07** | E.2/E.3 | **Agreed** | `stage-e2` §2.2, `stage-e3` §2.4 & §3 (reserve-before-allocate registry; normal destroy via `EU4_OP_{BUFFER,TEXTURE}_DESTROY`; sticky-failure on `create_{buffer,texture}`; pre-`reserve` atomic publish) | `renderer/metal/backend.mm`, `renderer/live/metal_live_adapter.mm` | Stage E.2a-dyn / E.3a / E.3b | None |
| **U08** | E.3 | **Agreed** | `stage-e3` §2.4 & §3 (single unified registry record for `0x44` texture/target header retiring both aliases) | `renderer/live/metal_live_adapter.{h,mm}` | Stage E.3b | Recover original `_GfxDestroyTexture`/`_GfxClearTexture` route before replacing |
| **U09** | E.0/E.3 | **Agreed** | `stage-e0` §1 & §4 (E.0b), `stage-e3` §2.3, §2.4, §3 (marked shader registration/resolution **Provisional pending E.0b**: GLSL bytes, linked metadata, artifact inventory, live `uniform_bound`) | `renderer/adapter_metal_common.{h,mm}`, `renderer/live/` | Stage E.3b | **E.0b** delivers all four prerequisites |
| **U10** | E.3 | **Agreed** | `stage-e3` §1, §2.3, §2.5, §4, §5 (E.3a limited strictly to init + fallback texture + GL guards + launch; shader loader & full registry deferred to E.3b; lazy default target at first default-target op) | `renderer/live/` | Stage E.3a / E.3b | None |
| **U11** | E.3 | **Agreed** | `stage-e3` §2.2, §3, §4, §5 (generalized `tools/original_process.py:run_capture` with protocol predicate + Metal config/report; distinct `_GfxShutdown` vs. external termination reporting) | `tools/original_process.py` | Stage E.3a | None |
| **U12** | E.3 | **Agreed** | `stage-e3` §1, §2.6, §4, §5 (ARC-retained callback-owned `Eu4PresentRecord`; explicit `metal_incremental_complete` per frame; consecutive `frame_id` N/N+1 + retained-resource verification) | `renderer/live/metal_live_adapter.mm` | Stage E.3c | None |
| **U13** | E.3/F | **Agreed** | `stage-e3` §1, §2.6, §5; `stage-e4` §2.1 (integration vs. causally qualified checkpoint for undefined targets; prior depth/stencil correspondence; 4-tier milestone evidence table) | `renderer/live/`, Phase F acceptance | Stage E.3b / Phase F | None |
| **U14** | Step 2 | **Agreed** | `stage-step2` §2.1, §2.2, §4, §5 (`verdict == "pass"` + all mandatory rendering & function cases `status == "exact"`; explicit tail-regression policy choice before first experiment) | Step 2 experimental contract | Step 2 | Predeclared before first Step 2 trial |
| **U15** | Overall | **Agreed** | `README.md`, `stage-e2` §4, `stage-e3` §4, §2 below (reconciled exact aggregate LOC arithmetic across all stages) | Planning ledger (`docs/plans/`) | All stages | Each stage approved individually under `AGENTS.md` §8 |

---

## 2. Verified Aggregate LOC Arithmetic (Resolves U15)

All stage ranges below are exact sums of their component estimates (planning estimates only, not approved ceilings; excludes unestimated E.4 capability gaps and individual Step 2 optimization PRs):

| Stage | Added LOC | Removed LOC | Net LOC | Projected Census (from `36,030`) |
| --- | ---: | ---: | ---: | ---: |
| **E.0 (a/b/c/d)** — Discovery | `0` | `0` | `0` | `36,030` |
| **E.1** — Engine seam & 4 mandatory Metal cases | `410–575` | `0` | `+410–575` | `36,440–36,605` |
| **E.2a-seed** — Usable empty context & fallback texture test | `70–110` | `0` | `+70–110` | `36,510–36,715` |
| **E.2a-dyn** — Dynamic lifecycle & native incremental clear | `375–540` | `0` | `+375–540` | `36,885–37,255` |
| **E.2b** — Sealed-ABI `_GfxClear` & setters | `160–250` | `0` | `+160–250` | `37,045–37,505` |
| **E.3a** — Exclusive init, GL guards & generalized launch | `610–870` | `0` | `+610–870` | `37,655–38,375` |
| **E.3b** — Checkpoint, shared extraction, registry & witness | `330–480` | `0` | `+330–480` | `37,985–38,855` |
| **E.3c** — Presentation (`Eu4PresentRecord`) & multi-frame | `140–210` | `0` | `+140–210` | `38,125–39,065` |
| **Subtotal through E.3c** | **`2,095–3,035`** | **`0`** | **`+2,095–3,035`** | **`38,125–39,065`** |
| **Step 2** — Conditional analysis & timing tooling | `80–260` | `0` | `+80–260` | `38,205–39,325` |
| **Total (through E.3c + conditional Step 2 tooling)** | **`2,175–3,295`** | **`0`** | **`+2,175–3,295`** | **`38,205–39,325`** |

---

## 3. Ready-to-Execute Discovery Gates (`0` Source LOC)

All four read-only/host discovery tracks in [stage-e0-feasibility-and-discovery.md](stage-e0-feasibility-and-discovery.md) are approved in design and ready for immediate execution upon operator sign-off: **E.0a** (finalizes E.1), **E.0b** (retained-evidence shader & loader inputs for E.3b), **E.0c** (Rosetta host profiler check for Step 2), and **E.0d** (static ABI & patching design for E.3a).
