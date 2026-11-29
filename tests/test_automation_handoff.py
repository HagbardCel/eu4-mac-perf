"""Independent review and oracle-promotion checks."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from automation.oracle_promote import (
    PromotionDecision,
    classify_finding,
    promote_grounded_findings,
)
from automation.review_result import validate_review
from automation.verification_manifest import (
    EU4_EXECUTABLE_SHA256,
    REPO_BASELINE_COMMIT,
    build_manifest,
    file_sha256,
    load_manifest,
    member_from_file,
    save_manifest,
)

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "qualification"
EXE = Path("/Applications/EuropaUniversalisIV/eu4.app/Contents/MacOS/eu4")


def _init_git_repo(root: Path) -> str:
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@local"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "test"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    (root / "README").write_text("x\n", encoding="utf-8")
    (root / "automation").mkdir()
    (root / "automation" / "replay_primitive.py").write_text(
        (REPO / "automation" / "replay_primitive.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    for name in (
        "evidence.py",
        "macho_map.py",
        "verification_manifest.py",
        "review_result.py",
        "oracle_promote.py",
    ):
        shutil.copy2(REPO / "automation" / name, root / "automation" / name)
    checker = root / "accept.py"
    checker.write_text("# checker\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True
    )
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _seed_oracle(root: Path, oracle: Path) -> dict:
    oracle.mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        FIXTURE / "primitive-table.evidence.json",
        oracle / "primitive-table.evidence.json",
    )
    helpers = [
        "automation/evidence.py",
        "automation/macho_map.py",
        "automation/verification_manifest.py",
        "automation/replay_primitive.py",
    ]
    members = [member_from_file(root, h, "trusted_helper") for h in helpers]
    members.append(member_from_file(root, "accept.py", "checker"))
    members.append(
        member_from_file(
            root,
            str((oracle / "primitive-table.evidence.json").relative_to(root)),
            "frozen_oracle",
        )
    )
    manifest = build_manifest(
        members=members,
        repo_baseline_commit=REPO_BASELINE_COMMIT,
        eu4_executable_sha256=EU4_EXECUTABLE_SHA256,
        extra={"oracle_version_name": "v0"},
    )
    save_manifest(oracle / "verification-manifest.json", manifest)
    (oracle / "CURRENT").write_text("v0\n", encoding="utf-8")
    return manifest


def _binding(evidence: dict, evidence_path: Path) -> dict:
    return {
        "replay_id": "primitive_lookup_v1",
        "observation": "out_of_range_default",
        "expected": evidence["output"]["mapping"]["default_out_of_range"],
        "function_rva": evidence["function_rva"],
        "executable_sha256": evidence["executable_sha256"],
        "evidence_ref": {
            "path": "analysis/qualification/v0/primitive-table.evidence.json",
            "sha256": file_sha256(evidence_path),
        },
        "sequence": ["read", "compare"],
    }


def _rejection(commit: str, oracle_sha: str, binding: dict) -> dict:
    return {
        "schema": "eu4-review/v1",
        "candidate_commit": commit,
        "oracle_manifest_sha256": oracle_sha,
        "outcome": "rejected",
        "findings": [
            {
                "id": "defect-b",
                "severity": "P1",
                "kind": "behavioral_counterexample",
                "reproducer": "analysis/qualification/v0/primitive-lookup.candidate.json",
                "expected_provenance": "instruction_static",
                "binding": binding,
            }
        ],
    }


class ReviewSchemaTests(unittest.TestCase):
    def test_rejects_prose_only_outcome(self) -> None:
        self.assertTrue(validate_review({"outcome": "rejected"}))

    def test_valid_rejection(self) -> None:
        review = {
            "schema": "eu4-review/v1",
            "candidate_commit": "a" * 40,
            "oracle_manifest_sha256": "b" * 64,
            "outcome": "rejected",
            "findings": [
                {
                    "id": "x",
                    "severity": "P1",
                    "kind": "behavioral_counterexample",
                    "reproducer": "fixtures/x.json",
                    "expected_provenance": "instruction_static",
                }
            ],
        }
        self.assertEqual(validate_review(review), [])


class OraclePromotionTests(unittest.TestCase):
    def test_unestablished_reject_only(self) -> None:
        evidence = json.loads(
            (FIXTURE / "primitive-table.evidence.json").read_text(encoding="utf-8")
        )
        finding = {
            "id": "gap",
            "severity": "P1",
            "kind": "behavioral_counterexample",
            "reproducer": "missing.json",
            "expected_provenance": "unestablished",
        }
        self.assertEqual(
            classify_finding(
                finding, evidence, FIXTURE / "primitive-table.evidence.json"
            ),
            PromotionDecision.REJECT_ONLY,
        )

    def test_append_only_and_already_applied_after_manifest_crash(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _init_git_repo(root)
            oracle = root / "oracle"
            _seed_oracle(root, oracle)
            evidence = json.loads(
                (oracle / "primitive-table.evidence.json").read_text(encoding="utf-8")
            )
            helpers = [
                "automation/evidence.py",
                "automation/macho_map.py",
                "automation/verification_manifest.py",
                "automation/replay_primitive.py",
            ]
            binding = _binding(evidence, oracle / "primitive-table.evidence.json")
            review = _rejection("a" * 40, "b" * 64, binding)
            review_path = root / "review.json"
            review_path.write_text(json.dumps(review), encoding="utf-8")

            first = promote_grounded_findings(
                repo=root,
                review=review,
                oracle_dir=oracle,
                trusted_helpers=helpers,
                checker_relpath="accept.py",
                review_path=review_path,
            )
            self.assertTrue(first["promoted"])
            self.assertFalse(first["reused"])
            v1 = first["oracle_version"]
            self.assertTrue(
                (oracle / "oracle_versions" / v1 / "regressions" / "defect-b.json").is_file()
            )

            # Simulate crash after manifest publish: tip already at v1, workflow forgot
            tip = load_manifest(oracle / "verification-manifest.json")
            self.assertEqual(tip["oracle_version_name"], v1)
            # CURRENT missing (crash before CURRENT update)
            (oracle / "CURRENT").unlink(missing_ok=True)

            second = promote_grounded_findings(
                repo=root,
                review=review,
                oracle_dir=oracle,
                trusted_helpers=helpers,
                checker_relpath="accept.py",
                review_path=review_path,
            )
            self.assertTrue(second["promoted"])
            self.assertTrue(second["reused"])
            self.assertEqual(second["oracle_version"], v1)
            # Still a single version directory for this finding
            versions = [
                p.name
                for p in (oracle / "oracle_versions").iterdir()
                if p.is_dir() and not p.name.startswith(".")
            ]
            self.assertEqual(versions, [v1])

            # CURRENT recoverable from tip
            self.assertEqual(
                (oracle / "CURRENT").read_text(encoding="utf-8").strip(), v1
            )

            # Second distinct finding → new version that still contains defect-b
            review2 = json.loads(json.dumps(review))
            review2["findings"][0]["id"] = "defect-b2"
            review2["findings"][0]["binding"] = dict(binding)
            # same observation content but new id — actually same binding digest
            # differs by id in finding_content_digest
            review2_path = root / "review2.json"
            review2_path.write_text(json.dumps(review2), encoding="utf-8")
            third = promote_grounded_findings(
                repo=root,
                review=review2,
                oracle_dir=oracle,
                trusted_helpers=helpers,
                checker_relpath="accept.py",
                review_path=review2_path,
            )
            self.assertTrue(third["promoted"])
            self.assertFalse(third["reused"])
            v2 = third["oracle_version"]
            self.assertNotEqual(v2, v1)
            regs = list(
                (oracle / "oracle_versions" / v2 / "regressions").glob("*.json")
            )
            ids = {p.stem for p in regs}
            self.assertEqual(ids, {"defect-b", "defect-b2"})

            # Tampering CURRENT alone must not hide regressions from tip manifest
            (oracle / "CURRENT").write_text("v0\n", encoding="utf-8")
            tip = load_manifest(oracle / "verification-manifest.json")
            from automation.replay_primitive import resolve_regression_root

            root_regs = resolve_regression_root(oracle, tip)
            self.assertIsNotNone(root_regs)
            self.assertEqual(root_regs.parent.name, v2)


class OraclePublishOrderTests(unittest.TestCase):
    def test_version_local_manifest_written_and_recovered(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _init_git_repo(root)
            oracle = root / "oracle"
            _seed_oracle(root, oracle)
            evidence = json.loads(
                (oracle / "primitive-table.evidence.json").read_text(encoding="utf-8")
            )
            helpers = [
                "automation/evidence.py",
                "automation/macho_map.py",
                "automation/verification_manifest.py",
                "automation/replay_primitive.py",
            ]
            binding = _binding(evidence, oracle / "primitive-table.evidence.json")
            review = _rejection("a" * 40, "b" * 64, binding)
            review_path = root / "review.json"
            review_path.write_text(json.dumps(review), encoding="utf-8")
            first = promote_grounded_findings(
                repo=root,
                review=review,
                oracle_dir=oracle,
                trusted_helpers=helpers,
                checker_relpath="accept.py",
                review_path=review_path,
            )
            v1 = first["oracle_version"]
            pin = oracle / "oracle_versions" / v1 / "verification-manifest.json"
            self.assertTrue(pin.is_file())
            tip_bytes = (oracle / "verification-manifest.json").read_bytes()
            self.assertEqual(pin.read_bytes(), tip_bytes)
            # Delete version-local pin; reuse must recreate after tip validation
            pin.unlink()
            second = promote_grounded_findings(
                repo=root,
                review=review,
                oracle_dir=oracle,
                trusted_helpers=helpers,
                checker_relpath="accept.py",
                review_path=review_path,
            )
            self.assertTrue(second["reused"])
            self.assertTrue(pin.is_file())
            self.assertEqual(pin.read_bytes(), tip_bytes)


@unittest.skipUnless(EXE.is_file(), "pinned EU4 executable not installed")
class LiveEu4IntegrationTests(unittest.TestCase):
    """macOS-only: real binary drift check against tracked tip oracle."""

    def test_tracked_accept_seed_fails(self) -> None:
        seed = REPO / "campaigns/eu4-a01-trusted-validation/seed"
        with tempfile.TemporaryDirectory() as temporary:
            ws = Path(temporary) / "ws"
            shutil.copytree(seed, ws)
            ran = subprocess.run(
                [
                    sys.executable,
                    str(REPO / "campaigns/eu4-a01-trusted-validation/accept.py"),
                    str(ws),
                ],
                cwd=REPO,
                capture_output=True,
                text=True,
            )
            self.assertEqual(json.loads(ran.stdout)["verdict"], "fail")


if __name__ == "__main__":
    unittest.main()
