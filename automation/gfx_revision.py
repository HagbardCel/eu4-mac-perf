"""Operator-owned policy and receipts for offline candidate qualification."""

from __future__ import annotations

from functools import cache
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from automation import (
    campaign_guard, case_locator, dsh_receipts, gfx_frame_compare,
    gfx_gl_control_qualification, gfx_prefix_check, gfx_sprite_replay, state,
)
from automation.state import outside_workspace as _outside
from automation.gfx_artifacts import sha256_bytes
from reverse_engineering import reconstruction_diff

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = dsh_receipts.REVISION_SCHEMA
POLICY = "EU4_QUALIFICATION_POLICY"
POLICY_DIGEST = "EU4_QUALIFICATION_POLICY_SHA256"
POLICY_SCHEMA = "eu4-operator-qualification/v1"
POLICY_CONTRACT = Path(__file__).with_name("qualification-policy-v1.json")


class QualificationError(RuntimeError):
    pass


def _policy(workspace: Path, commit: str) -> tuple[dict, str]:
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise QualificationError("a full candidate commit is required")
    if not (path := os.environ.get(POLICY)):
        raise QualificationError("operator qualification policy is unconfigured")
    raw = _outside(Path(path), workspace).read_bytes()
    digest = sha256_bytes(raw)
    if digest != os.environ.get(POLICY_DIGEST):
        raise QualificationError("operator qualification policy digest differs")
    policy = json.loads(raw)
    if not isinstance(policy, dict) or policy.get("schema") != POLICY_SCHEMA:
        raise QualificationError("unsupported qualification policy")
    _outside(ROOT, workspace)
    trusted = state.trusted_git(ROOT, "rev-parse", "HEAD").strip()
    if trusted != policy.get("trusted_revision") or state.trusted_git(
            ROOT, "status", "--porcelain", "--untracked-files=all"):
        raise QualificationError("trusted validator checkout differs from its approved revision")
    state.require_worktree(workspace, ROOT, commit)
    if state.trusted_git(workspace, "status", "--porcelain", "--untracked-files=all"):
        raise QualificationError("qualification requires a clean candidate checkpoint")
    return policy, digest


