"""Native deadline and offline admission at scientific entry points."""

import contextlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

from automation import campaign_guard, gfx_frame, gfx_independent_replay, launch_lease


class _FakeLease:
    def child_fds(self):
        return []

    def release(self):
        return None


class _FakeSession:
    display = None

    def display_env(self):
        return {}

    def register(self, role, process, token=None):
        return types.SimpleNamespace(
            as_dict=lambda: {"pid": process.pid, "role": role})


class NativeWindowTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "stop"
        self.marker = self.root / "window.json"
        self.enterContext(mock.patch.object(campaign_guard, "marker_path", return_value=self.marker))
        self.enterContext(mock.patch.dict(os.environ, {campaign_guard.SESSION: str(self.path)}))

    def start(self, seconds=60):
        self.marker.write_text(json.dumps({"session": str(self.path), "deadline": time.time() + seconds}))

    def test_missing_or_invalid_identity_refuses_bound_work(self):
        with self.assertRaisesRegex(campaign_guard.CampaignRefusal, "window_unavailable"):
            campaign_guard.require_active_from_env()
        self.start()
        with mock.patch.dict(os.environ, {campaign_guard.SESSION: "another-session"}):
            with self.assertRaisesRegex(campaign_guard.CampaignRefusal, "window_unavailable"):
                campaign_guard.require_active_from_env()

    def test_expired_window_blocks_live_without_an_environment_binding(self):
        self.start(-1)
        with self.assertRaisesRegex(campaign_guard.CampaignRefusal, "deadline"):
            campaign_guard.require_active_from_env()
        with mock.patch.dict(os.environ, {campaign_guard.SESSION: ""}):
            with self.assertRaisesRegex(campaign_guard.CampaignRefusal, "live_capture_disabled"):
                campaign_guard.require_live_campaign()

    def test_maintained_benchmarks_refuse_before_live_side_effects(self):
        import autonomous_runner
        import eu4_diagnostic
        import eu4_frame_counter

        self.start()
        with mock.patch.dict(os.environ, clear=True):
            for launch in (lambda: autonomous_runner.run(self.root, {}),
                           lambda: eu4_diagnostic.run(None),
                           lambda: eu4_frame_counter.measure(None)):
                with self.assertRaisesRegex(campaign_guard.CampaignRefusal, "live_capture_disabled"):
                    launch()

    def test_live_executable_lease_checks_host_marker(self):
        from automation import launch_lease

        self.start()
        with mock.patch.dict(os.environ, clear=True), mock.patch.object(launch_lease, "lease_path") as path:
            with self.assertRaisesRegex(campaign_guard.CampaignRefusal, "live_capture_disabled"):
                launch_lease.acquire(self.root / "eu4")
        path.assert_not_called()

    def _replay_lock_case(self, action):
        self.start()
        frame = self.root / "frame"
        (frame / "shaders").mkdir(parents=True)
        (frame / "shaders" / "shaders.json").write_text("{}")
        out = self.root / "out"
        outcomes = []

        def run():
            try:
                gfx_independent_replay._replay_locked(frame, out)
            except BaseException as exc:  # noqa: BLE001 - recorded below
                outcomes.append(exc)

        with mock.patch.dict(os.environ,
                             {campaign_guard.SESSION: str(self.path)}), \
             mock.patch.object(
                 gfx_independent_replay, "_replay_locked_serialized",
                 side_effect=AssertionError("the replay must not start")):
            with launch_lease.gpu_execution():
                thread = threading.Thread(target=run)
                thread.start()
                time.sleep(0.1)  # the thread is blocked on the GPU lock
                action()
            thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(outcomes), 1)
        self.assertIsInstance(outcomes[0], gfx_independent_replay.ReplayError)
        self.assertIn("campaign_refused", str(outcomes[0]))


    def test_an_operator_stop_while_waiting_for_the_gpu_lock_prevents_the_replay(self):
        self._replay_lock_case(
            self.path.touch)


    def test_a_deadline_expiry_while_waiting_for_the_gpu_lock_prevents_the_replay(self):
        self.start(0.1)
        frame = self.root / "frame2"
        (frame / "shaders").mkdir(parents=True)
        (frame / "shaders" / "shaders.json").write_text("{}")
        out = self.root / "out2"
        outcomes = []

        def run():
            try:
                gfx_independent_replay._replay_locked(frame, out)
            except BaseException as exc:  # noqa: BLE001
                outcomes.append(exc)

        with mock.patch.dict(os.environ,
                             {campaign_guard.SESSION: str(self.path)}), \
             mock.patch.object(
                 gfx_independent_replay, "_replay_locked_serialized",
                 side_effect=AssertionError("the replay must not start")):
            with launch_lease.gpu_execution():
                thread = threading.Thread(target=run)
                thread.start()
                time.sleep(0.2)  # expires while waiting
            thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(outcomes), 1)
        self.assertIn("campaign_refused", str(outcomes[0]))


    def test_a_stop_after_the_direct_replay_acquires_its_lock_prevents_execution(self):
        self.start()
        frame = self.root / "frame"
        frame.mkdir()
        out = self.root / "out"
        args = gfx_frame._parser().parse_args([
            "replay", "--frame", str(frame), "--out", str(out)])

        @contextlib.contextmanager
        def lock():
            # Simulate an operator stop while the replay waited for the lock.
            self.path.touch()
            yield

        with mock.patch.dict(os.environ,
                             {campaign_guard.SESSION: str(self.path)}), \
             mock.patch.object(gfx_frame, "build_replay_host",
                               return_value=self.root / "host"), \
             mock.patch.object(launch_lease, "gpu_execution", lock), \
             mock.patch.object(gfx_frame.subprocess, "run",
                               side_effect=AssertionError("must not execute")):
            self.assertEqual(gfx_frame._replay_command_body(args), 3)


    def test_autonomous_capture_refuses_before_spawning_any_child(self):
        self.start()
        args = gfx_frame._parser().parse_args(
            ["capture", "--output", str(self.root / "capture"), "--shadow"])
        fake_startup = types.SimpleNamespace(
            StartupError=RuntimeError,
            preflight_ops=lambda *a, **k: {},
            run_ops=lambda *a, **k: (_ for _ in ()).throw(
                AssertionError("EU4 must not launch")))
        with mock.patch.dict(os.environ,
                             {campaign_guard.SESSION: str(self.path)}), \
             mock.patch.dict(sys.modules,
                             {"eu4_gfx_startup_trace": fake_startup}), \
             mock.patch.object(
                 gfx_frame.subprocess, "Popen",
                 side_effect=AssertionError("coordinator must not spawn")):
            status = gfx_frame.capture(args)
        self.assertEqual(status, 3)
        self.assertFalse((self.root / "capture").exists())


    def spawn(self, name: str, popen, *, enabled=True):
        from automation import gfx_launch, test_profiles

        def prepare(role, config, run_dir, libraries=None, backend=None):
            Path(run_dir).mkdir(parents=True, exist_ok=False)
            return {}, Path(run_dir), Path(run_dir) / "observe"

        environment = ({campaign_guard.SESSION: str(self.path)}
                       if enabled else {})
        with mock.patch.dict(os.environ, environment), \
                mock.patch.object(test_profiles, "ensure_live_launch",
                                  return_value=None), \
                mock.patch.object(gfx_launch, "prepare", prepare), \
                mock.patch.object(gfx_launch.subprocess, "Popen", popen):
            if not enabled:
                os.environ.pop(campaign_guard.SESSION, None)
            config = types.SimpleNamespace(args=[], executable=Path("/tmp/eu4"))
            return gfx_launch.spawn(
                "reference", config, self.root / name,
                lease=_FakeLease(), session=_FakeSession())


    def test_autonomous_mode_refuses_a_direct_spawn(self):
        self.start()
        calls = []

        def popen(*args, **kwargs):
            calls.append(args)
            return types.SimpleNamespace(pid=4242)

        from automation import gfx_launch

        with self.assertRaises(gfx_launch.LaunchError) as raised:
            self.spawn("autonomous-direct", popen)
        self.assertIn("live_capture_disabled", str(raised.exception))
        self.assertEqual(calls, [])


    def test_standalone_spawn_keeps_its_existing_behavior(self):
        calls = []

        def popen(*args, **kwargs):
            calls.append(args)
            return types.SimpleNamespace(pid=4242)

        launched = self.spawn("unguarded", popen, enabled=False)
        self.assertEqual(launched.process.pid, 4242)
        self.assertEqual(len(calls), 1)
