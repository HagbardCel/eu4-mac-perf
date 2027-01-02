#!/usr/bin/env python3
"""Deterministic outer loop: build the candidate, shadow it against the original.

The loop runs the configured situations in order while they are clean. At a
discrepancy it stops, unless the configuration admits the inner loop: then it
reproduces the recording offline, hands it to one agent assignment, commits the
passing change and repeats the situation until the frame of the former failure
is presented and matches. Exit status is 0 for clean coverage, 1 for a
discrepancy and 2 otherwise.

With `mode` "m" the candidate is the Metal renderer and G is its reference. The loop
then first replays every recording G has passed and corrects Metal there, offline,
until it is as far as G; only then does it run the situations, which may be empty.

    python3 -m tools.shadow_loop loop.json

loop.json names executable, capture_library, placement_library, isolate_library,
window_probe and candidate (the checkout to correct), deadline_seconds and a
list of situations, each with name, duration_ms, max_bytes and limit_seconds
(15..120) and optionally continue_save, game_arguments, speed (1..5, which
starts a loaded save running instead of paused), graphics (values that replace
those of tools/live-settings.txt) and mods (names; the default mods if absent).
`mode` is optional, "g" by default, and fixed for the loop. So is `inner`:
corrections (assignments per loop), checks and minutes (per assignment). The
launch needs the same display isolation as every live acquisition.
The library is built from this checkout plus the candidate's editable bodies.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from agent import inner as inner_loop
from tools import assignment as assignments
from tools import capture, live_session, original_process, scenario_check
from tools.evidence import EvidenceError, sha256_file

TRUSTED = Path(__file__).resolve().parents[1]
# configuration key -> operator binding role
FILES = {"executable": "exe", "capture_library": "library",
         "placement_library": "placement", "isolate_library": "isolate",
         "window_probe": "window_probe"}
EXIT = {"clean_coverage": 0, "discrepancy": 1}
INNER = {"corrections", "checks", "minutes"}
# Time kept for settling a correction and shutting the next run down.
RESERVE_SECONDS = 60


def load(path: Path) -> dict:
    """Read the loop configuration and refuse anything it does not name."""
    config = json.loads(path.read_text())
    required = {*FILES, "candidate", "situations", "deadline_seconds"}
    if not required <= set(config) <= required | {"inner", "mode"}:
        raise ValueError(f"the configuration requires exactly: {', '.join(sorted(required))}"
                         " and optionally inner and mode")
    if config.setdefault("mode", "g") not in assignments.MODES:
        raise ValueError(f"mode is one of: {', '.join(assignments.MODES)}")
    if config["mode"] == "g" and not config["situations"]:
        raise ValueError("a G loop requires situations")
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
    return config


def build(candidate: Path, mode: str, deadline: float) -> Path:
    """Build and verify the library the next run shadows."""
    work, _, diagnostics = scenario_check.prepare(candidate, candidate, mode, deadline)
    if diagnostics is not None:
        raise RuntimeError(f"the candidate build failed:\n{diagnostics}")
    library = scenario_check.library(work, mode)
    scenario_check.verify_library(library)
    return library


def operator(config: dict, situation: dict, deadline: float, library: Path) -> dict:
    candidate = Path(config["candidate"]).resolve()
    save = situation.get("continue_save")
    binding = live_session.capture_binding(
        deadline=deadline, limit=situation["limit_seconds"], workspace=candidate,
        files={role: Path(config[key]).resolve() for key, role in FILES.items()},
        mode="gl-shadow", game_arguments=situation.get("game_arguments", []),
        continue_save=None if save is None else Path(save).resolve(),
        speed=situation.get("speed"), graphics=situation.get("graphics"),
        mods=situation.get("mods"))
    binding["candidateGl"] = {"path": str(library), "root": str(candidate / ".build"),
                              "workspace": str(candidate)}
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
    """Commit the checked view as the candidate's next revision; return its library."""
    receipt = json.loads((Path(document["directory"]) / "receipt.json").read_text())
    candidate, view = Path(document["candidate"]), Path(document["view"])
    if (assignments.git(candidate, "rev-parse", "HEAD").strip() != document["head"]
            or assignments.git(candidate, "status", "--porcelain").strip()):
        raise RuntimeError("the candidate changed during the assignment")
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
        raise RuntimeError(f"the settled candidate is not the checked one: {'; '.join(problems)}")
    return Path(receipt["library"]["path"])


