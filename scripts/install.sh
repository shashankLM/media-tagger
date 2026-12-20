#!/bin/sh
# Install Media Tagger for the user who runs this, without sudo, set up to update itself:
#
#   ~/.local/share/media-tagger/source   its own copy of main, which updates come through: a
#                                        git clone, or without git GitHub's archive of main
#   ~/.local/share/media-tagger/venv     a Python environment with Media Tagger installed
#   ~/.local/bin/media-tagger            the command
#   the app menu entry and icon
#
# Run it again to update or repair the install; Help > Update Media Tagger… and
# `media-tagger --update` update it too. --uninstall takes it all away; settings and tags stay.
#
# It runs from a clone (scripts/install.sh) or on its own:
#   curl -fsSL https://raw.githubusercontent.com/shashankLM/media-tagger/main/scripts/install.sh | sh
# and installs main of MEDIA_TAGGER_REPO: by default the remote of the clone it runs from, else
# the GitHub repository. MEDIA_TAGGER_PYTHON names the Python to make the venv with. It needs
# git, or else curl or wget to download from GitHub.
#
# It asks before changing anything, on the terminal even when it comes through a pipe. With no
# terminal it takes each question's default; --yes answers yes to all of them.
#
# Usage: install.sh [--yes] [--uninstall]
set -eu

DEFAULT_REPO=https://github.com/shashankLM/media-tagger.git
BRANCH=main

case ${XDG_DATA_HOME:-} in
/*) data_home=$XDG_DATA_HOME ;;
*) data_home=$HOME/.local/share ;;
esac
# These paths must stay in step with update.install_clone() and update.RECORD_NAME.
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
    say "usage: install.sh [--yes] [--uninstall]"
    say "Installs Media Tagger for you, without sudo, in $app_dir."
    say "  --yes        answer yes to every question"
    say "  --uninstall  remove it; settings and tags stay"
}

main() {
    action=install_app
    assume_yes=0
    for argument in "$@"; do
        case $argument in
        --uninstall) action=uninstall_app ;;
        -y | --yes) assume_yes=1 ;;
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
    repo=${MEDIA_TAGGER_REPO:-$(here_remote || recorded repo || say "$DEFAULT_REPO")}
    if command -v git >/dev/null 2>&1; then
        with_git=1
    elif ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
        die "Media Tagger comes down with git, curl or wget, and none of them is installed. \
Install one of them, then run this again."
    else
        case $repo in
        http://* | https://*) with_git=0 ;;
        *) die "without git, Media Tagger downloads from GitHub, and $repo isn't a web address. \
Install git, or set MEDIA_TAGGER_REPO to the repository's address on GitHub." ;;
        esac
    fi
    if installed=$(installed_commit); then
        ask "Media Tagger $installed is installed. Update it to the newest $BRANCH?" y ||
            nothing_changed
    else
        say "This installs Media Tagger for $(id -un), without sudo:"
        say "  the app and a Python environment for it, in $app_dir"
        say "  the media-tagger command, in $bin_dir"
        say "  an entry in the app menu, with its icon"
        say "It comes from $repo ($BRANCH), and updates itself from there."
        [ "$with_git" = 1 ] || say "git isn't installed, so it comes as GitHub's archive of $BRANCH."
        ask "Install Media Tagger?" y || nothing_changed
    fi
    if [ "$with_git" = 1 ]; then
        get_source
        make_venv
        PYTHONPATH="$source_dir/src" PYTHONDONTWRITEBYTECODE=1 \
            "$venv/bin/python" -P -m media_tagger.update install "$source_dir"
    else
        make_venv
        get_archive
    fi
    link_command
    "$program" --install-desktop
    report
}

# The repository the clone this script runs from came from, if it runs from one.
here_remote() {
    case $0 in
    *install.sh) ;;
    *) return 1 ;;
    esac
    here=$(CDPATH='' cd -- "$(dirname -- "$0")/.." 2>/dev/null && pwd -P) || return 1
    [ -f "$here/src/media_tagger/__init__.py" ] || return 1
    git -C "$here" remote get-url origin 2>/dev/null
}

# Prints the value of $1 in the install's record, if the install has one.
recorded() {
    "$venv/bin/python" -I -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' \
        "$record" "$1" 2>/dev/null
}

# Prints the commit installed, as the record or else the clone has it.
installed_commit() {
    commit=$(recorded commit) ||
        commit=$([ -d "$source_dir/.git" ] && git -C "$source_dir" rev-parse HEAD 2>/dev/null) ||
        return 1
    printf '%.7s\n' "$commit"
}

get_source() {
    if [ -d "$source_dir/.git" ]; then
        if [ -n "${MEDIA_TAGGER_REPO:-}" ]; then
            git -C "$source_dir" remote set-url origin "$MEDIA_TAGGER_REPO"
        fi
        say "Getting $BRANCH from $(git -C "$source_dir" remote get-url origin)"
        git -C "$source_dir" fetch --quiet --no-tags origin \
            "+refs/heads/$BRANCH:refs/remotes/origin/$BRANCH"
        git -C "$source_dir" checkout --quiet --force -B "$BRANCH" "origin/$BRANCH"
        return
    fi
    say "Getting $BRANCH from $repo"
    rm -rf "$source_dir"
    mkdir -p "$app_dir"
    git clone --quiet --branch "$BRANCH" "$repo" "$source_dir"
}

# Downloads GitHub's archive of main and hands it to the updater in it, which installs it into
# the venv and keeps its files in $source_dir.
get_archive() {
    url=${repo%.git}/archive/refs/heads/$BRANCH.zip
    say "Getting $BRANCH from $url"
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    download "$url" "$work/source.zip" || die "couldn't download $url"
    "$venv/bin/python" -I -m zipfile -e "$work/source.zip" "$work/files" ||
        die "$url isn't a zip archive"
    set -- "$work"/files/*/
    [ $# = 1 ] && [ -d "$1" ] || die "$url should hold one folder, Media Tagger's files"
    top=${1%/}
    PYTHONPATH="$top/src" PYTHONDONTWRITEBYTECODE=1 \
        "$venv/bin/python" -P -m media_tagger.update install-archive "$work/source.zip" "$repo"
}

