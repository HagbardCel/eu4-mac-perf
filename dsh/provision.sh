#!/bin/sh
# Provision the dedicated EU4 profile. Never touches the user's normal profile.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
DSH_HOME=${EU4_DSH_HOME:-${DSH_HOME:-$HOME/.local/share/eu4-dsh}}
PROFILE=eu4
export DSH_HOME

if [ ! -d "$DSH_HOME/profiles/$PROFILE" ]; then
  dsh --profile "$PROFILE" --from-default-profile web --dump-config >/dev/null
fi
install -m 0644 "$ROOT/dsh/profile/cordis.patch.yml" \
  "$DSH_HOME/profiles/$PROFILE/cordis.patch.yml"

LINK=$DSH_HOME/profiles/$PROFILE/node_modules/@eu4/dsh
PACKAGE=$ROOT/dsh/plugin
if [ -e "$LINK" ] && [ "$(CDPATH= cd -- "$LINK" && pwd -P)" = "$PACKAGE" ]; then
  :
else
  if [ -e "$LINK" ]; then
    dsh plugin --profile "$PROFILE" remove "@eu4/dsh"
  fi
  dsh plugin --profile "$PROFILE" add "link:$PACKAGE"
fi
[ "$(CDPATH= cd -- "$LINK" && pwd -P)" = "$PACKAGE" ] || {
  echo "provision: @eu4/dsh is not the trusted checkout" >&2
  exit 1
}
echo "Provisioned $DSH_HOME/profiles/$PROFILE"
