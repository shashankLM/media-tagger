#!/bin/sh
# Install Media Tagger for the user who runs this, without sudo, set up to update itself:
#
#   ~/.local/share/media-tagger/source   the files of a release, as GitHub archives it: the
#                                        files installed, and this script for --uninstall
#   ~/.local/share/media-tagger/venv     a Python environment with Media Tagger installed
#   ~/.local/bin/media-tagger            the command
#   the app menu entry and icon
#
# On Debian and Ubuntu without libxcb-cursor0, which Qt needs in X11 sessions, the venv's Qt
# gets that library from apt, without sudo (update.add_xcb_cursor).
#
# Run it again to update or repair the install; Help > Update Media Tagger… and
# `media-tagger --update` update it too. --uninstall takes it all away; settings and tags stay.
#
# It runs from a clone (scripts/install.sh) or on its own:
#   curl -fsSL https://github.com/shashankLM/media-tagger/releases/latest/download/install.sh | sh
#   wget -qO- https://github.com/shashankLM/media-tagger/releases/latest/download/install.sh | sh
# and installs the newest release of MEDIA_TAGGER_REPO, a repository on GitHub: by default the
# remote of the clone it runs from, else the GitHub repository. MEDIA_TAGGER_VERSION=0.2.0
# installs that release instead, older or not. It downloads with curl or wget.
#
# uv makes the venv, on a Python of its own: the uv on PATH, in ~/.local/bin or ~/.cargo/bin, or
# one it downloads from astral.sh into ~/.local/bin. python3 makes it only when uv can't be had,
# and MEDIA_TAGGER_PYTHON names a Python to make it with instead.
#
# --local installs the clone it runs from instead, as a local build: its working tree with the
# changes not yet committed, or with --local=REV a commit of it. The newest release can replace
# a local build, as an update.
#
# It asks before changing anything, on the terminal even when it comes through a pipe. With no
# terminal it takes each question's default; --yes answers yes to all of them.
#
# Usage: install.sh [--yes] [--local[=REV]] [--uninstall]
set -eu

DEFAULT_REPO=https://github.com/shashankLM/media-tagger.git

