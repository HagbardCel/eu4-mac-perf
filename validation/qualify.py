"""Independent qualification of one immutable candidate commit.

Runs from an approved validator checkout. The candidate supplies only the
scientific implementation listed in ALLOWLIST; mandatory case selection,
evidence identities, the workload loader, the observers, the comparison and
the verdict are all owned here.

Nothing in this module executes a candidate-provided build recipe, module or
case definition. Candidate sources are materialised from Git, compiled by this
checkout's own compiler invocation, and executed inside the worker boundary.

Scope of the separation: the trusted observer and the candidate backend share
an address space, so this is practical independence, not tamper-proof
isolation against arbitrary malicious code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from tools.compare import canonical_pixels
from validation import function_compare
from validation import worker

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EVIDENCE_ROOT = Path.home() / "eu4-science"

ALLOWLIST = (
    "renderer/engine/gfx_set_constant_buffer.cpp",
    "renderer/engine/gfx_set_constant_buffer.hpp",
    "renderer/gl/backend.c",
    "renderer/gl/backend.h",
    "renderer/metal/backend.mm",
    "renderer/metal/backend.h",
    "renderer/metal/shaders.metal",
    "renderer/draw_semantics.h",
)

CASES = {
    "synthetic-gl": {
        "kind": "gl-draw",
        "workload": "synthetic-gl",
        "input_sha256": "6d2ca173844ff074e10d47941a00d9463803fff9571cc8e6057a746c13b636df",
        "architecture": "arm64",
        "reference": {"member": "expected.bgra", "layout": "BGRA8",
                      "origin": "lower_left",
                      "sha256": "e5f58358cc2305886bae06af04a2c55098b36d97e2e9eb01dbd9e4cef885b0a7"},
        "pixels": 16,
        "contribution": None,
        "environment": {"vendor": "Apple", "renderer": "Apple M5 Max",
                        "version": "2.1 Metal - 91.7", "context_profile": "4096"},
    },
    "offscreen": {
        "kind": "gl-draw",
        "workload": "offscreen",
        "input_sha256": "798a38e6de22e30541ea225f0242af72c943209cf1734eed805a7303ac693f08",
        "architecture": "x86_64",
        "reference": {"member": "post.bgra", "layout": "RGBA8",
                      "origin": "lower_left",
                      "sha256": "63c6d8c04571f84843ead7f8326b441ce85dcbc98ca9d6625003fdfdb593aad0"},
        "seed": {"member": "pre.bgra", "layout": "RGBA8", "origin": "lower_left",
                 "sha256": "e139eeac793146caccdfa4f6735bc1d16e81a96c57916084e501ffec5acd1c2a"},
        "pixels": 482112,
        "contribution": 482112,
        "environment": {"vendor": "Apple", "renderer": "Apple M5 Max",
                        "version": "2.1 Metal - 91.7", "context_profile": "4096"},
        "macos_build": "26A434",
    },
    "sprite": {
        "kind": "metal-draw",
        "workload": "sprite",
        "input_sha256": "ba9e5abae4bd42b3a3ba6ab0972342971974e17b7862002c9f212b4c7bb61e81",
        "architecture": "arm64",
        "reference": {"member": "post.bgra", "layout": "BGRA8",
                      "origin": "lower_left",
                      "sha256": "9cff01cae22e91013b715bf59cb392ee0c9b33450d1497dc1e1c16482403784c"},
        "seed": {"member": "pre.bgra", "layout": "BGRA8", "origin": "lower_left",
                 "sha256": "c25baa6812776eeead3be5ef3c9a5fd265575f71fe10bb1419b464f307dee86a"},
        "pixels": 1930176,
        "contribution": 157254,
    },
    "constant-buffer": {
        "kind": "function",
        "scenarios_sha256": "c67f45ab6ec0116094673798175cc361833eed3b7f7131d838c8bbc95971dd88",
        "reference_sha256": "34b273977eddbbc658399d4515794887515dbf2d4957c148e9b29feb6d0df24e",
        "cases": 414,
    },
}

MANDATORY = tuple(CASES)


class QualificationProblem(RuntimeError):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def evidence_root() -> Path:
    return Path(os.environ.get("EU4_EVIDENCE_ROOT", DEFAULT_EVIDENCE_ROOT)).expanduser()


def git(candidate: Path, *arguments: str) -> str:
    completed = subprocess.run(["git", "-C", str(candidate), *arguments],
                               capture_output=True, text=True)
    if completed.returncode:
        raise QualificationProblem("execution_error", completed.stderr.strip())
    return completed.stdout


def materialise(candidate: Path, commit: str, destination: Path) -> dict:
    """Copy the reviewed candidate source closure out of immutable Git objects."""
    head = git(candidate, "rev-parse", "HEAD").strip()
    if head != commit:
        raise QualificationProblem(
            "invalid_provenance",
            f"candidate HEAD {head} is not the requested commit {commit}")
    dirty = git(candidate, "status", "--porcelain").strip()
    if dirty:
        raise QualificationProblem(
            "invalid_provenance", "candidate worktree is dirty")
    digests = {}
    for relative in ALLOWLIST:
        try:
            body = subprocess.run(
                ["git", "-C", str(candidate), "show", f"{commit}:{relative}"],
                capture_output=True, check=True).stdout
        except subprocess.CalledProcessError as error:
            raise QualificationProblem(
                "invalid_provenance",
                f"candidate has no {relative}: {error.stderr.decode().strip()}") from error
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        digests[relative] = sha256_bytes(body)
    return digests


def toolchain() -> tuple[str, str, str]:
    clang = subprocess.check_output(["/usr/bin/xcrun", "--find", "clang"],
                                    text=True).strip()
    clangxx = subprocess.check_output(["/usr/bin/xcrun", "--find", "clang++"],
                                      text=True).strip()
    sdk = subprocess.check_output(
        ["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"],
        text=True).strip()
    return clang, clangxx, sdk


def build(command: list[str], *, directory: Path) -> None:
    completed = subprocess.run(command, cwd=directory, capture_output=True, text=True)
    if completed.returncode:
        raise QualificationProblem(
            "execution_error", "trusted build failed: " + completed.stderr[-3000:])


def compile_gl(candidate_sources: Path, build_dir: Path, architecture: str) -> Path:
    clang, clangxx, sdk = toolchain()
    base = [clang, "-arch", architecture, "-O2", "-Wno-deprecated-declarations",
            "-isysroot", sdk, "-I", str(REPO_ROOT / "renderer"),
            "-I", str(candidate_sources / "renderer")]
    redirects = ["-DglDrawArrays=eu4_observed_draw_arrays",
                 "-DglDrawElements=eu4_observed_draw_elements"]
    object_path = build_dir / "candidate-backend.o"
    build([*base, *redirects, "-c",
           str(candidate_sources / "renderer/gl/backend.c"), "-o", str(object_path)],
          directory=build_dir)
    observer_object = build_dir / "observer.o"
    build([clang, "-arch", architecture, "-O2", "-Wno-deprecated-declarations",
           "-isysroot", sdk, "-c", str(REPO_ROOT / "validation/gl_observer.c"),
           "-o", str(observer_object)], directory=build_dir)
    executable = build_dir / "gl-host"
    build([clangxx, *base[1:], "-fobjc-arc", str(observer_object),
           str(REPO_ROOT / "validation/gl_host.mm"),
           str(REPO_ROOT / "renderer/workload.mm"), str(object_path),
           "-framework", "OpenGL", "-framework", "Foundation", "-o", str(executable)],
          directory=build_dir)
    return executable


def compile_metal(candidate_sources: Path, build_dir: Path, architecture: str) -> Path:
    _clang, clangxx, sdk = toolchain()
    executable = build_dir / "metal-host"
    build([clangxx, "-arch", architecture, "-O2", "-fobjc-arc", "-isysroot", sdk,
           "-I", str(REPO_ROOT / "renderer"),
           "-I", str(candidate_sources / "renderer"),
           str(REPO_ROOT / "validation/metal_host.mm"),
           str(candidate_sources / "renderer/metal/backend.mm"),
           str(REPO_ROOT / "renderer/workload.mm"),
           "-framework", "Metal", "-framework", "Foundation", "-o", str(executable)],
          directory=build_dir)
    return executable


def compile_function(candidate_sources: Path, build_dir: Path,
                     architecture: str) -> Path:
    _clang, clangxx, sdk = toolchain()
    executable = build_dir / "function-host"
    build([clangxx, "-arch", architecture, "-isysroot", sdk, "-std=c++20", "-O0",
           "-Wall", "-Wextra",
           "-Werror", "-fsanitize=undefined", "-fno-sanitize-recover=all",
           str(REPO_ROOT / "validation/function_host.cpp"),
           str(candidate_sources / "renderer/engine/gfx_set_constant_buffer.cpp"),
           "-fsanitize=undefined", "-o", str(executable)],
          directory=build_dir)
    return executable


def load_workload(name: str) -> dict:
    path = evidence_root() / "workloads" / name / "input/workload.json"
    if not path.is_file():
        raise QualificationProblem("missing_evidence", f"no workload input for {name}")
    return json.loads(path.read_text())


def verify_workload_input(name: str, expected_sha256: str) -> Path:
    path = evidence_root() / "workloads" / name / "input/workload.json"
    if not path.is_file():
        raise QualificationProblem("missing_evidence", f"no workload input for {name}")
    if sha256_file(path) != expected_sha256:
        raise QualificationProblem(
            "invalid_provenance", f"workload input for {name} is not the pinned one")
    return path.parent


def reference_bytes(name: str, entry: dict) -> bytes:
    path = evidence_root() / "workloads" / name / "reference" / entry["member"]
    if not path.is_file():
        raise QualificationProblem(
            "missing_evidence", f"no reference {entry['member']} for {name}")
    data = path.read_bytes()
    if sha256_bytes(data) != entry["sha256"]:
        raise QualificationProblem(
            "invalid_provenance",
            f"reference {entry['member']} for {name} does not match its pinned identity")
    return data


def resource_sha256(workload: dict, identity: str) -> str:
    for resource in workload["resources"]:
        if resource["id"] == identity:
            return resource["sha256"]
    raise QualificationProblem("invalid_provenance", f"unknown resource {identity}")


def gl_expectations(workload: dict) -> dict:
    """The restored-state contract, derived from the verified typed input."""
    target = workload["target"]
    state = workload["state"]
    gl = state["gl_state"]
    uniforms = {}
    for item in workload["uniforms"]:
        uniforms[item["name"]] = {
            "components": item["components"], "elements": item["elements"],
            "sha256": resource_sha256(workload, item["buffer"]),
        }
    for sampler in workload["samplers"]:
        texture = next(item for item in workload["textures"]
                       if item["unit"] == sampler["unit"])
        level = texture["levels"][0]
        gl_sampler = texture["gl_sampler"]
        uniforms[sampler["name"]] = {
            "unit": sampler["unit"], "format": level["internal_format"],
            "width": level["width"], "height": level["height"],
            "sha256": resource_sha256(workload, level["data"]),
            "sampler": [
                texture["min_filter"], texture["mag_filter"], texture["wrap_s"],
                texture["wrap_t"], gl_sampler["base_level"], gl_sampler["max_level"],
                gl_sampler["compare_mode"], gl_sampler["compare_func"],
                gl_sampler["min_lod"], gl_sampler["max_lod"], gl_sampler["lod_bias"],
                gl_sampler["anisotropy"],
            ],
        }
    attributes = {
        item["name"]: {
            "location": item["location"], "components": item["components"],
            "type": item["gl_type"], "stride": item["stride"], "enabled": 1,
            "normalized": int(item["normalized"]), "offset": item["offset"],
            "sha256": resource_sha256(workload, item["buffer"]),
        }
        for item in workload["attributes"]
    }
    restored = {
        "mode": workload["draw"]["mode"], "first": workload["draw"]["first"],
        "count": workload["draw"]["count"], "linked": 1, "gl_error": 0,
        "framebuffer_status": 0x8CD5, "draw_buffer": 0x8CE0,
        "viewport": state["viewport"],
        "scissor_enabled": int(state["scissor"]["enabled"]),
        "blend": int(state["blend"]["enabled"]),
        "depth_test": int(state["depth"]["test"]),
        "stencil_test": int(state["stencil"]["test"]),
        "cull": int(state["cull"]["enabled"]),
        "dither": int(gl["dither"]), "color_mask": state["color_mask"],
        "active_uniforms": len(uniforms), "active_attributes": len(attributes),
        "uniforms": uniforms, "attributes": attributes,
        "polygon_mode": gl["polygon"]["mode"],
        "polygon_offset": int(gl["polygon"]["offset_fill"]),
        "logic_enabled": int(gl["logic_op"]["enabled"]),
        "multisample": int(gl["multisample"]),
        "framebuffer_srgb": int(gl["framebuffer_srgb"]),
        "alpha_test": int(gl["alpha_test"]["enabled"]),
    }
    if state["scissor"]["enabled"]:
        restored["scissor"] = state["scissor"]["box"]
    if state["cull"]["enabled"]:
        restored["cull_mode"] = gl["cull"]["mode"]
        restored["front_face"] = gl["cull"]["front"]
    if gl["logic_op"]["enabled"]:
        restored["logic_mode"] = gl["logic_op"]["mode"]
    if target["depth_bits"] == 0 and target["stencil_bits"] == 0:
        restored["read_buffer"] = 0x8CE0
        restored["attachments"] = {
            "color_type": 0x1702, "color_level": 0, "depth_type": 0,
            "stencil_type": 0,
            "format": 0x8C43 if gl["framebuffer_srgb"] else 0x8058,
            "width": target["width"], "height": target["height"],
            "samples": 0 if target["samples"] <= 1 else target["samples"],
        }
    return {"restore": {**restored, "submitted": 0},
            "post": {**restored, "submitted": 1}}


def shader_identities(workload: dict, input_dir: Path) -> dict:
    """GL reports shader source with a trailing newline even when none was supplied."""
    identities = {}
    for stage, key in (("vertex", "vertex"), ("fragment", "pixel")):
        identity = workload["program"][stage]["source"]
        resource = next(item for item in workload["resources"]
                        if item["id"] == identity)
        body = (input_dir / resource["blob"]).read_bytes()
        if not body.endswith(b"\n"):
            body += b"\n"
        identities[key] = sha256_bytes(body)
    return identities


def run_gl(case: dict, executable: Path, workdir: Path) -> dict:
    input_dir = verify_workload_input(case["workload"], case["input_sha256"])
    reference = reference_bytes(case["workload"], case["reference"])
    seed = reference_bytes(case["workload"], case["seed"]) if "seed" in case else None
    workload = load_workload(case["workload"])
    expectations = gl_expectations(workload)
    shaders = shader_identities(workload, input_dir)
    for phase in expectations.values():
        phase["shader_sha256"] = shaders
    width, height = workload["target"]["width"], workload["target"]["height"]
    translated = case["architecture"] == "x86_64"

    observations = {}
    for mode in ("draw", "omit"):
        mode_dir = workdir / mode
        mode_dir.mkdir()
        completed = worker.run(
            [str(executable), "--input", str(input_dir), "--out", str(mode_dir),
             "--mode", mode],
            writable=mode_dir, readable=(input_dir,), graphics="gl",
            translated=translated)
        if completed.returncode:
            raise QualificationProblem(
                "execution_error",
                f"GL worker exit {completed.returncode}: {completed.stderr[-2000:]}")
        status = json.loads((mode_dir / "execution.json").read_text())
        if status.get("execution") != "completed":
            raise QualificationProblem(
                "unsupported" if status.get("execution") == "unsupported"
                else "execution_error",
                f"GL execution reported {status.get('execution')}: {status.get('reason', '')}")
        rows = [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]
        if [(row.get("transition"), row.get("phase")) for row in rows] != [
                (0, "restore"), (0, "post")]:
            raise QualificationProblem(
                "execution_error",
                "the trusted observer did not report exactly one draw boundary")
        environment = dict(zip(
            ("vendor", "renderer", "version", "context_profile"),
            (mode_dir / "observed-context.txt").read_text().splitlines(), strict=True))
        observations[mode] = {
            "rows": rows,
            "environment": environment,
            "restore": (mode_dir / "observed-0-restore.bgra").read_bytes(),
            "post": (mode_dir / "observed-0-post.bgra").read_bytes(),
        }

    expected_environment = case.get("environment")
    if expected_environment is not None:
        observed_environment = observations["draw"]["environment"]
        for key, value in expected_environment.items():
            if str(observed_environment.get(key)) != str(value):
                raise QualificationProblem(
                    "inapplicable_environment",
                    f"observed GL {key} {observed_environment.get(key)!r} is not "
                    f"the qualified {value!r}")

    problems = []
    statistics = {}
    draw = observations["draw"]
    omission = observations["omit"]
    for phase in ("restore", "post"):
        actual = draw["rows"][0 if phase == "restore" else 1]
        for field, expected in expectations[phase].items():
            if actual.get(field) != expected:
                problems.append(f"{phase}.{field} differs: expected {expected!r} "
                                f"observed {actual.get(field)!r}")
        if phase == "restore":
            continue
        if draw["rows"][1].get("submitted") != 1:
            problems.append("the normal control did not submit exactly one draw")
    for phase in ("restore", "post"):
        if omission["rows"][0 if phase == "restore" else 1].get("submitted") != 0:
            problems.append("the omission control submitted a draw")

    def compare(actual: bytes, expected: bytes, actual_layout: str,
                expected_layout: str, expected_origin: str) -> dict:
        from tools.compare import compare_pixels
        return compare_pixels(expected, actual, width=width, height=height,
                              reference_layout=expected_layout,
                              reference_origin=expected_origin,
                              actual_layout=actual_layout,
                              actual_origin="lower_left")

    post = compare(draw["post"], reference, "BGRA8",
                   case["reference"]["layout"], case["reference"]["origin"])
    statistics["post"] = post
    if post["exact"] is False:
        problems.append("the drawn attachment differs from the original observation")
    if seed is not None:
        restore = compare(draw["restore"], seed, "BGRA8",
                          case["seed"]["layout"], case["seed"]["origin"])
        statistics["restore"] = restore
        if restore["exact"] is False:
            problems.append("the seeded attachment was not restored exactly")
        omitted = compare(omission["post"], seed, "BGRA8",
                          case["seed"]["layout"], case["seed"]["origin"])
        statistics["omitted_post_equals_seed"] = omitted
        if omitted["exact"] is False:
            problems.append("the omission control did not preserve the seed image")
        differs = compare(omission["post"], reference, "BGRA8",
                          case["reference"]["layout"], case["reference"]["origin"])
        statistics["omitted_post_vs_reference"] = differs
        if differs["mismatched_pixels"] != case["contribution"]:
            problems.append(
                "the omission control differs from the reference at "
                f"{differs['mismatched_pixels']} pixels, expected {case['contribution']}")
        if omission["rows"] != [{**draw["rows"][0], "submitted": 0},
                                {**draw["rows"][1], "submitted": 0}]:
            problems.append("the omission control observed unexpected restored state")

    statistics["pixels"] = case["pixels"]
    return {"problems": problems, "statistics": statistics,
            "environment": observations["draw"]["environment"]}


def run_metal(case: dict, executable: Path, workdir: Path) -> dict:
    input_dir = verify_workload_input(case["workload"], case["input_sha256"])
    reference = reference_bytes(case["workload"], case["reference"])
    seed = reference_bytes(case["workload"], case["seed"]) if "seed" in case else None
    workload = load_workload(case["workload"])
    width, height = workload["target"]["width"], workload["target"]["height"]
    from tools.compare import compare_pixels

    results = []
    for run in range(2):
        run_dir = workdir / f"run-{run}"
        run_dir.mkdir()
        completed = worker.run(
            [str(executable), "--input", str(input_dir), "--out", str(run_dir)],
            writable=run_dir, readable=(input_dir,), graphics="metal")
        if completed.returncode:
            raise QualificationProblem(
                "execution_error",
                f"Metal worker exit {completed.returncode}: {completed.stderr[-2000:]}")
        status = json.loads((run_dir / "execution.json").read_text())
        if status.get("execution") != "completed":
            raise QualificationProblem(
                "unsupported" if status.get("execution") == "unsupported"
                else "execution_error",
                f"Metal execution reported {status.get('execution')}: {status.get('reason', '')}")
        if status.get("gpu", {}).get("completed") is not True:
            raise QualificationProblem(
                "execution_error", "GPU completion was not observed")
        results.append((run_dir / "result.bgra").read_bytes())

    problems = []
    if results[0] != results[1]:
        problems.append("two independent executions produced different raw results")
    statistics = {
        "post": compare_pixels(reference, results[0], width=width, height=height,
                               reference_layout=case["reference"]["layout"],
                               reference_origin=case["reference"]["origin"],
                               actual_layout="BGRA8", actual_origin="top_left"),
    }
    if statistics["post"]["exact"] is False:
        problems.append("the rendered attachment differs from the original observation")
    if seed is not None:
        expected = canonical_pixels(seed, width=width, height=height,
                                    layout=case["seed"]["layout"],
                                    origin=case["seed"]["origin"])
        actual = canonical_pixels(results[0], width=width, height=height,
                                  layout="BGRA8", origin="top_left")
        statistics["contribution"] = int(
            (expected != actual).any(axis=2).sum())
        if statistics["contribution"] != case["contribution"]:
            problems.append(
                f"the draw changed {statistics['contribution']} pixels, "
                f"expected {case['contribution']}")
    statistics["pixels"] = case["pixels"]
    return {"problems": problems, "statistics": statistics,
            "environment": {"device": "apple-gpu"}}


def run_function(case: dict, executable: Path, workdir: Path) -> dict:
    scenarios = evidence_root() / "workloads/constant-buffer/input/scenarios.json"
    reference = evidence_root() / "workloads/constant-buffer/reference/reference.json"
    for path, expected in ((scenarios, case["scenarios_sha256"]),
                           (reference, case["reference_sha256"])):
        if not path.is_file():
            raise QualificationProblem("missing_evidence", f"missing {path.name}")
        if sha256_file(path) != expected:
            raise QualificationProblem(
                "invalid_provenance", f"{path.name} does not match its pinned identity")
    # Each row is executed by the validator's own comparator, which starts the
    # host for one declared scenario and reads one observed result.
    result = function_compare.run_corpus(executable, scenarios, reference)
    problems = []
    if result["identity_failures"]:
        raise QualificationProblem(
            "invalid_provenance", "; ".join(result["identity_failures"]))
    if result["failed"]:
        failed = [verdict["id"] for verdict in result["verdicts"] if not verdict["ok"]]
        problems.append(f"{result['failed']} of {result['total']} rows differ "
                        f"(first: {failed[0]})")
    if result["total"] != case["cases"]:
        problems.append(f"the corpus has {result['total']} rows, expected {case['cases']}")
    return {"problems": problems,
            "statistics": {"cases": result["total"], "passed": result["passed"],
                           "failed": result["failed"]},
            "environment": {"architecture": "arm64"}}


RUNNERS = {"gl-draw": run_gl, "metal-draw": run_metal, "function": run_function}
COMPILERS = {"gl-draw": compile_gl, "metal-draw": compile_metal,
             "function": compile_function}


def qualify(candidate: Path, commit: str, output: Path, selected: str | None) -> dict:
    report = {
        "candidate_commit": commit,
        "validator_commit": git(REPO_ROOT, "rev-parse", "HEAD").strip(),
        "validator_clean": not git(REPO_ROOT, "status", "--porcelain").strip(),
        "evidence_root": str(evidence_root()),
        "execution": "completed",
        "verdict": "pass",
        "cases": [],
    }
    names = [selected] if selected else list(MANDATORY)
    for name in names:
        if name not in CASES:
            raise QualificationProblem("execution_error", f"unknown case {name}")
    with tempfile.TemporaryDirectory(prefix="qualification-") as temporary:
        workspace = Path(temporary)
        sources = workspace / "candidate"
        try:
            digests = materialise(candidate, commit, sources)
        except QualificationProblem as problem:
            report["verdict"] = "fail"
            report["cases"].append({"id": "candidate", "execution": "failed",
                                    "status": problem.status,
                                    "problems": [str(problem)], "statistics": {}})
            output.mkdir(parents=True, exist_ok=True)
            (output / "qualification.json").write_text(
                json.dumps(report, indent=2, sort_keys=True) + "\n")
            return report
        report["candidate_sources"] = digests
        for name in names:
            case = CASES[name]
            entry = {"id": name, "kind": case["kind"],
                     "evidence_tier": "synthetic" if name == "synthetic-gl"
                     else "emulated-original" if name == "constant-buffer"
                     else "original-eu4"}
            try:
                build_dir = workspace / f"build-{name}"
                build_dir.mkdir()
                executable = COMPILERS[case["kind"]](sources, build_dir,
                                                     case.get("architecture", "arm64"))
                workdir = workspace / f"run-{name}"
                workdir.mkdir()
                outcome = RUNNERS[case["kind"]](case, executable, workdir)
                entry.update(status="exact" if not outcome["problems"] else "different",
                             statistics=outcome["statistics"],
                             environment=outcome["environment"],
                             problems=outcome["problems"],
                             executable_sha256=sha256_file(executable))
                if case["kind"] == "function":
                    entry["status"] = "exact" if not outcome["problems"] else "different"
            except QualificationProblem as problem:
                entry.update(status=problem.status, problems=[str(problem)],
                             statistics={})
            except TimeoutError as expired:
                entry.update(status="execution_error", problems=[str(expired)],
                             statistics={})
            entry["execution"] = "completed" if entry["status"] in (
                "exact", "different", "unsupported") else "failed"
            report["cases"].append(entry)
    report["mandatory"] = list(MANDATORY)
    report["focused"] = selected is not None
    failing = [entry for entry in report["cases"] if entry["status"] != "exact"]
    report["verdict"] = "pass" if not failing else "fail"
    output.mkdir(parents=True, exist_ok=True)
    (output / "qualification.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--case", default=None)
    arguments = parser.parse_args(argv)
    report = qualify(arguments.candidate.resolve(), arguments.commit, arguments.out,
                     arguments.case)
    for entry in report["cases"]:
        print(f"{entry['id']}: {entry['status']}")
        for problem in entry["problems"]:
            print(f"  {problem}")
    print(f"verdict: {report['verdict']}")
    return 0 if report["verdict"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
