#!/bin/sh
# Boot the eu4-web profile, optionally with a campaign or an offline experiment
# workspace already selected.
#
#   ./dsh/scripts/run.sh                       # plain profile, free port
#   ./dsh/scripts/run.sh --campaign <sidecar>  # prepare the campaign, then boot
#   ./dsh/scripts/run.sh --workspace <dir>     # root new sessions in <dir>
#
# With --campaign the sidecar is resolved and prepared *before* DSH starts, and
# the campaign is handed to the plugin through the environment the tracked profile
# already reads (EU4_DSH_SIDECAR / EU4_DSH_REQUIRE_REVIEW), so the running process
# knows which campaign it serves without a second plugin row. The session workspace is still
# chosen in the UI -- DSH does not take it from the process cwd -- so the script
# registers the candidate and makes it the default before booting.
#
# With --workspace an ordinary (non-campaign) session is rooted in an existing
# Git worktree. The directory is canonicalized, registered in DSH's own
# workspace registry and made the default for newly created sessions. When
# EU4_DSH_SKILL_ROOT is not already set it is derived from that worktree, so the
# agent sees this checkout's reconstruction skill rather than another checkout's.
#
# For a one-turn autonomous campaign use run-campaign.sh instead.
set -eu

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
INFRA=$(CDPATH= cd -- "$HERE/../.." && pwd)

# The tools plugin's Python core must run from this trusted infrastructure
# checkout, not from the launcher's shell cwd and not from the editable
# --workspace worktree. Keep this separate from EU4_DSH_WORKSPACE: the bridge
# interprets that variable as an assertion about the campaign candidate.
: "${EU4_DSH_INFRA_ROOT:=$INFRA}"
export EU4_DSH_INFRA_ROOT

# The dedicated home is deliberate. An inherited DSH_HOME (the interactive
# session's ~/.dsh) must never be reused: this profile owns its own sessions,
# plugins and settings, and must not touch the user's normal installation.
: "${EU4_DSH_HOME:=$HOME/.local/share/eu4-dsh}"
DSH_HOME=$EU4_DSH_HOME
export DSH_HOME

CAMPAIGN=''
WORKSPACE=''
CAMPAIGN_STATE=''
MINUTES=''
while [ $# -gt 0 ]; do
  case "$1" in
    --campaign)
      CAMPAIGN=${2:?--campaign needs a sidecar path}
      shift 2
      ;;
    --campaign=)
      echo "run: --campaign needs a sidecar path" >&2
      exit 2
      ;;
    --campaign=*)
      CAMPAIGN=${1#--campaign=}
      shift
      ;;
    --workspace)
      WORKSPACE=${2:?--workspace needs a directory}
      shift 2
      ;;
    --workspace=)
      echo "run: --workspace needs a directory" >&2
      exit 2
      ;;
    --workspace=*)
      WORKSPACE=${1#--workspace=}
      shift
      ;;
    --campaign-state)
      CAMPAIGN_STATE=${2:?--campaign-state needs a path}
      shift 2
      ;;
    --campaign-state=)
      echo "run: --campaign-state needs a path" >&2
      exit 2
      ;;
    --campaign-state=*)
      CAMPAIGN_STATE=${1#--campaign-state=}
      shift
      ;;
    --minutes)
      MINUTES=${2:?--minutes needs a duration}
      shift 2
      ;;
    --campaign-mode)
      CAMPAIGN_MODE=${2:?--campaign-mode needs a value}
      shift 2
      ;;
    --campaign-mode=*)
      CAMPAIGN_MODE=${1#--campaign-mode=}
      shift
      ;;
    *)
      break
      ;;
  esac
done

if [ -n "$CAMPAIGN" ] && [ -n "$WORKSPACE" ]; then
  echo "run: use --campaign or --workspace, not both" >&2
  exit 2
fi
if [ -n "$MINUTES" ] && { [ -z "$WORKSPACE" ] || [ -z "$CAMPAIGN_STATE" ]; }; then
  echo "run: --minutes requires a bounded --workspace session with --campaign-state" >&2
  exit 2
