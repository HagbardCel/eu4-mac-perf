"""Launcher trusted-path admission and live-capture mode binding, without starting DSH."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from dsh import run as LAUNCHER
from tests import support
from tools.evidence import sha256_file


class LauncherPathTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "darwin", "requires macOS Seatbelt")
    def test_candidate_sandbox_reads_and_writes(self):
        root = support.scratch(self).resolve()
        workspace, objects, archive, evidence, corpus, shader_deps, gproj, gscratch = [
            root / name for name in ("candidate", "store", "archive", "evidence", "corpus",
                                     "shader-deps", "ghidra-proj", "ghidra-scratch")]
        for directory in (workspace / ".build", objects, archive, corpus, shader_deps, gproj, gscratch,
                          evidence / "research/dsh-trace-abcdefgh", evidence / "research/old-worktree",
                          evidence / "original/functions"):
            directory.mkdir(parents=True)
            (directory / "sentinel").write_text("present")
        gmeta = evidence / "original/ghidra_project.json"
        gmeta.write_text("present")
        (workspace / ".git").write_text("metadata")
        (workspace / "alias").symlink_to(archive / "sentinel")
        for hidden in ("AGENTS.md", "docs/budget.md", "docs/assessment/a.md", "docs/plans/p.md"):
            target = workspace / hidden
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("harness-only")
        args = dict(candidate=workspace, git_common=objects, evidence=evidence,
                    validator=archive, home=root / "home")
        emulation = {"ghidra": shader_deps, "java": shader_deps, "metadata": gmeta,
                     "project_dir": gproj, "scratch": gscratch}
        with mock.patch.dict(LAUNCHER.ENV, {"EU4_SHADER_DEPS_PREFIX": str(archive)}):
            with self.assertRaisesRegex(SystemExit, "overlap operator data"):
                LAUNCHER.sandbox_profile(args, {"research_corpus": corpus})
        with mock.patch.dict(LAUNCHER.ENV, {"EU4_SHADER_DEPS_PREFIX": str(shader_deps)}):
            profile = LAUNCHER.sandbox_profile(args, {"research_corpus": corpus, "emulation": emulation})
        runner = [sys.executable, "-I", "-B", str(LAUNCHER.ROOT / "dsh/run.py"),
                  "--sandbox-worker", str(workspace), profile, json.dumps(LAUNCHER.compiler_environment())]
        installed = Path(shutil.which("dsh")).resolve().parents[1] / "node_modules/@deepseek-ai"
        provider = """
import { pathToFileURL } from 'node:url';
const [modules, workspace, runner] = process.argv.slice(1);
const load = name => import(pathToFileURL(`${modules}/${name}/lib/index.js`));
const { Context } = await load('cordis');
const { default: Sandbox } = await load('dsh-sandbox-local');
const ctx = new Context();
ctx.plugin(Sandbox, { runnerCommand: JSON.parse(runner), runnerFailureSignatures: ['eu4-seatbelt:'] });
await new Promise(resolve => setImmediate(resolve));
const { argv } = await ctx.sandbox.confine(['/bin/true'], { workspaceRoot: workspace, mode: 'workspace-write' });
process.stdout.write(JSON.stringify(argv.slice(0, -1)));
"""
        wrapped = json.loads(subprocess.check_output(
            ["node", "--input-type=module", "-e", provider, str(installed),
             str(workspace), json.dumps(runner)], text=True))
        allowed = [objects / "sentinel", corpus / "sentinel",
                   evidence / "research/dsh-trace-abcdefgh/sentinel", shader_deps / "sentinel",
                   gmeta, gproj / "sentinel"]
        denied = [archive / "sentinel", workspace / "alias",
                  evidence / "research/old-worktree/sentinel",
                  evidence / "original/functions/sentinel",
                  workspace / "AGENTS.md", workspace / "docs/budget.md",
                  workspace / "docs/assessment/a.md", workspace / "docs/plans/p.md"]
        probe = """
import os, pathlib, shutil, subprocess, sys
for p in sys.argv[1:7]:
    assert pathlib.Path(p).read_text() == "present"
