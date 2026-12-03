"""Launcher trusted-path admission, without starting DSH."""

from __future__ import annotations

import unittest

from dsh import run as LAUNCHER
from tests import support


class LauncherPathTests(unittest.TestCase):
    def test_trusted_path_admission(self):
        root = support.scratch(self).resolve()
        candidate, trusted, temp = (root / name for name in ("candidate", "trusted", "temp"))
        for path in (candidate, trusted, temp):
            path.mkdir()
        self.assertEqual(LAUNCHER.protect(trusted, candidate, {temp}, overlap=True), trusted)
        self.assertEqual(LAUNCHER.protect(root, candidate, {temp}, overlap=False), root)
        link = root / "link"
        link.symlink_to(candidate)
        for path, roots in ((candidate, {temp}), (candidate / "inside", {temp}),
                            (root, {temp}), (trusted / "inside", {trusted}), (link, {temp})):
            with self.subTest(path=str(path)), self.assertRaises(SystemExit):
                LAUNCHER.protect(path, candidate, roots, overlap=True)


if __name__ == "__main__":
    unittest.main()