case ${XDG_DATA_HOME:-} in
/*) data_home=$XDG_DATA_HOME ;;
*) data_home=$HOME/.local/share ;;
esac
# These paths must stay in step with update.install_source() and update.RECORD_NAME.
app_dir=$data_home/media-tagger
source_dir=$app_dir/source
venv=$app_dir/venv
record=$venv/media-tagger-install.json
bin_dir=$HOME/.local/bin
link=$bin_dir/media-tagger
program=$venv/bin/media-tagger
entry=$data_home/applications/media-tagger.desktop
icon=$data_home/icons/hicolor/scalable/apps/media-tagger.svg

say() { printf '%s\n' "$*"; }

die() {
    printf 'install.sh: %s\n' "$*" >&2
    exit 1
}

usage() {
    say "usage: install.sh [--yes] [--local[=REV]] [--uninstall]"
    say "Installs Media Tagger for you, without sudo, in $app_dir."
    say "  --yes        answer yes to every question"
    say "  --local      install the clone this runs from, with changes not yet committed"
    say "  --local=REV  install a commit of that clone, such as HEAD"
    say "  --uninstall  remove it; settings and tags stay"
}

main() {
    action=install_app
    assume_yes=0
    local=0
    rev=""
    for argument in "$@"; do
        case $argument in
        --uninstall) action=uninstall_app ;;
        -y | --yes) assume_yes=1 ;;
        --local) local=1 ;;
        --local=?*)
            local=1
            rev=${argument#--local=}
            ;;
        -h | --help)
            usage
            return
            ;;
        *)
            usage >&2
            exit 2
            ;;
        esac
    done
    "$action"
}

# Asks $1 on the terminal and succeeds on yes. $2 (y or n) is the answer to an empty reply,
# and when there is no terminal to ask on.
ask() {
    [ "$assume_yes" = 0 ] || return 0
    { true </dev/tty; } 2>/dev/null || {
        [ "$2" = y ]
        return
    }
    case $2 in
    y) choices="[Y/n]" ;;
    *) choices="[y/N]" ;;
    esac
    printf '%s %s ' "$1" "$choices" >/dev/tty
    read -r answer </dev/tty || answer=""
    case $answer in
    [yY]*) return 0 ;;
    [nN]*) return 1 ;;
    *) [ "$2" = y ] ;;
    esac
}

nothing_changed() {
    say "Nothing was changed."
    exit 0
}

install_app() {
    [ "$(id -u)" != 0 ] || die "run this as yourself, not as root: it installs for whoever runs it"
    if [ "$local" = 1 ]; then
        clone=$(here_clone) ||
            die "--local installs the clone this script is in, and it doesn't run from one"
        command -v git >/dev/null 2>&1 || die "--local packs the clone with git, which is missing"
    elif ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
        die "Media Tagger downloads with curl or wget, and neither is installed. Install one \
of them, then run this again."
    fi
    given=${MEDIA_TAGGER_REPO:-$(here_remote || recorded repo || say "$DEFAULT_REPO")}
    repo=$(web_address "$given") || die "Media Tagger downloads from GitHub, and $given isn't a \
web address. Set MEDIA_TAGGER_REPO to the repository's address on GitHub."
    web=${repo%.git}
    version=""
    wanted="the newest Media Tagger"
    origin="It comes from $web, and updates itself from the releases there."
    if [ "$local" = 1 ]; then
        wanted="a local build of $clone"
        if [ -n "$rev" ]; then
            origin="It is built from $rev, and the releases at $web can replace it."
        else
            origin="It is built from the files as they are, changes not yet committed included, \
and the releases at $web can replace it."
        fi
    elif [ -n "${MEDIA_TAGGER_VERSION:-}" ]; then
        version=$(release_version "$MEDIA_TAGGER_VERSION") ||
            die "MEDIA_TAGGER_VERSION=$MEDIA_TAGGER_VERSION isn't a version, such as 0.2.0"
        wanted="Media Tagger $version"
    fi
    if installed=$(installed_version); then
        ask "Media Tagger $installed is installed. Install $wanted in its place?" y ||
            nothing_changed
    else
        say "This installs $wanted for $(id -un), without sudo:"
        say "  the app and a Python environment for it, in $app_dir"
        if wants_uv; then
            say "  uv, from astral.sh, for the Python it runs on, in $bin_dir"
        fi
        say "  the media-tagger command, in $bin_dir"
        say "  an entry in the app menu, with its icon"
        say "$origin"
        ask "Install Media Tagger?" y || nothing_changed
    fi
    if [ "$local" = 1 ]; then
        pack_local
        set -- --local "$commit"
    else
        if [ -z "$version" ]; then
            version=$(newest_version) || die "couldn't find the newest release at $web/releases"
        fi
        fetch_release
        set -- --version "$version"
    fi
    make_venv
    install_files "$@"
    link_command
    "$program" --install-desktop
    report
}

# The clone this script runs from, if it runs from one. The install's own copy of a release
# isn't a clone, though git would answer for a repository around it, such as a home kept in git.
here_clone() {
    case $0 in
    *install.sh) ;;
    *) return 1 ;;
    esac
    here=$(CDPATH='' cd -- "$(dirname -- "$0")/.." 2>/dev/null && pwd -P) || return 1
    [ -f "$here/src/media_tagger/__init__.py" ] && [ -e "$here/.git" ] || return 1
    say "$here"
}

# The repository the clone this script runs from came from, if it runs from one and that is
# on the web.
here_remote() {
    here=$(here_clone) || return 1
    remote=$(git -C "$here" remote get-url origin 2>/dev/null) || return 1
    web_address "$remote"
}

# The repository $1 names, as a web address without credentials, if it has one: a clone made
# over SSH names GitHub in a form downloads can't use, and a token mustn't reach the record.
web_address() {
    case $1 in
    git@github.com:*) address=https://github.com/${1#git@github.com:} ;;
    ssh://git@github.com/*) address=https://github.com/${1#ssh://git@github.com/} ;;
    http://* | https://*) address=$1 ;;
    *) return 1 ;;
    esac
    rest=${address#*://}
    case ${rest%%/*} in
    *@*) address=${address%%://*}://${rest#*@} ;;
    esac
    say "$address"
}

# Prints the value of $1 in the install's record, if the install has one.
recorded() {
    "$venv/bin/python" -I -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' \
        "$record" "$1" 2>/dev/null
}

# Prints the version installed, as the record has it.
installed_version() {
    number=$(recorded version) || return 1
    if [ "$(recorded local)" = True ]; then
        say "$number (local build)"
    else
        say "$number"
    fi
}

# Prints the version $1 names, as a version (0.2.0) or a release's tag (v0.2.0), if it is one.
release_version() {
    number=${1#v}
    printf '%s\n' "$number" | grep -Eqx '[0-9]+\.[0-9]+\.[0-9]+' || return 1
    say "$number"
}

# Prints the version of the newest release: GitHub sends releases/latest on to its page, or
# to the list of releases when there is none, through a redirect more for a renamed repository.
newest_version() {
    if command -v curl >/dev/null 2>&1; then
        page=$(curl -fsSL -o /dev/null -w '%{url_effective}' "$web/releases/latest") || return 1
    else
        page=$(wget -S -O /dev/null "$web/releases/latest" 2>&1 |
            sed -n 's/^  *[Ll]ocation: *//p' | tr -d '\r' | tail -n 1)
    fi
    release_version "${page##*/}"
}

