"""Launcher trusted-path admission and live-capture mode binding, without starting DSH."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import time
import unittest
from unittest import mock

from dsh import run as LAUNCHER
from tests import support
from tools.evidence import sha256_file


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

    def test_live_capture_mode_binding(self):
        root = support.scratch(self).resolve()
        paths = {k: root / k for k in ("candidate", "validator", "git_dir", "home",
                                       "evidence", "tmp", "dsh", "proc", "exe", "lib", "place", "iso", "probe")}
        for k in ("candidate", "validator", "git_dir", "home", "evidence", "tmp", "proc"):
            paths[k].mkdir()
        for k in ("dsh", "exe", "lib", "place", "iso", "probe"):
            paths[k].write_bytes(k.encode())
        target = root / "pinned.json"
        target.write_text(json.dumps({"sha256": sha256_file(paths["exe"]),
            "text_rva": {"start": "0x0", "end": "0x100000000"}}))
        base_argv = ["--workspace", str(paths["candidate"]), "--validator", str(paths["validator"]),
                     "--validator-commit", "a" * 40, "--live-exe", str(paths["exe"]),
                     "--live-placement-lib", str(paths["place"]), "--live-isolate-lib", str(paths["iso"]),
                     "--live-window-probe", str(paths["probe"]), "--live-display-procedure", str(paths["proc"]),
                     "--live-capture-lib", str(paths["lib"])]

        last = {}

        def run_cli(argv):
            resolved = {"candidate": paths["candidate"], "validator": paths["validator"],
                        "git_dir": str(paths["git_dir"]), "git_common": root,
                        "home": paths["home"], "profile": paths["home"] / "profiles/eu4", "evidence": paths["evidence"]}
            trusted = {"qualification_tmp": paths["tmp"], "home": paths["home"],
                       "path": "/usr/bin:/bin", "dsh": paths["dsh"]}
            output = io.StringIO()
            with (mock.patch.object(LAUNCHER, "resolve", return_value=resolved),
                  mock.patch.object(LAUNCHER, "validate", return_value=trusted),
                  mock.patch.object(LAUNCHER, "writable_roots", return_value=set()),
                  mock.patch.object(LAUNCHER, "hold_lock", return_value=0),
                  mock.patch.object(LAUNCHER, "admit", return_value={"branch": "b", "head": "b" * 40}),
                  mock.patch.object(LAUNCHER, "run_once", return_value=""),
                  mock.patch.object(LAUNCHER, "git", side_effect=[
                      "23e8b99c79231fe5b9de7844d152edcbfd51bc9a\n", ""]),
                  mock.patch.object(LAUNCHER, "compose"),
                  mock.patch.object(LAUNCHER, "register_workspace"),
                  mock.patch.object(LAUNCHER, "TARGET", target),
                  mock.patch.object(LAUNCHER.os, "chdir"),
                  mock.patch.object(LAUNCHER.os, "execvpe") as exec_mock,
                  redirect_stdout(output)):
                try:
                    LAUNCHER.main(argv)
                finally:
                    last["stdout"] = output.getvalue()
                    last["executed"] = bool(exec_mock.call_args)
            if exec_mock.call_args:
                last["argv"] = exec_mock.call_args.args[1]
                last["env"] = exec_mock.call_args.args[2]
                last["bindings"] = json.loads(last["env"]["EU4_DSH_BINDINGS"])
            return last.get("bindings")

        command = ("/goal Drive the autonomous native Metal migration of authentic EU4 "
                   "defined in AGENTS.md within the authorized session envelope. Resume "
                   "from the current repository state. Continue autonomously until the "
                   "envelope is exhausted, a genuine blocker prevents further meaningful "
                   "authorized progress, or the mission is achieved.")
        with mock.patch.dict(LAUNCHER.ENV, {"OPENCODE_GO_API_KEY": "sentinel-secret"}):
            live = run_cli(base_argv + ["--minutes", "30"])
            live_output = last["stdout"]
            offline = run_cli(["--workspace", str(paths["candidate"]), "--validator",
                               str(paths["validator"]), "--validator-commit", "a" * 40,
                               "--minutes", "45"])
            offline_output = last["stdout"]
        self.assertEqual(live["live"]["capture"]["mode"], "gl")
        self.assertEqual(last["argv"], [str(paths["dsh"]), "--profile", "eu4", "--port", "0"])
        self.assertEqual(last["env"]["DSH_HOME"], str(paths["home"]))
        self.assertEqual(last["env"]["EU4_EVIDENCE_ROOT"], str(paths["evidence"]))
        for bindings, minutes, mode, output in (
                (live, 30, "live-enabled", live_output),
                (offline, 45, "offline-only", offline_output)):
            deadline = bindings["native"]["deadline"]
            utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(deadline)))
            self.assertIn(f"Candidate {paths['candidate']} on b at {'b' * 40}", output)
            self.assertIn(f"Validator {paths['validator']} at {'a' * 40}", output)
            self.assertIn(f"Envelope {minutes} minutes, deadline {utc}, {mode}, "
                          "51,490 LOC permanent ceiling including tests", output)
            self.assertIn(f"Locations evidence {paths['evidence']}, DSH_HOME "
                          f"{paths['home']}, sessions {paths['home'] / 'sessions'}", output)
            self.assertIn("URL reported by DSH", output)
            self.assertIn(f"workspace {paths['candidate'].name} ({paths['candidate']})", output)
            self.assertEqual([line for line in output.splitlines()
                              if line.startswith("/goal")], [command])
            self.assertNotIn("sentinel-secret", output)
            self.assertNotIn("51,990", output)
            if mode == "live-enabled":
                self.assertEqual(str(bindings["live"]["capture"]["deadline"]), deadline)
            else:
                self.assertIsNone(bindings["live"])
            record = json.loads(LAUNCHER.launch_record(Path(bindings["native"]["stopPath"]))
                                .read_text())
            self.assertEqual(record["candidate"], {"path": str(paths["candidate"]),
                                                   "branch": "b", "head": "b" * 40})
            self.assertEqual(record["validator"], {"path": str(paths["validator"]),
                                                   "commit": "a" * 40})
            self.assertEqual(record["envelope"], {"minutes": minutes, "deadline": utc,
                                                  "live": mode == "live-enabled",
                                                  "ceiling": 51490})
            self.assertEqual(record["locations"], {
                "evidence": str(paths["evidence"]), "home": str(paths["home"]),
                "sessions": str(paths["home"] / "sessions")})
            self.assertEqual(record["disposition"], "awaiting_submission")
            self.assertNotIn("sentinel-secret", json.dumps(record))
        self.assertEqual(run_cli(base_argv + ["--live-capture-mode", "metal-live"])["live"]["capture"]["mode"],
                         "metal-live")
        with self.assertRaises(SystemExit):
            LAUNCHER.main(base_argv[:-4] + ["--live-capture-mode", "metal-live"])

        evolving = run_cli(base_argv + ["--live-candidate-metal", ".build/x86_64/libeu4-metal-live.dylib"])
        capture = evolving["live"]["capture"]
        self.assertNotIn("mode", capture)
        self.assertEqual(capture["modes"], ["gl", "metal-live"])
        self.assertEqual(capture["candidate"], {
            "path": str((paths["candidate"] / ".build/x86_64/libeu4-metal-live.dylib").resolve()),
            "root": str((paths["candidate"] / ".build").resolve()),
            "workspace": str(paths["candidate"])})
        self.assertEqual(capture["files"]["library"], [str(paths["lib"].resolve()),
                                                       sha256_file(paths["lib"])])
        gl = run_cli(base_argv + ["--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"])
        self.assertNotIn("captureGl", gl["live"])
        self.assertEqual(gl["live"]["candidateGl"], {
            "path": str((paths["candidate"] / ".build/x86_64/libeu4-gl-live.dylib").resolve()),
            "root": str((paths["candidate"] / ".build").resolve()),
            "workspace": str(paths["candidate"])})
        for argv in (
                ["--workspace", str(paths["candidate"]), "--validator",
                 str(paths["validator"]), "--validator-commit", "a" * 40,
                 "--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"],
                ["--workspace", str(paths["candidate"]), "--validator",
                 str(paths["validator"]), "--validator-commit", "a" * 40,
                 "--live-exe", str(paths["exe"]),
                 "--live-placement-lib", str(paths["place"]),
                 "--live-isolate-lib", str(paths["iso"]),
                 "--live-window-probe", str(paths["probe"]),
                 "--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"]):
            with self.assertRaises(SystemExit):
                run_cli(argv)
        (paths["candidate"] / ".build").mkdir()
        (root / "outside.dylib").write_bytes(b"outside")
        (paths["candidate"] / ".build/escape.dylib").symlink_to(root / "outside.dylib")
        for relative in ("/absolute/lib.dylib", "../escape.dylib", ".build/escape.dylib",
                         ".build/../../escape.dylib"):
            with self.subTest(relative=relative), self.assertRaises(SystemExit):
                run_cli(base_argv + ["--live-candidate-metal", relative])
            with self.subTest(gl=relative), self.assertRaises(SystemExit):
                run_cli(base_argv + ["--live-candidate-gl", relative])
        with self.assertRaises(SystemExit):
            run_cli(base_argv + ["--live-candidate-metal", ".build/x.dylib",
                                 "--live-capture-mode", "metal-live"])

        run_cli(base_argv + ["--headless", "acceptance task"])
        self.assertEqual(last["argv"][:5], [str(paths["dsh"]), "--profile", "headless",
                                            "--patch", str(paths["home"] / "state/headless.patch.yml")])
        self.assertEqual(last["argv"][-1], "acceptance task")
        with self.assertRaises(SystemExit):
            run_cli(base_argv + ["--headless", "  "])

        state = paths["home"] / "state"
        for stale in state.glob("launch-*.json"):
            stale.unlink()
        with (mock.patch.object(LAUNCHER.time, "time", side_effect=[1000.0, 2000.0]),
              self.assertRaises(SystemExit)):
            run_cli(["--workspace", str(paths["candidate"]), "--validator",
                     str(paths["validator"]), "--validator-commit", "a" * 40,
                     "--minutes", "1"])
        self.assertFalse(last["executed"])
        self.assertNotIn("/goal ", last["stdout"])
        self.assertIn("no fresh goal is offered", last["stdout"])
        records = list(state.glob("launch-*.json"))
        self.assertEqual(len(records), 1)
        expired = json.loads(records[0].read_text())
        self.assertEqual(expired["disposition"], "expired_before_submission")
        self.assertNotIn("goal", expired)
        self.assertNotIn("session", expired)

    def test_headless_composition_checks_services_and_plugin(self):
        root = support.scratch(self).resolve()
        home, candidate, dsh = root / "home", root / "candidate", root / "dsh"
        (home / "profiles/headless").mkdir(parents=True)
        candidate.mkdir()
        dsh.write_bytes(b"dsh")
        overlay = home / "state/headless.patch.yml"
        paths = {"home": home, "candidate": candidate, "profile": home / "profiles/eu4",
                 "dsh": dsh}
        plugin = (LAUNCHER.PLUGIN / "index.js").resolve().as_uri()
        rows = f"""- id: eu4
  name: >-
    {plugin}
  config: !!js JSON.parse(process.env.EU4_DSH_BINDINGS)
