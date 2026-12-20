#!/bin/sh
# Add Media Tagger and its icon to your app menu, starting this checkout through
# bin/media-tagger (made first when it's missing); --remove takes them out again.
# A running Media Tagger does the same from Help > Add Media Tagger to the app menu.
#
# Usage: scripts/install-desktop.sh [--remove]
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
case "${1:-}" in
"") flag=--install-desktop ;;
--remove) flag=--uninstall-desktop ;;
*)
    echo "usage: $0 [--remove]" >&2
    exit 2
    ;;
esac
[ -x "$root/bin/media-tagger" ] || "$root/scripts/make-bin.sh"
exec "$root/bin/media-tagger" "$flag"
