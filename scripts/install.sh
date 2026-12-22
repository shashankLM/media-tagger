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
# Run again, it looks over the install first. With the release asked for there already, it
# repairs only what is missing or broken: the command, the menu entry, the copy of the release,
# the Python environment and its packages, the copy of libxcb-cursor. With nothing to repair it
# says so, and offers to reinstall it in a new Python environment; --reinstall does that in any
# case. Another release goes in place of the one there, in the same Python environment unless
# its packages are out of order. Help > Update Media Tagger… and `media-tagger --update` update
# it too. --uninstall takes it all away, settings and tags aside, and offers to take the uv it
# downloaded too, with the Python uv got for it.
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
# and MEDIA_TAGGER_PYTHON names a Python to make it with instead. pip and uv keep no cache of
# what they download, unless PIP_CACHE_DIR or UV_CACHE_DIR names one.
#
# --local installs the clone it runs from instead, as a local build: its working tree with the
# changes not yet committed, or with --local=REV a commit of it. The newest release can replace
# a local build, as an update.
#
# It asks before changing anything, on the terminal even when it comes through a pipe. With no
# terminal, and with --yes, it takes each question's default: yes, but no to a reinstall.
#
# The terminal gets a line a step, in color where the terminal shows it and NO_COLOR isn't set,
# and after a first install how to start, update and remove the app. The full output of every
# tool goes to a log in ${TMPDIR:-/tmp}, its steps timed, which stays, and is named at the end,
# when the run changed something or failed.
#
# Usage: install.sh [--yes] [--reinstall] [--local[=REV]] [--uninstall]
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
# Left when the install downloaded uv (fetch_uv), which --uninstall then offers to remove, with
# the receipt its installer writes.
downloaded_uv=$app_dir/downloaded-uv
uv_receipt=${XDG_CONFIG_HOME:-$HOME/.config}/uv/uv-receipt.json

# What pip and uv download for the install, Qt's few hundred MB among it, goes once they are
# done, unless the user names a cache for them.
if [ -z "${PIP_CACHE_DIR:-}" ]; then
    export PIP_NO_CACHE_DIR=1
fi
if [ -z "${UV_CACHE_DIR:-}" ]; then
    export UV_NO_CACHE=1
fi

# Set as the install goes: its log (start_log), the folder it downloads into, whether it has
# begun to change the install, which keeps the log, and whether nothing was installed before.
log=""
work=""
changed=0
first_install=0

# Styles for steps, the outcome and errors, on a terminal that shows them: not in a pipe or a
# file, nor with NO_COLOR set (https://no-color.org) or TERM=dumb.
if [ -t 1 ] && [ -t 2 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != dumb ]; then
    step_style=$(printf '\033[1;34m')
    outcome_style=$(printf '\033[1;32m')
    error_style=$(printf '\033[1;31m')
    no_style=$(printf '\033[0m')
else
    step_style=""
    outcome_style=""
    error_style=""
    no_style=""
fi

# Prints a line for the user, and adds it to the log once there is one.
say() {
    printf '%s\n' "$*"
    note "$*"
}

# Says that a step of the install begins, marked out with ==>.
step() {
    printf '%s==>%s %s\n' "$step_style" "$no_style" "$*"
    note "==> $*"
}

# Says how the run ended up.
outcome() {
    printf '%s%s%s\n' "$outcome_style" "$*" "$no_style"
    note "$*"
}

# Adds a line to the log, once there is one, after the time of day.
note() {
    if [ -n "$log" ]; then
        printf '%s %s\n' "$(date +%H:%M:%S)" "$*" >>"$log"
    fi
}

# Prints the value a function gives, which the log has no use for.
put() { printf '%s\n' "$*"; }

