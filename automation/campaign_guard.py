"""Admission checks for the bounded native window and operator live launches."""

from __future__ import annotations

import json
import math
import os
import pwd
import time
from pathlib import Path

from automation.launch_lease import DEFAULT_LEASE_DIR

SESSION = "EU4_NATIVE_SESSION"


class CampaignRefusal(RuntimeError):
    def __init__(self, kind: str, detail: str):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def marker_path() -> Path:
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    return home / ".local/state/eu4-mac-perf/native-window.json"


def legacy_markers() -> tuple[Path, Path]:
    return (marker_path().with_name("active-campaign.json"),
            DEFAULT_LEASE_DIR / "active-campaign.json")


def require_active_from_env() -> None:
    """Check the original deadline and cancellation at worker boundaries."""
    session = os.environ.get(SESSION)
    if not session:
        return
    path = Path(session)
    try:
        marker = json.loads(marker_path().read_bytes())
        deadline = marker["deadline"]
        if marker["session"] != session or not math.isfinite(deadline):
            raise ValueError("native window identity differs")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CampaignRefusal("window_unavailable", str(exc)) from exc
    if path.exists():
        raise CampaignRefusal("stopped", "native session cancelled")
    if time.time() >= deadline:
        raise CampaignRefusal("deadline", "native session expired")


def require_live_campaign() -> None:
    """Use the host marker even when invoked outside the DSH environment."""
    if marker_path().exists() or any(path.exists() for path in legacy_markers()):
        raise CampaignRefusal("live_capture_disabled", "an offline window owns the host")
