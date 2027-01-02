# Inner-loop agent and live operation

The [outer loop](../tools/shadow_loop.py) is a program: it builds the candidate,
launches EU4, compares, retries and stops. An agent works only in the inner loop,
on one offline assignment. DSH supplies that agent's model, turns and session
record; this directory adds its tools, brief and confinement. Everything else in
the workbench runs without DSH.

Permanent ownership is recorded in [docs/architecture.md](../docs/architecture.md)
and the current state in [docs/status.md](../docs/status.md).

## Provision

Install the pinned DSH `0.2.2-rc.5`, then:

```sh
./dsh/provision.sh
```

The dedicated home defaults to `~/.local/share/eu4-dsh` and can be changed with
`EU4_DSH_HOME`. Provisioning creates the `eu4-inner` profile from the shipped
`headless` template and links `@eu4/dsh` from this checkout. It never touches the
user's normal profile and installs no Python dependency, credential or DSH
upgrade. [`dsh.inner`](inner.py) writes the tracked
[overlay](profile/inner.patch.yml) before each session and refuses to start when
the composed profile offers any tool beyond its own.

### Provider credentials

The profile names the provider and model and references `OPENCODE_GO_API_KEY`.
DSH resolves the value from the dedicated home's `.credentials.yaml` (mode 600),
through the credentials plugin that the overlay enables, or from the environment;
it is never tracked. `EU4_DSH_PROVIDER` and `EU4_DSH_MODEL`
override the default `opencode-go/deepseek-v4.1-flash`.

## Run the loop

