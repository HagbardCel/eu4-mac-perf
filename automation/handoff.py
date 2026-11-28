"""Legacy candidate snapshots and campaign reviewer receipts."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from automation.state import atomic_write

# Narrow editable surface: only the candidate artifact + progress. Frozen
# evidence / manifests / helpers stay on the trusted parent tree.
CANDIDATE_EDITABLE_BASENAME = "primitive-lookup.candidate.json"
PROTECTED_EVIDENCE_BASENAMES = (
    "primitive-table.evidence.json",
    "primitive-lookup.golden.json",
    "verification-manifest.json",
)


def path_allowlisted(rel: str) -> bool:
    """True iff *rel* may differ from the trusted parent in a candidate snapshot."""
    if rel == "progress.md":
        return True
    if not rel.startswith("analysis/qualification/"):
        return False
    return Path(rel).name == CANDIDATE_EDITABLE_BASENAME


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout.strip()


def collect_candidate_rels(workspace: Path) -> list[str]:
    """Collect only authorized editable candidate + progress files."""
    rels: list[str] = []
    base = workspace / "analysis" / "qualification"
    if base.is_dir():
        for path in base.rglob(CANDIDATE_EDITABLE_BASENAME):
            if path.is_file():
                rels.append(path.relative_to(workspace).as_posix())
    progress = workspace / "progress.md"
    if progress.is_file():
        rels.append("progress.md")
    return rels


def _blob_at(repo: Path, commit: str, rel: str) -> str | None:
    completed = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", f"{commit}:{rel}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def assert_protected_evidence_matches_parent(
    repo: Path, *, parent_commit: str, candidate_commit: str
) -> None:
    """Protected evidence/checker blobs in the snapshot must equal the trusted parent."""
    names = subprocess.run(
        ["git", "-C", str(repo), "ls-tree", "-r", "--name-only", candidate_commit],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    for rel in names:
        if not rel.startswith("analysis/qualification/"):
            continue
        if path_allowlisted(rel):
            continue
        name = Path(rel).name
        if name not in PROTECTED_EVIDENCE_BASENAMES and not rel.endswith(
            "/accept.py"
        ):
            # Still require any non-editable qualification path match parent if present
            pass
        parent_blob = _blob_at(repo, parent_commit, rel)
        cand_blob = _blob_at(repo, candidate_commit, rel)
        if parent_blob is None:
            # Candidate must not introduce protected evidence absent from parent
            if name in PROTECTED_EVIDENCE_BASENAMES:
                raise RuntimeError(
                    f"snapshot introduced protected evidence absent from parent: {rel}"
                )
            continue
        if cand_blob != parent_blob:
            raise RuntimeError(
                f"protected evidence diverged from trusted parent: {rel}"
            )


def snapshot_candidate(
    repo: Path,
    workspace: Path,
    *,
    workflow_id: str,
    round_id: int,
    parent_commit: str,
    message: str = "qualification candidate snapshot",
) -> dict:
    """Full baseline + editable overlay only; parented commit in the original object store.

    The delta machinery is shared with the DSH path (``automation.candidate_snapshot``),
    so there is one implementation of "reproduce exactly these changes on top of a
    pinned baseline". What stays here is A0's policy: which files are editable, the
    protected-evidence check, the ref namespace and the commit authorship.
    """
    from automation import candidate_snapshot

    rels = collect_candidate_rels(workspace)
    if not rels:
        raise RuntimeError("no candidate files to snapshot under analysis/qualification")
    for rel in rels:
        if not path_allowlisted(rel):
            raise RuntimeError(f"candidate path outside allowlist: {rel}")

    delta = []
    for rel in rels:
        source = workspace / rel
        if not source.is_file():
            raise RuntimeError(f"candidate file is missing: {rel}")
        parent_blob = _blob_at(repo, parent_commit, rel)
        live_mode = "100755" if source.stat().st_mode & 0o100 else "100644"
        parent_mode = subprocess.run(
            ["git", "-C", str(repo), "ls-tree", parent_commit, "--", rel],
            capture_output=True, text=True, check=True,
        ).stdout.split()[0] if parent_blob is not None else live_mode
        if parent_blob is not None:
            live = subprocess.run(
                ["git", "-C", str(repo), "hash-object", "--", str(source)],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
            if live == parent_blob and live_mode == parent_mode:
                # Unchanged files carry no delta; including them would ask the
                # snapshot to reproduce a change that does not exist.
                continue
        # Report the mode the snapshot will actually carry: the shared builder
        # preserves the executable bit, and the round-trip check compares against
        # this value.
        mode = live_mode
        delta.append({
            "path": rel,
            # An untracked candidate file is an addition, not a modification.
            "kind": "modify" if parent_blob is not None else "add",
            "mode": mode,
            "symlink": False,
            "exists": True,
        })
    if not delta:
        # Nothing differs from the parent. A0 produced a parent-equal commit
        # here, so do the same rather than failing the round.
        tree = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", f"{parent_commit}^{{tree}}"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        commit = subprocess.run(
            ["git", "-C", str(repo), "commit-tree", tree, "-p", parent_commit,
             "-m", f"{message} ({workflow_id} r{round_id})"],
            capture_output=True, text=True, check=True,
            env={
                **os.environ,
                "GIT_AUTHOR_NAME": "qualification",
                "GIT_AUTHOR_EMAIL": "qualification@local",
                "GIT_COMMITTER_NAME": "qualification",
                "GIT_COMMITTER_EMAIL": "qualification@local",
            },
        ).stdout.strip()
        ref = f"refs/qualification/{workflow_id}/r{round_id}"
        subprocess.run(["git", "-C", str(repo), "update-ref", ref, commit],
                       check=True, capture_output=True)
        return {
            "candidate_commit": commit,
            "candidate_tree": tree,
            "candidate_ref": ref,
            "candidate_parent": parent_commit,
            "changed_paths": [],
        }

    built = candidate_snapshot.build_candidate(
        workspace, repo, parent_commit, delta,
        message=f"{message} ({workflow_id} r{round_id})",
        identity={
            "GIT_AUTHOR_NAME": "qualification",
            "GIT_AUTHOR_EMAIL": "qualification@local",
            "GIT_COMMITTER_NAME": "qualification",
            "GIT_COMMITTER_EMAIL": "qualification@local",
        },
    )
    commit = built["candidate"]
    tree = built["tree"]

    problems = candidate_snapshot.verify_round_trip(repo, parent_commit, commit, delta)
    if problems:
        raise RuntimeError(
            "snapshot does not reproduce the candidate: " + "; ".join(problems[:4])
        )

    # Every diff vs parent must stay inside the editable allowlist
    diff = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", parent_commit, commit],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    for path in diff:
        if not path_allowlisted(path):
            raise RuntimeError(f"snapshot diff outside allowlist: {path}")

    assert_protected_evidence_matches_parent(
        repo, parent_commit=parent_commit, candidate_commit=commit
    )

    ref = f"refs/qualification/{workflow_id}/r{round_id}"
    subprocess.run(
        ["git", "-C", str(repo), "update-ref", ref, commit],
        check=True,
        capture_output=True,
    )
    return {
        "candidate_commit": commit,
        "candidate_tree": tree,
        "candidate_ref": ref,
        "candidate_parent": parent_commit,
        "changed_paths": diff,
    }


def verify_worktree_clean(repo: Path, worktree: Path) -> list[str]:
    """Return dirty-path errors. ``progress.md`` updates alone are allowed."""
    completed = subprocess.run(
        ["git", "-C", str(worktree), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        return [f"git status failed in {worktree}: {completed.stderr}"]
    errors: list[str] = []
    for line in completed.stdout.splitlines():
        if not line.strip():
            continue
        # porcelain: XY PATH or XY ORIG -> PATH
        path = line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        path = path.strip().strip('"')
        if path == "progress.md":
            continue
        errors.append(f"dirty: {line}")
    return errors


def verify_reviewer_checkout(
    repo: Path, worktree: Path, candidate_commit: str
) -> list[str]:
    """Reviewer must judge the frozen candidate from a registered, clean checkout."""
    if not worktree.is_dir():
        return [f"reviewer worktree missing: {worktree}"]
    registered = subprocess.run(
        ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    target = str(worktree.resolve())
    if registered.returncode != 0 or not any(
        line == f"worktree {target}" for line in registered.stdout.splitlines()
    ):
        return [f"reviewer worktree not registered: {worktree}"]
    head_run = subprocess.run(
        ["git", "-C", str(worktree), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if head_run.returncode != 0:
        return [f"reviewer worktree unusable: {worktree}"]
    errors: list[str] = []
    head = head_run.stdout.strip()
    if head != candidate_commit:
        errors.append(f"reviewer worktree HEAD {head} != {candidate_commit}")
    errors.extend(verify_worktree_clean(repo, worktree))
    return errors


def verify_ref_unmodified(repo: Path, ref: str, expected_commit: str) -> list[str]:
    errors = []
    try:
        head = _git(repo, "rev-parse", ref)
    except subprocess.CalledProcessError as exc:
        return [f"ref missing: {ref}: {exc}"]
    if head != expected_commit:
        errors.append(f"ref {ref} moved: {head} != {expected_commit}")
    return errors


def reviewer_receipt_path_for(report_path: Path) -> Path:
    return report_path.with_suffix(report_path.suffix + ".receipt.json")


def reviewer_invocation_path_for(report_path: Path) -> Path:
    return report_path.with_suffix(report_path.suffix + ".invocation.json")


def write_reviewer_invocation(
    path: Path,
    *,
    campaign_id: str,
    candidate_commit: str,
    oracle_digest: str,
    report_path: Path,
    worktree: Path,
) -> dict:
    """Launch record: the report path was absent when this reviewer session began."""
    payload = {
        "schema": "eu4-review-invocation/v1",
        "campaign_id": campaign_id,
        "candidate_commit": candidate_commit,
        "oracle_digest": oracle_digest,
        "report_path": str(report_path),
        "worktree": str(worktree),
    }
    atomic_write(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return payload


def write_reviewer_receipt(
    path: Path,
    *,
    campaign_id: str,
    candidate_commit: str,
    oracle_digest: str,
    reviewer_session_id: str,
    runner_status: str,
    report_sha256: str,
    qualification_mode: str = "live",
) -> dict:
    if runner_status != "complete":
        raise ValueError("reviewer receipt requires completed runner_status")
    if not reviewer_session_id:
        raise ValueError("reviewer receipt requires reviewer_session_id")
    payload = {
        "schema": "eu4-reviewer-receipt/v1",
        "campaign_id": campaign_id,
        "candidate_commit": candidate_commit,
        "oracle_digest": oracle_digest,
        "reviewer_session_id": reviewer_session_id,
        "runner_status": runner_status,
        "report_sha256": report_sha256,
        "qualification_mode": qualification_mode,
    }
    atomic_write(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return payload


def load_reviewer_receipt(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_reviewer_receipt(
    receipt: dict,
    *,
    campaign_id: str,
    candidate_commit: str,
    oracle_digest: str,
    report_sha256: str,
    require_live: bool = True,
) -> list[str]:
    errors: list[str] = []
    if receipt.get("schema") != "eu4-reviewer-receipt/v1":
        errors.append("bad receipt schema")
    if receipt.get("campaign_id") != campaign_id:
        errors.append("receipt campaign_id mismatch")
    if receipt.get("candidate_commit") != candidate_commit:
        errors.append("receipt candidate_commit mismatch")
    if receipt.get("oracle_digest") != oracle_digest:
        errors.append("receipt oracle_digest mismatch")
    if receipt.get("report_sha256") != report_sha256:
        errors.append("receipt report_sha256 mismatch")
    if receipt.get("runner_status") != "complete":
        errors.append("receipt runner_status not complete")
    if not receipt.get("reviewer_session_id"):
        errors.append("receipt missing reviewer_session_id")
    if require_live and receipt.get("qualification_mode") == "scripted":
        errors.append("scripted receipt not valid for live qualification")
    return errors


def reviewer_worktree_path(repo: Path, workflow_id: str, round_id: int) -> Path:
    return repo / ".local" / "qualification" / f"review-wt-{workflow_id}-r{round_id}"


def ensure_reviewer_worktree(
    repo: Path,
    *,
    workflow_id: str,
    round_id: int,
    candidate_commit: str,
    active_session: bool = False,
    existing_path: str | None = None,
) -> Path:
    """Reuse or safely recreate a detached reviewer worktree keyed by workflow+round."""
    wt = reviewer_worktree_path(repo, workflow_id, round_id)
    if existing_path:
        prior = Path(existing_path)
        if prior.resolve() != wt.resolve() and prior.exists() and active_session:
            # Active session owns a different path — do not destroy it.
            return prior

    def _head(path: Path) -> str | None:
        completed = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            return None
        return completed.stdout.strip()

    def _is_registered(path: Path) -> bool:
        completed = subprocess.run(
            ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            return False
        target = str(path.resolve())
        return any(
            line.startswith("worktree ") and line[len("worktree ") :] == target
            for line in completed.stdout.splitlines()
        )

    if wt.exists() and _is_registered(wt):
        head = _head(wt)
        if head == candidate_commit:
            return wt
        if active_session:
            raise RuntimeError(
                f"active reviewer session worktree HEAD {head} != {candidate_commit}"
            )
        subprocess.run(
            ["git", "-C", str(repo), "worktree", "remove", "--force", str(wt)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(repo), "worktree", "prune"],
            check=False,
            capture_output=True,
        )
    elif wt.exists():
        if active_session:
            raise RuntimeError(f"refusing to destroy active reviewer workspace: {wt}")
        # Orphan path (not a registered worktree) — safe to clear.
        import shutil

        shutil.rmtree(wt)

    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "worktree",
            "add",
            "--detach",
            str(wt),
            candidate_commit,
        ],
        check=True,
        capture_output=True,
    )
    return wt