# Downloads GitHub's archive of release $version into $work.
fetch_release() {
    archive=$web/archive/refs/tags/v$version.zip
    say "Getting Media Tagger $version from $archive"
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    download "$archive" "$work/source.zip" || die "couldn't download $archive"
}

# Packs the clone's files into $work/source.zip as GitHub packs a release: the commit $rev
# names, or else the working tree with the changes not yet committed and the new files git
# doesn't ignore. Sets $commit to the commit they come from.
pack_local() {
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    commit=$(git -C "$clone" rev-parse --verify --quiet "${rev:-HEAD}^{commit}") ||
        die "$clone has no commit ${rev:-yet}"
    if [ -n "$rev" ]; then
        tree=$commit
    else
        # In an index of its own, so that git's index and the working tree stay as they are.
        GIT_INDEX_FILE=$work/index git -C "$clone" read-tree "$commit"
        GIT_INDEX_FILE=$work/index git -C "$clone" add --all
        tree=$(GIT_INDEX_FILE=$work/index git -C "$clone" write-tree)
    fi
    archive="the local build of $clone"
    say "Packing $clone${rev:+ at $rev}"
    git -C "$clone" archive --format=zip --prefix=media-tagger-local/ -o "$work/source.zip" "$tree"
}

# Hands $work/source.zip to the updater in it, which installs it into the venv and keeps its
# files in $source_dir, in place of whatever was there; $@ goes to the updater too.
install_files() {
    "$venv/bin/python" -I -m zipfile -e "$work/source.zip" "$work/files" ||
        die "$archive isn't a zip archive"
    top=""
    for folder in "$work"/files/*; do
        [ -z "$top" ] && [ -d "$folder" ] ||
            die "$archive should hold one folder, Media Tagger's files"
        top=$folder
    done
    PYTHONPATH="$top/src" PYTHONDONTWRITEBYTECODE=1 \
        "$venv/bin/python" -P -m media_tagger.update install-archive "$work/source.zip" "$repo" "$@"
}

# Downloads $1 to the file $2, with curl or else wget.
download() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL -o "$2" "$1"
    else
        wget -q -O "$2" "$1"
    fi
}

# Succeeds when the Python in $1 is one the Qt the install takes runs on: 3.11 to 3.14 (see
# _QT_REQUIREMENT in src/media_tagger/update.py).
supported() {
    "$1" -c 'import sys; sys.exit(not (3, 11) <= sys.version_info < (3, 15))' 2>/dev/null
}

# Succeeds when the venv is there already, on a Python the install's Qt runs on, with pip.
venv_ready() {
    supported "$venv/bin/python" && "$venv/bin/python" -m pip --version >/dev/null 2>&1
}

# Whether the install is going to download uv: it makes the venv, with no uv at hand.
wants_uv() {
    [ -z "${MEDIA_TAGGER_PYTHON:-}" ] && ! venv_ready && ! find_uv >/dev/null
}

# uv makes the venv, on a Python of uv's own, which neither apt nor conda changing theirs can
# break; python3 makes it only when uv can't be had. MEDIA_TAGGER_PYTHON names one to use.
make_venv() {
    if venv_ready; then
        return
    fi
    rm -rf "$venv"
    if [ -n "${MEDIA_TAGGER_PYTHON:-}" ]; then
        venv_with_python "$MEDIA_TAGGER_PYTHON" || die "$problem"
    elif uv=$(find_uv || fetch_uv); then
        venv_with_uv "$uv" || venv_with_python3_instead "uv couldn't make the Python environment"
    else
        venv_with_python3_instead "Couldn't get uv to make the Python environment with"
    fi
}

# Prints the path of the uv installed, if there is one: on PATH, or where its installers put it.
find_uv() {
    for uv in "$(command -v uv 2>/dev/null || true)" "$bin_dir/uv" "$HOME/.cargo/bin/uv"; do
        if [ -n "$uv" ] && [ -x "$uv" ]; then
            say "$uv"
            return 0
        fi
    done
    return 1
}

# Downloads uv into $bin_dir and prints its path: everything else goes to stderr.
fetch_uv() {
    if ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
        return 1
    fi
    say "Getting uv from astral.sh, for the Python Media Tagger runs on" >&2
    download https://astral.sh/uv/install.sh "$work/uv-install.sh" >&2 &&
        env UV_INSTALL_DIR="$bin_dir" UV_NO_MODIFY_PATH=1 sh "$work/uv-install.sh" >&2 &&
        [ -x "$bin_dir/uv" ] && say "$bin_dir/uv"
}

venv_with_uv() {
    if UV_PYTHON_PREFERENCE=only-managed "$1" venv --seed --python ">=3.11,<3.15" "$venv"; then
        say "Made a Python environment in $venv with uv ($("$venv/bin/python" -V 2>&1))"
        return 0
    fi
    rm -rf "$venv"
    return 1
}

# Makes the venv with the Python $1, or says why it can't in $problem.
venv_with_python() {
    if ! command -v "$1" >/dev/null 2>&1; then
        problem="there is no $1"
    elif ! supported "$1"; then
        problem="$1 isn't Python 3.11 to 3.14"
    elif "$1" -m venv "$venv" >/dev/null 2>&1; then
        say "Made a Python environment in $venv ($("$venv/bin/python" -V 2>&1))"
        return 0
    else
        problem="$1 can't make a venv (Ubuntu keeps that in python3-venv, which needs sudo)"
    fi
    rm -rf "$venv"
    return 1
}

# Says $1, why uv didn't make the venv, then makes it with python3 or gives up.
venv_with_python3_instead() {
    say "$1, so python3 makes it instead."
    venv_with_python python3 || die "Media Tagger needs uv (https://docs.astral.sh/uv/, no sudo \
needed) or Python 3.11 to 3.14 that can make a venv, and $problem. Install uv, or point \
MEDIA_TAGGER_PYTHON at such a Python, then run this again."
}

link_command() {
    mkdir -p "$bin_dir"
    if [ -e "$link" ] && [ ! -L "$link" ]; then
        say "Left $link alone, since this script didn't make it."
        return
    fi
    ln -sfn "$program" "$link"
}

report() {
    say ""
    say "Media Tagger $(installed_version) is installed."
    say "Start it from the app menu, or with: media-tagger"
    case ":$PATH:" in
    *":$bin_dir:"*) ;;
    *) say "($bin_dir isn't on your PATH yet: log in again, or run $link)" ;;
    esac
    say "To update: Help > Update Media Tagger…, or media-tagger --update"
    say "To remove: $source_dir/scripts/install.sh --uninstall"
}

ours_linked() {
    [ -L "$link" ] && [ "$(readlink -- "$link")" = "$program" ]
}

ours_in_menu() {
    [ -f "$entry" ] && grep -qF -- "$program" "$entry"
}

uninstall_app() {
    if ! ours_linked && ! ours_in_menu && [ ! -e "$venv" ] && [ ! -e "$source_dir" ]; then
        say "Media Tagger isn't installed in $app_dir: nothing to remove."
        return
    fi
    ask "Remove Media Tagger from $app_dir? Settings and tags stay." y || nothing_changed
    if ours_linked; then
        rm -f -- "$link"
    fi
    if ours_in_menu; then
        if [ -x "$program" ]; then
            "$program" --uninstall-desktop
        else
            rm -f -- "$entry" "$icon"
        fi
    fi
    rm -rf -- "$venv" "$source_dir"
    rmdir -- "$app_dir" 2>/dev/null || true
    say "Removed Media Tagger. Settings and tags are kept."
}

# On one line, so the shell has read the whole script before running it: an update may
# rewrite this file, and a download cut short runs nothing.
main "$@"; exit
