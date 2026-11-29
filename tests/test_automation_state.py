"""Exclusive host lock across processes."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from automation.state import campaign_lock


class LockTests(unittest.TestCase):
    def test_second_process_cannot_take_the_lock(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "campaign.lock"
            ready = Path(temporary) / "ready"
            holder = subprocess.Popen(
                [sys.executable, "-c",
                 "import fcntl,sys,time; h=open(sys.argv[1],'a+');"
                 "fcntl.flock(h.fileno(), fcntl.LOCK_EX);"
                 "open(sys.argv[2],'w').write('1'); time.sleep(30)",
                 str(path), str(ready)],
            )
            try:
                for _ in range(50):
                    if ready.exists():
                        break
                    time.sleep(0.05)
                with self.assertRaises(RuntimeError) as caught:
                    with campaign_lock(path):
                        pass
                self.assertIn("campaign lock held", str(caught.exception))
            finally:
                holder.kill()
                holder.wait()


if __name__ == "__main__":
    unittest.main()