# Prints the path $1 as the terminal shows it, with ~ for the home folder.
tilde() {
    case $1 in
    "$HOME"/*) put "~${1#"$HOME"}" ;;
    *) put "$1" ;;
    esac
}

die() {
    printf '%sinstall.sh:%s %s\n' "$error_style" "$no_style" "$*" >&2
    note "install.sh: $*"
    exit 1
}

usage() {
    say "usage: install.sh [--yes] [--reinstall] [--local[=REV]] [--uninstall]"
    say "Installs Media Tagger for you, without sudo, in $app_dir."
    say "Run again, it repairs or updates the install, changing only what needs it."
    say "  --yes        don't ask: take each question's default, yes but for a reinstall"
    say "  --reinstall  install it again in a new Python environment, even when nothing needs it"
    say "  --local      install the clone this runs from, with changes not yet committed"
    say "  --local=REV  install a commit of that clone, such as HEAD"
    say "  --uninstall  remove it, and the uv it downloaded; settings and tags stay"
}

main() {
    command_line="$0${*:+ $*}"
    action=install_app
    take_defaults=0
    reinstall=0
    local=0
    rev=""
    for argument in "$@"; do
        case $argument in
        --uninstall) action=uninstall_app ;;
        -y | --yes) take_defaults=1 ;;
        --reinstall) reinstall=1 ;;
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
# with --yes, and when there is no terminal to ask on. The log keeps question and answer.
ask() {
    case $2 in
    y) choices="[Y/n]" ;;
    *) choices="[y/N]" ;;
    esac
    if [ "$take_defaults" = 1 ]; then
        answer="$2 (--yes)"
    elif ! { true </dev/tty; } 2>/dev/null; then
        answer="$2 (no terminal to ask on)"
    else
        printf '%s %s ' "$1" "$choices" >/dev/tty
        read -r answer </dev/tty || answer=""
        answer=${answer:-$2}
    fi
    note "$1 $choices $answer"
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

# Starts the log of this run in ${TMPDIR:-/tmp}: what the system is, then the full output of
# every tool, of which the terminal gets a line a step. finish keeps it when the run changed
# something or failed, and names it then.
start_log() {
    log=$(mktemp "${TMPDIR:-/tmp}/media-tagger-install.XXXXXX") ||
        die "couldn't make a log file in ${TMPDIR:-/tmp}, where pip builds too"
    trap finish EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    {
        put "Media Tagger install, $(date '+%Y-%m-%d %H:%M:%S %z')"
        put "Command: $command_line"
        put "System: $(uname -srm)"
        if [ -r /etc/os-release ]; then
            put "Distribution: $(. /etc/os-release && put "${PRETTY_NAME:-${NAME:-unknown}}")"
        fi
        put "C library: $(ldd --version 2>&1 | head -n 1)"
        put "Session: ${XDG_SESSION_TYPE:-unknown}, DISPLAY=${DISPLAY:-}," \
            "WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-}"
        put "Downloads with: $(command -v curl || command -v wget || put 'neither curl nor wget')"
        put "Installs in: $app_dir, with the command in $bin_dir"
        if [ -f "$record" ]; then
            put "Its record: $(tr -d '\n' <"$record")"
        else
            put "Its record: none"
        fi
    } >>"$log" 2>&1
}

# Runs as the script ends: takes the work folder away, and keeps the log only when the run
# changed something or failed, naming it then.
finish() {
    status=$?
    if [ -n "$work" ]; then
        rm -rf -- "$work"
    fi
    if [ "$status" != 0 ]; then
        printf 'Log of this install, for what went wrong: %s\n' "$log" >&2
    elif [ "$changed" = 1 ]; then
        say "Log of this install: $log"
    else
        rm -f -- "$log"
    fi
}

# Runs $@ with its output at the end of the log, after the command itself.
logged() {
    note "\$ $*"
    "$@" >>"$log" 2>&1
}

# The last line in the log, such as a tool's reason for failing.
last_said() {
    tail -n 1 "$log"
}

install_app() {
    [ "$(id -u)" != 0 ] || die "run this as yourself, not as root: it installs for whoever runs it"
    start_log
    if [ "$local" = 1 ]; then
        clone=$(here_clone) ||
            die "--local installs the clone this script is in, and it doesn't run from one"
        command -v git >/dev/null 2>&1 || die "--local packs the clone with git, which is missing"
    elif ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
        die "Media Tagger downloads with curl or wget, and neither is installed. Install one \
of them, then run this again."
    fi
    given=${MEDIA_TAGGER_REPO:-$(here_remote || recorded repo || put "$DEFAULT_REPO")}
    repo=$(web_address "$given") || die "Media Tagger downloads from GitHub, and $given isn't a \
web address. Set MEDIA_TAGGER_REPO to the repository's address on GitHub."
    web=${repo%.git}
    version=""
    wanted="the newest Media Tagger"
    origin="It comes from $web, and updates itself from the releases there."
    if [ "$local" = 1 ]; then
        wanted="a local build of $(tilde "$clone")"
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
    fresh=$reinstall
    if installed=$(installed_version); then
        if [ "$local" = 0 ]; then
            if [ -z "$version" ]; then
                version=$(newest_version) || die "couldn't find the newest release at $web/releases"
            fi
            if same_release; then
                look_over
                return
            fi
            wanted="Media Tagger $version"
            if ! same_repo; then
                wanted="$wanted from $web"
            fi
        fi
        ask "Media Tagger $installed is installed. Install $wanted in its place?" y ||
            nothing_changed
    else
        first_install=1
        say "This installs $wanted for $(id -un), without sudo:"
        say "  the app and a Python environment for it, in $(tilde "$app_dir")"
        if wants_uv; then
            say "  uv, from astral.sh, for the Python it runs on, in $(tilde "$bin_dir")"
        fi
        say "  the media-tagger command, in $(tilde "$bin_dir")"
        say "  an entry in the app menu, with its icon"
        say "$origin"
        ask "Install Media Tagger?" y || nothing_changed
    fi
    put_in_place
}

# Looks over the install of release $version, there already: repairs only what it lacks, or
# with nothing to repair says so and offers to reinstall it.
look_over() {
    if [ "$reinstall" = 1 ]; then
        ask "Media Tagger $version is installed already. Reinstall it, in a new Python \
environment?" y || nothing_changed
        put_in_place
        return
    fi
    examine
    if [ -z "$repairs" ]; then
        outcome "Media Tagger $version is installed already, and all in order: nothing to change."
        see_to_libraries
        ask "Reinstall it anyway?" n || exit 0
        fresh=1
        put_in_place
        return
    fi
    say "Media Tagger $version is installed, but:"
    say "$repairs"
    ask "Repair it?" y || nothing_changed
    if [ "$fresh" = 1 ] || [ "$whole" = 1 ]; then
        put_in_place
        return
    fi
    changed=1
    if [ "$relink" = 1 ]; then
        step "Putting the media-tagger command back"
        link_command
    fi
    if [ "$remenu" = 1 ]; then
        step "Putting Media Tagger back in the app menu"
        add_to_menu
    fi
    see_to_libraries
    report
}

# Lists in $repairs what the install of release $version lacks, a line each, and sets what
# repairing it takes: $fresh, a new Python environment; $whole, the release installed again;
# $relink, the command; $remenu, the menu entry. The copy of libxcb-cursor is put right in any
# case (see_to_libraries).
examine() {
    repairs=""
    whole=0
    relink=0
    remenu=0
    if ! supported "$venv/bin/python"; then
        fresh=1
        found "its Python environment runs a Python other than 3.11 to 3.14"
    elif ! "$venv/bin/python" -m pip --version >/dev/null 2>&1; then
        fresh=1
        found "its Python environment has no pip that works"
    else
        if problem=$(package_problem "$version"); then
            fresh=1
            found "$problem"
        fi
        if [ ! -x "$program" ]; then
            whole=1
            found "the media-tagger program is missing from its Python environment"
        fi
    fi
    if [ ! -f "$source_dir/scripts/install.sh" ]; then
        whole=1
        found "its copy of the release, which --uninstall runs, is missing from \
$(tilde "$source_dir")"
    fi
    if [ -L "$link" ]; then
        if ! ours_linked; then
            relink=1
            found "the media-tagger command in $(tilde "$bin_dir") leads to \
$(tilde "$(readlink -- "$link")")"
        fi
    elif [ ! -e "$link" ]; then
        relink=1
        found "the media-tagger command is missing from $(tilde "$bin_dir")"
    fi
    if [ ! -f "$entry" ]; then
        remenu=1
        found "its entry in the app menu is missing"
    elif ! ours_in_menu; then
        remenu=1
        found "the entry in the app menu starts another Media Tagger"
    elif [ ! -f "$icon" ]; then
        remenu=1
        found "its icon in the app menu is missing"
    fi
    if [ "$fresh" = 0 ] && change=$(libraries_change) && [ -n "$change" ]; then
        found "$change"
    fi
}

# Adds $1 to the list of what the install lacks.
found() {
    repairs="$repairs${repairs:+
}  $1"
}

# Says what keeps the venv's packages from being release $1's, as that release's own updater
# finds, and succeeds, when anything does. Releases from before that check can't tell, and pass.
package_problem() {
    note "\$ $venv/bin/python -I -m media_tagger.update check-packages $1"
    said=$("$venv/bin/python" -I -m media_tagger.update check-packages "$1" 2>>"$log") &&
        return 1
    [ "$?" = 1 ] || return 1
    if [ -z "$said" ]; then
        said="Media Tagger's own package is missing or broken"
    fi
    put "$said"
}

# Says what the release's own updater would change in the venv's copy of libxcb-cursor, if
# anything. Releases from before that check say nothing.
libraries_change() {
    note "\$ $venv/bin/python -I -m media_tagger.update libraries --check"
    "$venv/bin/python" -I -m media_tagger.update libraries --check 2>>"$log"
}

# Has the release's own updater add or remove the venv's copy of libxcb-cursor as
# libraries_change says, and name the system libraries still missing, for the terminal.
see_to_libraries() {
    note "\$ $venv/bin/python -I -m media_tagger.update libraries"
    said=$("$venv/bin/python" -I -m media_tagger.update libraries 2>>"$log") || true
    if [ -n "$said" ]; then
        say "$said"
    fi
}

# Installs release $version, or the local build, in place of what is there: in a new Python
# environment with $fresh, else in the one there if it is ready, which is made again should its
# packages then be out of order, as an earlier Qt can leave them.
put_in_place() {
    changed=1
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
    if [ "$kept" = 1 ] && problem=$(package_problem "$(recorded version)"); then
        note "Its packages are out of order: $problem"
        say "The Python environment has packages out of order, so it is made again."
        fresh=1
        make_venv
        install_files "$@"
    fi
    link_command
    add_to_menu
    logged "$venv/bin/python" -m pip list --disable-pip-version-check ||
        note "pip couldn't list the packages"
    report
}

add_to_menu() {
    logged "$program" --install-desktop ||
        die "couldn't add Media Tagger to the app menu: $(last_said)"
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
    put "$here"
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
    put "$address"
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
        put "$number (local build)"
    else
        put "$number"
    fi
}

# Whether the install is release $version from $repo already, not a local build.
same_release() {
    [ "$(recorded version)" = "$version" ] && [ "$(recorded local)" != True ] && same_repo
}

# Whether the install's record names the repository $repo, with or without .git.
same_repo() {
    installed_from=$(recorded repo) || return 1
    [ "${installed_from%.git}" = "$web" ]
}

# Prints the version $1 names, as a version (0.2.0) or a release's tag (v0.2.0), if it is one.
release_version() {
    number=${1#v}
    printf '%s\n' "$number" | grep -Eqx '[0-9]+\.[0-9]+\.[0-9]+' || return 1
    put "$number"
}

# Prints the version of the newest release: GitHub sends releases/latest on to its page, or
# to the list of releases when there is none, through a redirect more for a renamed repository.
newest_version() {
    if command -v curl >/dev/null 2>&1; then
        page=$(curl -fsSL -o /dev/null -w '%{url_effective}' "$web/releases/latest" 2>>"$log") ||
            return 1
    else
        page=$(wget -S -O /dev/null "$web/releases/latest" 2>&1 | tee -a "$log" |
            sed -n 's/^  *[Ll]ocation: *//p' | tr -d '\r' | tail -n 1)
    fi
    note "$web/releases/latest leads to ${page:-nothing}"
    release_version "${page##*/}"
}

