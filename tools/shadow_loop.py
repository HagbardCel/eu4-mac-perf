#!/usr/bin/env python3
"""Deterministic outer loop: shadow the original with this checkout's functions.

G runs first, then Metal with G as its reference. Each part replays every
recording G has passed and corrects its functions there, offline, then runs the
configured situations live. Metal runs live only once G is clean.

At a discrepancy the loop stops, unless the agent is admitted: then it reproduces
the recording offline, hands it to one agent assignment, commits the passing
change to the checked-out branch and repeats the run until the frame of the
former failure is presented and matches. Nothing is pushed. A commit the game
later contradicts is named and stays; `git revert` undoes any of them. Exit
status is 0 for clean coverage, 1 for a discrepancy and 2 otherwise.

    python3 -m tools.shadow_loop tools/loop.json [--no-agent]

The configuration names deadline_seconds and a list of situations, each with
name, duration_ms, max_bytes and limit_seconds (15..120) and optionally
continue_save, game_arguments, speed (1..5, which starts a loaded save running
instead of paused), graphics (values that replace those of
tools/live-settings.txt) and mods (names; the default mods if absent). `inner`
is optional: corrections (assignments per part), checks and minutes (per
assignment). The executable is the pinned one, the observer and window probe are
this checkout's x86-64 build, and the display libraries and saves lie in
<evidence root>/operator/. The launch needs the same display isolation as every
live acquisition.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from agent import inner as inner_loop
from tools import assignment as assignments
from tools import capture, evidence, live_session, original_process, scenario_check
from tools.evidence import EvidenceError, sha256_file

TRUSTED = Path(__file__).resolve().parents[1]
EXIT = {"clean_coverage": 0, "discrepancy": 1}
INNER = {"corrections", "checks", "minutes"}
# Time kept for settling a correction and shutting the next run down.
RESERVE_SECONDS = 60


def operator_files() -> Path:
    return evidence.root() / "operator"


def bound_files() -> dict[str, Path]:
    """The files of one launch, by their operator binding role."""
    build, operator = TRUSTED / ".build/x86_64", operator_files()
    return {"exe": Path(json.loads(original_process.TARGET.read_text())["default_executable"]),
            "library": build / "libeu4-gl-capture.dylib",
            "window_probe": build / "eu4-window-probe",
            "placement": operator / "libeu4_display_placement.dylib",
            "isolate": operator / "libeu4_display_isolate.dylib"}


def load(path: Path) -> dict:
    """Read the loop configuration and refuse anything it does not name."""
    config = json.loads(path.read_text())
    required = {"situations", "deadline_seconds"}
    if not required <= set(config) <= required | {"inner"} or not config["situations"]:
        raise ValueError(f"the configuration requires exactly: {', '.join(sorted(required))}"
                         " and optionally inner")
    if "inner" in config and (set(config["inner"]) != INNER or not all(
            type(value) is int and value > 0 for value in config["inner"].values())):
        raise ValueError(f"inner requires positive integers: {', '.join(sorted(INNER))}")
    for situation in config["situations"]:
        if not {"name", "duration_ms", "max_bytes", "limit_seconds"} <= set(situation) \
                <= {"name", "duration_ms", "max_bytes", "limit_seconds",
                    "continue_save", "game_arguments", "speed", "graphics", "mods"}:
            raise ValueError("a situation names unknown or missing fields")
        live_session.settings_text(situation.get("graphics", {}))
        live_session.find_mods(situation.get("mods", live_session.DEFAULT_MODS))
        if "speed" in situation and (situation["speed"] not in range(1, 6)
                                     or "continue_save" not in situation):
            raise ValueError("speed is 1 to 5 and needs continue_save")
        if "continue_save" in situation:
            situation["continue_save"] = str(operator_files() / situation["continue_save"])
    # The functions under correction are this checkout's.
    return {**config, "checkout": str(TRUSTED)}


def build(checkout: Path, mode: str, deadline: float) -> Path:
    """Build and verify the library the next run shadows."""
    work, _, diagnostics = scenario_check.prepare(checkout, checkout, mode, deadline)
    if diagnostics is not None:
        raise RuntimeError(f"the {mode} build failed:\n{diagnostics}")
    library = scenario_check.library(work, mode)
    scenario_check.verify_library(library)
    return library


def operator(config: dict, situation: dict, deadline: float, library: Path) -> dict:
    checkout = Path(config["checkout"]).resolve()
    save = situation.get("continue_save")
    binding = live_session.capture_binding(
        deadline=deadline, limit=situation["limit_seconds"], workspace=checkout,
        files={role: path.resolve() for role, path in bound_files().items()},
        mode="gl-shadow", game_arguments=situation.get("game_arguments", []),
        continue_save=None if save is None else Path(save).resolve(),
        speed=situation.get("speed"), graphics=situation.get("graphics"),
        mods=situation.get("mods"))
    binding["candidateGl"] = {"path": str(library), "root": str(checkout / ".build"),
                              "workspace": str(checkout)}
    return binding


def verification(former: dict, shadow: dict) -> tuple[str, str | None]:
    """Whether a run shows the former discrepancy corrected, and if not why.

    The frame holding the former call has to be presented and match. Until then a
    correction is pending if its function ran and another function's discrepancy
    ended that frame first, and refused otherwise.
    """
    selector, issue = former.get("selector"), shadow.get("issue") or {}
    frame = former.get("site_presentation", 0)
    matched = (shadow.get("presentations") or {}).get("matched", 0)
    site = (shadow.get("sites") or {}).get(selector) or {}
    if site.get("dispatched"):
        if matched >= frame + (selector != "present"):
            return "verified", None
        if (shadow.get("outcome") == "discrepancy" and issue.get("selector") != selector
                and issue.get("site_presentation") == frame):
            return "pending", "another discrepancy came before the end of its frame"
    if issue.get("selector") == selector:
        return "refused", "the same function still differs"
    return "refused", "the former failure point was not reached again"


def settle(document: dict) -> Path:
    """Commit the checked view on the checked-out branch; return its library."""
    receipt = json.loads((Path(document["directory"]) / "receipt.json").read_text())
    candidate, view = Path(document["candidate"]), Path(document["view"])
    if (assignments.git(candidate, "rev-parse", "HEAD").strip() != document["head"]
            or assignments.uncommitted(candidate)):
        raise RuntimeError("the checkout changed during the assignment")
    if {name: sha256_file(view / name) for name in document["editable"]} \
            != receipt["source"]["editable"]:
        raise RuntimeError("the view changed after its check")
    changed = [name for name in document["editable"]
               if (view / name).read_bytes() != (candidate / name).read_bytes()]
    for name in changed:
        (candidate / name).write_bytes((view / name).read_bytes())
    if changed:
        issue = document["active"]["issue"]
        assignments.git(candidate, "add", "--", *changed)
        assignments.git(candidate, "-c", "user.name=eu4-loop", "-c",
                        "user.email=eu4-loop@localhost", "-c", "commit.gpgSign=false",
                        "commit", "-q", "-m",
                        f"Correct {issue.get('selector')}: {issue.get('kind')}\n\n"
                        f"Passed check {receipt['check']} of {document['directory']}.")
    problems = scenario_check.settled_problems(receipt, document, candidate)
    if problems:
        raise RuntimeError(f"the settled checkout is not the checked one: {'; '.join(problems)}")
    return Path(receipt["library"]["path"])


def rehearse(config: dict, recording: dict, deadline: float) -> dict:
    """Replay a recording G has passed on the built functions, reported like an acquisition."""
    try:
        offline = scenario_check.replayed(
            {"acquisition": recording["acquisition"]},
            Path(config["checkout"]).resolve() / ".build/checked", "recorded",
            config["mode"], deadline)
    except TimeoutError as error:
        offline = {"replay": {"status": "incomplete",
                              "reason": f"the replay does not end: {error}"}}
    host = offline["replay"]
    return {"ok": host["status"] != "incomplete", "acquisition": recording["acquisition"],
            "offline": offline, "scientific": {"problems": [host["reason"]] if
                                               host["status"] == "incomplete" else []},
            "shadow": {"outcome": "discrepancy" if host.get("issue") else "clean_coverage",
                       "issue": host.get("issue")}}


def still_passing(work: Path, mode: str, acquisition: Path, deadline: float) -> list[dict]:
    """The recordings passed before that the built functions still pass.

    Only these can be required of a correction: one broken by a reverted
    function gets its own assignment and must not block this one.
    """
    active = assignments.scenario_identity(acquisition.resolve())["scenario_sha256"]
    kept = []
    for index, item in enumerate(assignments.passed(mode, excluding=active)):
        try:
            report = scenario_check.replayed(item, work, f"kept-{index}", mode, deadline)
        except TimeoutError:
            continue
        if report["result"] == "passed":
            kept.append(item)
    return kept


def correct(config: dict, acquisition: Path, deadline: float, offline: dict | None = None, *,
            inner=inner_loop.run) -> tuple[Path | None, dict]:
    """Hand one discrepancy to the inner loop; the corrected library or why not.

    `offline` is the replay that found it; a live one has to reproduce first.
    """
    checkout, mode = Path(config["checkout"]).resolve(), config["mode"]
    limits, work = config["inner"], checkout / ".build/checked"
    # The assignment may not use the time its verification run needs.
    end = min(time.time() + limits["minutes"] * 60,
              deadline - max((item["limit_seconds"] for item in config["situations"]), default=0)
              - RESERVE_SECONDS)
    if end <= time.time():
        return None, {"stopped": "no time remains for an assignment and its verification"}
    if assignments.uncommitted(checkout):
        return None, {"stopped": "the checkout has uncommitted changes"}
    found = {} if offline is None else {
        "issue": offline["replay"]["issue"], "until": offline["frame_end"]}
    if offline is None:
        offline = scenario_check.replayed({"acquisition": str(acquisition)},
                                          work, "recorded", mode, end)
        if offline["result"] != "reproduced":
            return None, {"stopped": "the recording does not reproduce offline",
                          "difference": scenario_check.difference(offline)}
    if "reference_failed" in offline:
        return None, {"stopped": "G does not replay this frame either and has to come first",
                      "difference": scenario_check.difference(offline)}
    path = assignments.create(checkout, acquisition, mode=mode, deadline=end,
                              checks=limits["checks"], trusted=TRUSTED,
                              regressions=still_passing(work, mode, acquisition, end),
                              draws=offline.get("draws"), **found)
    record = {"assignment": str(path), **inner(path)}
    if record["stopped"] != "passed":
        return None, record
    library = settle(assignments.load(path))
    record["commit"] = assignments.git(checkout, "rev-parse", "HEAD").strip()
    return library, record


def run(config: dict, deadline: float, library: Path, recordings: list[dict] = (), *,
        acquire=capture._acquire_direct, correct=correct) -> tuple[str, list[dict]]:
    """Return the loop outcome and one summary per started run."""
    results: list[dict] = []
    remaining = [*({"name": Path(item["acquisition"]).parent.name, "limit_seconds": 1,
                    "recording": item} for item in recordings), *config["situations"]]
    corrections, unverified = config.get("inner", {}).get("corrections", 0), []
    if not remaining:  # nothing ran, so nothing is covered
        return "incomplete", results
    while remaining:
        situation = remaining[0]
        if deadline - time.time() < situation["limit_seconds"]:
            return "deadline", results
        offline = "recording" in situation
        result = rehearse(config, situation["recording"], deadline) if offline else acquire(
            operator(config, situation, deadline, library), "gl-shadow",
            selection={key: situation[key] for key in ("duration_ms", "max_bytes")})
        shadow = result.get("shadow") or {}
        outcome = shadow.get("outcome") if result.get("ok") else None
        outcome = outcome or "incomplete"
        results.append({"situation": situation["name"], "outcome": outcome,
                        "issue": shadow.get("issue"),
                        "problems": [*result.get("operational", {}).get("problems", []),
                                     *result.get("scientific", {}).get("problems", [])],
                        "evidence": result.get("acquisition")})
        checked = [(former, *verification(former, shadow if result.get("ok") else {}))
                   for former in unverified]
        if checked:
            results[-1]["corrections"] = [
                {"selector": former.get("selector"), "state": state, "reason": reason,
                 "commit": former.get("commit")} for former, state, reason in checked]
            if any(state == "refused" for _, state, _ in checked):
                return "unverified", results
            unverified = [former for former, state, _ in checked if state == "pending"]
        if outcome == "clean_coverage":
            remaining.pop(0)
            continue
        if outcome != "discrepancy" or not corrections:
            return outcome, results
        corrections -= 1
        try:
            library, record = correct(config, Path(result["acquisition"]), deadline,
                                      result.get("offline"))
        except (OSError, RuntimeError, EvidenceError) as error:
            library, record = None, {"stopped": f"the assignment failed: {error}"}
        results[-1]["assignment"] = record
        if library is None:
            return outcome, results
        if not offline:  # the check replayed an offline one already
            unverified.append({**shadow["issue"], "commit": record.get("commit")})
    return "clean_coverage", results


def migrate(config: dict, deadline: float) -> tuple[str, dict]:
    """G first, then Metal as far as G allows; the outcome and what each part did."""
    parts: dict[str, dict] = {}
    for mode in assignments.MODES:
        # Both parts start from every recording G has passed by now.
        recordings = assignments.passed("g")
        # Without clean G a Metal launch would stop where G does.
        live = mode == "g" or parts["g"]["outcome"] == "clean_coverage"
        situations = config["situations"] if live else []
        if not recordings and not situations:
            parts[mode] = {"outcome": "skipped", "situations": []}
            continue
        library = build(Path(config["checkout"]), mode, deadline)
        outcome, results = run({**config, "mode": mode, "situations": situations},
                               deadline, library, recordings)
        parts[mode] = {"outcome": outcome, "situations": results}
        if outcome not in EXIT:  # nothing further can be trusted to run
            break
    outcomes = [part["outcome"] for part in parts.values() if part["outcome"] != "skipped"]
    worst = next((item for item in outcomes if item not in EXIT), None)
    return worst or max(outcomes, key=EXIT.get), parts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path, help="JSON configuration of the loop")
    parser.add_argument("--no-agent", action="store_true",
                        help="stop each part at its first difference")
    arguments = parser.parse_args(argv)
    try:
        config = load(arguments.config)
        if arguments.no_agent:
            config.pop("inner", None)
        if "inner" in config and assignments.uncommitted(TRUSTED):
            raise ValueError("commit or set aside your changes first: the loop commits here")
        pinned = json.loads(original_process.TARGET.read_text())["sha256"]
        if sha256_file(bound_files()["exe"]) != pinned:
            raise ValueError("the executable is not the pinned original")
        outcome, parts = migrate(config, time.time() + config["deadline_seconds"])
    except (OSError, ValueError, RuntimeError, original_process.LaunchError,
            live_session.SessionError) as error:
        print(f"shadow_loop: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"outcome": outcome, **parts}, indent=2))
    return EXIT.get(outcome, 2)


if __name__ == "__main__":
    raise SystemExit(main())
