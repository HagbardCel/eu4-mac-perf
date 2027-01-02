"""The outer loop stops on a run that is not clean, or verifies one correction."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from tests import support
from tools import assignment, live_session, scenario_check, shadow_loop


def config(root: Path, situations: int = 2) -> dict:
    for name in shadow_loop.FILES:
        (root / name).write_bytes(name.encode())
    return {**{name: str(root / name) for name in shadow_loop.FILES},
            "mode": "g", "candidate": str(root), "deadline_seconds": 600,
            "situations": [{"name": f"s{index}", "duration_ms": 1000,
                            "max_bytes": 1 << 20, "limit_seconds": 60,
                            "continue_save": str(root / "executable")}
                           for index in range(situations)]}


class ShadowLoopTests(unittest.TestCase):
    def test_only_clean_coverage_advances(self):
        with tempfile.TemporaryDirectory() as scratch:
            settings = config(Path(scratch).resolve())
            for outcomes, expected in (
                    (["clean_coverage", "clean_coverage"], "clean_coverage"),
                    (["discrepancy"], "discrepancy"),
                    (["clean_coverage", "incomplete"], "incomplete")):
                bindings = []

                def acquire(operator, mode, *, selection):
                    bindings.append(operator)
                    return {"ok": True, "shadow": {"outcome": outcomes[len(bindings) - 1]}}

                outcome, results = shadow_loop.run(
                    settings, time.time() + 600, Path("library"), acquire=acquire)
                self.assertEqual((outcome, len(results)), (expected, len(outcomes)))
            self.assertEqual(bindings[0]["mode"], "gl-shadow")
            # the acquisition must see time left in the bound deadline
            self.assertFalse(live_session.close_to(
                bindings[0]["deadline"], bindings[0]["limit"], 15))
            self.assertEqual(bindings[0]["gameArguments"], ["--continuelastsave"])
            self.assertEqual(set(bindings[0]["files"]),
                             set(shadow_loop.FILES.values()))

    def test_only_editable_candidate_files_are_built(self):
        with tempfile.TemporaryDirectory() as scratch:
            trusted, candidate, built = (Path(scratch, name) for name in
                                         ("trusted", "candidate", "built"))
            installer = "renderer/live/gl_live_install.cpp"
            body = "renderer/live/eu4_gl_live.cpp"
            for root in (trusted, candidate):
                for name in (installer, body):
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_text("original")
            (candidate / body).write_text("new body")
            (candidate / installer).write_text("reports every hook")
            (candidate / "renderer/live/added.cpp").write_text("always matched")
            identity = scenario_check.snapshot(candidate, built, "g", trusted)
            self.assertEqual((built / body).read_text(), "new body")
            self.assertEqual((built / installer).read_text(), "original")
            self.assertFalse((built / "renderer/live/added.cpp").exists())
            self.assertEqual(list(identity["editable"]), [body])
            # A Metal candidate does not bring its own reference.
            identity = scenario_check.snapshot(candidate, built, "m", trusted)
            self.assertEqual(((built / body).read_text(), identity["editable"]),
                             ("original", {}))
            self.assertEqual(scenario_check.unbuilt(candidate, "g", trusted),
                             ["renderer/live/added.cpp", installer])

    def test_correction_must_pass_the_former_failure_live(self):
        issue = {"kind": "missing_implementation", "selector": "draw_2d_lines",
                 "invocation": 6, "site_presentation": 3, "detail": "d"}

        def shadow(outcome, matched, dispatched, found=None):
            return {"ok": True, "acquisition": "recorded", "shadow": {
                "outcome": outcome, "issue": found,
                "presentations": {"matched": matched},
                "sites": {"draw_2d_lines": {"dispatched": dispatched}}}}

        with tempfile.TemporaryDirectory() as scratch:
            settings = {**config(Path(scratch).resolve(), 1),
                        "inner": {"corrections": 1, "checks": 2, "minutes": 5}}
            failed = shadow("discrepancy", 3, 0, issue)
            following = {**issue, "selector": "set_scissor"}
            for second, expected, state in (
                    (shadow("clean_coverage", 9, 4), "clean_coverage", "verified"),
                    # The frame with the former call never completed.
                    (shadow("clean_coverage", 3, 4), "unverified", "refused"),
                    (shadow("clean_coverage", 9, 0), "unverified", "refused"),
                    (shadow("discrepancy", 3, 0, issue), "unverified", "refused"),
                    (shadow("discrepancy", 3, 1, {**issue, "kind": "resource_divergence"}),
                     "unverified", "refused"),
                    # The next function in the same frame is progress, not proof.
                    (shadow("discrepancy", 3, 1, following), "discrepancy", "pending"),
                    (shadow("discrepancy", 3, 0, following), "unverified", "refused"),
                    (shadow("discrepancy", 5, 2, issue), "discrepancy", "verified")):
                runs, libraries = [failed, second], []

                def acquire(operator, mode, *, selection):
                    libraries.append(operator["candidateGl"]["path"])
                    return runs[len(libraries) - 1]

                outcome, results = shadow_loop.run(
                    settings, time.time() + 600, Path("/before"), acquire=acquire,
                    correct=lambda *_: (Path("/after"), {"stopped": "passed"}))
                self.assertEqual((outcome, libraries), (expected, ["/before", "/after"]))
                self.assertEqual(results[1]["corrections"][0]["state"], state)
            # A pending correction stays owed after the next one.
            settings["inner"]["corrections"] = 2
            both = shadow("clean_coverage", 3, 1)
            both["shadow"]["sites"]["set_scissor"] = {"dispatched": 1}
            runs = iter([failed, shadow("discrepancy", 3, 1, following), both])
            outcome, results = shadow_loop.run(
                settings, time.time() + 600, Path("/before"),
                acquire=lambda *_, **__: next(runs),
                correct=lambda *_: (Path("/after"), {"stopped": "passed"}))
            self.assertEqual((outcome, [item["state"] for item in results[2]["corrections"]]),
                             ("unverified", ["refused", "refused"]))
            settings["inner"]["corrections"] = 1
            self.assertEqual(shadow_loop.run(
                settings, time.time() + 600, Path("/before"),
                acquire=lambda *_, **__: failed,
                correct=lambda *_: (None, {"stopped": "escalated"}))[0], "discrepancy")

    def test_a_metal_candidate_edits_nothing_its_reference_compiles(self):
        build = support.REPO_ROOT / ".build/x86_64"
        if not (build / "build.ninja").is_file():
            self.skipTest("the x86-64 build is absent")
        listing = subprocess.run(["ninja", "-C", build, "-t", "deps"], check=True,
                                 capture_output=True, text=True).stdout
        compiled, reference = set(), False
        for line in listing.splitlines():
            if not line.startswith(" "):
                reference = line.startswith("CMakeFiles/eu4-gl-live.dir/")
            elif reference:
                compiled.add(os.path.relpath(build / line.strip(), support.REPO_ROOT))
        self.assertIn("renderer/engine/gfx_set_constant_buffer.hpp", compiled)
        editable = assignment.access(support.REPO_ROOT, "m")["editable"]
        self.assertEqual(compiled.intersection(editable), set())

    def test_metal_catches_up_with_g_offline_before_any_launch(self):
        issue = {"kind": "frame_divergence", "selector": "present", "invocation": 9}
        found = {"replay": {"status": "issue", "issue": issue}, "frame_end": 12}
        clean = {"replay": {"status": "clean", "reason": ""}}
        recordings = [{"acquisition": f"/evidence/{name}/gl-shadow"} for name in "ab"]
        with tempfile.TemporaryDirectory() as scratch:
            settings = {**config(Path(scratch).resolve(), 1), "mode": "m",
                        "inner": {"corrections": 1, "checks": 2, "minutes": 5}}
            launched, corrected = [], []

            def acquire(operator, *_, **__):
                launched.append(operator["candidateGl"]["path"])
                return {"ok": True, "shadow": {"outcome": "clean_coverage"}}

            def correct(_config, acquisition, _deadline, offline):
                corrected.append((str(acquisition), offline["frame_end"]))
                return Path("/after"), {"stopped": "passed"}

            for replays, outcome, runs in (
                    ([found, clean, clean], "clean_coverage", ["a", "a", "b", "s0"]),
                    ([found, clean, found], "discrepancy", ["a", "a", "b"]),
                    ([{"replay": {"status": "incomplete", "reason": "host exit 1"}}],
                     "incomplete", ["a"])):
                with self.subTest(runs=runs), mock.patch.object(
                        scenario_check, "replayed", side_effect=replays):
                    launched.clear()
                    reached, results = shadow_loop.run(
                        settings, time.time() + 600, Path("/before"), recordings,
                        acquire=acquire, correct=correct)
                    self.assertEqual((reached, [item["situation"] for item in results]),
                                     (outcome, runs))
                    self.assertEqual(launched, ["/after"] * (runs[-1] == "s0"))
            self.assertEqual(set(corrected), {("/evidence/a/gl-shadow", 12)})
            with mock.patch.object(scenario_check, "replayed",
                                   side_effect=TimeoutError("process exceeded 600s")):
                reached, results = shadow_loop.run(
                    settings, time.time() + 600, Path("/before"), recordings)
            self.assertEqual((reached, len(results)), ("incomplete", 1))
            self.assertIn("does not end", results[0]["problems"][0])
            # Without a recording or a situation nothing is covered.
            self.assertEqual(shadow_loop.run({**settings, "situations": []},
                                             time.time() + 600, Path("/before")),
                             ("incomplete", []))
            # Without G for that frame there is nothing to correct Metal against.
            with mock.patch.object(shadow_loop.assignments, "git", return_value=""):
                library, record = shadow_loop.correct(
                    settings, Path("/evidence/a/gl-shadow"), time.time() + 600,
                    {**found, "result": "different", "recorded_calls": 1, "recorded_issue": {},
                     "reference_failed": {"status": "issue"}}, inner=self.fail)
            self.assertIsNone(library)
            self.assertIn("G does not replay this frame", record["stopped"])

    def test_refused_run_and_exhausted_deadline_are_not_coverage(self):
        with tempfile.TemporaryDirectory() as scratch:
            settings = config(Path(scratch).resolve(), 1)
            refused = {"ok": False, "shadow": {"outcome": "clean_coverage"}}
            self.assertEqual(shadow_loop.run(
                settings, time.time() + 600, Path("library"),
                acquire=lambda *_, **__: refused)[0], "incomplete")
            self.assertEqual(shadow_loop.run(
                settings, time.time() + 1, Path("library"),
                acquire=self.fail), ("deadline", []))
            path = Path(scratch, "loop.json")
            path.write_text(json.dumps({**settings, "retries": 3}))
            with self.assertRaisesRegex(ValueError, "requires exactly"):
                shadow_loop.load(path)
            # A scene's settings reach its launch; a wrong one is refused before any launch.
            scene = settings["situations"][0]
            scene.update(graphics={"multi_sampling": 0}, mods=[])
            path.write_text(json.dumps(settings))
            binding = shadow_loop.operator(shadow_loop.load(path), scene, 0, Path("library"))
            self.assertEqual((binding["graphics"], binding["mods"]), ({"multi_sampling": 0}, []))
            for changes, refusal in (({"graphics": {"fullScreen": "yes"}}, "graphics_refused"),
                                     ({"graphics": None}, "graphics_refused"),
                                     ({"graphics": {}, "mods": None}, "mod_unavailable")):
                scene.update(changes)
                path.write_text(json.dumps(settings))
                with self.assertRaisesRegex(live_session.SessionError, refusal):
                    shadow_loop.load(path)


if __name__ == "__main__":
    unittest.main()