# Downloads GitHub's archive of release $version into $work.
fetch_release() {
    archive=$web/archive/refs/tags/v$version.zip
    step "Downloading Media Tagger $version"
    work=$(mktemp -d)
    download "$archive" "$work/source.zip" || die "couldn't download $archive: $(last_said)"
}

# Packs the clone's files into $work/source.zip as GitHub packs a release: the commit $rev
# names, or else the working tree with the changes not yet committed and the new files git
# doesn't ignore. Sets $commit to the commit they come from.
pack_local() {
    step "Packing $(tilde "$clone")${rev:+ at $rev}"
    work=$(mktemp -d)
    commit=$(git -C "$clone" rev-parse --verify --quiet "${rev:-HEAD}^{commit}") ||
        die "$clone has no commit ${rev:-yet}"
    if [ -n "$rev" ]; then
        tree=$commit
    else
        # In an index of its own, so that git's index and the working tree stay as they are.
        logged env GIT_INDEX_FILE="$work/index" git -C "$clone" read-tree "$commit" ||
            die "git couldn't read $commit: $(last_said)"
        logged env GIT_INDEX_FILE="$work/index" git -C "$clone" add --all ||
            die "git couldn't take the files of $clone: $(last_said)"
        tree=$(GIT_INDEX_FILE=$work/index git -C "$clone" write-tree)
    fi
    archive="the local build of $clone"
    logged git -C "$clone" archive --format=zip --prefix=media-tagger-local/ \
        -o "$work/source.zip" "$tree" || die "git couldn't pack $clone: $(last_said)"
}

