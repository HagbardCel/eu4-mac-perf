#!/bin/sh
set -eu

[ "$#" -eq 0 ] || { echo "Usage: $0" >&2; exit 2; }
INFRA=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd -P)
export DSH_HOME=${EU4_DSH_HOME:-$HOME/.local/share/eu4-dsh}
profile=$DSH_HOME/profiles/eu4-web
if [ ! -d "$profile" ]; then
  dsh --profile eu4-web --from-default-profile web --dump-config >/dev/null
fi
install -m 0644 "$INFRA/dsh/profile/eu4-web/cordis.patch.yml" "$profile/cordis.patch.yml"
for plugin in goal tools; do
  package=$INFRA/dsh/eu4-$plugin-plugin
  link=$profile/node_modules/@eu4/dsh-$plugin
  if [ -e "$link" ] && [ "$(cd "$link" && pwd -P)" = "$package" ]; then
    continue
  fi
  if [ -e "$link" ]; then
    dsh plugin --profile eu4-web remove "@eu4/dsh-$plugin"
  fi
  dsh plugin --profile eu4-web add "link:$package"
  [ "$(cd "$link" && pwd -P)" = "$package" ]
done
echo "Provisioned $profile"
