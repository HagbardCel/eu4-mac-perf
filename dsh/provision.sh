#!/bin/sh
# Provision the dedicated EU4 profile. Never touches the user's normal profile.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
DSH_HOME=${EU4_DSH_HOME:-$HOME/.local/share/eu4-dsh}
PACKAGE=$ROOT/dsh/plugin
export DSH_HOME

# provision NAME TEMPLATE: a dedicated profile with the trusted checkout's plugin.
provision() {
  if [ ! -d "$DSH_HOME/profiles/$1" ]; then
    dsh --profile "$1" --from-default-profile "$2" --dump-config >/dev/null
  fi
  LINK=$DSH_HOME/profiles/$1/node_modules/@eu4/dsh
  if [ -e "$LINK" ] && [ "$(CDPATH= cd -- "$LINK" && pwd -P)" = "$PACKAGE" ]; then
    :
  else
    if [ -e "$LINK" ]; then
      dsh plugin --profile "$1" remove "@eu4/dsh"
    fi
    dsh plugin --profile "$1" add "link:$PACKAGE"
  fi
  [ "$(CDPATH= cd -- "$LINK" && pwd -P)" = "$PACKAGE" ] || {
    echo "provision: @eu4/dsh is not the trusted checkout" >&2
    exit 1
  }
  echo "Provisioned $DSH_HOME/profiles/$1"
}

provision eu4 web
provision eu4-inner headless
