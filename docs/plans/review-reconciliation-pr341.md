# PR #341 Architectural Review Reconciliation (R01–R34, S01–S27, T01–T18, U01–U15, V01–V07)

**Base revision:** `origin/redevelopment` at `dd523c37` (`36,030` maintained LOC; historical architectural complexity target `29,500` LOC retained for visibility alongside operator-approved scientific exceptions)  
**Review history:** `661b6836` (`R01–R34`) → `267a35a6` (`S01–S27`) → `8749b52f` (`T01–T18`) → `a51083ca` (`U01–U15`) → `9043b4b7` (`V01–V07`)

## Convergence Status: Architecturally Approved & Ready to Merge

- **Overall architecture, scientific methodology, demand-driven sequencing, leanness, E.0 discovery plans, and earlier rationales (`R31`, `R34`):** Approved.
- **Final pre-merge consistency findings (`V01–V07`) + minor terminology cleanups:** **All 7 of 7 findings verified and resolved in place.** No disagreements or open architectural blockers remain; PR #341 is ready for merge so read-only E.0 discovery can begin.

---

## 1. Fifth Review Final Consistency Table (V01–V07)

| ID | Stage | Disposition | Exact Corrected Location | Notes |
| --- | --- | --- | --- | --- |
| **V01** | E.3 | **Agreed** | `stage-e3` §2.4 & §4 (replaced stale post-alloc mapping-fail rollback test with reserve-before-allocate controls; replaced `eu4_live_metal_destroy_texture` with `eu4_live_metal_destroy_texture_or_target`) | Matches reserve-before-allocate design cleanly. |
| **V02** | E.3/F | **Agreed** | `stage-e3` §4, `stage-e4` §3 (made E.3b omission verification conditional on defined pre-op storage; renamed Phase F matrix row to *First causally qualified rendering checkpoint*) | Matches E.3b work order & undefined-target semantics. |
| **V03** | E.3 | **Agreed** | `stage-e3` §2.6 (restored 5-step prepare → boundary check → encode → post-`EU4_OK` commit → observe sequence and explicit 3-outcome planned/preflight/terminal contract) | Prevents premature commit assumptions. |
| **V04** | E.2/E.3 | **Agreed** | `stage-e2` §2.2 & §5, `stage-e3` §2.6 & §4 (preserved `check_target_supported` native checks on dynamic targets; defined flags driven strictly by effective encoded clears incl. masks/`depth_write`/scissor; presentation refuses undefined color) | Zero new architecture; exact acceptance rules. |
| **V05** | E.1/E.2 | **Agreed** | `stage-e1` §4, `stage-e2` §4 & §5 (explicit runner extension for omission on pinned incremental workloads in `run_metal_draws`; progressive expansion of trusted `incremental-metal-lifecycle` across E.1 → E.2a-seed → E.2a-dyn) | Independently qualifies newly added dynamic capabilities. |
| **V06** | E.3 | **Agreed** | `stage-e3` §3 & §5 (added `CMakeLists.txt` x86-64 `libeu4-metal-live.dylib` target & framework closure to E.3a; marked `Eu4LiveMetalConfig`/`Eu4LiveMetalReport` & Metal launch protocol as E.3a finalization gate) | Complete E.3a build & launch prerequisite gate. |
| **V07** | Step 2 | **Agreed** | `stage-step2` §5 (Stop/report now references predeclared §2.2 acceptance rule directly; removed contradictory `CI spans zero/noise` clause) | Consistent acceptance wording. |
| **Cleanup** | E.1/E.4 | **Agreed** | `stage-e1` header/§2.1/§3.2 (`GfxUniformState` → `GfxRetainedUniforms`, removed stale `compile_gl` refs, clarified extracting internal `replay` orchestration in `adapter_metal.mm`); `stage-e4` §1 (`E.2a` → `E.2a-dyn`) | Eliminated all stale cross-references. |

---

## 2. Verified Aggregate LOC Arithmetic (Unchanged)

Planning envelopes only (not approved implementation budgets; excludes unestimated E.4 capability slices and individual Step 2 optimization PRs):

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

## 3. Governance Boundary & Recommended Next Steps After Merge

Merging PR #341 accepts the architectural roadmap only—it does **not** implicitly authorize projected LOC growth, future trusted-validator revisions, or live EU4 launches. Next actions after merge:
1. Execute read-only **E.0a** (produces finalized E.1 interface & acceptance scope).
2. Execute read-only **E.0b** (retained evidence) and **E.0d** (static ABI & patching) in parallel.
3. Execute **E.0c** (Rosetta host profiler check) opportunistically.
4. Review and approve **E.1** against actual E.0a discovery results.
