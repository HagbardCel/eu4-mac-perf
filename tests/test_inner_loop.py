"""A recorded issue is corrected through the real DSH runtime and the trusted checker."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import unittest
from unittest import mock

from agent import inner
from agent.inner import DSH
from tests import support
from tests.test_scenario import acquisition
from tools import assignment, scenario, scenario_check, shadow_loop

BODIES = "renderer/live/eu4_gl_live.cpp"
TOOLS = {"read", "read_image", "edit", "write", "grep", "glob", "eu4_research",
         "eu4_inspect_scenario", "eu4_check_scenario", "eu4_escalate"}


def scripted_model(test, turns: list) -> tuple[str, list]:
    """An OpenAI-compatible endpoint that answers with `turns` in order."""
    requests, stopped = [], threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            turn = turns[len(requests) - 1] if len(requests) <= len(turns) else "Done."
            if turn is None:  # a model that never answers
                stopped.wait()
                return
            if isinstance(turn, str):
                delta, finish = {"content": turn}, "stop"
            else:
                call = {"name": turn[0], "arguments": json.dumps(turn[1])}
                delta = {"tool_calls": [{"index": 0, "id": f"call-{len(requests)}",
                                         "type": "function", "function": call}]}
                finish = "tool_calls"
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for part, reason in (({"role": "assistant", **delta}, None), ({}, finish)):
                chunk = {"id": "c", "object": "chat.completion.chunk", "created": 0,
                         "model": "scripted",
                         "choices": [{"index": 0, "delta": part, "finish_reason": reason}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # Cleanups run last first: release a hanging answer before the server stops.
    test.addCleanup(server.server_close)
    test.addCleanup(server.shutdown)
    test.addCleanup(stopped.set)
    return f"http://127.0.0.1:{server.server_port}/v1", requests


def remove_body(path: Path, symbol: str) -> None:
    """Make one exported body missing again, if the repository has it."""
    text = path.read_text()
    at = text.find(f"{symbol}(")
    if at < 0:
        return
    end = text.index("\n}\n", at) + 3
    path.write_text(text[:text.rindex('extern "C"', 0, at)] + text[end:])


def candidate_checkout() -> Path:
    """A fresh candidate repository with the editable bodies; its build is kept."""
    candidate = support.REPO_ROOT / ".build/inner-test/candidate"
    for stale in ("renderer", ".git", ".build/inner"):
        shutil.rmtree(candidate / stale, ignore_errors=True)
    for name in assignment.access(support.REPO_ROOT, "g")["editable"]:
        (candidate / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(support.REPO_ROOT / name, candidate / name)
    remove_body(candidate / BODIES, "eu4_gl_live_draw_2d_lines")
    (candidate / ".gitignore").write_text(".build/\n")
    support.repository(candidate)
    return candidate


class InnerLoopTests(unittest.TestCase):
    def setUp(self):
        recorder = support.build("x86_64") / "eu4-live-host"
        self.dsh = shutil.which("dsh")
        if not recorder.is_file():
            self.skipTest("the x86-64 recorder is not built")
        if self.dsh is None or subprocess.run(
                [self.dsh, "--version"], capture_output=True, text=True,
                timeout=60).stdout.strip() != DSH:
            self.skipTest(f"DSH {DSH} is not installed")
        self.scratch = support.scratch(self).resolve()
        recording = self.scratch / "recording"
        recording.mkdir()
        subprocess.run([str(recorder)], check=True, timeout=120, capture_output=True,
                       env={**os.environ, "EU4_TEST_SCENARIO_DIR": str(recording)})
        self.issue = json.loads((recording / "recorded.json").read_text())
        stream = (recording / scenario.FILE).read_bytes()
        self.acquisition = acquisition(self.scratch / "acquired", self.issue, stream,
                                       scenario.parse(stream), recorder)
        self.home = self.scratch / "dsh-home"
        subprocess.run(["/bin/sh", str(support.REPO_ROOT / "agent/provision.sh")], check=True,
                       timeout=180, capture_output=True,
                       env={**os.environ, "EU4_DSH_HOME": str(self.home)})

    def wrapper(self, endpoint: str) -> str:
        """DSH with the scripted model added to the composed profile."""
        path = self.scratch / "dsh"
        path.write_text(f'''#!/bin/sh
patch="$DSH_HOME/profiles/eu4-inner/cordis.patch.yml"
case " $* " in *" --json "*) grep -q scripted "$patch" || cat >>"$patch" <<'EOF'
- id: llm-pi-ai
  config:
    providers:
      scripted:
        api: openai-completions
        baseURL: {endpoint}
        apiKeyEnv: SCRIPTED_KEY
        models:
          - id: scripted
            contextWindow: 200000
            maxTokens: 4000
EOF
;; esac
exec "{self.dsh}" "$@"
''')
        path.chmod(0o755)
        return str(path)

    def correct(self, candidate: Path, endpoint: str, minutes: float = 10):
        config = {"mode": "g", "checkout": str(candidate), "situations": [{"limit_seconds": 15}],
                  "inner": {"checks": 3, "minutes": minutes, "corrections": 1}}
        with mock.patch.dict(os.environ, {
                "EU4_EVIDENCE_ROOT": str(self.scratch / "evidence"),
                "EU4_RESEARCH_CORPUS": str(self.scratch / "corpus"),
                "EU4_DSH_PROVIDER": "scripted", "EU4_DSH_MODEL": "scripted",
                "SCRIPTED_KEY": "unused"}):
            deadline = time.time() + 900
            shadow_loop.build(candidate, "g", deadline)
            return shadow_loop.correct(
                config, self.acquisition, deadline,
                inner=lambda path: inner.run(path, dsh=self.wrapper(endpoint), home=self.home))

    def test_recorded_issue_is_corrected_checked_and_committed(self):
        candidate = candidate_checkout()
        body = (support.REPO_ROOT / "validation/scenario_bodies.cpp").read_text()
        body = body[body.index('extern "C"'):body.index("// end of the substitute")].replace(
            "substitute_draw_2d_lines", "eu4_gl_live_draw_2d_lines")
        endpoint, requests = scripted_model(self, [
            "I have not checked anything yet.",  # ends the turn; the loop resumes it
            ("read", {"file_path": "/etc/hosts"}),
            ("bash", {"command": "true"}),
            ("edit", {"file_path": "renderer/live/gl_live_sites.h",
                      "old_string": "#include <cstdint>", "new_string": ""}),
            ("eu4_inspect_scenario", {"view": "issue"}),
            ("eu4_check_scenario", {}),
            ("read", {"file_path": BODIES, "limit": 40}),
            ("edit", {"file_path": BODIES, "old_string": "#include <new>\n",
                      "new_string": f"#include <new>\n\n{body}"}),
            ("eu4_check_scenario", {}),
            ("read", {"file_path": BODIES, "limit": 5}),
            "Added the missing draw_2d_lines body.",
        ])
        library, record = self.correct(candidate, endpoint)
        self.assertEqual(record["stopped"], "passed", record)
        path = Path(record["assignment"])
        receipt = json.loads((path.parent / "receipt.json").read_text())
        checks = [json.loads((path.parent / f"checks/{n}.json").read_text()) for n in (1, 2)]

        self.assertEqual({tool["function"]["name"] for tool in requests[0]["tools"]}, TOOLS)
        task = json.dumps(requests[0]["messages"])
        for stated in ("void eu4_gl_live_draw_2d_lines(void **handle",
                       "docs/knowledge/gfx/draw/_GfxDraw2dLines.md", "missing_implementation"):
            self.assertIn(stated, task)
        results = {message["tool_call_id"]: message["content"]
                   for message in requests[-1]["messages"] if message["role"] == "tool"}
        self.assertIn("inside the assignment view", results["call-2"])
        self.assertIn("bash", results["call-3"])
        self.assertIn("only these files are editable", results["call-4"])
        self.assertIn("missing_implementation", results["call-5"])
        self.assertIn("call no more tools", results["call-10"])
        self.assertEqual([(check["result"], check.get("stage")) for check in checks],
                         [("failed", "active"), ("passed", None)])
        self.assertEqual(checks[0]["difference"]["result"], "reproduced")
        self.assertEqual(library, Path(receipt["library"]["path"]))
        # One commit holds exactly the corrected body.
        self.assertEqual(assignment.git(candidate, "status", "--porcelain"), "")
        self.assertEqual(assignment.git(candidate, "rev-list", "--count", "HEAD").strip(), "2")
        self.assertEqual(assignment.git(candidate, "diff", "--name-only", "HEAD~1").split(),
                         [BODIES])
        self.assertEqual(record["commit"], assignment.git(candidate, "rev-parse", "HEAD").strip())
        self.assertIn("draw_2d_lines", assignment.git(candidate, "log", "-1", "--format=%s"))
        self.assertEqual(scenario_check.settled_problems(
            receipt, assignment.load(path), candidate), [])
        (candidate / BODIES).write_text("// later edit\n")
        document = assignment.load(path)
        self.assertIn(f"{BODIES} changed after the check", scenario_check.settled_problems(
            receipt, document, candidate))
        # A view edited after its check is not committed.
        assignment.git(candidate, "reset", "-q", "--hard", document["head"])
        (Path(document["view"]) / BODIES).write_text("// late edit\n")
        with self.assertRaisesRegex(RuntimeError, "changed after its check"):
            shadow_loop.settle(document)
        self.assertEqual(assignment.git(candidate, "rev-parse", "HEAD").strip(), document["head"])

    def test_escalation_and_deadline_leave_the_candidate_unchanged(self):
        candidate = candidate_checkout()
        head = assignment.git(candidate, "rev-parse", "HEAD")
        edit = ("edit", {"file_path": BODIES, "old_string": "#include <new>\n",
                         "new_string": "#include <new>\n// guess\n"})
        endpoint, _ = scripted_model(self, [
            ("read", {"file_path": BODIES, "limit": 40}), edit,
            ("eu4_escalate", {"blocker": "needs another file", "boundary": "draw_2d_lines",
                              "evidence": "check 0"}), "Escalated."])
        library, record = self.correct(candidate, endpoint)
        self.assertEqual((library, record["stopped"]), (None, "escalated"))
        hanging, requests = scripted_model(self, [None])
        library, record = self.correct(candidate, hanging, minutes=0.25)
        self.assertEqual((library, record["stopped"], len(requests)), (None, "deadline", 1))
        self.assertEqual((assignment.git(candidate, "rev-parse", "HEAD"),
                          assignment.git(candidate, "status", "--porcelain")), (head, ""))


class CandidateCodeTests(unittest.TestCase):
    def test_a_replay_that_never_ends_fails_the_check(self):
        document = {"mode": "g", "active": {"acquisition": "recorded"}, "regressions": []}
        with mock.patch.object(scenario_check, "verify_library"), \
                mock.patch.object(scenario_check, "controls", return_value=None), \
                mock.patch.object(scenario_check.replay, "replay_scenario",
                                  side_effect=TimeoutError("process exceeded 600s")):
            stage, first, results = scenario_check.evaluate(
                document, support.scratch(self), time.time() + 60)
        self.assertEqual((stage, results), ("active", None))
        self.assertIn("does not end", first["reached"]["reason"])

    def test_candidate_code_reads_writes_and_starts_only_what_it_was_given(self):
        scratch = support.scratch(self).resolve()
        work, private = scratch / "work", scratch / "private"
        for directory in (work, private):
            directory.mkdir()
            (directory / "file").write_text("content\n")
        for execute in (False, True):
            prefix = scenario_check.confinement(work, (Path("/bin/sh"), Path("/bin/bash")),
                                                execute=execute)
            for script, allowed in (
                    (f"read line < {work}/file; echo more > {work}/out", True),
                    (f"read line < {private}/file", False),
                    (f"echo more > {private}/out", False),
                    ("/usr/bin/true", not execute)):
                with self.subTest(script, execute=execute):
                    completed = subprocess.run([*prefix, "/bin/sh", "-ec", script], cwd=work,
                                               capture_output=True, timeout=30)
                    self.assertEqual(completed.returncode == 0, allowed, completed.stderr)


if __name__ == "__main__":
    unittest.main()
