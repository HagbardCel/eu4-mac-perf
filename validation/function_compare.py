"""Differential comparison of the reconstructed _GfxSetConstantBuffer with the frozen reference.

For every scenario the trusted host executes only the declared input and reports the observed
context; this module compares that observation with the original-emulation record row by row.
It independently verifies the pinned identities of the scenario and reference files, but it does
not reimplement the historical capture-time qualification (executable identity, instruction
bytes, execution order, declared stores, repeat-run consistency) and does not require the
historical checkout. A row is accepted only when the candidate agrees with the frozen reference
inside the common comparison region and passes the role, containment and preservation checks.

Usage:
    python3 -m validation.function_compare --scenarios ... --reference ... --host ...

Exit status: 0 when every row and every identity check passes, 1 on any mismatch, 2 when the
evidence cannot be read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

PINNED_SCENARIOS_SHA256 = "c67f45ab6ec0116094673798175cc361833eed3b7f7131d838c8bbc95971dd88"
PINNED_REFERENCE_SHA256 = "34b273977eddbbc658399d4515794887515dbf2d4957c148e9b29feb6d0df24e"

CONTEXT_SIZE = 0x130
SLOT_COUNT = 6
SLOT_STRIDE = 0x10
WORD_COUNT_BASE = 0xC8
BUFFER_BASE = 0xD0
DIRTY_OFFSET = 0x128
COMMON_START = 0xB8
COMMON_END = CONTEXT_SIZE
BUFFER_MARKER = 0xFFFFFFFF
HOST_TIMEOUT = 60


def hexint(value: str | int) -> int:
    return int(value, 16) if isinstance(value, str) else int(value)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evidence_root() -> Path:
    return Path(os.environ.get("EU4_EVIDENCE_ROOT", str(Path.home() / "eu4-science")))


def default_paths() -> tuple[Path, Path]:
    root = evidence_root() / "workloads" / "constant-buffer"
    return root / "input" / "scenarios.json", root / "reference" / "reference.json"


def fill_pattern(corpus: dict) -> bytes:
    """The corpus's declared context pre-state, interpreted from its own description."""
    pattern = corpus["memory"]["fill_pattern"]
    if pattern["kind"] != "linear_byte_pattern":
        raise ValueError(f"unsupported fill pattern {pattern['kind']!r}")
    return bytes(
        ((index * pattern["multiplier"]) + pattern["increment"]) & 0xFF
        for index in range(CONTEXT_SIZE)
    )


def path_label(selector: int) -> str:
    return "length_from_buffer" if selector == BUFFER_MARKER else "explicit_length"


def layout_failures(corpus: dict) -> list[str]:
    """The documented offsets are part of the compared contract, not a free input."""
    layout = corpus["layout"]
    expected = {
        "word_count_base": WORD_COUNT_BASE,
        "pointer_base": BUFFER_BASE,
        "dirty": DIRTY_OFFSET,
        "slot_stride": SLOT_STRIDE,
        "canary_before_start": COMMON_START,
        "canary_after_end": 0x139,
    }
    failures = []
    for key, value in expected.items():
        if hexint(layout.get(key, -1)) != value:
            failures.append(f"corpus layout {key}={layout.get(key)!r}, expected {value:#x}")
    return failures


def identity_failures(scenarios_path: Path, reference_path: Path, corpus: dict,
                      reference: dict) -> list[str]:
    failures = []
    scenarios_sha256 = sha256_file(scenarios_path)
    reference_sha256 = sha256_file(reference_path)
    if scenarios_sha256 != PINNED_SCENARIOS_SHA256:
        failures.append(
            f"scenarios.json sha256 {scenarios_sha256} is not the pinned identity "
            f"{PINNED_SCENARIOS_SHA256}"
        )
    if reference_sha256 != PINNED_REFERENCE_SHA256:
        failures.append(
            f"reference.json sha256 {reference_sha256} is not the pinned identity "
            f"{PINNED_REFERENCE_SHA256}"
        )
    if reference.get("canonical", {}).get("scenarios_sha256") != scenarios_sha256:
        failures.append("the reference is not bound to this scenarios.json digest")
    return failures


