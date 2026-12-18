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
        with mock.patch.dict(LAUNCHER.ENV, {"EU4_RESEARCH_CORPUS": str(trusted)}):
            self.assertEqual(LAUNCHER.research_corpus(), trusted)
        for configured in ("", "relative", str(root / "missing")):
            with mock.patch.dict(LAUNCHER.ENV, {"EU4_RESEARCH_CORPUS": configured}):
                with self.assertRaises(SystemExit):
                    LAUNCHER.research_corpus()
        checkout = root / "checkout"
        checkout.mkdir()
        with mock.patch.object(LAUNCHER.evidence_store, "REPO_ROOT", checkout), \
                mock.patch.dict(LAUNCHER.ENV, {}):
            LAUNCHER.ENV.pop("EU4_RESEARCH_CORPUS", None)
            with self.assertRaises(SystemExit):
                LAUNCHER.research_corpus()
            (checkout / "static-research").mkdir()
            self.assertEqual(LAUNCHER.research_corpus(),
                             (checkout / "static-research").resolve())

    def test_live_capture_mode_binding(self):
        root = support.scratch(self).resolve()
        paths = {k: root / k for k in ("candidate", "validator", "git_dir", "home",
                                       "evidence", "tmp", "dsh", "exe", "lib", "place", "iso", "probe")}
        for k in ("candidate", "validator", "git_dir", "home", "evidence", "tmp"):
            paths[k].mkdir()
        for k in ("dsh", "exe", "lib", "place", "iso", "probe"):
            paths[k].write_bytes(k.encode())
        settings = root / "settings.txt"
        settings.write_bytes(support.SETTINGS_ORIGINAL)
        corpus = root / "static-research"
        target = root / "pinned.json"
        target.write_text(json.dumps({"sha256": sha256_file(paths["exe"]),
            "text_rva": {"start": "0x0", "end": "0x100000000"}}))
        offline_argv = ["--workspace", str(paths["candidate"]), "--validator",
                        str(paths["validator"]), "--validator-commit", "a" * 40]
        live_bindings = dict(zip(
            ("--live-exe", "--live-placement-lib", "--live-isolate-lib",
             "--live-window-probe", "--live-capture-lib"),
            (str(paths[k]) for k in ("exe", "place", "iso", "probe", "lib"))))

        def live_argv(*extra, omit=()):
            return offline_argv + [item for flag, value in live_bindings.items()
                                   if flag not in omit for item in (flag, value)] + list(extra)

        last = {}

        def run_cli(argv):
            last.clear()
            resolved = {**paths, "git_dir": str(paths["git_dir"]), "git_common": root,
                        "profile": paths["home"] / "profiles/eu4", "research_corpus": corpus}
            trusted = {"qualification_tmp": paths["tmp"], "home": paths["home"], "path": "/usr/bin:/bin", "dsh": paths["dsh"]}
            output = io.StringIO()
            with (mock.patch.multiple(LAUNCHER,
                    resolve=mock.Mock(return_value=resolved),
                    validate=mock.Mock(return_value=trusted),
                    writable_roots=mock.Mock(return_value=set()),
                    hold_lock=mock.Mock(return_value=0),
                    admit=mock.Mock(return_value={"branch": "b", "head": "b" * 40}),
                    run_once=mock.Mock(return_value=""),
                    compose=mock.Mock(), register_workspace=mock.Mock(), TARGET=target),
                  mock.patch.object(LAUNCHER.live_session.original_process,
                                    "DEFAULT_SETTINGS", settings),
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
            return json.loads(last["env"]["EU4_DSH_BINDINGS"]) if last.get("env") else None

        def refused(argv, *fragments):
            with self.assertRaises(SystemExit) as caught:
                run_cli(argv)
            self.assertFalse(last["executed"])
            for fragment in fragments:
                self.assertIn(fragment, str(caught.exception))

        command = "/goal Drive the autonomous native Metal migration of authentic EU4 defined in AGENTS.md within the authorized session envelope. Resume from the current repository state. Continue autonomously until the envelope is exhausted, a genuine blocker prevents further meaningful authorized progress, or the mission is achieved."
        with mock.patch.dict(LAUNCHER.ENV, {"OPENCODE_GO_API_KEY": "sentinel-secret"}):
            live = run_cli(live_argv("--minutes", "30"))
            live_output = last["stdout"]
            offline = run_cli(offline_argv + ["--minutes", "45"])
            offline_output = last["stdout"]
        self.assertEqual(live["live"]["capture"]["mode"], "gl")
        self.assertEqual(last["argv"], [str(paths["dsh"]), "--profile", "eu4", "--port", "0"])
        self.assertEqual([last["env"][k] for k in ("DSH_HOME", "EU4_EVIDENCE_ROOT", "EU4_RESEARCH_CORPUS")],
                         [str(paths["home"]), str(paths["evidence"]), str(corpus)])
        for bindings, minutes, mode, output in (
                (live, 30, "live-enabled", live_output),
                (offline, 45, "offline-only", offline_output)):
            deadline = bindings["native"]["deadline"]
            utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(deadline)))
            expected = (
                f"Candidate {paths['candidate']} on b at {'b' * 40}",
                f"Validator {paths['validator']} at {'a' * 40}",
                f"Envelope {minutes} minutes, deadline {utc}, {mode}",
                f"Source policy {LAUNCHER.SOURCE_POLICY}",
                f"Locations evidence {paths['evidence']}, DSH_HOME {paths['home']}, sessions {paths['home'] / 'sessions'}",
                "URL reported by DSH", f"workspace {paths['candidate'].name} ({paths['candidate']})")
            for line in expected:
                self.assertIn(line, output)
            self.assertNotIn("54,448", output)
            self.assertNotIn("permanent ceiling", output)
            self.assertEqual([line for line in output.splitlines()
                              if line.startswith("/goal ")], [command])
            self.assertNotIn("sentinel-secret", output)
            self.assertNotIn("54,948", output)
            self.assertEqual(bindings["live"] and str(bindings["live"]["capture"]["deadline"]),
                             deadline if mode == "live-enabled" else None)
            record = json.loads(LAUNCHER.launch_record(Path(bindings["native"]["stopPath"]))
                                .read_text())
            expected_record = {
                "candidate": {"path": str(paths["candidate"]), "branch": "b", "head": "b" * 40},
                "validator": {"path": str(paths["validator"]), "commit": "a" * 40},
                "envelope": {"minutes": minutes, "deadline": utc,
                             "live": mode == "live-enabled",
                             "source_policy": LAUNCHER.SOURCE_POLICY},
                "locations": {"evidence": str(paths["evidence"]), "home": str(paths["home"]), "sessions": str(paths["home"] / "sessions")},
                "disposition": "awaiting_submission",
            }
            self.assertEqual({key: record[key] for key in expected_record}, expected_record)
            self.assertNotIn("sentinel-secret", json.dumps(record))
        self.assertEqual(run_cli(live_argv("--live-capture-mode", "metal-live"))["live"]["capture"]["mode"],
                         "metal-live")
        for absent in [*((flag,) for flag in live_bindings), ("--live-capture-lib",)]:
            with self.subTest(missing=absent):
                refused(live_argv(omit=absent), "live bindings require", *absent)
        for timeout in ("14", "121"):
            with self.subTest(timeout=timeout):
                refused(live_argv("--live-timeout", timeout), "--live-timeout")

        def binding(relative):
            return {"path": str((paths["candidate"] / relative).resolve()),
                    "root": str((paths["candidate"] / ".build").resolve()),
                    "workspace": str(paths["candidate"])}

        evolving = run_cli(live_argv("--live-candidate-metal", ".build/x86_64/libeu4-metal-live.dylib"))
        capture = evolving["live"]["capture"]
        self.assertNotIn("mode", capture)
        self.assertEqual(capture["modes"], ["gl", "metal-live"])
        self.assertEqual(capture["candidate"], binding(".build/x86_64/libeu4-metal-live.dylib"))
        self.assertEqual(capture["files"]["library"], [str(paths["lib"].resolve()),
                                                       sha256_file(paths["lib"])])
        gl = run_cli(live_argv("--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"))
        self.assertNotIn("captureGl", gl["live"])
        self.assertEqual(gl["live"]["candidateGl"], binding(".build/x86_64/libeu4-gl-live.dylib"))
        combined = run_cli(live_argv(
            "--live-candidate-metal", ".build/x86_64/libeu4-metal-live.dylib",
            "--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"))
        self.assertNotEqual(combined["live"]["capture"]["candidate"]["path"],
                            combined["live"]["candidateGl"]["path"])
        refused(offline_argv + ["--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"],
                "live bindings require")
        (paths["candidate"] / ".build").mkdir()
        (root / "outside.dylib").write_bytes(b"outside")
        (paths["candidate"] / ".build/escape.dylib").symlink_to(root / "outside.dylib")
        (paths["candidate"] / ".build/both.dylib").write_bytes(b"both")
        (paths["candidate"] / ".build/alias.dylib").symlink_to("both.dylib")
        (paths["candidate"] / ".build/hard.dylib").hardlink_to(paths["candidate"] / ".build/both.dylib")
        (paths["candidate"] / ".build/Case.dylib").write_bytes(b"case")
        for metal_path, gl_path in ((".build/both.dylib", ".build/both.dylib"),
                (".build/both.dylib", ".build/alias.dylib"),
                (".build/both.dylib", ".build/hard.dylib"),
                (".build/Case.dylib", ".build/case.dylib"), (".build/Caf\u00e9.dylib", ".build/Cafe\u0301.dylib")):
            refused(live_argv("--live-candidate-metal", metal_path,
                              "--live-candidate-gl", gl_path), "must be distinct")
        for flag in ("--live-candidate-metal", "--live-candidate-gl"):
            for relative in ("/absolute/lib.dylib", "../escape.dylib", ".build/escape.dylib",
                             ".build/../../escape.dylib"):
                with self.subTest(flag=flag, relative=relative), self.assertRaises(SystemExit):
                    run_cli(live_argv(flag, relative))
        refused(live_argv("--live-candidate-metal", ".build/x.dylib",
                          "--live-capture-mode", "metal-live"), "cannot be combined")

        state = paths["home"] / "state"
        for stale in state.glob("launch-*.json"):
            stale.unlink()
        with (mock.patch.object(LAUNCHER.time, "time", side_effect=[1000.0, 2000.0]),
              self.assertRaises(SystemExit)):
            run_cli(offline_argv + ["--minutes", "1"])
        expired = json.loads(next(state.glob("launch-*.json")).read_text())
        self.assertFalse(last["executed"])
        self.assertNotIn("/goal ", last["stdout"])
        self.assertEqual(expired["disposition"], "expired")
        self.assertEqual((expired.get("goal"), expired.get("session")), (None, None))
        original = settings.read_bytes()
        for document in (original.replace(b"borderless=no", b"borderless=maybe"),
                         original.replace(b"fullScreen=yes",
                                          b"fullScreen=yes\n    fullScreen=no")):
            settings.write_bytes(document)
            refused(live_argv(), "settings_malformed", str(settings))
        settings.unlink()
        refused(live_argv(), "live settings prerequisite missing", "settings_missing", str(settings))