Run it from the trusted checkout after [building](../README.md#build) the
x86-64 observer there:

```sh
python3.14 -m tools.shadow_loop loop.json
```

```json
{"executable": "<pinned eu4 executable>",
 "capture_library": "<trusted checkout>/.build/x86_64/libeu4-gl-capture.dylib",
 "window_probe": "<trusted checkout>/.build/x86_64/eu4-window-probe",
 "placement_library": "<libeu4_display_placement.dylib>",
 "isolate_library": "<libeu4_display_isolate.dylib>",
 "candidate": "<candidate checkout>",
 "deadline_seconds": 14400,
 "situations": [
   {"name": "venice-paused", "duration_ms": 105000, "max_bytes": 8589934592,
    "limit_seconds": 120, "continue_save": "<save.eu4>"},
   {"name": "venice-running", "duration_ms": 105000, "max_bytes": 8589934592,
    "limit_seconds": 120, "continue_save": "<save.eu4>", "speed": 3,
    "graphics": {"multi_sampling": 0}}],
 "inner": {"corrections": 3, "checks": 8, "minutes": 60}}
```

`max_bytes` bounds the recording as well as the retained evidence, and
`limit_seconds` (15–120) the whole launch. `speed` (1–5) unpauses the continued
game through the game's own `--auto_run` command file, without input events.
`graphics` and `mods` are described [below](#private-user-directory).
Without `inner` the loop stops at the first discrepancy.

`candidate` must be a clean checkout on its own branch, separate from the
trusted one. At a discrepancy the loop reproduces the recording offline, creates
the assignment, runs [`dsh.inner`](inner.py), commits a passing change to the
candidate and repeats the situation. The correction counts only once a live run
matches the frame of the former failure and dispatches the former function.

Run one loop at a time: launches share a host-wide lease, and a launch that
finds it taken ends its loop as incomplete. `SIGINT` or `SIGTERM` cancels a loop:
the game, the agent and a running check are reaped and the private user directory
is removed before it exits. Uncertain cleanup stops the loop and
is reported; resolve it before launching again.

### Metal mode

`"mode": "m"` runs the same loop for exclusive Metal (M) with G as read-only
reference. It needs the recorded approval of the
[G completion review](../docs/architecture.md#complete-g-before-resuming-metal-migration)
before its corrections count as migration work.

1. The loop replays every recording that G has passed on the Metal shadow, offline
   and in order. At the first difference it creates an assignment that ends with
   the frame of that difference, commits a passing change and replays the same
   recording again, until M is as far as G. A recording found with G needs no
   launch to serve M.
2. Then it runs the configured situations live with the Metal shadow, as for G.
   `situations` may be empty to stay offline.

Every result is compared with the recorded original. G, built from the trusted
checkout, replays the same frame: its drawing calls locate a difference, and if G
does not replay that frame itself the loop stops, because G has to come first.
An M assignment edits the Metal bodies, adapter, backend, translation and
`renderer/workload.mm`; every file that G compiles is read-only.

### The assignment

The agent works in `<candidate>/.build/inner/<assignment>`, which holds the
editable bodies and the declarations they compile against. It has file tools
confined to that view, static research, scenario inspection, the check and
escalation; no shell, live tools, goals or project instructions
([brief](inner.md)). `eu4_check_scenario` builds the view's files with everything
else taken from the trusted checkout, inside a Seatbelt profile without network,
then runs the native controls, the active scenario and every previously passed
one.

The agent starts with the issue. A difference in contents or a frame
surfaces at a resolve or presentation that is usually correct itself, so its
issue also carries `draws`: the recording is replayed a second time with the
original's own state and drawing functions, and the first drawing call that left
another GL state or other pixels is named with both values, and with where and by
how much both images differ
([how](../docs/knowledge/renderer/live-seams.md#scenario-record-and-replay)).

Records are under `<evidence root>/loop/<mode>/<assignment>/`: `assignment.json`,
`checks/`, `receipt.json` or `escalation.json`, and `session-<n>.jsonl`, the full
session. The trusted parts also run by hand:

```sh
python3.14 -m tools.scenario_check inspect <assignment.json> '{"view":"issue"}'
python3.14 -m tools.scenario_check check <assignment.json>
python3.14 -m dsh.inner <assignment.json>
```

Passing corrections accumulate as commits on the candidate branch. Promoting or
merging that branch is a separate operator decision, and only
[independent qualification](../README.md#qualify) issues a verdict.

## Background isolation

Every live acquisition uses the operator-bound executable, libraries, scope,
durations, remaining deadline and admitted output. [tools/live_session.py](../tools/live_session.py)
owns the shared host-wide installation lease, the legacy lease path, offline-window
markers, BetterDisplay isolation and the private user directory.

- Keep the physical display primary. Use the qualified `EU4 Test` display at
  1920×1200, HiDPI off, with a 1728×1117 window and 27 px margin. Keep the whole
  window there and enable the focus guard explicitly, including historical plans.
- Refuse or terminate if isolation fails. Never activate EU4, fall back to the
  foreground, send global input or move unrelated windows.
- Leave the operator's files alone and clean up only owned processes. Retain actual
  placement, foreground activation, ownership, cleanup and restoration
  observations. Library presence and display availability prove no isolation.

### Private user directory

The game normally keeps settings, saves and logs in the operator's
`~/Documents/Paradox Interactive/Europa Universalis IV GOG`. Every live launch
passes `--userdir` instead, and the game reads and writes only
`<acquisition>/user`, which the envelope creates for that launch:

| Content | Source |
| --- | --- |
| `settings.txt` | [`live-settings.txt`](live-settings.txt) with the situation's `graphics` values |
| `dlc_load.json`, `mod/` | The situation's `mods`, by name. Their content stays in the operator's `mod/` and is only read |
| `gfx/flags` | Copy of the operator's flag cache. Without one the game builds it with functions the shadow cannot attribute |
| `save games/situation.eu4`, `continue_game.json` | `continue_save`, bound by digest |
| `eu4_scenario_commands.txt` | `speed` |

The tracked settings ask for the most detail the game and the Mac offer, so that
the migration does not leave out a rendering path: 8× multisampling, 16×
anisotropic filtering and every map detail. Shadows are the exception, because
[the game never enables them](../docs/knowledge/gfx/init/_GfxInit.md#shadows-are-off-on-this-build-2027-01-02).
A situation turns detail down, for example to isolate a difference:

```json
{"name": "venice-flat", "duration_ms": 105000, "max_bytes": 8589934592,
 "limit_seconds": 120, "continue_save": "<save.eu4>",
 "graphics": {"multi_sampling": 0, "draw_trees": "no"}, "mods": []}
```

`graphics` changes values of the `graphics` and `mapRenderingOptions` blocks.
Window size, fullscreen, borderless and autosave are fixed, and a wrong name or
value is refused before any launch. Without `mods` a launch uses "Proper 2K UI
Enhanced"; `[]` runs the original interface. The scene belongs to the loop's
configuration: the loop never varies it and the offline agent does not see it.

The launch is refused when a mod, the flag cache or the save is missing. It is
terminated when the game opens a window without having written to its private
directory; a trace runs under the debugger and checks this only after the run.
The directory lies in the acquisition, so the evidence root must not contain
whitespace. After verified termination the envelope compares the operator's
`settings.txt` and `continue_game.json` with their state before the launch, moves
the game's final `settings.txt` into the acquisition and removes the directory.
An uncertain termination keeps it. `display-restoration.json` records the
comparison, the effective graphics values and those the game replaced. A
replaced value makes the run incomplete, because it did not show the requested
scene: 1.37.5 turns `shadows=yes` into `no`. So does requesting graphics values
from a game that ends without writing its settings.

Confirm with two original GL launches that a new situation reaches the same
gameplay boundary before relying on it, and keep both receipts while save, game,
observer and boundary stay the same.

## Scientific tools

Operators run these from the trusted checkout. Options are in `--help`; results
are diagnostic, and only `validation.qualify` issues a verdict.

| Command | Role |
| --- | --- |
| `python3.14 -m tools.research` | Static corpus: resolve, search, decompile, callers, callees, disassemble |
| `python3.14 -m tools.workload_view` | Bounded inspection of one retained workload |
| `python3.14 -m tools.capture` | Prepare, acquire and verify rendering captures (`gl`, `gl-live`, `metal-live`, `gl-shadow`) |
| `python3.14 -m tools.trace` | Observe one function's entry and exit in a live run |
| `python3.14 -m tools.replay` | Replay a workload, or a shadow recording with `--scenario` |
| `python3.14 -m tools.compare` | Compare pixels, with reviewed frames and O stability masks |
| `python3.14 -m validation.function_compare` | Compare two retained function traces; `--progress` rechecks recorded proofs |
| `python3.14 -m tools.emulate`, `tools.function_differential` | Bounded execution of original functions in Ghidra's emulator |
| `python3.14 -m tools.shader_translate` | Translate a retained workload's shaders |
| `python3.14 -m validation.qualify` | Independent qualification from the validator checkout |

Live acquisitions set `SDL_AUDIODRIVER=dummy` in the game process, are bounded to
15–120 seconds and retain the admitted artifacts, process lifecycle and
restoration under `<evidence root>/research/`. A candidate library is copied and
identified before launch; its source association stays unverified. An acquisition
binds only the binary it observed, so reacquire after consequential edits.

Live captures and traces take the launch binding as JSON.
`tools.live_session.capture_binding` builds it from the same files as `loop.json`.
Add the library under test as `{"path", "root", "workspace"}`: a capture reads
`candidateGl` for `gl-live` and `gl-shadow` and `candidate` for `metal-live`; a
trace reads `candidate`, with `candidateRole` `gl` or `metal`.

### Static research

`tools.research` reads the retained indexed corpus only and never launches
Ghidra. The corpus is `EU4_RESEARCH_CORPUS` when set, otherwise
`static-research/` in the primary checkout. `index.sqlite` and `provenance.json`
must be regular files, fully checkpointed, and match the pinned executable.

Operations are `resolve`, `search_text`, `function`, `decompile`, `callers`,
`callees` and `disassemble`, which reads the pinned executable from a function's
entry or from an address, with `offset` and `limit` in bytes. `resolve` accepts
an exact symbol or 0x-prefixed function-entry RVA and returns exact matches before partial candidates; partial matches and
name-only candidates (where the retained corpus has no signature information for
an explicitly signed query) are explicitly marked and are not verified
identities. Exact full signatures take precedence and an explicitly incompatible
corpus signature or qualifier is never transformed into an exact match. For an RVA that is not an
exact entry but is a recorded callsite in `call_edges`, `resolve` reports the
requested address, actual containing entry, function identity and
`relation: interior-callsite`; it does not guess an owner from the nearest
preceding entry when reliable extent information is absent. Full demangled
signatures with parameters resolve to the corresponding retained identity when
unambiguous. Identity matching distinguishes an absent signature from an
explicit empty signature (`Foo` vs `Foo()`) and preserves parameter lists and
trailing qualifiers (`const`, `volatile`); distinct overloads and namespaces are
not conflated. `search_text` queries the
FTS5 pseudocode index; `function` returns compact metadata; `decompile` returns
pseudocode; `callers` and `callees` return individual callsite edges with
resolution and external/ultimate-external symbols. Representative calls:

```json
{"operation": "resolve", "target": "_GfxSetConstantBuffer"}
{"operation": "search_text", "target": "\"glBindFramebuffer\"", "limit": 20}
{"operation": "function", "target": "0x15ec36a"}
{"operation": "decompile", "target": "0x15ec36a", "offset": 0, "limit": 8000}
{"operation": "callers", "target": "_GfxSetConstantBuffer", "limit": 30}
{"operation": "callees", "target": "0x15e8ea0", "limit": 50}
```

Collection operations return at most 256 rows (default 100; `resolve` and
`search_text` default 20) and supply `next_offset` for stable continuation;
`decompile` pages Unicode characters (default 8,000, maximum 16,384) using
`offset` and `limit`; search excerpts are bounded to 512 characters and a
serialized response above 256 KiB returns an `invalid` result asking for a
smaller page; symbol and RVA targets are bounded to 4,096 characters and this
serialized bound applies to error results as well as successful results.
Responses carry the verified corpus identity and
`evidence_tier: "static-analysis"`; status distinguishes `present`, `absent`,
`ambiguous`, `not_decompiled`, `invalid`, `unavailable` and
`identity_mismatch`. The corpus must be fully checkpointed: a nonempty
`index.sqlite-wal` is refused as `unavailable` and must be prepared outside
routine retrieval; an absent WAL or zero-byte WAL is admitted. FTS5 syntax
supports quoted phrases, `AND`/`OR`/`NOT` and prefix `*`; its default
`unicode61` tokenizer is case-insensitive and treats punctuation and
underscores as separators, so code punctuation, hexadecimal literals and
substrings are not literal matches. Query-parser failures (including
`no such column`, unterminated strings and unknown operators) return a concise
`invalid` result, while genuine database failures remain `unavailable`. A query
that contains `::` is taken as one phrase.
Retrieval covers the retained decompilation and call-edge export (including
its failed decompilations, absent thunks, unresolved indirect calls and
historical qualification limits in
[docs/evidence.md](../docs/evidence.md#static-reverse-engineering-corpus));
it is a static-analysis lead, not verified native behavior.

`tools.emulate` needs `GHIDRA_INSTALL`, `JAVA_HOME` and
`$EU4_EVIDENCE_ROOT/original/ghidra_project.json`. Emulated results are
supplementary and never an authentic observation.

### Function traces

`--mode gl` observes the original entry, `gl-live` and `metal-live` the declared
`--replacement-symbol`. Dispatch is proven by resolving the patched original
entry to that replacement. A memory selector `name=register:offset:size[:indirect]`
captures entry and exit; `name@exit=…` only the exit, for objects that exist only
after the call. `--caller-rva` selects among the hits from one caller while
keeping the global invocation index.

`validation.function_compare` compares O with G, O with M or G with M under one
`LiveContract` per function. To add a function, declare its normalizer over the
shared `Invocation`/`RegionPair` access, its evaluator and CPU effects, and any
supplemental `gpu_effect`, with an independently authored positive and a
material negative fixture. Establish a new contract with an authentic negative
control: introduce a targeted defect in G, acquire the divergent observation,
confirm that the comparison reports the affected effect, restore G and acquire
again. Covered effects are listed in `effects`; header or argument checks leave
unobserved GPU effects open.

### Rendering comparisons

Select corresponding presentations with the same `present_indices` in every mode.
Pass `tools.compare` `--stability-reference` O frames from separate launches and
another as `--held-out` to measure only pixels that agree across O; masked
agreement applies to those pixels, never to the full frame.

`{"function":"_GfxResolve","caller_rva":"0xed7926","occurrence":1,"resource":"destination","phase":"after"}`
retains a resolve destination after the transfer and before later writes.
`start_clear` with `caller_rva` retains one direct clear. It establishes resolved
color pixels for full-color clears on 1× and 4× targets, not per-sample, depth or
stencil contents.

## Limits

- Workers deliberately detached beyond their process group, or a loop killed by
  `SIGKILL`, are outside the cancellation guarantee.
- The candidate snapshot identifies what ran. It does not prove that the artifact
  was built from a recorded commit.
- The Metal shadow follows the original's route, so it also meets calls that
  exclusive Metal avoids by advertising fewer
  [capabilities](../docs/knowledge/gfx/init/_GfxInit.md#open-capability-parity-gap-caps710-2026-12-22).
  It shows agreement with the original, not that Metal starts, presents and shuts
  down without GL.

## Verification

Choose checks [proportionate](../docs/assessment/component-audit-and-consolidation.md#proportionate-verification)
to the change and build both Release architectures first; missing artifacts skip
tests explicitly and never count as passes.

```sh
python3.14 -m unittest discover -s tests
```

`tests/test_inner_loop.py` drives a real headless DSH session with a scripted
model and no credential.
