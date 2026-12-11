"""Original-process admission, bounded ownership and cleanup for native observation."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import signal
import struct
import subprocess
import tempfile
import time

from tools import process
from tools.evidence import EvidenceError, admit_output, admitted_output_file, sha256_bytes, sha256_file

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET = REPO_ROOT / "docs/knowledge/target.json"
LLDB = Path("/usr/bin/lldb")
DEFAULT_SETTINGS = (Path.home() / "Documents/Paradox Interactive/Europa Universalis IV GOG"
                    / "settings.txt")
TERMINATION_GRACE = 5.0


class LaunchError(RuntimeError):
    """The original-process launch or its identity prerequisites failed."""


def _library_uuid(path: Path) -> str | None:
    """The Mach-O UUID of one supplied library for the executing x86-64 slice.

    A universal artifact has one UUID per slice; the executing identity is the
    x86-64 one. A thin artifact whose output omits the architecture is accepted
    only when it reports a single UUID.
    """
    try:
        completed = process.run(["dwarfdump", "--uuid", str(path)], timeout=10)
    except (OSError, TimeoutError):
        return None
    if completed.returncode != 0:
        return None
    candidates = []
    for line in (completed.stdout or "").splitlines():
        match = re.match(r"^UUID:\s*([0-9A-Fa-f-]+)\s*(?:\(([^)]*)\))?", line)
        if match is None:
            continue
        candidates.append((match.group(1), (match.group(2) or "").strip()))
    executing = [value for value, arch in candidates if arch == "x86_64"]
    if executing:
        return executing[0] if len(executing) == 1 else None
    archless = [value for value, arch in candidates if not arch]
    return archless[0] if len(archless) == 1 and len(candidates) == 1 else None


def prepare(*, exe: Path, placement: Path, isolate: Path, window_pos: str,
            display_name: str, display_id: str, window_size: str, margin: str,
            display_origin: str, display_size: str,
            window_probe: Path | None) -> dict:
    """Admit the identities and build the shared launch request."""
    exe = Path(exe).expanduser().resolve()
    if not exe.is_file():
        raise LaunchError(f"executable is absent: {exe}")
    target = json.loads(TARGET.read_text(encoding="utf-8"))
    digest = sha256_file(exe)
    if digest != target.get("sha256"):
        raise LaunchError("executable identity does not match the pinned target")
    if not placement.is_file() or not isolate.is_file():
        raise LaunchError("display isolation libraries are absent")
    placement_uuid = _library_uuid(placement)
    isolate_uuid = _library_uuid(isolate)
    if not placement_uuid or not isolate_uuid:
        raise LaunchError("display library UUIDs are unavailable")
    if window_probe is not None:
        window_probe = Path(window_probe).expanduser().resolve()
        if not window_probe.is_file():
            raise LaunchError("the window probe is absent")
    environment = {
        "DYLD_INSERT_LIBRARIES": f"{placement.resolve()}:{isolate.resolve()}",
        "SDL_VIDEO_WINDOW_POS": window_pos,
        "EU4_DISPLAY_MODE": "background",
        "EU4_DISPLAY_NAME": display_name,
        "EU4_DISPLAY_ID": display_id,
        "EU4_DISPLAY_WINDOW_SIZE": window_size,
        "EU4_DISPLAY_MARGIN": margin,
    }
    return {
        "schema": "native-function-request/v1",
        "executable": str(exe),
        "executable_sha256": digest,
        "environment": environment,
        "settings_path": str(DEFAULT_SETTINGS),
        "display": {
            "name": display_name, "id": display_id, "window_pos": window_pos,
            "window_size": window_size, "margin": margin,
            "placement_library": str(placement.resolve()),
            "placement_library_sha256": sha256_file(placement),
            "placement_library_uuid": placement_uuid,
            "isolation_library": str(isolate.resolve()),
            "isolation_library_sha256": sha256_file(isolate),
            "isolation_library_uuid": isolate_uuid,
            "window_probe": str(window_probe) if window_probe else None,
            "window_probe_sha256": (sha256_file(window_probe)
                                    if window_probe else None),
            "origin": display_origin, "size": display_size,
        },
    }


def _process_state(pid: int) -> str | None:
    """The simple process state of an acquired pid, or None when unobservable."""
    try:
        completed = process.run(["ps", "-o", "stat=", "-p", str(pid)], timeout=2)
    except (OSError, TimeoutError):
        return None
    if completed.returncode == 1:
        return ""
    if completed.returncode != 0:
        return None
    state = (completed.stdout or "").strip()
    return state or None


def _alive(pid: int) -> bool | None:
    """Whether the acquired pid is running; None when the state is unavailable."""
    state = _process_state(pid)
    if state is None:
        return None
    if not state:
        return False
    return not state.startswith("Z")


def _stop_game(pid: int | None, *, owner_exited: bool, deadline: float) -> dict:
    """The one termination owner: the debugger, or bounded emergency cleanup.

    A completed debugger has already killed the debuggee; the owner is not
    signalled again. Only an interrupted or timed-out launch is terminated here
    by the positive acquired pid, within the cleanup budget.
    """
    record = {"started": pid is not None,
              "owner": "debugger" if owner_exited else "emergency",
              "identity_known": True, "terminated": pid is None,
              "alive_before": False, "sigterm": False, "sigkill": False,
              "state": None, "reaped": False, "owner_terminated": owner_exited,
              "reason": None}
    if pid is None:
        return record
    if owner_exited:
        # The owning debugger killed the debuggee as it exited; do not signal again.
        record["terminated"] = True
        return record
    alive = _alive(pid)
    if alive is None:
        record["reason"] = "the acquired process state is unavailable"
        return record
    record["state"] = "alive" if alive else ""
    record["alive_before"] = alive
    if not alive:
        record["terminated"] = True
        return record
    try:
        os.kill(pid, signal.SIGTERM)
        record["sigterm"] = True
    except ProcessLookupError:
        record["terminated"] = True
        return record
    for forced in (False, True):
        stop = min(time.monotonic() + TERMINATION_GRACE, deadline)
        while time.monotonic() < stop:
            alive = _alive(pid)
            if alive is None:
                record["reason"] = "the acquired process state became unavailable"
                return record
            if not alive:
                record["terminated"] = True
                return record
            time.sleep(0.1)
        if forced:
            break
        try:
            os.kill(pid, signal.SIGKILL)
            record["sigkill"] = True
        except ProcessLookupError:
            record["terminated"] = True
            return record
    record["reason"] = "the acquired process did not exit within the cleanup budget"
    return record


def _restore_settings(path: Path, before: bytes | None) -> dict:
    record = {"path": str(path), "existed": before is not None,
              "created": False, "changed": False, "restored": True}
    try:
        after = path.read_bytes() if path.is_file() else None
        if before is None:
            if after is None:
                return record
            record["changed"] = record["created"] = True
            path.unlink()
            record["restored"] = not path.exists()
            return record
        if after == before:
            return record
        record["changed"] = True
        path.write_bytes(before)
        record["restored"] = path.is_file() and path.read_bytes() == before
        return record
    except OSError:
        record["restored"] = False
        return record


def _display_command(display: dict) -> list[str]:
    """The window-probe command that verifies placement and isolation."""
    command = [display["window_probe"]]
    for flag, key in (("window-pos", "window_pos"), ("window-size", "window_size"),
                      ("display-id", "id"), ("display-origin", "origin"), ("display-size", "size")):
        command += [f"--{flag}", str(display[key])]
    return command


def _verify_identities(request: dict, prepared: dict, executable: Path, library: Path,
                       display: dict, protocol: str) -> None:
    """The pinned executable, injected library and display library identities."""
    for role, path in (("executable", executable), ("library", library)):
        expected = prepared.get(role, {})
        if expected != {"path": str(path), "sha256": sha256_file(path)}:
            raise LaunchError(f"{protocol} request {role} identity changed")
    if prepared["executable"]["sha256"] != request["executable_sha256"] or \
            request["executable_sha256"] != json.loads(TARGET.read_text())["sha256"]:
        raise LaunchError(f"{protocol} executable is outside the pinned target")
    for role in ("placement", "isolation", "window_probe"):
        path = display.get(role if role == "window_probe" else f"{role}_library")
        key = f"{role}_sha256" if role == "window_probe" else f"{role}_library_sha256"
        if not path or sha256_file(Path(path)) != display.get(key):
            raise LaunchError(f"{protocol} {role} identity changed")


ADMITTED_METAL_BOUNDARIES = {
    "_GfxPresent": "0x15ea6cb", "_GfxClear": "0x15ea552",
    "_GfxSetPrimitiveType": "0x15ea76f", "_GfxDraw": "0x15ea789", "_GfxDrawIndexed": "0x15eaa77",
    "_GfxDrawIndexedInstanced": "0x15eac9c", "_GfxDraw2dLines": "0x15ead87",
    "_GfxAddVertexShader": "0x15eafae",
    "_GfxBuildAndAddVertexShader": "0x15eb352", "_GfxAddPixelShader": "0x15eb425",
    "_GfxBuildAndAddPixelShader": "0x15eb7ae", "_GfxLinkShader": "0x15eb884",
    "_GfxDestroyShader": "0x15ebb1c", "_GfxSetShader": "0x15ebbb0",
    "_GfxUpdateVertexBuffer": "0x15ebd81", "_GfxUpdateVertexBufferMultiple": "0x15ebe5f",
    "_GfxSetVertexBuffers": "0x15ebf41", "_GfxCreateIndexBuffer": "0x15ec154",
    "_GfxDestroyIndexBuffer": "0x15ec1e6", "_GfxUpdateIndexBuffer": "0x15ec23c",
    "_GfxSetIndexBuffer": "0x15ec28e", "_GfxInitializeTexture": "0x15ec43b",
    "_GfxUpdateTexture": "0x15ec66f",
    "_GfxGenerateMipMaps": "0x15ec6fd", "_GfxUpdateTextureRectangle": "0x15ec72f",
    "_GfxClearTexture": "0x15ec836", "_GfxInitializeRenderTargetTexture": "0x15ec8e2",
    "_GfxCreateRenderTargetTexture": "0x15ecb7f", "_GfxSetTextures": "0x15ecbf2",
    "_GfxResolve": "0x15ece13", "_GfxResolveTexture": "0x15ece63",
    "_GfxSetScissorRectangle": "0x15ed0aa", "_GfxWriteScreenshot": "0x15ed1b5",
    "_GfxWriteTextureAsTGA": "0x15ed272", "_GfxGetTextureBuffer": "0x15ed31d",
    "_GfxDestroyBlendState": "0x15ec3dd", "_GfxDestroyDepthStencilState": "0x15ec419",
    "_GfxDestroyRasterizerState": "0x15ec42a",
}

# The corrected original default for a null-colour full-target clear.
CORRECTED_CLEAR_COLOR = [0, 0, 0, 1]
# Retained blue-clear checkpoints keep their own declared contract. The
# exception is bound to the exact witness digests, never to the colour value.
# Historical blue-clear checkpoints that still cold-verify under the current
# contract: dsh-metal-08_85t3f, dsh-metal-cx8lb8rf, dsh-metal-jf2potu8 and
# dsh-metal-ok2jck14. dsh-metal-4rue2oby and dsh-metal-oukpk6dn are retained
# but are not applicable: their pre-corrective prepared-index bindings fail
# independently before the colour check, so their digests are not excepted.
HISTORICAL_CHECKPOINT_WITNESSES = frozenset({
    "ec9e18023a0154be337c0852e7ebfcce332453749db485c03be271949b026dbd",
    "085ae3a174699ecf9e7bc70a89f37e7bc9af3924ea0676b0e0858f9a01fe104b",
    "6c16c3b30440408767248343eaecd29a52304bdcc918e092c065aaf2b2e11411",
    "7b223e2bdb6e841d3485d3d726bf8cab65c0fc61c1cc7f0190760157451e8969",
})


def metal_selection_kind(selection) -> str | None:
    """The one interpretation of a metal-live request selection.

    Only three strict Boolean shapes are admitted. Equality or membership
    tests would also accept integers or explicit nulls through Python truth
    semantics, so every value is checked with ``is True``.
    """
    if not isinstance(selection, dict):
        return None
    keys = set(selection)
    if keys == {"initialization_only"}:
        return "initialization" if selection["initialization_only"] is True else None
    if keys == {"checkpoint"}:
        return "checkpoint" if selection["checkpoint"] is True else None
    if keys == {"checkpoint", "continue"}:
        return ("continuation" if selection["checkpoint"] is True and
                selection["continue"] is True else None)
    return None


def _pos_int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _probe_placement(sample: dict, pid: int | None, placed: bool) -> bool:
    """Return the next placement state or reject the observation."""
    if isinstance(sample, dict) and (pid is None or sample.get("pid") == pid):
        checks = sample.get("checks")
        count, ok = sample.get("window_count"), sample.get("ok")
        if isinstance(checks, dict) and checks.get("foreground") is True and checks.get("display") is True:
            if type(count) is int and count == 0 and ok is False and not placed:
                return False
            if type(count) is int and count == 1 and checks.get("containment") is True and \
                    checks.get("one_window") is True and (ok is True or (ok is False and not placed)):
                return ok
    raise LaunchError("actual game window isolation failed")


def _probe_loop(game, command: list[str], receipt: dict, deadline: float, stopped,
                loaded_paths: list[str], complete, *,
                require_placement_for_lsof: bool = True) -> bool:
    """Shared window-isolation monitoring loop."""
    placed = False
    while not stopped() and game.poll() is None and (remaining := deadline - time.monotonic()) > 10:
        result = process.run(command + ["--pid", str(game.pid)], timeout=min(remaining - 10, 2),
                             handle_sigterm=False)
        sample = json.loads(result.stdout)
        receipt["window_probes"].append(sample)
        # An exited process can lose its window between poll and sampling.
        if placed and isinstance(sample, dict) and sample.get("window_count") == 0 and \
                game.poll() is not None:
            _probe_placement(sample, game.pid, False)
            receipt["window_probes"].pop()
            break
        placed = _probe_placement(sample, game.pid, placed)
        receipt["isolated"] = placed
        if (placed or not require_placement_for_lsof) and not receipt["loaded"] and \
                not stopped() and (remaining := deadline - time.monotonic()) > 10:
            maps = process.run(["/usr/sbin/lsof", "-a", "-p", str(game.pid), "-d", "txt", "-Fn"],
                               timeout=min(remaining - 10, 2), handle_sigterm=False)
            lines = set(maps.stdout.splitlines())
            receipt["loaded"] = all("n" + path in lines for path in loaded_paths)
        if complete(placed):
            return True
        time.sleep(0.25)
    # Never complete after cancellation; allow non-cancelled exits to inspect
    # the final protocol report under the explicit `placed`/`loaded` state.
    return False if stopped() else complete(placed)


def _verify_probe_samples(probes: list, pid: int | None, problems: list[str],
                          *, placed_required: bool) -> bool:
    """Shared window-isolation probe witness check across GL and Metal receipts."""
    if not isinstance(probes, list) or not probes:
        if placed_required:
            problems.append("the launch receipt contains no window isolation probes")
        return False
    placed = False
    try:
        for sample in probes:
            placed = _probe_placement(sample, pid, placed)
    except LaunchError as error:
        problems.append(str(error))
        return False
    if placed_required and not placed:
        problems.append("the final window probe did not establish containment")
        return False
    return True


def verify_launch_receipt(launch: dict, request: dict, request_sha256: str,
                          pid: int | None, problems: list[str], *,
                          require_observed: bool, require_placed: bool,
                          config_sha256: str | None = None) -> None:
    """Shared launch-receipt validation across GL capture and Metal live."""
    if launch.get("request_sha256") != request_sha256:
        problems.append("the launch receipt is not bound to request.json")
    if config_sha256 is not None and launch.get("config_sha256") != config_sha256:
        problems.append("the launch receipt is not bound to metal-live-config.json")
    if pid is not None and launch.get("pid") != pid:
        problems.append("the launch receipt pid disagrees with the observed process")
    if any(launch.get(role) != request.get(role) for role in ("executable", "library")):
        problems.append("the launch receipt executable or library differs from the request")
    if launch.get("loaded") is not True:
        problems.append("required injected libraries were not verified as loaded")
    if require_observed and launch.get("observed") is not True:
        problems.append("the launch receipt did not record a verified observation")
    if launch.get("failure") is not None:
        problems.append(f"launch failure recorded: {launch['failure']}")
    cleanup = launch.get("cleanup") or {}
    if cleanup.get("terminated") is not True or cleanup.get("reaped") is not True:
        problems.append("process termination or reaping was not verified")
    if (launch.get("settings") or {}).get("restored") is not True:
        problems.append("settings restoration was not verified")
    if require_placed and launch.get("isolated") is not True:
        problems.append("window placement/isolation was not established")
    _verify_probe_samples(launch.get("window_probes") or [], pid, problems,
                          placed_required=require_placed)


def _settle(directory: Path, game, settings: Path, before: bytes | None, receipt: dict,
            stopped, failure: str | None, deadline: float, protocol: str,
            *, finalize=None, wait_for_native_exit: bool = False) -> dict:
    """The one cleanup owner: terminate, reap, record exit status, restore
    settings, run protocol evaluator (if supplied) and write launch-receipt.json."""
    cleanup = {"started": game is not None, "terminated": False, "reaped": False}
    try:
        if game:
            rc = game.poll()
            terminated_by_owner = False
            if rc is None and wait_for_native_exit and not stopped():
                try:
                    rc = game.wait(timeout=max(0, min(0.5, deadline - time.monotonic())))
                except subprocess.TimeoutExpired:
                    rc = game.poll()
            if rc is None:
                terminated_by_owner = True
                game.terminate()
                try:
                    rc = game.wait(timeout=max(0, min(TERMINATION_GRACE, deadline - time.monotonic())))
                except subprocess.TimeoutExpired:
                    game.kill()
                    rc = game.wait(timeout=max(0, min(2, deadline - time.monotonic())))
                if rc is None:
                    rc = game.poll()
            cleanup["terminated_by_owner"] = terminated_by_owner
            cleanup["exit_code"] = rc
            cleanup["signal"] = (-rc if isinstance(rc, int) and rc < 0 else None)
            cleanup["terminated"] = game.poll() is not None
            cleanup["reaped"] = cleanup["terminated"]
        else:
            cleanup["terminated"] = True
        if cleanup["terminated"]:
            receipt["settings"] = _restore_settings(settings, before)
    except (OSError, subprocess.TimeoutExpired) as error:
        cleanup["reason"] = str(error)
    receipt.update(cleanup=cleanup,
                   failure=f"{protocol} cancelled" if stopped() else failure)
    if finalize is not None:
        finalize(receipt)
    else:
        receipt["ok"] = bool(receipt.get("observed", False) and cleanup["reaped"] and
                             (receipt["settings"] or {}).get("restored") is True and
                             receipt["failure"] is None)
    with (directory / "launch-receipt.json").open("x", encoding="utf-8") as file:
        json.dump(receipt, file, indent=2, sort_keys=True)
    return receipt


def _run_monitored(prepared: dict, request: dict, directory: Path, *,
                   executable: Path, library: Path, duration: float,
                   lease_fds: tuple[int, ...], display_env: dict, cancelled,
                   protocol: str, env_var: tuple[str, str], receipt_extra: dict,
                   require_placement_for_lsof: bool, complete_fn,
                   on_incomplete=None, finalize=None, native_exit: bool = False) -> dict:
    """Shared direct-launch monitor/cleanup lifecycle for GL capture & Metal live."""
    deadline = time.monotonic() + duration
    executable = executable.resolve()
    library = library.resolve()
    display = request["display"]
    if not lease_fds or not 1 <= duration <= 120 or display_env.get("EU4_DISPLAY_MODE") != "background":
        raise LaunchError(f"{protocol} requires the bounded background display session")
    _verify_identities(request, prepared, executable, library, display, protocol)
    command = _display_command(display)
    env = dict(os.environ, **display_env)
    env.update(request["environment"])
    env["DYLD_INSERT_LIBRARIES"] += ":" + str(library)
    env[env_var[0]] = env_var[1]
    settings = Path(request["settings_path"])
    before = settings.read_bytes() if settings.is_file() else None
    receipt = dict(prepared, window_probes=[], settings=None, isolated=False,
                   loaded=False, **receipt_extra)
    complete = lambda placed: complete_fn(receipt, placed)
    stopping = False

    def cancel(_signum, _frame):
        nonlocal stopping
        stopping = True

    previous = signal.signal(signal.SIGTERM, cancel) if cancelled is None else None
    stopped = cancelled if cancelled is not None else lambda: stopping
    game = None
    failure, done = None, False
    try:
        with (directory / "game.stdout").open("xb") as stdout, \
                (directory / "game.stderr").open("xb") as stderr:
            if stopped() or deadline - time.monotonic() <= 10:
                raise LaunchError(f"{protocol} cancelled or expired before launch")
            game = subprocess.Popen([str(executable)], cwd=executable.parent, env=env,
                                    stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                    pass_fds=lease_fds, start_new_session=True)
        receipt["pid"] = game.pid
        done = _probe_loop(
            game, command, receipt, deadline, stopped,
            [str(library), display["placement_library"], display["isolation_library"]],
            complete, require_placement_for_lsof=require_placement_for_lsof)
        if not done and on_incomplete is not None:
            on_incomplete(receipt, stopped())
    except (OSError, ValueError, TimeoutError, LaunchError) as error:
        failure = str(error)
    finally:
        try:
            _settle(directory, game, settings, before, receipt, stopped, failure,
                    deadline, protocol, finalize=finalize,
                    wait_for_native_exit=native_exit and done and failure is None)
        finally:
            if previous is not None:
                signal.signal(signal.SIGTERM, previous)
    return receipt


def run_capture(request: dict, directory: Path, *, executable: Path, library: Path,
                duration: float, lease_fds: tuple[int, ...], display_env: dict, cancelled=None) -> dict:
    """Run one prepared rendering acquisition inside an operator-held display lease."""
    directory = Path(directory).resolve(strict=True)
    admit_output(directory / "launch-receipt.json")
    blobs = directory / "blobs"
    if {member.name for member in directory.iterdir()} != {"request.json", "blobs"} or \
            blobs.is_symlink() or not blobs.is_dir() or any(blobs.iterdir()):
        raise LaunchError("capture requires a fresh prepared request directory")
    request_bytes = admitted_output_file(directory / "request.json", directory).read_bytes()
    prepared = json.loads(request_bytes)
    observation = directory / "observation.json"

    def complete(receipt: dict, placed: bool) -> bool:
        if not (placed and receipt["loaded"] and observation.is_file()):
            return False
        try:
            native = json.loads(observation.read_bytes())
        except ValueError:
            return False
        identity = native.get("process", {})
        if native.get("pid") == receipt["pid"] and identity.get("library_sha256") == \
                prepared["library"]["sha256"]:
            receipt["observed"] = True
            return True
        return False

    def on_incomplete(_receipt: dict, _is_stopped: bool) -> None:
        raise LaunchError("capture did not finalize with verified isolation and loaded libraries")

    return _run_monitored(
        prepared, request, directory, executable=executable, library=library,
        duration=duration, lease_fds=lease_fds, display_env=display_env,
        cancelled=cancelled, protocol="capture",
        env_var=("EU4_GL_CAPTURE_REQUEST", str(directory / "request.json")),
        receipt_extra={"request_sha256": sha256_bytes(request_bytes), "observed": False},
        require_placement_for_lsof=True, complete_fn=complete, on_incomplete=on_incomplete)


def _metal_live_config(report_path: Path, prepared: dict, directory: Path) -> dict:
    """The EU4_METAL_LIVE_CONFIG request for initialization or one checkpoint."""
    config = {
        "schema": "eu4-metal-live/v1",
        "report_path": str(report_path),
        "executable_sha256": prepared["executable"]["sha256"],
        "library_sha256": prepared["library"]["sha256"],
    }
    selection = prepared.get("selection")
    kind = metal_selection_kind(selection)
    if selection is not None and kind is None:
        raise ValueError("the metal-live request selection is not admitted")
    if kind in ("checkpoint", "continuation"):
        config["checkpoint"] = True
        config["checkpoint_out_dir"] = str(directory)
        if kind == "continuation":
            config["continue_after_clear"] = True
        binding = prepared.get("prepared_programs")
        if isinstance(binding, dict):
            config["prepared_programs_dir"] = binding["directory"]
            config["prepared_association_sha256"] = binding["association_sha256"]
    return config


def metal_report_identity(report, pid: int | None, prepared: dict,
                          config_sha256: str) -> str | None:
    """Why a parsed native report is not the identity-bound report, or None."""
    if not isinstance(report, dict):
        return "the native report is not an object"
    expected = (
        ("schema", "eu4-metal-live-report/v1"),
        ("request_sha256", config_sha256),
        ("executable_sha256", prepared["executable"]["sha256"]),
        ("library_sha256", prepared["library"]["sha256"]),
    )
    for key, value in expected:
        if report.get(key) != value:
            return f"the native report {key} differs"
    if pid is not None and report.get("pid") != pid:
        return "the native report does not name the acquired process"
    return None


def read_metal_report(report_path: Path, pid: int | None, prepared: dict,
                      config_sha256: str) -> dict | None:
    if not report_path.is_file():
        return None
    try:
        native = json.loads(report_path.read_bytes())
    except ValueError:
        return None
    if metal_report_identity(native, pid, prepared, config_sha256) is not None:
        return None
    return native


def _metal_events_ok(report: dict, expect_status: str, boundary: str | None,
                     boundary_rva: str | None, *,
                     continuation_checkpoint: bool = False) -> bool:
    events = report.get("events")
    if not isinstance(events, list) or not events or not all(
            isinstance(e, dict) and isinstance(e.get("kind"), str) for e in events):
        return False
    kinds = [e["kind"] for e in events]
    req = ("shim_installed", "window_created", "handoff_ok", "init_success")
    cursor = -1
    for step in req:
        pos = next((i for i, k in enumerate(kinds) if i > cursor and k == step), None)
        if pos is None:
            return False
        cursor = pos
    tail = events[cursor + 1:]
    tail_kinds = [e["kind"] for e in tail]
    if expect_status == "stopped" and report.get("boundary_kind") == "planned_checkpoint":
        if "shutdown_entered" in tail_kinds or "shutdown_completed" in tail_kinds:
            return False
        committed = next((i for i, e in enumerate(tail)
                          if e.get("kind") == "checkpoint_committed" and
                          e.get("symbol") == "_GfxClear" and e.get("rva") == 0x15ea552), None)
        stopped = next((i for i, e in enumerate(tail)
                        if e.get("kind") == "planned_checkpoint" and
                        e.get("symbol") == "_GfxClear" and e.get("rva") == 0x15ea552), None)
        return committed is not None and stopped is not None and committed < stopped
    if expect_status == "stopped":
        if "shutdown_entered" in tail_kinds or "shutdown_completed" in tail_kinds:
            return False
        try:
            rva_int = int(boundary_rva, 16) if isinstance(boundary_rva, str) else None
        except ValueError:
            rva_int = None
        boundary_pos = next((i for i, e in enumerate(tail)
                             if e["kind"] == "expected_unsupported_engine_boundary" and
                             e.get("symbol") == boundary and
                             isinstance(e.get("rva"), int) and
                             not isinstance(e.get("rva"), bool) and
                             e["rva"] == rva_int), None)
        if boundary_pos is None:
            return False
        if not continuation_checkpoint:
            return True
        committed = next((i for i, e in enumerate(tail)
                          if e.get("kind") == "checkpoint_committed" and
                          e.get("symbol") == "_GfxClear" and
                          e.get("rva") == 0x15ea552), None)
        return committed is not None and committed < boundary_pos
    if expect_status == "shutdown":
        s_in = next((i for i, k in enumerate(tail_kinds) if k == "shutdown_entered"), None)
        s_out = next((i for i, k in enumerate(tail_kinds) if k == "shutdown_completed"), None)
        return s_in is not None and s_out is not None and s_in < s_out
    return "shutdown_entered" not in tail_kinds and "shutdown_completed" not in tail_kinds and \
        "expected_unsupported_engine_boundary" not in tail_kinds


# Independently read pinned GetDefault* descriptors and retained CPU conversions.
# Words are little endian on both supported host architectures.
def _words_hex(*words: int) -> str:
    return struct.pack(f"<{len(words)}I", *words).hex()


_DEFAULT_DESCRIPTORS = [
    _words_hex(0, 1, 0, 0, 1, 0, 0, 15, 6),
    _words_hex(1, 1, 3, 0, 0xffffffff, 0xffffffff, 0, 0, 0, 7),
    _words_hex(2, 2, 0, 0, 0, 0) + "0000",
]
_DEFAULT_SNAPSHOTS = _words_hex(
    0, 1, 0, 0x8006, 1, 0, 0x8006, 0x206, 0x01010101,
    0x101, 0x203, 0, 0xffffffff, 0xffffffff, 0x207, 0x1e00, 0x1e00, 0x1e00,
    0x405, 0x1b02, 0x900, 0x100,
)


def _init_witness_ok(witness) -> bool:
    if not isinstance(witness, dict):
        return False
    identities = (("master_ptr", "master_self_ptr", "global_master_ptr"),
                  ("adapter_ptr", "owner_ptr"),
                  ("layer_device_ptr", "backend_device_ptr", "queue_device_ptr"),
                  ("native_depth_ptr",), ("fallback_ptr",))
    for key, *peers in identities:
        ptr = witness.get(key)
        if not isinstance(ptr, str) or re.fullmatch(r"0x[1-9a-f][0-9a-f]{0,15}", ptr) is None or \
                any(witness.get(peer) != ptr for peer in peers):
            return False
    index = witness.get("fallback_index")
    texture = witness.get("fallback_texture")
    return (type(index) is int and 0 <= index < 0xffffffff and
            texture == [4, 4, 1, 80] and all(type(value) is int for value in texture) and
            witness.get("caps_hex") in ("0020000001010100000000", "0040000001010100000000") and
            witness.get("descriptors_hex") == _DEFAULT_DESCRIPTORS and
            witness.get("snapshots_hex") == _DEFAULT_SNAPSHOTS)


def _checkpoint_evidence(report: dict, directory: Path | None,
                         problems: list[str], *, allow_historical: bool = True) -> bool:
    """Verify the retained integration checkpoint against the native report."""
    if directory is None:
        problems.append("no checkpoint output directory was supplied")
        return False
    image_name = report.get("checkpoint_image")
    witness_name = report.get("checkpoint_witness")
    if not isinstance(image_name, str) or not isinstance(witness_name, str) or \
            not image_name or not witness_name or "/" in image_name or "/" in witness_name:
        problems.append("the native checkpoint image or witness identity is malformed")
        return False
    if report.get("checkpoint_reached") is not True or report.get("terminal_failure") is not False:
        problems.append("the native checkpoint did not complete successfully")
        return False
    try:
        body = admitted_output_file(directory / image_name, directory).read_bytes()
        witness_bytes = admitted_output_file(directory / witness_name, directory).read_bytes()
    except (EvidenceError, OSError):
        problems.append("the retained checkpoint image or witness is unavailable")
        return False
    try:
        witness = json.loads(witness_bytes)
    except ValueError:
        problems.append("the retained checkpoint witness is not JSON")
        return False
    if sha256_bytes(body) != report.get("checkpoint_image_sha256") or \
            sha256_file(directory / witness_name) != report.get("checkpoint_witness_sha256"):
        problems.append("the retained checkpoint digest differs from the native report")
        return False
    pid = _pos_int(report.get("pid"))
    if not isinstance(witness, dict) or witness.get("schema") != "eu4-metal-live-checkpoint/v1" or \
            witness.get("pid") != pid or \
            witness.get("executable_sha256") != report.get("executable_sha256") or \
            witness.get("library_sha256") != report.get("library_sha256") or \
            witness.get("request_sha256") != report.get("request_sha256"):
        problems.append("the checkpoint witness identity is invalid")
        return False
    boundary = witness.get("boundary")
    if not isinstance(boundary, dict) or boundary != {
            "symbol": "_GfxClear", "rva": "0x15ea552", "op_kind": "clear",
            "target_role": "default_backbuffer", "kind": "integration"}:
        problems.append("the checkpoint witness boundary is not the admitted integration clear")
        return False
    target = witness.get("target")
    if not isinstance(target, dict) or target.get("engine_ptr") is not None or \
            target.get("internal_format") != "0x8058" or target.get("samples") != 1 or \
            target.get("depth_bits") != 32 or target.get("stencil_bits") != 8 or \
            any(target.get(key) != "undefined" for key in (
                "prior_color", "prior_depth", "prior_stencil")):
        problems.append("the checkpoint target is not the undefined default back buffer")
        return False
    width, height = target.get("width"), target.get("height")
    image_record = witness.get("image")
    if not isinstance(image_record, dict) or not all(
            type(value) is int and value > 0 for value in (width, height)) or \
            len(body) != width * height * 4 or \
            image_record != {"file": image_name,
                             "sha256": report.get("checkpoint_image_sha256"),
                             "bytes": len(body), "width": width, "height": height,
                             "layout": "BGRA8", "origin": "top_left"}:
        problems.append("the checkpoint image does not match its witness extent")
        return False
    operation = witness.get("operation")
    if not isinstance(operation, dict) or operation.get("mask") != 0x4500 or \
            operation.get("depth") != 1 or operation.get("stencil") != 0 or \
            operation.get("scissor") != [0, 0, width, height]:
        problems.append("the checkpoint operation is not the admitted full clear")
        return False
    historical = (allow_historical and
                  report.get("checkpoint_witness_sha256") in HISTORICAL_CHECKPOINT_WITNESSES)
    color = operation.get("color")
    if historical:
        if color != [0, 0, 1, 0]:
            problems.append("the historical checkpoint operation is not its declared blue clear")
            return False
        expected_pixel = bytes((255, 0, 0, 0))
    else:
        if color != CORRECTED_CLEAR_COLOR:
            problems.append("the checkpoint operation is not the corrected full clear")
            return False
        expected_pixel = bytes((0, 0, 0, 255))
    if body != expected_pixel * (width * height):
        problems.append("the checkpoint image does not match the declared uniform clear colour")
        return False
    counters = witness.get("counters")
    ops = counters.get("ops_executed") if isinstance(counters, dict) else None
    if type(ops) is not int or ops <= 0 or report.get("ops_executed") != ops:
        problems.append("the checkpoint operation count is inconsistent")
        return False
    return True


def evaluate_metal_acceptance(prepared: dict, launch: dict,
                              report: dict | None, *,
                              request_sha256: str | None = None,
                              config_sha256: str | None = None,
                              historical_report: bool = False,
                              checkpoint_dir: Path | None = None) -> tuple[bool, str, list[str]]:
    """The one Metal initialization acceptance predicate shared by live launch
    settlement and cold offline directory verification."""
    problems: list[str] = []
    cleanup = launch.get("cleanup") or {}
    by_owner = cleanup.get("terminated_by_owner") is True
    rc, sig = cleanup.get("exit_code"), cleanup.get("signal")

    if launch.get("failure") == "metal live cancelled":
        return False, "cancelled", ["metal live cancelled"]
    if sig is not None and (not by_owner or sig != signal.SIGTERM):
        return False, "crash", [f"subprocess crashed with signal {sig}"]
    if report is None:
        return False, "missing_report", ["no valid identity-bound native report was observed"]

    status, phase = report.get("status", ""), report.get("phase")
    b_kind, b_disp = report.get("boundary_kind"), report.get("boundary_disposition")
    b_name, b_rva = report.get("boundary"), report.get("boundary_rva")
    flags = {k: report.get(k) is True for k in (
        "executable_identity_verified", "init_attempted", "init_succeeded",
        "handoff_verified", "context_active", "shutdown_entered", "shutdown_completed")}
    if status in ("failed", "installed") or b_kind in ("shim_failed", "patch_failed"):
        return False, b_kind or "failed", [f"shim failed at {b_kind or status}: {b_name}"]
    for kinds, counters in (
        (("prohibited_gl_dependency", "gl_trap"), ("prohibited_gl_count", "gl_trap_count")),
        (("engine_invariant_failure",), ("invariant_failure_count",)),
        (("premature_stop",), ("premature_stop_count",)),
    ):
        if b_kind in kinds or any(type(report.get(key)) is not int or report[key] != 0 for key in counters):
            outcome = kinds[0]
            if outcome == "prohibited_gl_dependency" and not launch.get("isolated") and not flags["init_succeeded"]:
                outcome = "pre_window_diagnostic_stop"
            return False, outcome, [f"{kinds[0]} at {b_name}"]
    natural = not by_owner and sig is None and type(rc) is int and rc == 0
    external = by_owner and type(rc) is int and ((rc, sig) in ((0, None), (-signal.SIGTERM, signal.SIGTERM)))
    if not (external if status == "initialized" else natural or external):
        return False, "unexpected_exit", [f"unexpected or missing process termination status {rc!r}"]

    pid = _pos_int(launch.get("pid"))
    if pid is None or report.get("pid") != pid:
        problems.append("launch receipt and report do not establish a matching positive integer pid")
    verify_launch_receipt(
        launch, prepared,
        request_sha256 if request_sha256 is not None else launch.get("request_sha256", ""),
        pid, problems, require_observed=False, require_placed=True,
        config_sha256=config_sha256 if config_sha256 is not None else launch.get("config_sha256"))
    for key, msg in (("executable_identity_verified", "pinned executable identity verification is false"),
                     ("init_attempted", "initialization attempt was not recorded"),
                     ("init_succeeded", "initialization did not succeed"),
                     ("handoff_verified", "window CAMetalLayer handoff was not verified")):
        if not flags[key]:
            problems.append(msg)
    if not historical_report and not _init_witness_ok(report.get("init_witness")):
        problems.append("native initialization witness is missing or invalid")

    active = flags["context_active"] and not flags["shutdown_entered"] and not flags["shutdown_completed"]
    actual_rva = b_rva.lower() if isinstance(b_rva, str) else None
    selection = prepared.get("selection")
    kind = metal_selection_kind(selection)
    if selection is not None and kind is None:
        return False, "invalid_selection", ["metal-live request selection is not admitted"]

    if kind == "checkpoint":
        if not (status == "stopped" and active and natural and phase == "after_init" and
                b_kind == "planned_checkpoint" and b_disp == b_kind and
                b_name == "_GfxClear" and actual_rva == "0x15ea552"):
            problems.append(
                f"the checkpoint request did not reach and retain the selected checkpoint "
                f"(status={status!r}, boundary={b_name!r})")
            return False, "checkpoint_not_reached", problems
        if not _checkpoint_evidence(report, checkpoint_dir, problems):
            return False, "checkpoint_evidence_failed", problems
        if not _metal_events_ok(report, status, b_name, actual_rva):
            problems.append("native milestone event order does not witness the checkpoint")
        return not problems, f"{'rejected' if problems else 'accepted'}_checkpoint", problems

    if status == "stopped" and active and natural and phase == "after_init" and \
            b_kind == "expected_unsupported_engine_boundary":
        outcome = "continuation"
        expected_rva = ADMITTED_METAL_BOUNDARIES.get(b_name) if isinstance(b_name, str) else None
        if b_disp != b_kind or expected_rva is None or actual_rva != expected_rva:
            problems.append(f"unadmitted continuation boundary {b_name!r} ({b_rva!r}, {b_disp!r})")
    elif status == "shutdown" and natural and flags["shutdown_entered"] and flags["shutdown_completed"] and \
            not flags["context_active"] and b_kind is None and b_name is None:
        outcome = "shutdown"
    elif status == "initialized" and active and external and b_kind is None:
        outcome = "bounded_init"
    else:
        problems.append(f"unadmitted Metal initialization outcome (status={status!r}, boundary_kind={b_kind!r})")
        return False, "init_or_guard_failed", problems

    if kind == "continuation":
        if outcome != "continuation":
            problems.append(
                "the after-clear request did not reach a subsequent admitted guard")
            return False, "continuation_not_reached", problems
        if not _checkpoint_evidence(report, checkpoint_dir, problems, allow_historical=False):
            return False, "checkpoint_evidence_failed", problems
        if not _metal_events_ok(report, status, b_name, actual_rva,
                                continuation_checkpoint=True):
            problems.append(
                "native milestone event order does not witness the clear before the boundary")
    elif not _metal_events_ok(report, status, b_name, actual_rva):
        problems.append(f"native milestone event order does not witness {outcome}")
    return not problems, f"{'rejected' if problems else 'accepted'}_{outcome}", problems


def run_metal_live(prepared: dict, request: dict, directory: Path, *, executable: Path,
                   library: Path, duration: float, lease_fds: tuple[int, ...],
                   display_env: dict, cancelled=None) -> dict:
    """Run one bounded exclusive-Metal live session (`mode == 'metal-live'`),
    retaining request, native config, report, and launch receipt."""
    directory = Path(directory).resolve(strict=True)
    admit_output(directory / "launch-receipt.json")
    existing = {m.name for m in directory.iterdir()}
    if not existing.issubset({"request.json"}):
        raise LaunchError("metal live requires a fresh output directory")
    if not lease_fds or not 1 <= duration <= 120 or display_env.get("EU4_DISPLAY_MODE") != "background":
        raise LaunchError("metal live requires the bounded background display session")
    req_path = directory / "request.json"
    if req_path.is_file():
        request_bytes = admitted_output_file(req_path, directory).read_bytes()
    else:
        request_bytes = (json.dumps(prepared, indent=2, sort_keys=True) + "\n").encode("utf-8")
        with req_path.open("xb") as file:
            file.write(request_bytes)
    req_sha = sha256_bytes(request_bytes)
    report_path = directory / "milestone-report.json"
    config = _metal_live_config(report_path, prepared, directory)
    config_bytes = (json.dumps(config, indent=2, sort_keys=True) + "\n").encode("utf-8")
    config_path = directory / "metal-live-config.json"
    with config_path.open("xb") as file:
        file.write(config_bytes)
    config_sha = sha256_bytes(config_bytes)

    def complete(receipt: dict, _placed: bool) -> bool:
        native = read_metal_report(report_path, receipt.get("pid"), prepared, config_sha)
        return native is not None and (native.get("status") in ("stopped", "shutdown") or
                                       native.get("boundary_kind") in ("shim_failed", "patch_failed"))

    def settle_metal(receipt: dict) -> None:
        native = read_metal_report(report_path, receipt.get("pid"), prepared, config_sha)
        accepted, outcome, problems = evaluate_metal_acceptance(
            prepared, receipt, native, checkpoint_dir=directory)
        receipt.update(ok=accepted,
                       protocol_outcome=outcome, problems=problems)

    return _run_monitored(
        prepared, request, directory, executable=executable, library=library,
        duration=duration, lease_fds=lease_fds, display_env=display_env,
        cancelled=cancelled, protocol="metal live",
        env_var=("EU4_METAL_LIVE_CONFIG", str(config_path)),
        receipt_extra={"request_sha256": req_sha, "config_sha256": config_sha,
                       "protocol_outcome": None, "problems": []},
        require_placement_for_lsof=False, complete_fn=complete, finalize=settle_metal, native_exit=True)


def _launch_evidence(pid_path: Path, observation_path: Path) -> tuple:
    pid = None
    source = None
    if pid_path.is_file():
        try:
            value = int(pid_path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            value = None
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            pid = value
            source = "pid-file"
    observation = None
    if observation_path.is_file():
        try:
            observation = json.loads(observation_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            observation = None
    declared = observation.get("pid") if isinstance(observation, dict) else None
    if not (isinstance(declared, int) and not isinstance(declared, bool)
            and declared > 0):
        declared = None
    status = observation.get("status") if isinstance(observation, dict) else None
    launch_failed = status == "launch-failed"
    conflict = None
    if pid is not None and declared is not None and pid != declared:
        conflict = "the retained pid records disagree"
    if pid is None and declared is not None:
        pid = declared
        source = "observation"
    return pid, source, not launch_failed, launch_failed, observation, conflict


def run(script: Path, request: dict, *, exe: Path, timeout: float,
        out: Path, deadline: float | None = None,
        lease_fds: tuple[int, ...] = ()) -> tuple[dict, dict, Path]:
    """Run one LLDB script under the single deadline and unconditional owner.

    ``deadline`` is an absolute monotonic bound for the whole operation when the
    caller owns the experiment budget; otherwise the historical timeout plus a
    fixed reserve is used.
    """
    destination = admit_output(out)
    destination.mkdir(parents=True, exist_ok=True)
    request = dict(request)
    (destination / "request.json").write_text(
        json.dumps(request, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    observation_path = destination / "observation.json"
    pid_path = destination / "game.pid"
    settings_path = Path(request.get("settings_path") or DEFAULT_SETTINGS).expanduser()
    settings_before = settings_path.read_bytes() if settings_path.is_file() else None
    started = time.monotonic()
    deadline = (time.monotonic() + timeout + 60 if deadline is None
                else float(deadline))
    cleanup_reserve = min(2.0 * TERMINATION_GRACE, 15.0)
    completed = None
    failure = None
    timed_out = False
    interrupted = None
    receipt_error = None
    try:
        with tempfile.TemporaryDirectory(prefix="eu4-original-") as temporary:
            spec_path = Path(temporary) / "spec.json"
            budget = max(1.0, deadline - time.monotonic() - cleanup_reserve)
            spec = dict(request, exe=str(Path(exe).resolve()),
                        out=str(observation_path),
                        deadline_monotonic=time.monotonic() + budget)
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            environment = dict(os.environ, EU4_TRACE_SPEC=str(spec_path),
                               EU4_REPO_ROOT=str(REPO_ROOT))
            command = [str(LLDB), "-b", "-o",
                       f"script exec(compile(open({str(script)!r}).read(), "
                       f"{str(script)!r}, 'exec'))"]
            try:
                completed = process.run(
                    command, timeout=budget,
                    cwd=str(Path(exe).resolve().parent), env=environment,
                    pass_fds=lease_fds)
            except TimeoutError:
                timed_out = True
                failure = "LLDB exceeded the bounded trace budget"
            except OSError as error:
                failure = f"LLDB invocation failed: {error}"
    except BaseException as error:  # cancellation and unexpected interruption
        interrupted = error
    finally:
        stdout, stderr = ((completed.stdout or "", completed.stderr or "")
                          if completed else ("", ""))
        pid, source, possible, launch_failed, observation, conflict = (
            _launch_evidence(pid_path, observation_path))
        owner_exited = isinstance(observation, dict) and (
            observation.get("killed") is True)
        cleanup_error = None
        try:
            cleanup = _stop_game(
                None if conflict is not None else pid,
                owner_exited=owner_exited, deadline=deadline)
        except BaseException as error:
            cleanup_error = str(error)
            cleanup = {"started": pid is not None, "identity_known": False,
                       "identity_mismatch": False, "terminated": False,
                       "reaped": False, "state": None,
                       "reason": f"cleanup raised: {error}"}
        if conflict is not None:
            cleanup.update(identity_known=False, terminated=False,
                           reason=conflict)
        if possible and not launch_failed and pid is None:
            cleanup.update(identity_known=False, terminated=False,
                           reason="a launch was possible but no process "
                                  "identity was captured")
        if cleanup.get("terminated"):
            try:
                settings = _restore_settings(settings_path, settings_before)
            except BaseException as error:
                settings = {"path": str(settings_path), "restored": False,
                            "blocked": f"settings restoration raised: {error}"}
        else:
            settings = {"path": str(settings_path),
                        "existed": settings_before is not None,
                        "restored": False,
                        "blocked": "the acquired process may still be using "
                                   "the settings"}
        lifecycle = {"deadline_s": round(max(0.0, deadline - started), 3),
                     "cleanup_reserve_s": cleanup_reserve,
                     "timed_out": timed_out, "interrupted": interrupted is not None,
                     "launch_possible": possible, "launch_failed": launch_failed,
                     "pid": pid, "pid_source": source,
                     "cleanup_error": cleanup_error,
                     "observation_status": (observation.get("status")
                                            if isinstance(observation, dict) else None),
                     "cleanup": cleanup, "settings": settings}
        try:
            (destination / "lifecycle.json").write_text(
                json.dumps(lifecycle, indent=2, sort_keys=True) + "\n",
                encoding="utf-8")
            (destination / "lldb.log").write_text(
                stdout + "\n" + stderr, encoding="utf-8")
        except OSError as error:
            receipt_error = str(error)
    if interrupted is not None:
        raise interrupted
    if failure is not None:
        raise LaunchError(
            f"{failure}; lifecycle cleanup "
            + ("verified" if cleanup["terminated"] else "UNVERIFIED"))
    if not cleanup["identity_known"]:
        raise LaunchError(cleanup["reason"] or
                          "the original game process identity is unverified")
    if not cleanup["terminated"]:
        raise LaunchError(
            "the original game process could not be verified as terminated")
    if not settings["restored"]:
        raise LaunchError(
            "the original process changed settings that could not be restored")
    if receipt_error is not None:
        raise LaunchError(
            f"lifecycle receipt retention failed: {receipt_error}")
    if not observation_path.is_file():
        raise LaunchError(
            "LLDB produced no observation: " + (stderr or stdout).strip()[-2000:])
    return json.loads(observation_path.read_text(encoding="utf-8")), request, destination