fi
# A campaign carries an operator deadline and a safety mode. Without a state
# file neither exists, so the launch is refused instead of running ungoverned.
if [ -n "$CAMPAIGN" ] && [ -z "$CAMPAIGN_STATE" ]; then
  echo "run: --campaign requires --campaign-state <path>; the campaign deadline and safety mode live in that state" >&2
  exit 2
fi


if [ -n "$WORKSPACE" ]; then
  [ -d "$WORKSPACE" ] || {
    echo "run: --workspace is not a directory: $WORKSPACE" >&2
    exit 1
  }
  WORKSPACE=$(CDPATH= cd -- "$WORKSPACE" && pwd -P)
  TOP=$(git -C "$WORKSPACE" rev-parse --show-toplevel 2>/dev/null) || {
    echo "run: --workspace is not a Git checkout/worktree: $WORKSPACE" >&2
    exit 1
  }
  TOP=$(CDPATH= cd -- "$TOP" && pwd -P)
  [ "$TOP" = "$WORKSPACE" ] || {
    echo "run: --workspace must be the top level of the Git worktree: $WORKSPACE" >&2
    echo "run: the worktree root is $TOP" >&2
    exit 1
  }
  [ -d "$DSH_HOME/profiles/eu4-web" ] || {
    echo "run: eu4-web profile missing: run dsh/scripts/provision.sh --init" >&2
    exit 1
  }
fi

# One interpreter, resolved once, absolute, with NumPy. The tools plugin and
# this launcher must never disagree: an explicitly configured EU4_DSH_PYTHON is
# authoritative and is not replaced when it is unusable. Without one, prefer the
# checkout venv and otherwise resolve python3.14/python3 through the same
# dependency probe preflight uses. A relative or bare name is resolved to its
# absolute PATH target now, so the profile receives a stable path.
PYTHON_REQUEST=${EU4_DSH_PYTHON:-}
if [ -z "$PYTHON_REQUEST" ]; then
  if [ -x "$INFRA/.venv/bin/python3" ]; then
    PYTHON_REQUEST=$INFRA/.venv/bin/python3
  elif command -v python3.14 >/dev/null 2>&1; then
    PYTHON_REQUEST=$(command -v python3.14)
  else
    PYTHON_REQUEST=$(command -v python3 || true)
  fi
fi
[ -n "$PYTHON_REQUEST" ] || {
  echo "$(basename "$0"): no Python 3 interpreter is available on PATH" >&2
  exit 1
}
EU4_DSH_PYTHON=$(
  cd "$INFRA" && "$PYTHON_REQUEST" -m automation.python_runtime \
    resolve --requested "$PYTHON_REQUEST" --print-path
) || {
  echo "run: no Python 3 interpreter with NumPy is available" >&2
  echo "run: install NumPy, or set EU4_DSH_PYTHON to an absolute interpreter that has it" >&2
  (
    cd "$INFRA" && "$PYTHON_REQUEST" -m automation.python_runtime \
      resolve --requested "$PYTHON_REQUEST" --json >&2
  ) || true
  exit 1
}
export EU4_DSH_PYTHON

