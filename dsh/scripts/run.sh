#!/bin/sh
set -eu

INFRA=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd -P)
workspace=
minutes=120
while [ "$#" -gt 0 ]; do
  case "$1" in
    --workspace) workspace=${2:?missing worktree}; shift 2 ;;
    --minutes) minutes=${2:?missing duration}; shift 2 ;;
    -h|--help) echo "Usage: $0 --workspace <linked-worktree> [--minutes 120]"; exit 0 ;;
    *) echo "run: unknown option $1" >&2; exit 2 ;;
  esac
done
[ -n "$workspace" ] || { echo "run: --workspace is required" >&2; exit 2; }
export DSH_HOME=${EU4_DSH_HOME:-$HOME/.local/share/eu4-dsh}
python=${EU4_DSH_PYTHON:-}
if [ -z "$python" ]; then
  python=$(command -v python3.14 || command -v python3)
  [ ! -x "$INFRA/.venv/bin/python3" ] || python=$INFRA/.venv/bin/python3
fi
export EU4_DSH_PYTHON=$(
  cd "$INFRA" && "$python" -m automation.python_runtime resolve --requested "$python" --print-path
)
exec "$EU4_DSH_PYTHON" -I -c '
import sys
sys.path.insert(0, sys.argv.pop(1))
from automation.dsh_profile import main
main(*sys.argv[1:])
' "$INFRA" "$workspace" "$minutes"