def run_host(host: Path, spec: dict, workdir: Path,
             runner=None) -> tuple[dict | None, str | None]:
    """Execute one declared input and return the host's observation."""
    protocol = "\n".join((
        str(spec["slot"]),
        spec["selector"],
        "absent" if spec["buffer_first_dword"] is None else spec["buffer_first_dword"],
        spec["context"],
    )) + "\n"
    command = [str(host)]
    try:
        if runner is None:
            process = subprocess.run(
                command, input=protocol, capture_output=True, text=True, timeout=HOST_TIMEOUT
            )
        else:
            process = runner(command, workdir, stdin_text=protocol)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"host invocation failed: {exc}"
    if process.returncode != 0:
        return None, f"host exited {process.returncode}: {process.stderr.strip()}"
    try:
        observation = json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        return None, f"host result unreadable: {exc}"
    if not isinstance(observation, dict):
        return None, "host observation is not a JSON object"
    return observation, None


def compare_case(scenario: dict, expected: dict | None, corpus: dict, context: bytes,
                 observed: dict | None) -> list[str]:
    """Reconcile one row; returns every disagreement, with the row id as the prefix."""
    tag = scenario["id"]

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(f"{tag}: {message}")

    failures: list[str] = []
    if expected is None:
        return [f"{tag}: the reference has no row for this scenario input"]
    if observed is None:
        return [f"{tag}: no observation"]

    selector = hexint(scenario["r9d"])
    slot = int(scenario["slot"])
    check(slot == expected.get("slot"), "the reference row's slot is not the scenario's")
    check(hexint(expected.get("r9d", "0xdeadbeef")) == selector,
          "the reference row's selector is not the scenario's")
    check(expected.get("path") == path_label(selector),
          f"the reference row's path is not what selector {selector:#x} selects")
    check(expected.get("qualified") is True, "the frozen reference row is not qualified")
    check(expected.get("uninitialized_reads") == [],
          "the frozen reference row read uninitialized constructed state")

    check(observed.get("context_size") == CONTEXT_SIZE,
          f"the host reported context size {observed.get('context_size')!r}")
    check(observed.get("returned_context") is True, "the function did not return the context")
    check(observed.get("stored_buffer") == "argument",
          f"the function stored {observed.get('stored_buffer')!r}, not the buffer argument")
    check(observed.get("handle_preserved") is True, "the input handle was modified")

    if scenario["buffer_first_dword"] is None:
        check(observed.get("buffer_absent") is True,
              "the host did not treat the buffer contents as unreadable")
    else:
        check(observed.get("buffer_absent") is False,
              "the host treated a declared buffer as unreadable")
        check(observed.get("buffer_preserved") is True, "the input buffer was modified")

    try:
        pre = bytes.fromhex(observed.get("pre", ""))
        post = bytes.fromhex(observed.get("post", ""))
    except ValueError:
        return failures + [f"{tag}: the host reported malformed context bytes"]
    if len(pre) != CONTEXT_SIZE or len(post) != CONTEXT_SIZE:
        return failures + [f"{tag}: the host reported a context of the wrong length"]
    check(pre == context, "the candidate did not start from the declared context pre-state")

    try:
        window_before = bytes.fromhex(expected.get("ctx_window_before", ""))
        window_after = bytes.fromhex(expected.get("ctx_window_after", ""))
    except ValueError:
        return failures + [f"{tag}: the reference row has malformed context bytes"]
    length = COMMON_END - COMMON_START
    if len(window_before) < length or len(window_after) < length:
        return failures + [f"{tag}: the reference row's compared window is too short"]
    reference_before = window_before[:length]
    reference_after = window_after[:length]

    context_base = hexint(corpus["memory"]["ctx"])
    check(hexint(expected.get("ctx_window_base", "0x0")) == context_base + COMMON_START,
          "the reference row's window is not the declared common region")
    check(reference_before == context[COMMON_START:COMMON_END],
          "the frozen reference began from a different context pre-state")

    word_count = WORD_COUNT_BASE + slot * SLOT_STRIDE
    pointer = BUFFER_BASE + slot * SLOT_STRIDE
    window_word_count = word_count - COMMON_START
    window_dirty = DIRTY_OFFSET - COMMON_START
    window_pointer = pointer - COMMON_START

    # Declared fields, byte-exact where the field is a value. The pointer is compared as a role:
    # the reference stores the constructed address, the candidate its host argument.
    check(post[word_count:word_count + 4]
          == reference_after[window_word_count:window_word_count + 4],
          "the word-count field differs from the frozen reference: candidate "
          f"{int.from_bytes(post[word_count:word_count + 4], 'little'):#x}, reference "
          f"{int.from_bytes(reference_after[window_word_count:window_word_count + 4], 'little'):#x}")
    check(post[DIRTY_OFFSET] == reference_after[window_dirty],
          f"the dirty byte differs: candidate {post[DIRTY_OFFSET]:#04x}, reference "
          f"{reference_after[window_dirty]:#04x}")
    stored_pointer = int.from_bytes(reference_after[window_pointer:window_pointer + 8], "little")
    check(stored_pointer == hexint(corpus["memory"]["buffer"]),
          f"the frozen reference stored {stored_pointer:#x}, not the constructed buffer address")
    check(hexint(expected.get("final_registers", {}).get("RAX", "0xdeadbeef")) == context_base,
          "the frozen reference did not leave the context base in RAX")

    # The common region [ctx+0xb8, ctx+0x130), with only the stored-pointer field normalised.
    differing = [
        offset
        for offset in range(COMMON_START, COMMON_END)
        if post[offset] != reference_after[offset - COMMON_START]
        and not pointer <= offset < pointer + 8
    ]
    check(not differing,
          f"candidate context differs from the frozen reference at "
          f"{[hex(offset) for offset in differing[:8]]}"
          + (" ..." if len(differing) > 8 else ""))

    # Containment: only the declared fields may change, on either side.
    declared = set(range(word_count, word_count + 4)) | set(range(pointer, pointer + 8)) | {
        DIRTY_OFFSET
    }
    candidate_changed = {index for index in range(CONTEXT_SIZE) if pre[index] != post[index]}
    check(candidate_changed <= declared,
          f"the candidate changed bytes outside the declared fields: "
          f"{sorted(candidate_changed - declared)}")
    reference_changed = {
        COMMON_START + index
        for index in range(length)
        if reference_before[index] != reference_after[index]
    }
    check(reference_changed <= declared,
          f"the frozen reference changed bytes outside the declared fields: "
          f"{sorted(reference_changed - declared)}")
    return failures


