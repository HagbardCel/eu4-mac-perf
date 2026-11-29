"""Read historical launch provenance used by the retained packet checker."""

from __future__ import annotations

import json
import math
from pathlib import Path

LEDGER_SCHEMA = "live-launch-ledger/v1"
POINTER_SCHEMA = "live-launch-ledger-pointer/v1"
STATUSES = frozenset({"reserved", "started", "completed", "failed", "abandoned"})


class LedgerError(RuntimeError):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(kind if not detail else f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def validate_timeout(value, *, field: str = "timeout") -> float:
    """Return a finite positive timeout, or raise LedgerError.

    Booleans and non-numeric values are rejected at the ledger boundary so a
    direct Python caller cannot bypass the CLI checks with NaN or infinity.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LedgerError("timeout", f"{field} must be a finite positive number")
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise LedgerError("timeout", f"{field} must be a finite positive number") from exc
    if not math.isfinite(number) or number <= 0:
        raise LedgerError("timeout", f"{field} must be a finite positive number")
    return number


def pointer_path(run_root: Path) -> Path:
    return Path(run_root) / "workflow-ledger.json"


def read_pointer(run_root: Path) -> dict | None:
    path = pointer_path(run_root)
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise LedgerError("malformed", f"ledger pointer unreadable: {exc}") from exc
    if not isinstance(value, dict) or value.get("schema") != POINTER_SCHEMA:
        raise LedgerError("malformed", "unexpected ledger pointer schema")
    ledger = value.get("ledger")
    limit = value.get("limit")
    if not isinstance(ledger, str) or not ledger or type(limit) is not int:
        raise LedgerError("malformed", "ledger pointer lacks a path or limit")
    return value


def load_ledger(path: Path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise LedgerError("missing", f"workflow ledger is absent: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise LedgerError("malformed", str(exc)) from exc
    errors = validate_ledger(value)
    if errors:
        raise LedgerError("malformed", "; ".join(errors))
    return value


def validate_ledger(value: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(value, dict):
        return ["ledger is not an object"]
    if value.get("schema") != LEDGER_SCHEMA:
        errors.append(f"schema must be {LEDGER_SCHEMA}")
    if not isinstance(value.get("workflow_id"), str) or not value["workflow_id"]:
        errors.append("workflow_id is missing")
    limit = value.get("limit")
    used = value.get("used")
    receipts = value.get("launches")
    if type(limit) is not int or limit < 0:
        errors.append("limit is invalid")
    if type(used) is not int or used < 0:
        errors.append("used is invalid")
    if not isinstance(receipts, list):
        errors.append("launches is not a list")
        return errors
    if type(used) is int and used != len(receipts):
        errors.append("used does not equal the number of receipts")
    tokens: set[str] = set()
    for index, receipt in enumerate(receipts):
        if not isinstance(receipt, dict):
            errors.append(f"launches[{index}] is not an object")
            continue
        token = receipt.get("token")
        if not isinstance(token, str) or not token:
            errors.append(f"launches[{index}] has no token")
        elif token in tokens:
            errors.append(f"launches[{index}] duplicates a token")
        else:
            tokens.add(token)
        if receipt.get("status") not in STATUSES:
            errors.append(f"launches[{index}] has an invalid status")
        if not isinstance(receipt.get("campaign_id"), str) or not receipt["campaign_id"]:
            errors.append(f"launches[{index}] has no campaign id")
    if type(limit) is int and type(used) is int and used > limit:
        errors.append("used exceeds the limit")
    executable = value.get("executable")
    if executable is not None:
        if not isinstance(executable, dict):
            errors.append("executable is not an object")
        elif not isinstance(executable.get("path"), str) or not executable["path"]:
            errors.append("executable.path is missing")
        elif not isinstance(executable.get("sha256"), str) or not executable["sha256"]:
            errors.append("executable.sha256 is missing")
    output_root = value.get("output_root")
    if output_root is not None and (not isinstance(output_root, str) or not output_root):
        errors.append("output_root is invalid")
    deadline = value.get("deadline_seconds")
    if deadline is not None:
        try:
            validate_timeout(deadline, field="deadline_seconds")
        except LedgerError as exc:
            errors.append(str(exc))
    return errors


def campaign_receipts(
    value: dict, campaign_id: str, *, status: str | None = None
) -> list[dict]:
    rows = [
        receipt
        for receipt in value.get("launches", [])
        if isinstance(receipt, dict) and receipt.get("campaign_id") == campaign_id
    ]
    if status is not None:
        rows = [receipt for receipt in rows if receipt.get("status") == status]
    return rows