- id: goal
  name: goal
- id: goal-round-driver
  name: goal-round-driver
- id: tools
  name: tools
- id: sandbox
  name: sandbox
- id: sandbox-policy
  name: sandbox-policy
- id: approval
  config:
    policy: never
- id: permission
  config:
    defaultPreset: autonomous
"""
        def fake(command, **_):
            return "0.2.2-rc.5" if "--version" in command else rows
        with (mock.patch.object(LAUNCHER, "writable_roots", return_value=set()),
              mock.patch.object(LAUNCHER, "run_once", side_effect=fake)):
            LAUNCHER.compose(paths, {}, overlay)
            self.assertIn(str(LAUNCHER.PLUGIN / "index.js"), overlay.read_text())
            self.assertNotIn("'@eu4/dsh'", overlay.read_text())
            for name in ("terminal-controller", "schedule"):
                bad = rows.replace("- id: goal", f"- id: {name}\n  disabled: false\n- id: goal")
                with mock.patch.object(LAUNCHER, "run_once",
                                       side_effect=lambda command, **_: (
                                           "0.2.2-rc.5" if "--version" in command else bad)):
                    with self.assertRaises(SystemExit):
                        LAUNCHER.compose(paths, {}, overlay)
            escaped = root / "escaped-overlay"
            escaped.mkdir()
            (escaped / "state").symlink_to(candidate)
            with mock.patch.object(LAUNCHER, "writable_roots", return_value=set()):
                with self.assertRaises(SystemExit):
                    LAUNCHER.compose({**paths, "home": escaped}, {},
                                     escaped / "state/headless.patch.yml")
            self.assertFalse((candidate / "headless.patch.yml").exists())
            escaped = root / "escaped-profile"
            (escaped / "profiles").mkdir(parents=True)
            (escaped / "profiles/headless").symlink_to(candidate)
            escaped_overlay = escaped / "state/headless.patch.yml"
            with mock.patch.object(LAUNCHER, "writable_roots", return_value=set()):
                with self.assertRaises(SystemExit):
                    LAUNCHER.compose({**paths, "home": escaped}, {}, escaped_overlay)
            self.assertFalse(escaped_overlay.exists())
            wrong = rows.replace(plugin, "file:///tmp/evil.js")
            with mock.patch.object(LAUNCHER, "run_once",
                                   side_effect=lambda command, **_: (
                                       "0.2.2-rc.5" if "--version" in command else wrong)):
                with self.assertRaises(SystemExit):
                    LAUNCHER.compose(paths, {}, overlay)