# Optional campaign safety policy enforced by the action sites independently of
# the model.  There is no replay or validation quota: the mode decides whether a
# live EU4 launch is compatible with the active campaign.
: "${CAMPAIGN_MODE:=autonomous_reconstruction}"
if [ -n "$CAMPAIGN_STATE" ] && [ -z "$WORKSPACE" ]; then
  EU4_CAMPAIGN_STATE=$(CDPATH= cd -- "$(dirname -- "$CAMPAIGN_STATE")" 2>/dev/null && pwd)/$(basename -- "$CAMPAIGN_STATE") || EU4_CAMPAIGN_STATE=$CAMPAIGN_STATE
  export EU4_CAMPAIGN_STATE
  # The operator's unattended allowance is declared once in the sidecar; the
  # guard enforces it at every expensive action.  It starts at this launch.
  CAMPAIGN_DEADLINE=''
  if [ -n "$CAMPAIGN" ] && [ -f "$CAMPAIGN" ]; then
    CAMPAIGN_DEADLINE=$("$EU4_DSH_PYTHON" -c 'import json,sys
try:
    data = json.load(open(sys.argv[1]))
except Exception:
    raise SystemExit(0)
limits = data.get("limits") or {}
value = limits.get("deadline_seconds", limits.get("wall_clock_seconds"))
print("" if value is None else value)' "$CAMPAIGN" 2>/dev/null || true)
  fi
  # ``ensure`` validates the mode of an existing state as well as creating a
  # new one, so a controlled-capture state cannot be reused as autonomous.
  if [ -n "$CAMPAIGN_DEADLINE" ]; then
    ( cd "$INFRA" && "$EU4_DSH_PYTHON" -m automation.campaign_guard ensure \
        --state "$EU4_CAMPAIGN_STATE" --mode "$CAMPAIGN_MODE" \
        --deadline-seconds "$CAMPAIGN_DEADLINE" ) >&2 || {
      echo "run: campaign state refused (mode/deadline/marker)" >&2
      exit 1
    }
  else
    ( cd "$INFRA" && "$EU4_DSH_PYTHON" -m automation.campaign_guard ensure \
        --state "$EU4_CAMPAIGN_STATE" --mode "$CAMPAIGN_MODE" ) >&2 || {
      echo "run: campaign state refused (mode/marker)" >&2
      exit 1
    }
  fi
  echo "run: campaign state=$EU4_CAMPAIGN_STATE mode=$CAMPAIGN_MODE deadline=${CAMPAIGN_DEADLINE:-none}" >&2
  echo "run: deactivate with \`python3 -m automation.campaign_guard deactivate --state \$EU4_CAMPAIGN_STATE\` when the campaign ends" >&2
fi
echo "run: Python interpreter: $EU4_DSH_PYTHON" >&2

if [ -n "$WORKSPACE" ]; then
  : "${EU4_DSH_SKILL_ROOT:=$WORKSPACE/.opencode/skills}"
fi
export EU4_DSH_SKILL_ROOT=${EU4_DSH_SKILL_ROOT:-$INFRA/.opencode/skills}
if [ -n "$WORKSPACE" ]; then
  EXPECTED_SKILL_ROOT=$(CDPATH= cd -- "$WORKSPACE/.opencode/skills" 2>/dev/null && pwd -P) || {
    echo "run: reconstruction skill directory missing under $WORKSPACE/.opencode/skills" >&2
    exit 1
  }
  ACTUAL_SKILL_ROOT=$(CDPATH= cd -- "$EU4_DSH_SKILL_ROOT" 2>/dev/null && pwd -P) || {
    echo "run: reconstruction skill root does not exist: $EU4_DSH_SKILL_ROOT" >&2
    exit 1
  }
  [ "$ACTUAL_SKILL_ROOT" = "$EXPECTED_SKILL_ROOT" ] || {
    echo "run: EU4_DSH_SKILL_ROOT does not belong to the requested worktree" >&2
    echo "run: expected $EXPECTED_SKILL_ROOT" >&2
    echo "run: found    $ACTUAL_SKILL_ROOT" >&2
    exit 1
  }
  [ -f "$EU4_DSH_SKILL_ROOT/opengl-metal-reconstruction/SKILL.md" ] || {
    echo "run: reconstruction skill missing under $EU4_DSH_SKILL_ROOT" >&2
    exit 1
  }
fi

# Register one directory in DSH's durable workspace registry and make it the
# default for new sessions. This is the same record format the Web UI writes.
# strict=1 (--workspace) creates a missing registry and fails if the result
# cannot be read back; strict=0 preserves the campaign path's historical
# best-effort behavior.
register_workspace() {
  python3 - "$DSH_HOME/storages/workspace.json" "$1" "$2" <<'PYREG'
import datetime, json, os, sys, uuid

reg_path, directory, strict = sys.argv[1], os.path.realpath(sys.argv[2]), sys.argv[3] == "1"


def fail(message):
    print(message, file=sys.stderr)
    raise SystemExit(1)


try:
    with open(reg_path, encoding="utf-8") as handle:
        reg = json.load(handle)
except FileNotFoundError:
    if not strict:
        raise SystemExit(0)  # DSH creates its own registry; do not invent one
    os.makedirs(os.path.dirname(reg_path), mode=0o700, exist_ok=True)
    reg = {
        "unit": {"name": "workspace", "version": 2},
        "global": {"initialized": True, "workspaceIds": []},
        "tables": {"workspaces": {}},
    }
except (OSError, ValueError) as error:
    if strict:
        fail(f"run: cannot read workspace registry {reg_path}: {error}")
    raise SystemExit(0)

try:
    workspaces = reg.setdefault("tables", {}).setdefault("workspaces", {})
    wide = reg.setdefault("global", {})
    ids = wide.setdefault("workspaceIds", [])
    found = next(
        (
            wid
            for wid, ws in workspaces.items()
            if os.path.realpath(str(ws.get("path", ""))) == directory
        ),
        None,
    )
    if found is None:
        found = str(uuid.uuid4())
        now = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
        workspaces[found] = {
            "path": directory,
            "title": os.path.basename(directory.rstrip("/")) or directory,
            "sessionIds": [],
            "createdAt": now,
            "updatedAt": now,
        }
        ids.append(found)
    # Always point the default at the requested directory, even when it was
    # registered before: an older default would otherwise keep winning.
    wide["initialized"] = True
    wide["defaultWorkspaceId"] = found

    temporary = reg_path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(reg, handle, indent=2)
        handle.write("\n")
    os.replace(temporary, reg_path)

    with open(reg_path, encoding="utf-8") as handle:
        check = json.load(handle)
    default_id = check["global"]["defaultWorkspaceId"]
    entry = check["tables"]["workspaces"][default_id]
    if os.path.realpath(entry["path"]) != directory or default_id not in check["global"]["workspaceIds"]:
        fail(f"run: workspace registration could not be verified for {directory}")
except (OSError, KeyError, ValueError) as error:
    if strict:
        fail(f"run: workspace registration failed for {directory}: {error}")
    raise

print(f"run: default DSH workspace is {directory}", file=sys.stderr)
PYREG
}

# Never collide with a DSH that is already running: the composed web default is
# 127.0.0.1:3080, where the operator's ordinary GUI usually listens. The flag is
# appended rather than prepended, because a launcher option such as --dump-config
# is only recognised before the first app argument.
seen_port=0
launcher_only=0
for argument in "$@"; do
  case "$argument" in
    --port|--port=*) seen_port=1 ;;
    --dump-config|--dump-config-schema|--dump-default-config) launcher_only=1 ;;
  esac
