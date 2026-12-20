#!/usr/bin/env bash
# Build dist/media-tagger_<version>_<arch>.deb: a PyInstaller bundle in /opt/media-tagger,
# the /usr/bin/media-tagger command, the menu entry, the icon and AppStream metadata.
#
# Steps: a fresh venv from PyPI wheels in build/deb/venv, the test suite against that
# venv's PySide6, PyInstaller, one offscreen start of the frozen app, then the package's
# dependencies worked out from the bundled libraries with dpkg-shlibdeps.
#
# Usage: packaging/build-deb.sh [PYTHON]   (default: the py311 conda env's Python)
# DEBFULLNAME and DEBEMAIL set the Maintainer field; git's user.name and user.email are
# the default.
set -euo pipefail

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
base_python=${1:-$("$root/scripts/env-python.sh")}
build=$root/build/deb
venv=$build/venv
py=$venv/bin/python
bundle=$build/dist/media-tagger
pkg=$build/root

die() {
    echo "build-deb: $*" >&2
    exit 1
}
step() { echo "==> $*"; }

for tool in dpkg-deb dpkg-shlibdeps ldd timeout; do
    command -v "$tool" >/dev/null || die "$tool is missing (it comes with dpkg-dev or coreutils)"
done

step "Fresh venv in $venv"
rm -rf "$build"
"$base_python" -m venv "$venv"
"$py" -m pip install --quiet --upgrade pip
"$py" -m pip install --quiet "$root[dev,package]"
version=$("$py" -c 'import media_tagger; print(media_tagger.__version__)')
arch=$(dpkg --print-architecture)

step "Tests against PySide6 $("$py" -c 'import PySide6; print(PySide6.__version__)')"
(cd "$root" && "$py" -m pytest -q -p no:cacheprovider)

step "Freezing with PyInstaller"
"$py" -m PyInstaller --noconfirm --log-level WARN \
    --distpath "$build/dist" --workpath "$build/work" "$root/packaging/media-tagger.spec"

step "Starting the frozen app once, offscreen"
smoke=$build/smoke
mkdir -p "$smoke/home" "$smoke/media"
"$py" -c 'import sys; from PySide6.QtGui import QImage; i = QImage(64, 48, QImage.Format.Format_RGB32); i.fill(0x3366aa); sys.exit(not i.save(sys.argv[1]))' \
    "$smoke/media/sample.png"
status=0
env HOME="$smoke/home" XDG_CONFIG_HOME="$smoke/home/.config" \
    XDG_DATA_HOME="$smoke/home/.local/share" XDG_CACHE_HOME="$smoke/home/.cache" \
    QT_QPA_PLATFORM=offscreen timeout 8 "$bundle/media-tagger" "$smoke/media" \
    >"$smoke/log" 2>&1 || status=$?
# The player is made at startup, so a missing multimedia plugin shows up here too.
if [ "$status" -ne 124 ] || grep -qE 'Traceback|No QtMultimedia backends' "$smoke/log"; then
    cat "$smoke/log" >&2
    die "the frozen app failed to start (exit status $status)"
fi
"$bundle/media-tagger" --version

step "Package tree"
install -d "$pkg/DEBIAN" "$pkg/opt" "$pkg/usr/bin" "$pkg/usr/share/applications" \
    "$pkg/usr/share/icons/hicolor/scalable/apps" "$pkg/usr/share/metainfo"
cp -a "$bundle" "$pkg/opt/media-tagger"
ln -s /opt/media-tagger/media-tagger "$pkg/usr/bin/media-tagger"
entry=$pkg/usr/share/applications/media-tagger.desktop
"$py" -c 'import sys; from media_tagger.desktop import desktop_entry; sys.stdout.write(desktop_entry(["media-tagger"]))' \
    >"$entry"
install -m 644 "$root/src/media_tagger/resources/media-tagger.svg" \
    "$pkg/usr/share/icons/hicolor/scalable/apps/"
install -m 644 "$root/packaging/media-tagger.metainfo.xml" "$pkg/usr/share/metainfo/"
if command -v desktop-file-validate >/dev/null; then
    desktop-file-validate "$entry" || die "the menu entry is invalid"
fi
if command -v appstreamcli >/dev/null; then
    # Warnings (no homepage, no reverse-DNS id) are fine for a local package; errors aren't.
    appstreamcli validate --no-net "$pkg/usr/share/metainfo/media-tagger.metainfo.xml" \
        >"$build/appstream.log" 2>&1 || true
    if grep -q '^E:' "$build/appstream.log"; then
        cat "$build/appstream.log" >&2
        die "the AppStream metadata has errors"
    fi
fi
find "$pkg" -type d -exec chmod 755 {} +
chmod -R go-w "$pkg"

step "Dependencies of the bundled libraries"
depends=$("$py" "$root/packaging/deb_depends.py" "$pkg/opt/media-tagger")
name=${DEBFULLNAME:-$(git -C "$root" config user.name || true)}
email=${DEBEMAIL:-$(git -C "$root" config user.email || true)}
maintainer="${name:-Media Tagger} <${email:-media-tagger@localhost}>"
installed_size=$(du -sk --exclude=DEBIAN "$pkg" | cut -f1)
cat >"$pkg/DEBIAN/control" <<CONTROL
Package: media-tagger
Version: $version
Architecture: $arch
Maintainer: $maintainer
Installed-Size: $installed_size
Depends: $depends
Recommends: ffmpeg
Section: graphics
Priority: optional
Description: Tag images and videos at the file level, or just view them
 Media Tagger opens a folder of pictures and videos side by side. Number keys
 put tags on the file on screen, and arrow keys step through a video frame by
 frame. Tags are kept in a small folder beside the media.
CONTROL

mkdir -p "$root/dist"
out=$root/dist/media-tagger_${version}_${arch}.deb
dpkg-deb --root-owner-group --build "$pkg" "$out" >/dev/null
step "Built $out ($(du -h "$out" | cut -f1))"
echo "Install it with: sudo apt install $out"