def rehearse(config: dict, recording: dict, deadline: float) -> dict:
    """Replay a recording G has passed on the candidate, reported like an acquisition."""
    try:
        offline = scenario_check.replayed(
            {"acquisition": recording["acquisition"]},
            Path(config["candidate"]).resolve() / ".build/checked", "recorded",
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


def correct(config: dict, acquisition: Path, deadline: float, offline: dict | None = None, *,
            inner=inner_loop.run) -> tuple[Path | None, dict]:
    """Hand one discrepancy to the inner loop; the corrected library or why not.

    `offline` is the replay that found it; a live one has to reproduce first.
    """
    candidate, mode = Path(config["candidate"]).resolve(), config["mode"]
    limits = config["inner"]
    if candidate == TRUSTED:
        return None, {"stopped": "the candidate must not be the trusted checkout"}
    # The assignment may not use the time its verification run needs.
    end = min(time.time() + limits["minutes"] * 60,
              deadline - max((item["limit_seconds"] for item in config["situations"]), default=0)
              - RESERVE_SECONDS)
    if end <= time.time():
        return None, {"stopped": "no time remains for an assignment and its verification"}
    if assignments.git(candidate, "status", "--porcelain").strip():
        return None, {"stopped": "the candidate has uncommitted changes"}
    found = {} if offline is None else {
        "issue": offline["replay"]["issue"], "until": offline["frame_end"]}
    if offline is None:
        offline = scenario_check.replayed({"acquisition": str(acquisition)},
                                          candidate / ".build/checked", "recorded", mode, end)
        if offline["result"] != "reproduced":
            return None, {"stopped": "the recording does not reproduce offline",
                          "difference": scenario_check.difference(offline)}
    if "reference_failed" in offline:
        return None, {"stopped": "G does not replay this frame either and has to come first",
                      "difference": scenario_check.difference(offline)}
    path = assignments.create(candidate, acquisition, mode=mode, deadline=end,
                              checks=limits["checks"], trusted=TRUSTED,
                              draws=offline.get("draws"), **found)
    record = {"assignment": str(path), **inner(path)}
    if record["stopped"] != "passed":
        return None, record
    return settle(assignments.load(path)), record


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
                {"selector": former.get("selector"), "state": state, "reason": reason}
                for former, state, reason in checked]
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
            unverified.append(shadow["issue"])
    return "clean_coverage", results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path, help="JSON configuration of the loop")
    arguments = parser.parse_args(argv)
    try:
        config = load(arguments.config)
        pinned = json.loads(original_process.TARGET.read_text())["sha256"]
        if sha256_file(Path(config["executable"])) != pinned:
            raise ValueError("the executable is not the pinned original")
        deadline = time.time() + config["deadline_seconds"]
        candidate = Path(config["candidate"]).resolve()
        library = build(candidate, config["mode"], deadline)
        outcome, results = run(config, deadline, library, assignments.passed("g")
                               if config["mode"] == "m" else [])
        report = {"outcome": outcome, "situations": results,
                  "not_built": scenario_check.unbuilt(candidate, config["mode"])}
    except (OSError, ValueError, RuntimeError, original_process.LaunchError,
            live_session.SessionError) as error:
        print(f"shadow_loop: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return EXIT.get(outcome, 2)


if __name__ == "__main__":
    raise SystemExit(main())