done
PORT_ARGS=''
if [ "$seen_port" -eq 0 ] && [ "$launcher_only" -eq 0 ]; then
  PORT_ARGS="--port ${EU4_DSH_PORT:-0}"
fi

if [ -n "$WORKSPACE" ]; then
  OFFLINE_PATCH=$INFRA/dsh/profile/offline-reconstruction.patch.yml
  [ -f "$OFFLINE_PATCH" ] || {
    echo "run: offline reconstruction overlay missing at $OFFLINE_PATCH" >&2
    exit 1
  }
  register_workspace "$WORKSPACE" 1
  cat >&2 <<INFO

Offline reconstruction workspace: $WORKSPACE
  skill root : $EU4_DSH_SKILL_ROOT
  overlay    : $OFFLINE_PATCH
Create a NEW session (do not continue the previous one); its cwd will be:
  $WORKSPACE
The workspace registry's default is already set to that directory.
INFO
  # The workspace mode always carries the offline overlay; an extra --patch is
  # applied after it, so an operator overlay can still override individual rows.
  # shellcheck disable=SC2086  # PORT_ARGS is a deliberate two-word flag pair
  if [ -n "$CAMPAIGN_STATE" ] && [ "$launcher_only" -eq 0 ]; then
    for argument in "$@"; do
      case "$argument" in
        --patch|--patch=*|--profile|--profile=*|--from-default-profile|--from-default-profile=*)
          echo "run: bounded native sessions use the provisioned Web profile and its offline overlay" >&2
          exit 2
          ;;
      esac
    done
    exec "$EU4_DSH_PYTHON" -I -c '
