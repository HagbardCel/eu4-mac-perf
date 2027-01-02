#!/bin/sh
# Provision the dedicated inner-loop profile. Never touches the user's normal profile.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
DSH_HOME=${EU4_DSH_HOME:-$HOME/.local/share/eu4-dsh}
PROFILE=eu4-inner
PACKAGE=$ROOT/agent/plugin
LINK=$DSH_HOME/profiles/$PROFILE/node_modules/@eu4/dsh
export DSH_HOME

[ -d "$DSH_HOME/profiles/$PROFILE" ] ||
  dsh --profile "$PROFILE" --from-default-profile headless --dump-config >/dev/null
if [ ! -e "$LINK" ] || [ "$(CDPATH= cd -- "$LINK" && pwd -P)" != "$PACKAGE" ]; then
  [ ! -e "$LINK" ] || dsh plugin --profile "$PROFILE" remove "@eu4/dsh"
  dsh plugin --profile "$PROFILE" add "link:$PACKAGE"
fi
[ "$(CDPATH= cd -- "$LINK" && pwd -P)" = "$PACKAGE" ] || {
  echo "provision: @eu4/dsh is not the trusted checkout" >&2
  exit 1
}
echo "Provisioned $DSH_HOME/profiles/$PROFILE"