def qualify(workspace: Path | str, commit: str, case_id: str | None = None) -> dict:
    workspace = Path(workspace).expanduser().resolve(strict=True)
    policy, policy_digest = _policy(workspace, commit)
    qualified_ref = policy.get("qualified_ref") if case_id is None else None
    previous_qualified = None
    if qualified_ref is not None:
        if not isinstance(qualified_ref, str) or not qualified_ref.startswith("refs/eu4/qualified/"):
            raise QualificationError("qualified ref must be under refs/eu4/qualified/")
        state.trusted_git(ROOT, "check-ref-format", qualified_ref)
        refs = state.trusted_git(ROOT, "for-each-ref",
                                 "--format=%(refname) %(objectname) %(symref)", qualified_ref)
        previous_qualified = "0" * 40
        for line in refs.splitlines():
            name, oid, symbolic = line.split(" ", 2)
            if name == qualified_ref:
                if symbolic:
                    raise QualificationError("qualified ref must be a direct ref")
                previous_qualified = oid
                try:
                    state.trusted_git(ROOT, "merge-base", "--is-ancestor", oid, commit)
                except RuntimeError as exc:
                    raise QualificationError("candidate must descend from the qualified ref") from exc
                break
    contract_bytes = POLICY_CONTRACT.read_bytes()
    contract = json.loads(contract_bytes)
    if contract["schema"] != POLICY_SCHEMA:
        raise QualificationError("operator policy contract version differs")
    required = list(contract["cases"])
    authentic = contract["authentic_case"]
    evidence = policy.get("evidence", {})
    if set(evidence) - set(required) or {"cases", "authentic_case"}.intersection(policy):
        raise QualificationError("deployment cannot change protected case definitions")
    cases = {}
    for name, rule in contract["cases"].items():
        deployment = evidence.get(name, {})
        committed = rule.get("reference", {})
        if any(key in deployment and deployment[key] != value for key, value in committed.items()):
            raise QualificationError(f"committed reference identity differs for {name}")
        allowed = {"path", "package", "expected", "architecture", "gl", "reuse_receipt"}
        if name == authentic:
            allowed |= {"key", "manifest_sha256", "seal_sha256"}
        if set(deployment) - allowed - committed.keys():
            raise QualificationError(f"unexpected deployment settings for {name}")
        deployment = dict(deployment)
        reuse = deployment.pop("reuse_receipt", None)
        cases[name] = {**rule, "reference": {**committed, **deployment}, "reuse_receipt": reuse}
    if case_id is not None and case_id not in cases:
        raise QualificationError("case id is absent from the protected policy")
    selected = [case_id] if case_id is not None else required
    run_root = _outside(Path(policy["run_root"]), workspace)
    run_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory = Path(tempfile.mkdtemp(prefix="qualification-", dir=run_root))
    tree = state.trusted_git(ROOT, "rev-parse", f"{commit}^{{tree}}").strip()

    @cache
    def get_metal_host():
        return gfx_prefix_check._build_fenced_candidate(
            ROOT,
            policy["trusted_revision"],
            commit,
            Path(tempfile.mkdtemp(prefix="metal-build-", dir=directory)),
        )

    results = []
    for index, key in enumerate(selected):
        case = cases[key]
        job = directory / f"case-{index}"
        job.mkdir()
        try:
            if case["kind"] == "constant-buffer":
                previous = None
                if case["reuse_receipt"]:
                    previous = run_root / case["reuse_receipt"]
                    if not previous.resolve().is_relative_to(run_root):
                        raise QualificationError("execution receipt escapes the protected run root")
                row = reconstruction_diff.qualify_candidate(
                    ROOT, commit, job, case["reference"], previous=previous)
            elif case["kind"] == "synthetic-gl":
                reference = case["reference"]
                row = gfx_gl_control_qualification.qualify_candidate(ROOT, commit, job, _outside(Path(reference["package"]), workspace),
                                   _outside(Path(reference["expected"]), workspace), reference)
            elif case["kind"] in ("gl", "metal-prefix"):
                source, row = case_locator.resolve_sealed_reference(
                    policy.get("evidence_roots"), case["reference"], workspace)
                if source is not None and case["kind"] == "gl":
                    row = gfx_gl_control_qualification.qualify_published_candidate(
                        ROOT, commit, job, source, case)
                elif source is not None:
                    frame, _, _, trusted = source
                    row = gfx_prefix_check.qualify_candidate(
                        ROOT, policy["trusted_revision"], commit, job, frame, trusted, case,
                        get_host=get_metal_host)
            elif case["kind"] in ("isolated-sprite", "metal-final-frame", "raw-pair"):
                reference = case["reference"]
                original = case_locator.resolve_legacy_reference(
                    policy.get("evidence_roots"), reference, workspace)
                if case["kind"] == "isolated-sprite":
                    row = gfx_sprite_replay.qualify_candidate(commit, job, original, reference, case["configuration"])
                elif case["kind"] == "metal-final-frame":
                    row = gfx_prefix_check.qualify_full_frame(
                        ROOT, policy["trusted_revision"], commit, job, original, reference,
                        case["configuration"]["comparison_policy"],
                        get_host=get_metal_host)
                else:
                    row = gfx_frame_compare.qualify_raw_pair(
                        original, job, reference, case["configuration"])
            else:
                row = {"verdict": "unsupported", "problems": ["case executor is unavailable"]}
        except case_locator.CaseLocatorError as exc:
            row = {"verdict": exc.kind, "problems": [str(exc)]}
        except (KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            row = {"verdict": "execution_failure", "problems": [str(exc)]}
        receipt = row.pop("reused_execution_receipt", None)
        if receipt is None:
            receipt, issued = dsh_receipts.write_receipt(job, {
                "schema": SCHEMA, "nonce": directory.name, "case_id": key,
                "execution_revision": commit, "tree": tree, "policy_sha256": policy_digest,
                "validator_revision": policy["trusted_revision"], **row,
            })
            receipt_digest = issued["receipt_digest"]
            row["execution_revision"] = commit
        else:
            row["execution_reused"] = True
            receipt_digest = row.pop("reused_receipt_digest")
        results.append({"case_id": key, "category": case["category"],
                        "receipt": str(receipt), "receipt_digest": receipt_digest,
                        "requirement_satisfied": dsh_receipts.case_satisfies(case, row), **row})
    decision = dsh_receipts.policy_decision(contract, results, focused=case_id is not None)
    result = {
        "schema": SCHEMA, "revision": commit, "tree": tree, "policy_sha256": policy_digest,
        "qualified_ref": qualified_ref,
        "mode": "focused" if case_id is not None else "mandatory",
        "required_cases": required, "cases": results, **decision,
        "policy_contract_sha256": sha256_bytes(contract_bytes),
    }
    campaign_guard.require_active_from_env()
    path, _ = dsh_receipts.write_receipt(directory, result)
    if case_id is None:
        dsh_receipts.verify_revision(path, revision=commit, policy_sha256=policy_digest,
                                     contract_path=POLICY_CONTRACT, run_root=run_root)
    if qualified_ref is not None and result["qualified"]:
        if _policy(workspace, commit)[1] != policy_digest:
            raise QualificationError("qualification deployment changed during execution")
        campaign_guard.require_active_from_env()
        state.trusted_git(ROOT, "update-ref", "--no-deref", qualified_ref, commit, previous_qualified)
    return {**result, "receipt": str(path)}