import sys
from pathlib import Path
sys.path.insert(0, sys.argv.pop(1))
from automation.dsh_profile import exec_native
exec_native(Path(sys.argv[1]), Path(sys.argv[2]), float(sys.argv[3]), sys.argv[4:])
' "$INFRA" "$WORKSPACE" "$CAMPAIGN_STATE" "${MINUTES:-120}" dsh \
      --profile eu4-web --patch "$OFFLINE_PATCH" "$@" $PORT_ARGS
  fi
  exec dsh --profile eu4-web --patch "$OFFLINE_PATCH" "$@" $PORT_ARGS
fi

if [ -z "$CAMPAIGN" ]; then
  # shellcheck disable=SC2086  # PORT_ARGS is a deliberate two-word flag pair
  exec dsh --profile eu4-web "$@" $PORT_ARGS
fi

export EU4_DSH_SIDECAR=$(CDPATH= cd -- "$(dirname -- "$CAMPAIGN")" && pwd)/$(basename -- "$CAMPAIGN")
PLUGIN=$INFRA/dsh/eu4-goal-plugin/lib/index.js
[ -f "$PLUGIN" ] || { echo "run: plugin missing at $PLUGIN" >&2; exit 1; }

# Prepare runs from the trusted checkout, not the launcher's cwd and not the
# editable candidate workspace.
PREPARE=$(cd "$INFRA" && "$EU4_DSH_PYTHON" -m automation.dsh_bridge prepare --create-anchor --sidecar "$EU4_DSH_SIDECAR" 2>&1) || {
  echo "run: prepare failed: $PREPARE" >&2
  exit 1
}
WORKSPACE=$(printf '%s' "$PREPARE" | "$EU4_DSH_PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["workspace"])')
OBJECTIVE=$(printf '%s' "$PREPARE" | "$EU4_DSH_PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["objective"])')
GOAL_TEXT=$(printf '%s' "$PREPARE" | "$EU4_DSH_PYTHON" -c 'import json,sys; d=json.load(sys.stdin); print(d.get("goal_text") or d.get("objective") or "")')
RUN_ROOT=$(printf '%s' "$PREPARE" | "$EU4_DSH_PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["run_root"])')
REQUIRE_REVIEW=$(printf '%s' "$PREPARE" | "$EU4_DSH_PYTHON" -c 'import json,sys; print(str(bool(json.load(sys.stdin)["require_independent_review"])).lower())')
export EU4_DSH_REQUIRE_REVIEW=$REQUIRE_REVIEW

# The session workspace is the candidate itself, not the checkout. DSH confines
# writes to the session workspace, so a session rooted at the checkout would let
# the agent edit the trusted checker, the shared acceptance code and the sidecars.
# Rooting it at the candidate keeps every trusted path outside the sandbox.
SESSION_DIR=$WORKSPACE

# A DSH Web session takes its working directory from the workspace registry, not
# from the process cwd. Registering the candidate and making it the default means
# a new session lands on it without the operator picking anything; it is what the
# UI's "open folder" does.
register_workspace "$SESSION_DIR" 0

cat >&2 <<INFO

Campaign prepared: $EU4_DSH_SIDECAR
  candidate workspace : $WORKSPACE
  qualification state : $RUN_ROOT
Create the session with this workspace:
  $SESSION_DIR
Then send this as one message (the /goal command):
--------------------------------------------------------------------
$GOAL_TEXT
--------------------------------------------------------------------

INFO

# shellcheck disable=SC2086  # PORT_ARGS is a deliberate two-word flag pair
# shellcheck disable=SC2086
dsh --profile eu4-web "$@" $PORT_ARGS