def run_corpus(host: Path, scenarios_path: Path | None = None,
               reference_path: Path | None = None, runner=None) -> dict:
    """Run every frozen row through the host and return per-case verdicts and counts."""
    defaults = default_paths()
    scenarios_path = Path(scenarios_path or defaults[0])
    reference_path = Path(reference_path or defaults[1])
    corpus = json.loads(scenarios_path.read_text())
    reference = json.loads(reference_path.read_text())

    failures = identity_failures(scenarios_path, reference_path, corpus, reference)
    failures += layout_failures(corpus)
    if failures:
        # An unverified corpus establishes nothing; refuse before executing.
        return {"total": 0, "passed": 0, "failed": 0, "executed": False,
                "identity_failures": failures, "verdicts": []}
    context = fill_pattern(corpus)
    recorded = {
        result.get("id"): result
        for result in reference.get("canonical", {}).get("results", [])
    }

    verdicts = []
    with tempfile.TemporaryDirectory(prefix="constant-buffer-") as temporary:
        workdir = Path(temporary)
        for scenario in corpus["scenarios"]:
            spec = {
                "slot": scenario["slot"],
                "selector": f"{hexint(scenario['r9d']):08x}",
                "buffer_first_dword": (
                    None if scenario["buffer_first_dword"] is None
                    else f"{hexint(scenario['buffer_first_dword']):08x}"
                ),
                "context": context.hex(),
            }
            observed, error = run_host(Path(host), spec, workdir, runner=runner)
            case_failures = (
                [f"{scenario['id']}: {error}"] if error is not None
                else compare_case(scenario, recorded.get(scenario["id"]), corpus, context,
                                  observed)
            )
            if observed is None:
                kind = "execution_error"
            elif case_failures:
                kind = "mismatch"
            else:
                kind = "match"
            verdicts.append(
                {"id": scenario["id"], "ok": not case_failures, "kind": kind,
                 "failures": case_failures, "observation": observed}
            )

    passed = sum(1 for verdict in verdicts if verdict["ok"])
    execution_errors = [verdict for verdict in verdicts
                        if verdict["kind"] == "execution_error"]
    return {
        "total": len(verdicts),
        "passed": passed,
        "failed": len(verdicts) - passed,
        "executed": True,
        "execution_errors": execution_errors,
        "identity_failures": failures,
        "verdicts": verdicts,
    }


def main(argv: list[str] | None = None) -> int:
    scenarios_default, reference_default = default_paths()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scenarios", type=Path, default=scenarios_default)
    parser.add_argument("--reference", type=Path, default=reference_default)
    parser.add_argument("--host", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = run_corpus(args.host, args.scenarios, args.reference)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}")
        return 2

    for failure in result["identity_failures"]:
        print(f"identity: {failure}")
    for verdict in result["verdicts"]:
        for failure in verdict["failures"][:4]:
            print(failure)
    print(
        f"constant-buffer: {result['passed']}/{result['total']} cases passed, "
        f"{result['failed']} failed"
    )
    return 0 if not result["failed"] and not result["identity_failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