# Downloads $1 to the file $2, with curl or else wget.
download() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL -o "$2" "$1"
    else
        wget -q -O "$2" "$1"
    fi
}

# Succeeds when the Python in $1 is 3.11 or newer.
recent() {
    "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null
}

make_venv() {
    if recent "$venv/bin/python" && "$venv/bin/python" -m pip --version >/dev/null 2>&1; then
        return
    fi
    rm -rf "$venv"
    python=${MEDIA_TAGGER_PYTHON:-python3}
    if ! command -v "$python" >/dev/null 2>&1; then
        problem="there is no $python"
    elif ! recent "$python"; then
        problem="$python is older than Python 3.11"
    elif "$python" -m venv "$venv" >/dev/null 2>&1; then
        say "Made a Python environment in $venv ($("$venv/bin/python" -V 2>&1))"
        return
    else
        problem="$python can't make a venv (Ubuntu keeps that in python3-venv, which needs sudo)"
    fi
    rm -rf "$venv"
    [ -z "${MEDIA_TAGGER_PYTHON:-}" ] || die "$problem"
    say "Media Tagger needs Python 3.11 or newer that can make a venv, and $problem."
    uv=$(find_uv || offer_uv) || die "Install uv (https://docs.astral.sh/uv/, no sudo needed) or \
point MEDIA_TAGGER_PYTHON at Python 3.11 or newer, then run this again."
    "$uv" venv --quiet --seed --python ">=3.11" "$venv"
    say "Made a Python environment in $venv with uv"
}

find_uv() {
    for uv in "$(command -v uv 2>/dev/null || true)" "$bin_dir/uv"; do
        if [ -n "$uv" ] && [ -x "$uv" ]; then
            say "$uv"
            return 0
        fi
    done
    return 1
}

# Asks before downloading uv, and prints its path: everything else goes to stderr.
offer_uv() {
    say "uv can provide one without sudo: it goes in $bin_dir and keeps Pythons in your home." >&2
    ask "Download uv from astral.sh?" n || return 1
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf https://astral.sh/uv/install.sh
    elif command -v wget >/dev/null 2>&1; then
        wget -qO- https://astral.sh/uv/install.sh
    else
        say "Neither curl nor wget is installed to download uv with." >&2
        return 1
    fi | env UV_INSTALL_DIR="$bin_dir" UV_NO_MODIFY_PATH=1 sh >&2 || return 1
    [ -x "$bin_dir/uv" ] && say "$bin_dir/uv"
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
    say "Media Tagger $(installed_commit) is installed."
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