for p in sys.argv[7:]:
    try:
        pathlib.Path(p).read_bytes()
    except PermissionError:
        pass
    else:
        raise AssertionError(p)
(pathlib.Path(os.environ["EU4_GHIDRA_TMP"]) / "stage").write_text("ok")
deps = pathlib.Path(os.environ["EU4_SHADER_DEPS_PREFIX"]).resolve()
assert deps == pathlib.Path(sys.argv[4]).resolve().parent
try:
    (deps / "mutated").write_text("no")
except PermissionError:
    pass
else:
    raise AssertionError("shader deps prefix was writable")
git_bin = shutil.which("git")
assert git_bin and git_bin != "/usr/bin/git", git_bin
assert subprocess.check_output(["git", "--version"], text=True).startswith("git version ")
ws = pathlib.Path.cwd().resolve()
assert pathlib.Path(os.environ["TMPDIR"]).resolve() == ws / ".build/.sandbox-tmp"
assert pathlib.Path(os.environ["HOME"]).resolve() == ws / ".build/.sandbox-home"
sibling = ws / ".build/trace-evidence-ok/research"
sibling.mkdir(parents=True, exist_ok=True)
assert (ws / ".build/.sandbox-tmp") not in sibling.parents
"""
        child = [sys.executable, "-I", "-c", probe, *map(str, allowed + denied)]
        child_env = {**os.environ, "EU4_SHADER_DEPS_PREFIX": str(shader_deps),
                     "EU4_GHIDRA_TMP": str(gscratch)}
        result = subprocess.run([*wrapped, *child], cwd=workspace, env=child_env,
                                capture_output=True, text=True)
        if result.returncode == 71 and "sandbox_apply: Operation not permitted" in result.stderr:
            self.skipTest("outer sandbox disallows nested Seatbelt")
        self.assertEqual(result.returncode, 0, result.stderr)
        command = shlex.join(child)
        for shell in (command, f"{command} & wait $!", "printf changed > .git"):
            with self.subTest(shell=shell[:40]):
                completed = subprocess.run([*wrapped, "/bin/bash", "-c", shell],
                                           cwd=workspace, env=child_env,
                                           capture_output=True, text=True)
                self.assertEqual(completed.returncode == 0, shell != "printf changed > .git",
                                 completed.stderr)
        self.assertEqual((workspace / ".git").read_text(), "metadata")
        rejected = subprocess.run([*runner, "--", "/bin/true"], capture_output=True, text=True)
        self.assertIn(LAUNCHER.RUNNER_ERROR, rejected.stderr)

    def test_sandbox_admits_resolved_toolchain_and_homebrew_config(self):
        root = support.scratch(self).resolve()
        for name in ("candidate", "evidence", "corpus"):
            (root / name).mkdir()
        (root / "evidence/research").mkdir()
        args = dict(candidate=root / "candidate", git_common=root / "store",
                    evidence=root / "evidence", validator=root / "validator",
                    home=root / "home")
        profile = LAUNCHER.sandbox_profile(args, {"research_corpus": root / "corpus"})
        self.assertIn('/opt/homebrew/etc', profile)
        self.assertIn('/Applications/Xcode.app', profile)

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
            with self.assertRaisesRegex(SystemExit, "static corpus files unavailable"):
                LAUNCHER.research_corpus(candidate, {temp})
            with self.assertRaisesRegex(SystemExit, "candidate-controlled"):
                LAUNCHER.research_corpus(trusted, {temp})
        with mock.patch.dict(LAUNCHER.ENV, {"GHIDRA_INSTALL": str(root / "absent"), "JAVA_HOME": str(root / "absent")}):
            self.assertIsNone(LAUNCHER.emulation_binding({"candidate": candidate, "evidence": root}, {temp}))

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
        base_argv = ["--workspace", str(paths["candidate"]), "--validator",
                     str(paths["validator"]), "--validator-commit", "a" * 40]
        offline_argv = base_argv + ["--offline"]
        live_bindings = dict(zip(
            ("--live-exe", "--live-placement-lib", "--live-isolate-lib",
             "--live-window-probe", "--live-capture-lib"),
            (str(paths[k]) for k in ("exe", "place", "iso", "probe", "lib"))))

        def live_argv(*extra, omit=()):
            return base_argv + [item for flag, value in live_bindings.items()
                                if flag not in omit for item in (flag, value)] + list(extra)

        last = {}

        def run_cli(argv):
            last.clear()
            resolved = {**paths, "git_dir": str(paths["git_dir"]), "git_common": root,
                        "profile": paths["home"] / "profiles/eu4"}
            trusted = {"qualification_tmp": paths["tmp"], "home": paths["home"],
                       "path": "/usr/bin:/bin", "dsh": paths["dsh"], "research_corpus": corpus}
            output = io.StringIO()
            with (mock.patch.multiple(LAUNCHER,
                    resolve=mock.Mock(return_value=resolved),
                    validate=mock.Mock(return_value=trusted),
                    writable_roots=mock.Mock(return_value=set()),
                    hold_lock=mock.Mock(return_value=0),
                    admit=mock.Mock(return_value={"branch": "b", "head": "b" * 40}),
                    sandbox_profile=mock.Mock(return_value="(version 1)"),
                    compiler_environment=mock.Mock(return_value={
                        "EU4_NM": "/x/nm", "EU4_OTOOL": "/x/otool"}),
                    run_once=mock.Mock(return_value=""),
                    verify_integration_gl_host=mock.Mock(),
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

        pinned = root / "pinned.eu4"
        pinned.write_bytes(b"pinned save")
        save_flag = ["--live-continue-save", str(pinned)]
        save_digest = sha256_file(pinned)
        game_argument = "--start_tag=VEN"
        for argv, minutes, capture_mode, digest, gameplay in (
                (live_argv("--minutes", "35791", *save_flag, f"--live-game-argument={game_argument}"),
                 35791, "gl", save_digest, True),
                (offline_argv, 120, None, None, False),
                (live_argv(), 120, "gl", None, False),
                (live_argv("--live-capture-mode", "metal-live", *save_flag), 120, "metal-live", save_digest, False)):
            with (mock.patch.dict(LAUNCHER.ENV, {"OPENCODE_GO_API_KEY": "sentinel-secret"}),
                  mock.patch.object(LAUNCHER.time, "time", return_value=1000.0)):
                bindings = run_cli(argv)
            self.assertEqual(last["argv"], [str(paths["dsh"]), "--profile", "eu4", "--port", "0"])
            self.assertEqual([last["env"][k] for k in ("DSH_HOME", "EU4_EVIDENCE_ROOT", "EU4_RESEARCH_CORPUS")],
                             [str(paths["home"]), str(paths["evidence"]), str(corpus)])
            for name, tool in (("EU4_NM", "/x/nm"), ("EU4_OTOOL", "/x/otool")):
                self.assertEqual(bindings["qualifierEnvironment"][name], tool)
            capture = bindings["live"] and bindings["live"]["capture"]
            self.assertEqual(capture and capture["mode"], capture_mode)
            if digest:
                self.assertEqual(capture["continueSave"], {"path": str(pinned), "sha256": digest})
                args = [game_argument, "--continuelastsave"] if gameplay else ["--continuelastsave"]
                self.assertEqual(capture["gameArguments"], args)
            mode = "live-enabled" if capture_mode else "offline-only"
            output = last["stdout"]
            deadline = bindings["native"]["deadline"]
            self.assertEqual(float(deadline), 1000 + minutes * 60)
            utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(deadline)))
            command, = (line for line in output.splitlines() if line.startswith("/goal "))
            self.assertIn(f"(deadline {utc})", command)
            self.assertIn("A pinned save is bound." if gameplay else "With no pinned original-GL scenario bound,", command)
            expected = (
                f"Candidate {paths['candidate']} on b at {'b' * 40}",
                f"Validator {paths['validator']} at {'a' * 40}",
                f"Envelope {minutes} minutes, deadline {utc}, {mode}, pinned save SHA-256 {digest or 'absent'}",
                f"Source policy {LAUNCHER.SOURCE_POLICY}",
                f"Locations evidence {paths['evidence']}, DSH_HOME {paths['home']}, sessions {paths['home'] / 'sessions'}",
                "URL reported by DSH", f"workspace {paths['candidate'].name} ({paths['candidate']})")
            for line in expected:
                self.assertIn(line, output)
            self.assertEqual(bindings["live"] and str(bindings["live"]["capture"]["deadline"]),
                             deadline if mode == "live-enabled" else None)
            record = json.loads(LAUNCHER.launch_record(Path(bindings["native"]["stopPath"]))
                                .read_text())
            expected_record = {
                "candidate": {"path": str(paths["candidate"]), "branch": "b", "head": "b" * 40},
                "validator": {"path": str(paths["validator"]), "commit": "a" * 40},
                "envelope": {"minutes": minutes, "deadline": utc,
                             "live": mode == "live-enabled", "pinned_save_sha256": digest,
                             "source_policy": LAUNCHER.SOURCE_POLICY},
                "locations": {"evidence": str(paths["evidence"]), "home": str(paths["home"]), "sessions": str(paths["home"] / "sessions")},
                "disposition": "awaiting_submission",
            }
            self.assertEqual({key: record[key] for key in expected_record}, expected_record)
            for private in ("sentinel-secret", str(pinned), game_argument):
                self.assertNotIn(private, output + json.dumps(record))
        for minutes in ("0", "35792"):
            refused(live_argv("--minutes", minutes), "--minutes")
        for flag in live_bindings:
            with self.subTest(missing=flag):
                refused(live_argv(omit=(flag,)), "live bindings require", flag)
        for timeout in ("14", "121"):
            with self.subTest(timeout=timeout):
                refused(live_argv("--live-timeout", timeout), "--live-timeout")
        too_many = sum((["--live-game-argument", f"a{i}"] for i in range(16)), [])
        refused(live_argv("--live-continue-save", str(pinned), *too_many), "at most 16")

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
        self.assertEqual(gl["live"]["capture"]["modes"], ["gl", "gl-live"])
        shadow = run_cli(live_argv(
            "--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib",
            "--live-gl-shadow"))
        self.assertEqual(shadow["live"]["capture"]["modes"],
                         ["gl", "gl-live", "gl-shadow"])
        combined = run_cli(live_argv(
            "--live-candidate-metal", ".build/x86_64/libeu4-metal-live.dylib",
            "--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"))
        self.assertNotEqual(combined["live"]["capture"]["candidate"]["path"],
                            combined["live"]["candidateGl"]["path"])
        refused(live_argv("--live-gl-shadow"), "--live-gl-shadow requires --live-candidate-gl")
        for extra, message in (
            (["--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"], "live bindings require"),
            (["--live-gl-shadow"], "live bindings require"),
            (["--live-timeout", "120"], "live bindings require"),
            (["--live-capture-mode", "gl"], "live bindings require"),
            (["--offline", "--live-exe", str(paths["exe"])], "cannot be combined"),
            (["--offline", "--live-timeout", "120"], "cannot be combined"),
            (["--offline", "--live-capture-mode", "gl"], "cannot be combined"),
            (["--offline", "--live-candidate-gl", ".build/x86_64/libeu4-gl-live.dylib"], "cannot be combined"),
            (["--offline", "--live-gl-shadow"], "cannot be combined"),
        ):
            with self.subTest(launch_mode=extra):
                refused(base_argv + extra, message)
        with (mock.patch.object(LAUNCHER, "resolve") as r, mock.patch.object(LAUNCHER, "hold_lock") as l,
              mock.patch.object(LAUNCHER, "admit") as a, self.assertRaises(SystemExit) as caught):
            LAUNCHER.main(base_argv)
        self.assertIn("--offline", str(caught.exception))
        for mocked in (r, l, a): mocked.assert_not_called()
        (paths["candidate"] / ".build").mkdir(exist_ok=True)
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

    def test_migration_instructions_and_profile_composition(self):
        root = support.scratch(self).resolve()
        repo, candidate, validator = (root / name for name in ("repo", "candidate", "validator"))

        def commit(directory, message, *files):
            if files:
                LAUNCHER.git(directory, "add", *files)
            LAUNCHER.git(directory, "-c", "user.name=T", "-c", "user.email=t@t", "commit", "-qm", message)

        for directory in (repo, validator):
            directory.mkdir()
            LAUNCHER.git(directory, "init", "-q")
            (directory / "README.md").write_text("base\n", encoding="utf-8")
            commit(directory, "init", "README.md")
        (repo / "AGENTS.md").write_text("# Dev instructions\n", encoding="utf-8")
        (repo / "AGENTS.migration.md").write_text("# Migration brief\n", encoding="utf-8")
        for rel in ("docs/budget.md", "docs/assessment/a.md", "docs/plans/p.md", "docs/status.md"):
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(f"# {rel}\n", encoding="utf-8")
        commit(repo, "brief", "AGENTS.md", "AGENTS.migration.md",
               "docs/budget.md", "docs/assessment/a.md", "docs/plans/p.md", "docs/status.md")
        revision = LAUNCHER.git(repo, "rev-parse", "HEAD").strip()
        with mock.patch.object(LAUNCHER, "ROOT", repo):
            LAUNCHER.seed_candidate(candidate, revision)
        common = candidate / "candidate.git"
        candidate = candidate / "workspace"
        for hidden in ("AGENTS.md", "docs/budget.md", "docs/assessment", "docs/plans"):
            self.assertFalse((candidate / hidden).exists(), hidden)
        self.assertTrue((candidate / "docs/status.md").is_file())
        self.assertEqual(LAUNCHER.git(candidate, "status", "--porcelain").strip(), "")
        paths = {"candidate": candidate, "validator": validator,
                 "git_common": common,
                 "git_dir": LAUNCHER.git(candidate, "rev-parse", "--absolute-git-dir").strip()}
        args = mock.Mock(validator_commit=LAUNCHER.git(validator, "rev-parse", "HEAD").strip())
        with mock.patch.object(LAUNCHER, "ROOT", repo):
            self.assertEqual(LAUNCHER.admit(paths, args)["anchor"], revision)
            self.assertEqual(LAUNCHER.git(candidate, "rev-list", "--count", "HEAD").strip(), "1")
            old = LAUNCHER.git(repo, "rev-parse", "HEAD^").strip()
            with self.assertRaises(SystemExit):
                LAUNCHER.git(candidate, "cat-file", "-e", old)
            LAUNCHER.git(candidate, "tag", "unrelated")
            with self.assertRaisesRegex(SystemExit, "independent shallow Git store"):
                LAUNCHER.admit(paths, args)
            LAUNCHER.git(candidate, "tag", "-d", "unrelated")

            brief = candidate / "AGENTS.migration.md"
            (candidate / "science.py").write_text("progress = 1\n")
            commit(candidate, "unfinished work", "science.py")
            settled = LAUNCHER.admit(paths, args)["head"]
            (repo / brief.name).write_text("# Updated instructions\n")
            with self.assertRaisesRegex(SystemExit, "differs from integration checkout"):
                LAUNCHER.admit(paths, args)
            shutil.copyfile(repo / brief.name, brief)
            commit(candidate, "refresh brief", brief.name)
            self.assertEqual(LAUNCHER.admit(paths, args)["anchor"], revision)
            self.assertEqual(LAUNCHER.git(candidate, "rev-parse", "HEAD^").strip(), settled)
            self.assertEqual(LAUNCHER.git(candidate, "diff", "--name-only", settled).strip(), brief.name)
            for label, mutate, message in (
                ("missing", lambda: brief.unlink(), "readable regular non-symlink file"),
                ("symlink", lambda: (brief.unlink(), brief.symlink_to("AGENTS.md")), "readable regular non-symlink file"),
                ("directory", lambda: (brief.unlink(), brief.mkdir()), "regular file"),
                ("empty", lambda: brief.write_text("  \n", encoding="utf-8"), "non-empty"),
                ("oversized", lambda: brief.write_bytes(b"a" * (LAUNCHER.MAX_INSTRUCTION_BYTES + 1)), "<= 65536"),
                ("invalid-utf8", lambda: brief.write_bytes(b"\xff\xfe"), "valid UTF-8"),
                ("drifted", lambda: brief.write_text("# Stale brief\n", encoding="utf-8"), "differs from integration checkout"),
            ):
                with self.subTest(case=label):
                    try:
                        mutate()
                        with self.assertRaisesRegex(SystemExit, message):
                            LAUNCHER.verify_migration_instructions(candidate)
                    finally:
                        if brief.is_dir() and not brief.is_symlink():
                            brief.rmdir()
                        elif brief.exists() or brief.is_symlink():
                            brief.unlink()
                        LAUNCHER.git(candidate, "checkout", "--", "AGENTS.migration.md")
            brief.chmod(0)
            try:
                with self.assertRaisesRegex(SystemExit, "readable regular non-symlink file"):
                    LAUNCHER.verify_migration_instructions(candidate)
            finally:
                brief.chmod(0o644)
            for label, setup in (
                ("untracked-ignored", lambda: (
                    LAUNCHER.git(candidate, "rm", "-q", "AGENTS.migration.md"),
                    (candidate / ".gitignore").write_text("AGENTS.migration.md\n", encoding="utf-8"),
                    commit(candidate, "drop", ".gitignore"),
                    brief.write_text("# Untracked brief\n", encoding="utf-8"),
                )),
                ("tracked-symlink", lambda: (
                    (candidate / ".gitignore").write_text("", encoding="utf-8"),
                    brief.unlink(),
                    brief.symlink_to("AGENTS.md"),
                    commit(candidate, "link", ".gitignore", "AGENTS.migration.md"),
                )),
            ):
                with self.subTest(case=label):
                    setup()
                    with self.assertRaisesRegex(
                            SystemExit, "tracked as a regular file|readable regular non-symlink file"):
                        LAUNCHER.admit(paths, args)

        dsh_bin = shutil.which("dsh")
        self.assertIsNotNone(dsh_bin, "pinned dsh must be installed")
        home = root / "dsh-home"
        env = {**os.environ, "DSH_HOME": str(home), "EU4_DSH_RUNNER": '["/usr/bin/false"]'}
        subprocess.check_call([dsh_bin, "--profile", "eu4", "--from-default-profile", "web", "--dump-config"],
                              env=env, stdout=subprocess.DEVNULL)
        profile = home / "profiles/eu4"
        (profile / "node_modules/@eu4").mkdir(parents=True, exist_ok=True)
        (profile / "node_modules/@eu4/dsh").symlink_to(LAUNCHER.PLUGIN)
        LAUNCHER.compose({"profile": profile, "dsh": Path(dsh_bin)}, env)
        composed_preset = LAUNCHER.standard_preset_patch(
            subprocess.check_output([dsh_bin, "--profile", "eu4", "--dump-default-config"],
                                    env=env, text=True))
        std_instr = ("- id: preset-standard\n  config:\n    id: standard\n    plugins:\n"
                     "      - id: agent-instructions\n        name: '@deepseek-ai/dsh-agent-instructions'\n"
                     "        config:\n          maxBytes: 65536\n")
        for label, home_patch, message in (
            ("re-enable-ptc", "- id: preset-ptc\n  disabled: false\n", "preset-ptc must be disabled"),
            ("re-enable-host-instr", "- id: agent-instructions\n  disabled: false\n", "agent-instructions must be disabled"),
            ("wrong-default-preset", "- id: agent-preset-registry\n  config:\n    default: ptc\n", "default to standard"),
            ("custom-preset", "- insert:\n    - id: preset-custom\n      name: '@deepseek-ai/dsh-agent-preset'\n      config:\n        id: custom\n        plugins: []\n", "preset-custom must be disabled"),
            ("wrong-candidate", std_instr + "          instructionFileCandidates: [AGENTS.md]\n          localInstructionFileCandidates: []\n", "load only AGENTS.migration.md"),
            ("local-overlay", std_instr + "          instructionFileCandidates: [AGENTS.migration.md]\n          localInstructionFileCandidates: [AGENTS.local.md]\n", "load only AGENTS.migration.md"),
            ("re-enable-agent-team", "- id: tool-agent-team\n  disabled: false\n", "tool-agent-team must be disabled"),
            ("re-enable-deliverables", "- id: deliverable-file-references\n  disabled: false\n", "deliverable-file-references must be disabled"),
            ("re-enable-harness-dev", "- id: harness-dev-context\n  disabled: false\n", "harness-dev-context must be disabled"),
            ("re-enable-surface", "- id: web-runtime\n  config:\n    surfaceContext: true\n", "surfaceContext"),
            ("wrong-runner", "- id: sandbox\n  config:\n    runnerCommand: []\n",
             "bound Seatbelt runner"),
            ("raise-spill", "- id: spill-policy\n  config:\n    maxInlineTokens: 12500\n", "maxInlineTokens"),
            ("re-enable-preset-skill", composed_preset.replace(
                "      - id: skill-filesystem\n" + dict(LAUNCHER.PRESET_PLUGINS.findall(composed_preset))["skill-filesystem"],
                "      - id: skill-filesystem\n        name: '@deepseek-ai/dsh-skill-filesystem'\n        disabled: false\n"),
             "preset-standard.skill-filesystem must be disabled"),
            ("tamper-compaction", composed_preset.replace("thresholdRatio: 0.28", "thresholdRatio: 0.8"),
             "bounded compaction-basic policy"),
            ("re-enable-pruner", composed_preset.replace(
                "          - id: tool-result-pruner\n" + LAUNCHER.TOOL_RESULT_PRUNER_BLOCK,
                "          - id: tool-result-pruner\n            name: '@deepseek-ai/dsh-compaction-tool-result-pruner'\n            disabled: false\n"),
             "must disable tool-result-pruner"),
            ("re-enable-todo", composed_preset.replace(
                "      - id: tool-todo\n" + dict(LAUNCHER.PRESET_PLUGINS.findall(composed_preset))["tool-todo"],
                "      - id: tool-todo\n        name: '@deepseek-ai/dsh-tool-todo'\n        disabled: false\n"),
             "preset-standard.tool-todo must be disabled"),
            ("raise-read-limit", composed_preset.replace("readLimit: 400", "readLimit: 2000"),
             "preset-standard.tool-fs must cap readLimit and readMaxBytes"),
            ("raise-read-bytes", composed_preset.replace("readMaxBytes: 24576", "readMaxBytes: 51200"),
             "preset-standard.tool-fs must cap readLimit and readMaxBytes"),
        ):
            with self.subTest(tamper=label):
                (home / "cordis.patch.yml").write_text(home_patch, encoding="utf-8")
                with self.assertRaisesRegex(SystemExit, message):
                    LAUNCHER.compose({"profile": profile, "dsh": Path(dsh_bin)}, env)
        (home / "cordis.patch.yml").unlink()

    def test_verify_integration_gl_host_refuses_missing_stale_and_broken_hosts(self):
        host = support.scratch(self).resolve() / "eu4-gl-host"
        with self.assertRaisesRegex(SystemExit, "missing"):
            LAUNCHER.verify_integration_gl_host(host)
        host.write_bytes(b"host")
        with mock.patch.object(LAUNCHER.artifacts, "build_current", return_value=False):
            with self.assertRaisesRegex(SystemExit, "stale"):
                LAUNCHER.verify_integration_gl_host(host)
        with mock.patch.object(LAUNCHER.artifacts, "build_current", return_value=True):
            for label, effect, pattern in (
                ("crash", LAUNCHER.replay_tool.ReplayUnavailable("no execution report (exit -11)"), "exit -11"),
                ("unknown-mode", LAUNCHER.replay_tool.ReplayUnavailable("no execution report (exit 2: unknown mode)"), "unknown mode"),
                ("invalid-report", {"ok": False, "execution": "failed", "reason": "dyld failure", "exit_code": 4}, "dyld failure"),
            ):
                with self.subTest(case=label):
                    kw = {"side_effect": effect} if isinstance(effect, Exception) else {"return_value": effect}
                    with mock.patch.object(LAUNCHER.replay_tool, "replay", **kw):
                        with self.assertRaisesRegex(SystemExit, pattern):
                            LAUNCHER.verify_integration_gl_host(host)
            with mock.patch.object(LAUNCHER.replay_tool, "replay",
                                   return_value={"ok": True, "execution": "completed", "exit_code": 0}):
                LAUNCHER.verify_integration_gl_host(host)

    def test_verify_validator_abi_warns_without_blocking_drift(self):
        root = support.scratch(self).resolve()
        integration, validator, candidate = (root / n for n in ("integration", "validator", "candidate"))
        for d in (integration, validator, candidate):
            (d / "validation").mkdir(parents=True)
            (d / "validation/qualify.py").write_text('TRUSTED_ABI = ("abi.h",)\n', encoding="utf-8")
            (d / "abi.h").write_text("v1\n", encoding="utf-8")
        with mock.patch.object(LAUNCHER, "ROOT", integration):
            buf = io.StringIO()
            with redirect_stdout(buf):
                LAUNCHER.verify_validator_abi(validator, candidate, "a" * 40)
            self.assertEqual(buf.getvalue(), "")
            (candidate / "abi.h").write_text("cand-ext\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                LAUNCHER.verify_validator_abi(validator, candidate, "a" * 40)
            self.assertIn("Warning: candidate TRUSTED_ABI differs", buf.getvalue())
            (integration / "abi.h").write_text("v2\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                LAUNCHER.verify_validator_abi(validator, candidate, "a" * 40)
            self.assertIn("drifts from integration checkout", buf.getvalue())
            self.assertIn("abi.h", buf.getvalue())
            self.assertEqual((drift := LAUNCHER.verify_validator_abi(validator, candidate, "a" * 40))["integration"], ["abi.h"])
            self.assertEqual(drift["candidate"], ["abi.h"])

    def test_sandbox_worker_prepends_operator_python_bin(self):
        root = support.scratch(self).resolve()
        workspace, cellar = root / "ws", root / "Cellar/python/bin"
        opt_bin, libexec = root / "opt/python/bin", root / "opt/python/libexec/bin"
        for d in (workspace, cellar, opt_bin, libexec):
            d.mkdir(parents=True)
        real_py = cellar / "python3.14"
        real_py.write_text("#!/bin/sh\necho ok-314\n")
        real_py.chmod(0o755)
        (opt_bin / "python3.14").symlink_to(real_py)
        (libexec / "python3").symlink_to(real_py)
        self.assertEqual(LAUNCHER.python_bin_dir(str(opt_bin / "python3.14")), libexec)
        captured = {}
        with mock.patch.object(LAUNCHER.os, "execve", side_effect=lambda *a: captured.update(argv=a[1], env=a[2])):
            LAUNCHER.sandbox_worker(str(workspace), "(version 3)",
                json.dumps({"PYTHON_BIN": str(libexec), "CC": "/usr/bin/clang", "GIT": "/usr/bin/git"}),
                [*LAUNCHER.RUNNER_ARGS, "--tmpfs", "/tmp", "--bind", str(workspace), str(workspace), "--", "/bin/true"])
        self.assertEqual(captured["env"]["PATH"].split(":")[0], str(libexec))
        self.assertEqual(subprocess.check_output(["python3"], env={"PATH": captured["env"]["PATH"]}, text=True).strip(), "ok-314")
        with self.assertRaisesRegex(SystemExit, "candidate-controlled"):
            LAUNCHER.protect(workspace / "py", workspace, set(), overlap=False)
