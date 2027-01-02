"""The research corpus is found from any checkout of the repository."""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from unittest import mock

from tests import support
from tools import evidence


class CorpusLocationTests(unittest.TestCase):
    def test_default_corpus_resolves_primary_checkout_from_linked_worktree(self):
        root = support.scratch(self, prefix="corpus-location-")
        main = root / "main"
        main.mkdir()

        def git(*arguments):
            subprocess.run([shutil.which("git") or "/usr/bin/git", "-C", str(main), *arguments],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        git("init", "-q")
        (main / "tracked").write_text("x")
        git("add", "tracked")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-qm", "init")
        worktree = root / "worktree"
        git("worktree", "add", "-q", "-b", "linked", str(worktree))
        (main / "static-research").mkdir()
        with mock.patch.object(evidence, "REPO_ROOT", worktree), \
                mock.patch("tools.process.run", side_effect=AssertionError("unexpected subprocess")), \
                mock.patch.dict(os.environ, {}):
            os.environ.pop("EU4_RESEARCH_CORPUS", None)
            self.assertEqual(evidence.research_corpus(),
                             (main / "static-research").resolve())