# Hands $work/source.zip to the updater in it, which installs it into the venv and keeps its
# files in $source_dir, in place of whatever was there; $@ goes to the updater too. Releases
# that know MEDIA_TAGGER_INSTALL_LOG send pip's output to the log; older ones show it.
install_files() {
    logged "$venv/bin/python" -I -m zipfile -e "$work/source.zip" "$work/files" ||
        die "$archive isn't a zip archive"
    top=""
    for folder in "$work"/files/*; do
        [ -z "$top" ] && [ -d "$folder" ] ||
            die "$archive should hold one folder, Media Tagger's files"
        top=$folder
    done
    if [ "$local" = 1 ]; then
        what="the local build"
    else
        what="Media Tagger $version"
    fi
    if has_qt; then
        step "Installing $what"
    else
        step "Installing $what and Qt, which can take a few minutes"
    fi
    note "\$ install-archive $work/source.zip $repo $*"
    PYTHONPATH="$top/src" PYTHONDONTWRITEBYTECODE=1 MEDIA_TAGGER_INSTALL_LOG="$log" \
        "$venv/bin/python" -P -m media_tagger.update install-archive "$work/source.zip" "$repo" "$@"
}

# Downloads $1 to the file $2, with curl or else wget, saying why it can't in the log.
download() {
    if command -v curl >/dev/null 2>&1; then
        logged curl -fsSL -o "$2" "$1"
    else
        logged wget -q -O "$2" "$1"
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

# Succeeds when the venv has Qt already, which pip then needn't download.
has_qt() {
    "$venv/bin/python" -I -c 'import importlib.metadata as m; m.version("PySide6")' 2>/dev/null
}

# Whether the install is going to download uv: it makes the venv, with no uv at hand.
wants_uv() {
    [ -z "${MEDIA_TAGGER_PYTHON:-}" ] && { [ "$fresh" = 1 ] || ! venv_ready; } &&
        ! find_uv >/dev/null
}

# uv makes the venv, on a Python of uv's own, which neither apt nor conda changing theirs can
# break; python3 makes it only when uv can't be had. MEDIA_TAGGER_PYTHON names one to use. The
# venv there is kept when it is ready, unless $fresh; $kept says whether it was.
make_venv() {
    kept=0
    if [ "$fresh" = 0 ] && venv_ready; then
        kept=1
        return
    fi
    logged rm -rf "$venv" || die "couldn't remove $venv: $(last_said)"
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
            put "$uv"
            return 0
        fi
    done
    return 1
}

# Downloads uv into $bin_dir and prints its path, leaving $downloaded_uv for --uninstall; its
# installer's output goes to the log, and the line for the user to stderr.
fetch_uv() {
    if ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
        return 1
    fi
    step "Downloading uv from astral.sh" >&2
    download https://astral.sh/uv/install.sh "$work/uv-install.sh" &&
        logged env UV_INSTALL_DIR="$bin_dir" UV_NO_MODIFY_PATH=1 sh "$work/uv-install.sh" &&
        [ -x "$bin_dir/uv" ] || return 1
    mkdir -p "$app_dir" && : >"$downloaded_uv"
    put "$bin_dir/uv"
}

# The venv gets copies of pip's files, not links into uv's cache: that one goes when uv is done,
# unless a cache is named, and the user may empty one that is.
venv_with_uv() {
    step "Making a Python environment with uv"
    if logged env UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy "$1" venv --seed \
        --python ">=3.11,<3.15" "$venv"; then
        note "Made $venv, on $("$venv/bin/python" -V 2>&1)"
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
    else
        step "Making a Python environment with $(tilde "$1")"
        if logged "$1" -m venv "$venv"; then
            note "Made $venv, on $("$venv/bin/python" -V 2>&1)"
            return 0
        fi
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
        say "Left $(tilde "$link") alone, since this script didn't make it."
        return
    fi
    logged ln -sfn "$program" "$link" || die "couldn't link $link to $program: $(last_said)"
}

# Says the install is in place, and after a first install how to start, update and remove it.
report() {
    say ""
    outcome "Media Tagger $(installed_version) is installed."
    if [ "$first_install" = 0 ]; then
        return
    fi
    say "Start it from the app menu, or with: media-tagger"
    case ":$PATH:" in
    *":$bin_dir:"*) ;;
    *) say "($(tilde "$bin_dir") isn't on your PATH yet: log in again, or run $(tilde "$link"))" ;;
    esac
    say "To update: Help > Update Media Tagger…, or media-tagger --update"
    say "To remove: $(tilde "$source_dir")/scripts/install.sh --uninstall"
}

ours_linked() {
    [ -L "$link" ] && [ "$(readlink -- "$link")" = "$program" ]
}

ours_in_menu() {
    [ -f "$entry" ] && grep -qF -- "$program" "$entry"
}

uninstall_app() {
    if ! ours_linked && ! ours_in_menu && [ ! -e "$venv" ] && [ ! -e "$source_dir" ] &&
        [ ! -e "$downloaded_uv" ]; then
        say "Media Tagger isn't installed in $(tilde "$app_dir"): nothing to remove."
        return
    fi
    start_log
    ask "Remove Media Tagger from $(tilde "$app_dir")? Settings and tags stay." y || nothing_changed
    uv=""
    python=""
    if [ -f "$downloaded_uv" ] && [ -x "$bin_dir/uv" ]; then
        if python=$(uv_python "$bin_dir/uv"); then
            question="Remove uv too, which the install downloaded, and the Python uv got for \
Media Tagger?"
        else
            question="Remove uv too, which the install downloaded?"
        fi
        if ask "$question" y; then
            uv=$bin_dir/uv
        fi
    fi
    if ours_linked; then
        rm -f -- "$link"
    fi
    if ours_in_menu; then
        if [ -x "$program" ]; then
            "$program" --uninstall-desktop >/dev/null
        else
            rm -f -- "$entry" "$icon"
        fi
    fi
    removed="Media Tagger"
    if [ -n "$uv" ]; then
        remove_uv
        if [ -n "$python" ]; then
            removed="Media Tagger, uv and its Python"
        else
            removed="Media Tagger and uv"
        fi
    fi
    # The venv and the release copy go after uv's Python: should uv fail to remove it, the same
    # command can run again, from the release copy, and find that Python through the venv.
    rm -rf -- "$venv" "$source_dir"
    rm -f -- "$downloaded_uv"
    rmdir -- "$app_dir" 2>/dev/null || true
    outcome "Removed $removed. Settings and tags are kept."
}

# Prints the folder of the Python the venv runs on, as its pyvenv.cfg names it, if uv $1 holds
# it: uv names it by a link with the minor version alone, which leads to that folder.
uv_python() {
    home=$(sed -n 's/^home *= *//p' "$venv/pyvenv.cfg" 2>/dev/null) && [ -n "$home" ] || return 1
    folder=$(CDPATH='' cd -P -- "$home/.." 2>/dev/null && pwd -P) || return 1
    installs=$("$1" python dir 2>>"$log") || return 1
    installs=$(CDPATH='' cd -P -- "$installs" 2>/dev/null && pwd -P) || return 1
    [ "${folder%/*}" = "$installs" ] || return 1
    put "$folder"
}

# Removes uv $uv, which the install downloaded, with uvx and its installer's receipt, and first
# the Python $python, if uv got one for the venv; when uv then holds no other Python, the folder
# it keeps them in goes too.
remove_uv() {
    if [ -n "$python" ]; then
        logged "$uv" python uninstall "${python##*/}" ||
            die "couldn't remove the Python in $python: $(last_said)"
        installs=${python%/*}
        if [ -z "$(find "$installs" -mindepth 1 -maxdepth 1 ! -name .gitignore ! -name .lock \
            ! -name .temp 2>/dev/null)" ]; then
            rm -rf -- "$installs"
            rmdir -- "${installs%/*}" 2>/dev/null || true
        fi
    fi
    rm -f -- "$uv" "$bin_dir/uvx" "$uv_receipt"
    rmdir -- "${uv_receipt%/*}" 2>/dev/null || true
}

# On one line, so the shell has read the whole script before running it: an update may
# rewrite this file, and a download cut short runs nothing.
main "$@"; exit
