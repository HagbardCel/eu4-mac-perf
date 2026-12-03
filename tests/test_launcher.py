"""Launcher trusted-path admission, without starting DSH."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest

from tests import support

SPEC = importlib.util.spec_from_file_location(
    "eu4_launcher", Path(__file__).resolve().parent.parent / "dsh/run.py")
LAUNCHER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LAUNCHER)


class LauncherPathTests(unittest.TestCase):
    def test_trusted_path_admission(self):
        root = support.scratch(self).resolve()
        candidate, trusted, temp = (root / name for name in ("candidate", "trusted", "temp"))
        for path in (candidate, trusted, temp):
            path.mkdir()
        assert LAUNCHER.protect(trusted, candidate, {temp}, overlap=True) == trusted
        assert LAUNCHER.protect(root, candidate, {temp}, overlap=False) == root
        link = root / "link"
        link.symlink_to(candidate)
        cases = [(candidate, True, {temp}), (candidate / "inside", True, {temp}),
                 (root, True, {temp}), (trusted / "inside", True, {trusted}),
                 (link, True, {temp})]
        for path, overlap, roots in cases:
            with self.subTest(path=str(path)), self.assertRaises(SystemExit):
                LAUNCHER.protect(path, candidate, roots, overlap=overlap)


if __name__ == "__main__":
    unittest.main()
