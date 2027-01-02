"""Run the inner loop for one assignment on DSH's headless profile.

The outer loop owns continuation: one DSH invocation is one turn, resumed with
the same session until the trusted checker writes a receipt, the agent
escalates, the checks are spent or the deadline passes. DSH owns the model and
the session; nothing here runs goals or a second agent runtime.

    python3 -m agent.inner ASSIGNMENT
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

from tools import assignment as assignments, evidence, process, scenario_check

ROOT = Path(__file__).resolve().parent.parent
DSH, PROFILE, PLUGIN = "0.2.2-rc.5", "eu4-inner", ROOT / "agent/plugin"
PATCH = ROOT / "agent/profile/inner.patch.yml"
BRIEF = ROOT / "agent/inner.md"
TOOL_ROWS = {"tool-fs", "tool-fs-search", "tool-executor-native", "tool-result-pruner"}
INVOCATIONS = 3
# A tool's worker stops what it runs at the deadline and on SIGTERM. Killing DSH
# with it would leave that process, which has its own session, running.
SETTLE_SECONDS = 10
RESUME = ("The assignment is still open: no check has passed and nothing was escalated. "
          "Continue, check again, or escalate.")


class InnerError(RuntimeError):
    """The inner runtime cannot be started as bound."""


def _output(command: list[str], environment: dict) -> str:
    completed = process.run(command, timeout=60, env=environment)
    if completed.returncode != 0:
        raise InnerError(f"{' '.join(command)} failed: {completed.stderr.strip()[-500:]}")
    return completed.stdout


def dump_rows(text: str) -> dict[str, str]:
    """The composed configuration rows by id."""
    return dict(re.findall(r"(?ms)^- id: ([^\n]+)\n(.*?)(?=^- id: |\Z)", text))


def compose(home: Path, dsh: str, environment: dict) -> None:
    """Write the tracked overlay into the provisioned profile and verify the result."""
    profile = home / "profiles" / PROFILE
    link = profile / "node_modules/@eu4/dsh"
    if not link.exists() or link.resolve() != PLUGIN:
        raise InnerError("the eu4-inner profile is not provisioned; run agent/provision.sh")
    if _output([dsh, "--version"], environment).strip() != DSH:
        raise InnerError(f"install the pinned DSH {DSH}")
    overlay = PATCH.read_text(encoding="utf-8")
    (profile / "cordis.patch.yml").write_text(overlay, encoding="utf-8")
    rows = dump_rows(_output([dsh, "--profile", PROFILE, "--dump-config"], environment))
    enabled = {name for name, row in rows.items()
               if not re.search(r"(?m)^  disabled: (?!false\s*$)", row)}
    closed = set(re.findall(r"(?m)^- id: (\S+)\n  disabled: true$", overlay))
    if "eu4-inner" not in enabled or not {"tool-fs", "tool-fs-search"} <= enabled:
        raise InnerError("the composed profile lacks the inner tools")
    extra = (closed & enabled) | {name for name in enabled - TOOL_ROWS if name.startswith("tool-")}
    if extra:
        raise InnerError(f"must be disabled in the composed profile: {', '.join(sorted(extra))}")
    if "policy: never" not in rows.get("approval", ""):
        raise InnerError("the inner profile must not wait for interactive approval")


def brief(mode: str) -> str:
    """The brief without the section of any other mode."""
    return re.sub(rf"(?ms)^## Mode (?!{mode}$).*?(?=^## )", "", BRIEF.read_text(encoding="utf-8"))


def finished(document: dict) -> str | None:
    """Why the assignment needs no further turn, from the trusted records."""
    directory = Path(document["directory"])
    if (directory / "receipt.json").is_file():
        return "passed"
    if (directory / "escalation.json").is_file():
        return "escalated"
    if len(list(directory.glob("checks/*.json"))) >= document["checks"]:
        return "check budget spent"
    return None


def events(output: str) -> dict:
    """The session id and final event of one DSH `--json` run."""
    found = {}
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "session":
            found["session"] = event.get("sessionId")
        elif event.get("type") == "final":
            found["reason"] = (event.get("reason") or {}).get("kind")
    return found


def run(path: Path, *, invocations: int = INVOCATIONS, dsh: str | None = None,
        home: Path | None = None) -> dict:
    """Drive one assignment until its records close it; return why it stopped."""
    document = assignments.load(path)
    home = home or Path(os.environ.get("EU4_DSH_HOME", "~/.local/share/eu4-dsh")).expanduser().resolve()
    dsh = dsh or shutil.which("dsh")
    if dsh is None:
        raise InnerError("dsh is not installed")
    view, directory = Path(document["view"]), Path(document["directory"])
    bindings = {"python": sys.executable, "infra": str(ROOT), "assignment": str(path),
                "directory": str(directory), "view": str(view),
                "editable": document["editable"], "deadline": document["deadline"],
                "researchCorpus": str(evidence.research_corpus()),
                "evidenceRoot": str(evidence.root())}
    environment = {**os.environ, "DSH_HOME": str(home),
                   "DSH_PERMISSION_MODE": "workspace-write",
                   "EU4_INNER_BINDINGS": json.dumps(bindings)}
    environment.pop("RIPGREP_CONFIG_PATH", None)
    compose(home, dsh, environment)
    task = (brief(document["mode"])
            + f"\nEditable: {', '.join(document['editable'])}\n"
            + f"The issue: {json.dumps(scenario_check.inspect(path, {}))}\n")
    session, stopped = None, finished(document)
    for number in range(1, invocations + 1):
        if stopped is not None:
            break
        remaining = document["deadline"] - time.time()
        if remaining <= 0:
            stopped = "deadline"
            break
        command = [dsh, "--profile", PROFILE, "--json",
                   *(["--session-id", session] if session else []), task]
        try:
            completed = process.run(command, cwd=view, env=environment,
                                    timeout=remaining + SETTLE_SECONDS,
                                    settle=SETTLE_SECONDS)
        except TimeoutError:
            stopped = finished(document) or "deadline"
            break
        (directory / f"session-{number}.jsonl").write_text(completed.stdout)
        report = events(completed.stdout)
        session = report.get("session", session)
        stopped = finished(document) or (
            "deadline" if time.time() >= document["deadline"] else None)
        if stopped is None and (completed.returncode != 0 or session is None
                                or report.get("reason") != "completed"):
            stopped = f"the model session failed: {completed.stderr.strip()[-500:]}"
        task = RESUME
    return {"stopped": stopped or "the model stopped without a passing check",
            "session": session}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m agent.inner ASSIGNMENT", file=sys.stderr)
        return 2
    try:
        result = run(Path(argv[1]).resolve())
    except (InnerError, assignments.AssignmentError, evidence.EvidenceError, OSError) as error:
        print(f"inner: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["stopped"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
