# Live operation

The [outer loop](../tools/shadow_loop.py) is a program: it builds the candidate,
launches EU4, compares, retries and stops. The offline agent it hands a
discrepancy to is described in [agent/README.md](../agent/README.md).

Permanent ownership is recorded in [architecture.md](architecture.md) and the
current state in [status.md](status.md).

## Run the loop

From a checkout on the branch that should receive the corrections:

```sh
make test     # both builds and the full suite; no game
make shadow   # the loop without the agent: where G and Metal stand
make loop     # the autonomous loop
```

`make shadow` changes nothing. `make loop` also [provisions](../agent/README.md#provision)
the agent, and refuses to start while tracked files or files under `renderer/`
are uncommitted. Exit status is 0 for clean coverage, 1 for a difference and 2
otherwise; a difference means that the harness works and the renderer is
incomplete.

A machine needs these once:

- BetterDisplay with the `EU4 Test` display ([isolation](#background-isolation));
- `libeu4_display_placement.dylib`, `libeu4_display_isolate.dylib` and the saves
  the configuration names in `<evidence root>/operator/`;
- the shader libraries the Metal backend links, DSH and its
  [credentials](../agent/README.md#provider-credentials).

### Configuration

[`tools/loop.json`](../tools/loop.json) names the scenes and limits;
`make loop CONFIG=<file>` takes another:

```json
{"deadline_seconds": 14400,
 "situations": [
   {"name": "venice-running", "duration_ms": 105000, "max_bytes": 8589934592,
    "limit_seconds": 120, "continue_save": "venice_paused.eu4", "speed": 3,
    "graphics": {"multi_sampling": 0}}],
 "inner": {"corrections": 20, "checks": 8, "minutes": 60}}
```

`continue_save` is a file in `<evidence root>/operator/` or an absolute path.
`max_bytes` bounds the recording as well as the retained evidence, and
`limit_seconds` (15–120) the whole launch. `speed` (1–5) unpauses the continued
game through the game's own `--auto_run` command file, without input events.
`graphics` and `mods` are described [below](#private-user-directory).

### What a run does

G runs first, then Metal. Each part:

1. replays every recording that G has passed, offline and in order;
2. runs the configured situations live.

At a difference the loop reproduces the recording offline, creates an
assignment, runs [`agent.inner`](../agent/inner.py), commits a passing change
and repeats the run. A live correction counts only once a live run matches the
frame of the former failure and dispatches the former function. A correction has
to keep passing every recording that the functions passed before it. Without
`inner`, or with `--no-agent`, each part stops at its first difference.

Run one loop at a time: launches share a host-wide lease, and a launch that
finds it taken ends its loop as incomplete. `SIGINT` or `SIGTERM` cancels a loop:
the game, the agent and a running check are reaped and the private user directory
is removed before it exits. Uncertain cleanup stops the loop and
is reported; resolve it before launching again.

### Commits

Every G and Metal function is the best version so far, judged against the
original on each run. Each passing correction is one commit on the checked-out
branch, which names its check record. A correction that had to change two
functions together is one commit, because only the combination was checked.
Nothing is pushed.

`git revert <commit>` undoes a correction; the next run finds the gap again and
hands it to the agent. If the game later contradicts a correction, the loop stops
and names its commit. Merging and [independent qualification](../README.md#qualify),
the only source of a verdict, remain separate decisions.

### Metal mode

The second part checks exclusive Metal (M) with G as read-only reference. The
[G completion review](architecture.md#complete-g-before-resuming-metal-migration)
that opens it is approved. Its recordings are those G has passed, so a recording
found with G needs no launch to serve M. It runs live only once G is clean; until
then it stays offline.

Every result is compared with the recorded original. G of the same checkout
replays the same frame: its drawing calls locate a difference, and if G does not
replay that frame itself the part stops, because G has to come first. An M
assignment edits the Metal bodies, adapter, backend, translation and
`renderer/workload.mm`; every file that G compiles is read-only.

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
| `settings.txt` | [`live-settings.txt`](../tools/live-settings.txt) with the situation's `graphics` values |
| `dlc_load.json`, `mod/` | The situation's `mods`, by name. Their content stays in the operator's `mod/` and is only read |
| `gfx/flags` | Copy of the operator's flag cache. Without one the game builds it with functions the shadow cannot attribute |
| `save games/situation.eu4`, `continue_game.json` | `continue_save`, bound by digest |
| `eu4_scenario_commands.txt` | `speed` |

The tracked settings ask for the most detail the game and the Mac offer, so that
the migration does not leave out a rendering path: 8× multisampling, 16×
anisotropic filtering and every map detail. Shadows are the exception, because
[the game never enables them](knowledge/gfx/init/_GfxInit.md#shadows-are-off-on-this-build-2027-01-02).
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

Operators run these from their checkout. Options are in `--help`; results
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
`tools.live_session.capture_binding` builds it from the files
`tools.shadow_loop.bound_files` names.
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
[docs/evidence.md](evidence.md#static-reverse-engineering-corpus));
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
  [capabilities](knowledge/gfx/init/_GfxInit.md#open-capability-parity-gap-caps710-2026-12-22).
  It shows agreement with the original, not that Metal starts, presents and shuts
  down without GL.

## Verification

Choose checks [proportionate](assessment/component-audit-and-consolidation.md#proportionate-verification)
to the change and build both Release architectures first; missing artifacts skip
tests explicitly and never count as passes.

```sh
python3.14 -m unittest discover -s tests
```

`tests/test_inner_loop.py` drives a real headless DSH session with a scripted
model and no credential.
