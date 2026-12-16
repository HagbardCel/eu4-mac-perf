"""Operator-authorized live launch envelope.

One owner for the bounded launch conditions shared by rendering capture and
function observation: the host-wide lease, the qualified background display,
the pinned display identities, windowed settings, the experiment deadline and
the restoration receipts. The execution mechanism (direct native run or LLDB)
stays with its existing owner.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sys
import time

from tools import original_process
from tools.evidence import sha256_file


class SessionError(RuntimeError):
    """The bounded launch conditions are not established."""


def restoration_ok(document: object) -> bool:
    """Whether one restoration document records successful primary and alternate restore."""
    return (isinstance(document, dict) and document.get("restored") is True and all(
        isinstance(document.get(role), dict) and document[role].get("restored") is True
        for role in ("primary", "alternate")))


def restoration_uncertain(session: dict | None) -> bool:
    """Whether a started preparation session failed to establish verified restoration."""
    return isinstance(session, dict) and session.get("restored") is not True


def failure_settlement(session: dict | None, launch_possible: bool
                       ) -> tuple[bool, str, bool]:
    """Shared pre/post-launch failure decision: preserve recovery, outcome, uncertain."""
    uncertain = restoration_uncertain(session)
    return (launch_possible or uncertain,
            "unsettled" if launch_possible else "not_started", uncertain)


def budget(deadline: float, limit: float) -> tuple[float, float]:
    """The remaining experiment seconds and its absolute monotonic deadline.

    The operator session deadline is wall-clock; the execution owners use the
    monotonic clock, so the remaining session time is converted once here. The
    experiment never outlives the session.
    """
    remaining = min(float(limit), float(deadline) - time.time())
    return remaining, time.monotonic() + max(0.0, remaining)


def close_to(deadline: float, limit: float, reserve: float) -> bool:
    """Whether the session or experiment budget is within the reserve."""
    return budget(deadline, limit)[0] < reserve


@contextmanager
def bounded(binding: dict, *, root: Path, terminated, cancelled=lambda: False):
    """Yield the verified launch request and display environment for one run."""
    deadline, limit = binding["deadline"], min(120, binding["limit"])
    paths = {key: Path(pair[0]) for key, pair in binding["files"].items()}
    sys.path.insert(0, binding["procedure"])
    from automation import campaign_guard, gfx_display, launch_lease

    session = {"deadline": deadline, "limit": limit, "root": Path(root),
               "restored": False, "terminated": terminated}
    try:
        with launch_lease.acquire(paths["exe"], output=root) as lease:
            screen = gfx_display.find_display()
            if not screen or screen.main or screen.hidpi or (
                    screen.width, screen.height, screen.pixel_width,
                    screen.pixel_height) != (1920, 1200, 1920, 1200):
                raise SessionError("the qualified background display is unavailable")
            environment = gfx_display.launch_environment(screen)
            launch_request = original_process.prepare(
                **{key: value for key, value in paths.items() if key != "library"},
                window_pos=environment["SDL_VIDEO_WINDOW_POS"], display_name=screen.name,
                display_id=str(screen.display_id), window_size="1728x1117", margin="27",
                display_origin=f"{int(screen.origin_x)},{int(screen.origin_y)}",
                display_size="1920x1200")
            if any(launch_request["display"][f"{key}_sha256"] != binding["files"][role][1]
                   for key, role in (("placement_library", "placement"),
                                     ("isolation_library", "isolate"),
                                     ("window_probe", "window_probe"))):
                raise SessionError("the display launch identities differ from the operator binding")
            lease.check_manual_game()
            alternate = original_process.DEFAULT_SETTINGS
            prior = alternate.read_bytes() if alternate.is_file() else None
            if cancelled() or close_to(deadline, limit, 15):
                raise SessionError("the bounded session closed before settings preparation")
            user_data = alternate.parent.with_name("Europa Universalis IV")
            settings = gfx_display.prepare_windowed_settings(user_data, run_dir=root)
            launch_request["settings_path"] = settings["path"]
            session.update(environment=environment, launch_request=launch_request,
                           lease_fds=lease.child_fds(), settings=settings)
            try:
                yield session
            finally:
                safe = bool(terminated())
                primary = secondary = {"restored": False,
                                       "reason": "termination unestablished"}
                if safe:
                    try:
                        primary = gfx_display.restore_settings(settings)
                        primary["restored"] = sha256_file(
                            Path(settings["path"])) == settings["original_sha256"]
                    except (OSError, gfx_display.DisplayError) as error:
                        primary = {"restored": False, "error": str(error)}
                    secondary = original_process._restore_settings(alternate, prior)
                restored = bool(primary.get("restored") is True and
                                secondary.get("restored") is True)
                payload = json.dumps(dict(restored=restored, primary=primary,
                                          alternate=secondary))
                (Path(root) / "display-restoration.json").write_text(payload)
                session.update(restored=restored, restoration=payload)
    except (launch_lease.LeaseError, campaign_guard.CampaignRefusal,
            gfx_display.DisplayError) as error:
        raise SessionError(str(error)) from error
