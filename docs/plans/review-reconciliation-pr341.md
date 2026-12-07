# PR #341 Architectural Review Reconciliation (R01–R34 & S01–S27)

**Base revision:** `origin/redevelopment` at `dd523c37`  
**First review head:** `661b68362a08c6bfc14b271685b803db2501d72d` (`R01–R34`)  
**Second review head:** `267a35a6218dfe960b8b6cf28580ae8e758bbe9c` (`S01–S27`)

## Convergence Status: Full Agreement Reached

- **Previous disagreements (`R31`, `R34`):** Both rationales were accepted in the second review. The remaining metric distinction on `R31` (elapsed GPU span $T_{\text{span}}$ vs. cumulative GPU duration sum $T_{\text{sum}}$ vs. end-to-end frame latency) and the 6-point function-header completeness standard on `R34` have been incorporated across all stage plans.
- **Second review findings (`S01–S27`):** **All 27 of 27 findings are fully agreed and incorporated** after direct verification against `dd523c37`. **No unresolved architectural or implementation-contract disagreements remain.**

---

## 1. Second Review Reconciliation Table (S01–S27)

| ID | Stage | Disposition | Where Addressed in Updated Plans | Remaining Evidence-Dependent Gate |
| --- | --- | --- | --- | --- |
| **S01** | E.0 | **Agreed** | `stage-e0` §2.1 (3 discovery outcomes aligned with `docs/status.md`; start from retained draws) | Request narrow acquisition extension only if retained evidence misses E.3b draw. |
| **S02** | E.0/E.3 | **Agreed** | `stage-e0` §2.2 (offline-prepared verified original interface metadata; no live GL reflection; verify `_GfxLinkShader` postconditions) | E.0b confirms `0x78`-byte shader object fields consumed by engine. |
| **S03** | E.0/E.2/E.3 | **Agreed** | `stage-e0` §2.3, `stage-e3` §3 (`(shader_ptr, link_gen, flip_v_mask) -> program_index`; re-check on binding change; explicit initial 1-variant refusal) | E.0b checks whether E.3b/E.3c switches texture origin per shader. |
| **S04** | E.0 | **Agreed** | `README.md`, `stage-e0` §1, `stage-e3` header (E.3a depends on E.0d + E.2a, **not** E.0b) | None. |
| **S05** | E.1 | **Agreed** | `stage-e1` §2.1 & §3.1 (removed `populate_bound_state` callback; engine owns sole translation over plain typed `GfxDrawInputs`) | E.0a confirms exact fields recovered vs. fixture-supplied for draw 1. |
| **S06** | E.1 | **Agreed** | `stage-e0` §1 (E.0a), `stage-e1` §2.1 (CB slots vs. `Eu4Program.constants` vs. `Eu4DrawOperation.uniforms` + retained effective-value vs. mutable source-byte semantics) | E.0a establishes uniform representation for selected draw. |
| **S07** | E.1 | **Agreed** | `stage-e1` §2.2 & §3.1 (bounds derived from `EU4_METAL_MAX_*`, checked overflow refusal, `uniform_bytes_used` reset, `Eu4Uniform.data` inside scratch, `operation.value.draw`, `out != nullptr` guard) | E.0a verifies uniform count/byte caps cover selected draw. |
| **S08** | E.1 | **Agreed** | `stage-e1` §4 (4 non-overlapping quadrants on one target so all 4 draws are independently observable) | None. |
| **S09** | E.1 | **Agreed** | `stage-e1` §2, §3.2, §4 (3 distinct qualification input representations: admitted workload replay, typed lifecycle sequence, engine-context fixture) | None. |
| **S10** | E.1/E.2 | **Agreed** | `stage-e1` §4 (`x86_64` Rosetta + `arm64` mandatory cases, references, controls, `compile_metal`/`compile_gl`), `stage-e2` §2.1 (explicit trusted-validator revision for `renderer/workload.{h,mm}`) | Operator approval of validator revision. |
| **S11** | E.2 | **Agreed** | `stage-e2` §2.1 (single authoritative `synthetic` `Eu4Workload` descriptor view; liveness-only `program_alive`/`target_alive` in `Eu4AdmissionState`) | Audit internal `backend.mm` call sites during E.2a. |
| **S12** | E.2 | **Agreed** | `stage-e2` §2.2 & §3 (removed redundant `sampleable` flag; undefined live target contents; dead-target refusal in `metal_target_texture` & `metal_prepare_readback`; descriptor copy/upload lifetimes; live pointer reuse moved to E.3) | None. |
| **S13** | E.2 | **Agreed** | `stage-e2` §2.3 & §5 (mechanical extraction of `prepare_clear_op` & `execute_clear_op`; preserved Metal clear-domain refusals) | Sealed `_GfxClear` ABI verification before E.2b. |
| **S14** | E.2 | **Agreed** | `stage-e2` §2.2 & §3 (reconciled sticky-failure status to `EU4_INVALID_INPUT`; transactional prepare-then-publish; overflow, seed-target, and duplicate-destroy refusal) | None. |
| **S15** | E.3 | **Agreed** | `stage-e3` §2.1 (corrected indirect-call claim; 4-form dispatch classification + targeted guards on reached unreplaced `_Gfx*` RVAs) | E.0d verifies exact reached dispatch sites. |
| **S16** | E.3 | **Agreed** | `README.md`, `stage-e0` §1 & §4 (restored explicit **E.0d** live ABI & x86-64 patching verification work order as E.3a prerequisite) | E.0d completes before E.3a coding. |
| **S17** | E.3 | **Agreed** | `stage-e3` §2.4 & §3 (`Eu4LiveEngineContext` giving engine functions access to `Eu4MetalResources *` + single pointer-identity registry without duplicating GPU tables) | None. |
| **S18** | E.3 | **Agreed** | `stage-e3` §2.5 (removed back-buffer init from `_GfxInit` & recreation from `_GfxReset`; lazy default target resolution for `nullptr` target pointer; distinct window/drawable/target sizes) | Back-buffer resize behavior confirmed on observed reset/resize. |
| **S19** | E.3 | **Agreed** | `stage-e3` §2.3 (named extractions to `renderer/adapter_metal_common.{h,mm}` vs. offline-only `load_program_index` / `uniform_bound` excluded from live linker closure) | Verify linker deployment closure in E.3a. |
| **S20** | E.3 | **Agreed** | `stage-e3` §2.6 & §3 (`MTLDrawable.addPresentedHandler:` + `presentedTime`; `nextDrawable == nil` fail-stop; named scientific E.3b stop boundary post-commit; bounded process owner cleanup) | None. |
| **S21** | E.4/F | **Agreed** | `stage-e4` §2.1 & §4 (milestone-specific minimal opt-in correspondence witness route + honest `+90–150` LOC enabling budget) | None. |
| **S22** | E.4/F | **Agreed** | `stage-e4` §2.2 (restored canonical operation-sequence correspondence + explicit handling of nondeterministic process/time-dependent inputs) | Deterministic/matched-input scene selection per Phase F scope. |
| **S23** | E.4/F | **Agreed** | `stage-e4` §3 (8-row objective minimum acceptance matrix; rectangular updates conditional on observed scene need) | Operator approval of concrete menu/map scenes when reachable. |
| **S24** | Step 2 | **Agreed** | `stage-step2` §2.1 & §3.1 (split qualification provenance on source commit vs. live benchmark provenance on injected dylib + EU4 executable + config) | None. |
| **S25** | Step 2 | **Agreed** | `stage-step2` §2.2, §2.3, §3.1 (8-quantity statistical contract, `rendering_config_sha256`, CI fields in `PerfDecision`, $T_{\text{span}}$ vs. $T_{\text{sum}}$, variability-driven $N$, unranked measurement-driven hypotheses) | Predeclare primary metric & practical threshold per experiment. |
| **S26** | Overall | **Agreed** | All stage docs §4/§5 (reconciled arithmetic envelopes, separated net-zero relocation from deletion, retained cheap targeted unit tests, budgeted Phase F witness honestly) | Each stage LOC envelope approved individually under `AGENTS.md` §8. |
| **S27** | Overall | **Agreed** | All stage docs (explicit 4-way function classifications; compact 5-field work orders added for E.0b, E.0c, E.0d, E.2b, E.3b, E.3c; PR #341 description synchronized) | None. |

---

## 2. Historical Record of First Review (R01–R34)

All 34 findings from the first review (`661b6836`) are now fully resolved—either directly in commit `267a35a` (18 resolved), via the accepted rationales for `R31` and `R34`, or via `S01–S27` above (resolving the remaining 14 partial and 2 open items: `R01`→`S01/S04/S16`, `R02`→`S02/S03`, `R04`→`S05/S06`, `R05`→`S06/S08`, `R07`→`S07`, `R08`→`S09`, `R09`→`S09/S10`, `R11`→`S11`, `R12`→`S03/S12/S14`, `R13`→`S13`, `R16`→`S15`, `R18`→`S19`, `R19`→`S16/S18`, `R20`→`S14/S20`, `R21`→`S18/S20`, `R25`→`S21/S22`, `R28`→`S23`, `R29`→`S25`, `R30`→`S24`, `R32`→`S26`, `R34`→`S27`).

---

## 3. Summary of Remaining Evidence-Dependent Unknowns (Not Speculatively Resolved)

| Unknown | First Affected Milestone | Simplest Resolution Mechanism |
| --- | --- | --- |
| Selected draw's CB-slot vs. ordinary-uniform vs. constant-block mapping & retained-value semantics | Stage E.1 | E.0a static + retained-evidence inspection (`0` source LOC). |
| `_GfxClear` flag/mask/depth-stencil source & `_GfxSetViewPort` dword ordering | Stage E.2b | Sealed instruction-level read before implementing E.2b engine seams. |
| E.3a patch-set entry bytes, prologues, call-through need, and reached GL dispatch forms | Stage E.3a | E.0d static/historical binary audit (`0` source LOC). |
| Fallback texture numeric format & sample-record field placement (`metal-init-interface.md`) | Stage E.3a | Sealed init-body check during E.0d / E.3a. |
| Whether E.3b/E.3c switches texture origin per shader & `_GfxLinkShader` `0x78` object postconditions | Stage E.3b | E.0b inspection of retained draws + `_GfxLinkShader` dossier (`0` source LOC). |
| Whether `sample`/`xctrace` yield automated per-frame Rosetta metrics | Step 2 | E.0c host verification (`0` source LOC). |
