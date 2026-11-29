"""Tests for the host-wide EU4 process lease and bounded operator authorization.

These tests never launch EU4. Stub child processes hold the inherited lease
descriptor, which is the same mechanism a real game uses.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

from automation import campaign_guard, launch_ledger, launch_lease, state  # noqa: E402
import eu4_benchmark  # noqa: E402
import eu4_metal_boot  # noqa: E402

STUB_LAUNCHER = textwrap.dedent(
    """
    import os, sys, time
    sys.path.insert(0, {root!r})
    from automation import launch_lease
    try:
        override = sys.argv[3] if len(sys.argv) > 3 else None
        lease = launch_lease.acquire(sys.argv[1], check_manual=False,
                                     lease_dir_override=override)
    except launch_lease.LeaseError as exc:
        print(exc.kind, exc.detail, file=sys.stderr)
        raise SystemExit(3)
    print(lease.fd, flush=True)
    time.sleep(float(sys.argv[2]))
    lease.release()
    """
)


class LeaseEnvironment:
    def __init__(self, test: unittest.TestCase) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        test.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.exe = self.root / "eu4.app" / "Contents" / "MacOS" / "eu4"
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b"stub executable")
        self.lease_dir = self.root / "lease"
        self._lease = patch.object(
            launch_lease, "lease_dir",
            lambda override=None: (Path(override) if override is not None
                                   else self.lease_dir))
        self._lease.start()
        test.addCleanup(self._lease.stop)

    def acquire(self, *, check_manual: bool = False) -> launch_lease.ProcessLease:
        return launch_lease.acquire(self.exe, check_manual=check_manual)


class ProcessLeaseTests(unittest.TestCase):
    def test_one_lease_per_installation(self) -> None:
        env = LeaseEnvironment(self)
        first = env.acquire()
        self.addCleanup(first.release)
        with self.assertRaises(launch_lease.LeaseError) as caught:
            env.acquire()
        self.assertEqual(caught.exception.kind, "busy")
        self.assertIn(str(os.getpid()), str(caught.exception))

    def test_a_different_worktree_and_output_do_not_bypass_the_lease(self) -> None:
        env = LeaseEnvironment(self)
        other = env.root / "other-worktree"
        other.mkdir()
        first = env.acquire()
        self.addCleanup(first.release)
        # Same canonical executable, different cwd/output: same lease file.
        script = STUB_LAUNCHER.format(root=str(ROOT))
        ran = subprocess.run(
            [sys.executable, "-c", script, str(env.exe), "5",
             str(env.lease_dir)],
            cwd=other,
            capture_output=True,
            text=True,
            timeout=20,
            env=os.environ.copy(),
        )
        self.assertEqual(ran.returncode, 3, ran.stderr)
        self.assertIn("busy", ran.stderr)

    def test_inherited_descriptor_survives_launcher_exit(self) -> None:
        """A launcher crash must not release the lease while the child lives."""
        env = LeaseEnvironment(self)
        lease = env.acquire()
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            pass_fds=lease.child_fds(),
        )
        self.addCleanup(child.kill)
        # Simulate the launcher dying: release the parent's descriptor only.
        lease.release()
        time.sleep(0.2)
        with self.assertRaises(launch_lease.LeaseError) as caught:
            env.acquire()
        self.assertEqual(caught.exception.kind, "busy")
        child.terminate()
        child.wait(timeout=10)
        time.sleep(0.2)
        second = env.acquire()
        second.release()

    def test_native_and_live_exclude_each_other_across_child_handoff(self) -> None:
        env = LeaseEnvironment(self)
        marker = env.root / "native-window.json"
        lock = marker.with_suffix(".lock")
        with patch.object(campaign_guard, "marker_path", return_value=marker):
            # Native startup holds the lock before publishing a marker.
            with state.campaign_lock(lock):
                with self.assertRaisesRegex(campaign_guard.CampaignRefusal, "offline window"):
                    env.acquire()
            with env.acquire() as lease:
                child = subprocess.Popen(
                    [sys.executable, "-c", "import time; time.sleep(30)"],
                    pass_fds=lease.child_fds(),
                )
            try:
                with self.assertRaisesRegex(RuntimeError, "campaign lock held"):
                    with state.campaign_lock(lock):
                        self.fail("native window admitted while live child held its lease")
            finally:
                child.terminate()
                child.wait(timeout=10)
            with state.campaign_lock(lock):
                pass

    def test_release_after_timeout_and_error(self) -> None:
        env = LeaseEnvironment(self)
        first = env.acquire()
        with self.assertRaises(launch_lease.LeaseError) as caught:
            launch_lease.acquire(env.exe, wait=0.1, check_manual=False)
        self.assertEqual(caught.exception.kind, "busy")
        first.release()
        first.release()  # idempotent
        again = env.acquire()
        again.release()

    def test_a_manual_game_is_refused(self) -> None:
        env = LeaseEnvironment(self)
        with patch.object(launch_lease, "manual_game_pids", return_value=[4242]):
            with self.assertRaises(launch_lease.LeaseError) as caught:
                env.acquire(check_manual=True)
        self.assertEqual(caught.exception.kind, "manual")
        self.assertIn("4242", str(caught.exception))
        # The failed acquisition released its descriptor.
        lease = env.acquire(check_manual=False)
        lease.release()

    def test_manual_detection_matches_the_canonical_path(self) -> None:
        env = LeaseEnvironment(self)
        output = "  111 /usr/bin/other\n  222 /Applications/eu4.app/Contents/MacOS/eu4\n"
        pids = launch_lease.manual_game_pids(
            env.exe,
            ps_output=output,
            resolve_pid=lambda pid: str(env.exe) if pid == 222 else "/usr/bin/other",
        )
        self.assertEqual(pids, [222])

    def test_injected_process_data_works_on_non_macos_hosts(self) -> None:
        """Portable CI is Linux; explicit test data must not be platform-gated."""
        env = LeaseEnvironment(self)
        output = "  111 /usr/bin/other\n  222 /Applications/eu4.app/Contents/MacOS/eu4\n"
        with patch.object(launch_lease.sys, "platform", "linux"):
            resolved = launch_lease.manual_game_pids(
                env.exe,
                ps_output=output,
                resolve_pid=lambda pid: str(env.exe) if pid == 222 else "/usr/bin/other",
            )
            self.assertEqual(resolved, [222])
            # Without a resolver, the Linux path uses the recorded comm column.
            comm = launch_lease.manual_game_pids(
                env.exe, ps_output=f"  222 {env.exe}\n"
            )
            self.assertEqual(comm, [222])
            self.assertEqual(launch_lease.process_executables(), [])

    def test_stale_json_body_is_not_a_lock(self) -> None:
        env = LeaseEnvironment(self)
        lease = env.acquire()
        path = lease.path
        lease.release()
        self.assertTrue(path.is_file())
        # The file still contains the old holder body. The kernel lock is free.
        self.assertIn("pid", json.loads(path.read_text()))
        again = env.acquire()
        again.release()


class TimeoutValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_non_finite_zero_and_negative_timeouts_are_rejected(self) -> None:
        for value in (math.nan, math.inf, -math.inf, 0, 0.0, -1, -1.0, True, "30",
                      10 ** 400):
            with self.assertRaises(launch_ledger.LedgerError) as caught:
                launch_ledger.validate_timeout(value)
            self.assertEqual(caught.exception.kind, "timeout")

    def test_ledger_rejects_invalid_recorded_deadline(self) -> None:
        ledger = self.root / "ledger.json"
        for value in (0, -1, math.inf, math.nan):
            ledger.write_text(json.dumps({
                "schema": launch_ledger.LEDGER_SCHEMA, "workflow_id": "historical",
                "limit": 2, "used": 0, "launches": [], "deadline_seconds": value,
            }))
            with self.assertRaises(launch_ledger.LedgerError):
                launch_ledger.load_ledger(ledger)

    def test_metal_boot_rejects_invalid_wait_before_spawn(self) -> None:
        for value in (math.nan, math.inf, -math.inf, 0, -1, True, "180"):
            with patch.object(eu4_metal_boot.subprocess, "Popen") as popen:
                with self.assertRaises(eu4_benchmark.BenchmarkError):
                    eu4_metal_boot.launch_session(
                        self.root / f"boot-{str(value)}", wait_seconds=value
                    )
                popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class GpuExecutionLockTests(unittest.TestCase):
    def test_trusted_gpu_executions_are_serialized(self):
        import threading
        import time

        order = []
        barrier = threading.Barrier(2)

        def worker(name):
            barrier.wait()
            with launch_lease.gpu_execution():
                order.append(name + "-enter")
                time.sleep(0.05)
                order.append(name + "-exit")

        threads = [threading.Thread(target=worker, args=(name,))
                   for name in ("a", "b")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(order), 4)
        self.assertNotIn("a-enter", order[1:2] + ["b-enter"])
        self.assertIn(order[:2], (["a-enter", "a-exit"],
                                  ["b-enter", "b-exit"]))
        self.assertIn(order[2:], (["b-enter", "b-exit"],
                                  ["a-enter", "a-exit"]))


class LeaseInspectionTests(unittest.TestCase):
    def test_free_lease_is_reported_without_taking_it(self) -> None:
        env = LeaseEnvironment(self)
        value = launch_lease.inspect(env.exe)
        self.assertEqual(value["state"], "free")
        self.assertIsNone(value["holder"])
        # Inspection must not leave a lock behind.
        lease = env.acquire()
        self.addCleanup(lease.release)

    def test_busy_lease_reports_the_holder(self) -> None:
        env = LeaseEnvironment(self)
        lease = env.acquire()
        self.addCleanup(lease.release)
        value = launch_lease.inspect(env.exe)
        self.assertEqual(value["state"], "busy")
        self.assertEqual(value["holder"]["pid"], os.getpid())

    def test_released_lease_becomes_free_again(self) -> None:
        env = LeaseEnvironment(self)
        lease = env.acquire()
        self.assertEqual(launch_lease.inspect(env.exe)["state"], "busy")
        lease.release()
        self.assertEqual(launch_lease.inspect(env.exe)["state"], "free")
