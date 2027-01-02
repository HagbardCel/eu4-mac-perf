"""The outer loop stops on a run that is not clean, or verifies one correction."""
import io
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


ROLES = ("exe", "library", "window_probe", "placement", "isolate")


def config(root: Path, situations: int = 2) -> dict:
    for name in (*ROLES, "save"):
        (root / name).write_bytes(name.encode())
    return {"mode": "g", "checkout": str(root), "deadline_seconds": 600,
            "situations": [{"name": f"s{index}", "duration_ms": 1000,
                            "max_bytes": 1 << 20, "limit_seconds": 60,
                            "continue_save": str(root / "save")}
                           for index in range(situations)]}


class ShadowLoopTests(unittest.TestCase):
    def scratch(self, directory: str) -> Path:
        self.root = Path(directory).resolve()
        return self.root

    def setUp(self):
        files = mock.patch.object(shadow_loop, "bound_files", lambda: {
            role: self.root / role for role in ROLES})
        files.start()
        self.addCleanup(files.stop)

    def test_only_clean_coverage_advances(self):
        with tempfile.TemporaryDirectory() as scratch:
            settings = config(self.scratch(scratch))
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
            self.assertEqual(set(bindings[0]["files"]), set(ROLES))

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

    def test_correction_must_pass_the_former_failure_live(self):
        issue = {"kind": "missing_implementation", "selector": "draw_2d_lines",
                 "invocation": 6, "site_presentation": 3, "detail": "d"}

        def shadow(outcome, matched, dispatched, found=None):
            return {"ok": True, "acquisition": "recorded", "shadow": {
                "outcome": outcome, "issue": found,
                "presentations": {"matched": matched},
                "sites": {"draw_2d_lines": {"dispatched": dispatched}}}}

        with tempfile.TemporaryDirectory() as scratch:
            settings = {**config(self.scratch(scratch), 1),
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
                    correct=lambda *_: (Path("/after"), {"stopped": "passed", "commit": "c1"}))
                self.assertEqual((outcome, libraries), (expected, ["/before", "/after"]))
                # A contradicted correction is named by its commit.
                self.assertEqual((results[1]["corrections"][0]["state"],
                                  results[1]["corrections"][0]["commit"]), (state, "c1"))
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
            settings = {**config(self.scratch(scratch), 1), "mode": "m",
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
            settings = config(self.scratch(scratch), 1)
            refused = {"ok": False, "shadow": {"outcome": "clean_coverage"}}
            self.assertEqual(shadow_loop.run(
                settings, time.time() + 600, Path("library"),
                acquire=lambda *_, **__: refused)[0], "incomplete")
            self.assertEqual(shadow_loop.run(
                settings, time.time() + 1, Path("library"),
                acquire=self.fail), ("deadline", []))
            path = Path(scratch, "loop.json")
            written = {key: settings[key] for key in ("situations", "deadline_seconds")}
            path.write_text(json.dumps({**written, "retries": 3}))
            with self.assertRaisesRegex(ValueError, "requires exactly"):
                shadow_loop.load(path)
            # A scene's settings reach its launch; a wrong one is refused before any launch.
            scene = written["situations"][0]
            scene.update(graphics={"multi_sampling": 0}, mods=[], continue_save="venice.eu4")
            path.write_text(json.dumps(written))
            operator_files = Path(scratch).resolve() / "evidence/operator"
            operator_files.mkdir(parents=True)
            (operator_files / "venice.eu4").write_bytes(b"save")
            with mock.patch.dict(os.environ, {
                    "EU4_EVIDENCE_ROOT": str(operator_files.parent)}):
                loaded = shadow_loop.load(path)
            binding = shadow_loop.operator(
                {**loaded, "checkout": scratch}, loaded["situations"][0], 0, Path("library"))
            self.assertEqual((binding["graphics"], binding["mods"]), ({"multi_sampling": 0}, []))
            # A save is named relative to the operator's evidence directory.
            self.assertEqual(binding["continueSave"]["path"], str(operator_files / "venice.eu4"))
            for changes, refusal in (({"graphics": {"fullScreen": "yes"}}, "graphics_refused"),
                                     ({"graphics": None}, "graphics_refused"),
                                     ({"graphics": {}, "mods": None}, "mod_unavailable")):
                scene.update(changes)
                path.write_text(json.dumps(written))
                with self.assertRaisesRegex(live_session.SessionError, refusal):
                    shadow_loop.load(path)

    def test_metal_follows_g_and_launches_only_once_g_is_clean(self):
        recording = {"acquisition": "/evidence/a/gl-shadow"}
        settings = {"situations": ["scene"], "checkout": "/checkout", "deadline_seconds": 600}
        for recordings, outcomes, expected, steps in (
                ([recording], ("clean_coverage", "clean_coverage"), "clean_coverage",
                 [("g", 1), ("m", 1)]),
                # G stopped: Metal still works offline.
                ([recording], ("discrepancy", "clean_coverage"), "discrepancy",
                 [("g", 1), ("m", 0)]),
                ([], ("discrepancy",), "discrepancy", [("g", 1)]),
                ([recording], ("clean_coverage", "unverified"), "unverified",
                 [("g", 1), ("m", 1)]),
                ([recording], ("incomplete",), "incomplete", [("g", 1)])):
            reached, replies = [], iter(outcomes)

            def run(config, _deadline, library, given):
                reached.append((config["mode"], len(config["situations"])))
                self.assertEqual((library, given), (f"{config['mode']}-library", recordings))
                return next(replies), []

            with self.subTest(outcomes), \
                    mock.patch.object(assignment, "passed", return_value=recordings), \
                    mock.patch.object(shadow_loop, "build",
                                      lambda _checkout, mode, _deadline: f"{mode}-library"), \
                    mock.patch.object(shadow_loop, "run", run):
                outcome, parts = shadow_loop.migrate(settings, time.time() + 600)
            self.assertEqual((outcome, reached), (expected, steps))

    def test_uncommitted_work_is_refused_and_kept(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = self.scratch(scratch)
            body = "renderer/live/eu4_gl_live.cpp"
            for name in (body, "notes.md"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("committed\n")
            support.repository(root)
            (root / "untracked.json").write_text("{}")  # no part of a correction
            self.assertEqual(assignment.uncommitted(root), "")
            path = root / "loop.json"
            path.write_text(json.dumps({"deadline_seconds": 600, "situations": [
                {"name": "s", "duration_ms": 1, "max_bytes": 1, "limit_seconds": 60}],
                "inner": {"corrections": 1, "checks": 1, "minutes": 1}}))
            for changed in (body, "notes.md", "renderer/added.cpp"):
                with self.subTest(changed):
                    (root / changed).write_text("mine\n")
                    with mock.patch.object(shadow_loop, "TRUSTED", root), \
                            mock.patch.object(shadow_loop, "migrate", self.fail), \
                            mock.patch("sys.stderr", new_callable=io.StringIO) as error:
                        self.assertEqual(shadow_loop.main([str(path)]), 2)
                    self.assertIn("commit or set aside", error.getvalue())
                    self.assertEqual((root / changed).read_text(), "mine\n")
                    subprocess.run(["git", "-C", scratch, "checkout", "-q", "--", "."],
                                   check=True, timeout=30)
                    (root / "renderer/added.cpp").unlink(missing_ok=True)

    def test_only_recordings_that_still_pass_are_required_of_a_correction(self):
        # Two functions were reverted: each recording needs its own assignment.
        passed = [{"scenario_sha256": name, "acquisition": name} for name in "abc"]
        results = {"a": "passed", "b": "reproduced", "c": TimeoutError("endless")}

        def replayed(item, *_):
            result = results[item["acquisition"]]
            if isinstance(result, Exception):
                raise result
            return {"result": result}

        with mock.patch.object(assignment, "scenario_identity",
                               return_value={"scenario_sha256": "active"}), \
                mock.patch.object(assignment, "passed", return_value=passed) as listed, \
                mock.patch.object(scenario_check, "replayed", replayed):
            kept = shadow_loop.still_passing(Path("/work"), "g", Path("/active"), 0)
        self.assertEqual(([item["acquisition"] for item in kept], listed.call_args),
                         (["a"], mock.call("g", excluding="active")))


if __name__ == "__main__":
    unittest.main()
