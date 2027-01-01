"""The outer loop stops on the first run that is not clean."""
import json
from pathlib import Path
import tempfile
import time
import unittest

from tools import live_session, shadow_loop


def config(root: Path, situations: int = 2) -> dict:
    for name in shadow_loop.FILES:
        (root / name).write_bytes(name.encode())
    return {**{name: str(root / name) for name in shadow_loop.FILES},
            "candidate": str(root), "deadline_seconds": 600,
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
                    settings, time.time() + 600, acquire=acquire)
                self.assertEqual((outcome, len(results)), (expected, len(outcomes)))
            self.assertEqual(bindings[0]["mode"], "gl-shadow")
            # the acquisition must see time left in the bound deadline
            self.assertFalse(live_session.close_to(
                bindings[0]["deadline"], bindings[0]["limit"], 15))
            self.assertEqual(bindings[0]["gameArguments"], ["--continuelastsave"])
            self.assertEqual(set(bindings[0]["files"]),
                             set(shadow_loop.FILES.values()))

    def test_candidate_may_change_bodies_but_not_the_harness(self):
        with tempfile.TemporaryDirectory() as scratch:
            trusted, candidate = Path(scratch, "trusted"), Path(scratch, "candidate")
            harness = "renderer/live/gl_shadow_sites.cpp"
            body = "renderer/live/eu4_gl_live.cpp"
            for root in (trusted, candidate):
                for name in (harness, body):
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_text("original")
            (candidate / body).write_text("new body")
            shadow_loop.check_harness(candidate, trusted)
            for name in (harness, "tools/capture/added.mm"):
                (candidate / name).parent.mkdir(parents=True, exist_ok=True)
                (candidate / name).write_text("always matched")
                with self.assertRaisesRegex(ValueError, Path(name).name):
                    shadow_loop.check_harness(candidate, trusted)
                (candidate / name).write_text("original")
        # every pattern names a real file, so a rename cannot empty the guard
        for pattern in shadow_loop.HARNESS:
            self.assertTrue(list(shadow_loop.TRUSTED.glob(pattern)), pattern)

    def test_refused_run_and_exhausted_deadline_are_not_coverage(self):
        with tempfile.TemporaryDirectory() as scratch:
            settings = config(Path(scratch).resolve(), 1)
            refused = {"ok": False, "shadow": {"outcome": "clean_coverage"}}
            self.assertEqual(shadow_loop.run(
                settings, time.time() + 600,
                acquire=lambda *_, **__: refused)[0], "incomplete")
            self.assertEqual(shadow_loop.run(
                settings, time.time() + 1,
                acquire=self.fail), ("deadline", []))
            path = Path(scratch, "loop.json")
            path.write_text(json.dumps({**settings, "retries": 3}))
            with self.assertRaisesRegex(ValueError, "requires exactly"):
                shadow_loop.load(path)


if __name__ == "__main__":
    unittest.main()
