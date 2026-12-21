#!/bin/sh
# Release Media Tagger VERSION from main: the version goes into src/media_tagger/__init__.py
# and the app's metainfo, committed when it changes; the commit is tagged vVERSION; main and
# the tag go to origin together; and the release is published on GitHub with install.sh,
# which the install command downloads from the newest release.
#
# It checks first: main checked out with nothing uncommitted and not behind origin, a version
# after every release's, gh signed in, make test lint passing. Then it asks, on the terminal;
# --yes answers yes. The notes list the feat, fix and perf commits since the last release;
# --notes FILE gives others, from a file outside the checkout.
#
# Usage: scripts/release.sh VERSION [--yes] [--notes FILE]
set -eu

metainfo=packaging/media-tagger.metainfo.xml

say() { printf '%s\n' "$*"; }

die() {
    printf 'release.sh: %s\n' "$*" >&2
    exit 1
}

usage() {
    say "usage: scripts/release.sh VERSION [--yes] [--notes FILE]"
    say "Releases Media Tagger VERSION, such as 0.2.0, from main: tags it, pushes it and"
    say "publishes it on GitHub."
    say "  --yes         answer yes to the question"
    say "  --notes FILE  the release's notes, from outside the checkout, in place of the"
    say "                ones drafted from the commits"
}

main() {
    version=""
    notes=""
    assume_yes=0
    while [ $# -gt 0 ]; do
        case $1 in
        -y | --yes) assume_yes=1 ;;
        --notes)
            [ $# -gt 1 ] || refuse_usage
            notes=$2
            shift
            ;;
        --notes=?*) notes=${1#--notes=} ;;
        -h | --help)
            usage
            exit 0
            ;;
        -*) refuse_usage ;;
        *)
            [ -z "$version" ] || refuse_usage
            version=${1#v}
            ;;
        esac
        shift
    done
    [ -n "$version" ] || refuse_usage
    printf '%s\n' "$version" | grep -Eqx '(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)' ||
        die "$version isn't a version, such as 0.2.0"
    if [ "$assume_yes" = 0 ] && ! { true </dev/tty; } 2>/dev/null; then
        die "there is no terminal to ask on: run it again with --yes"
    fi
    work=$(mktemp -d)
    trap 'rm -rf -- "$work"' EXIT
    if [ -n "$notes" ]; then
        cp -- "$notes" "$work/notes.md" || die "couldn't read the notes in $notes"
    fi
    CDPATH='' cd -- "$(dirname -- "$0")/.."

    check
    [ -n "$notes" ] || draft_notes >"$work/notes.md"
    say ""
    say "This releases Media Tagger $version:"
    [ "$current" = "$version" ] || say "  commits the version, $version, in place of $current"
    say "  tags main as $tag"
    say "  pushes main and $tag to $origin"
    say "  publishes the release on GitHub, with install.sh"
    say "Its notes:"
    sed 's/^/  /' "$work/notes.md"
    if ! ask "Release Media Tagger $version?"; then
        say "Nothing was changed."
        exit 0
    fi
    release
}

refuse_usage() {
    usage >&2
    exit 2
}

check() {
    for program in git gh make; do
        command -v "$program" >/dev/null 2>&1 || die "releasing takes $program, which is missing"
    done
    [ "$(git symbolic-ref --quiet --short HEAD)" = main ] ||
        die "releases come from main: check it out"
    [ -z "$(git status --porcelain)" ] ||
        die "a release is made of commits: commit or stash the changes first"
    current=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' src/media_tagger/__init__.py)
    [ -n "$current" ] || die "src/media_tagger/__init__.py doesn't say its __version__"
    grep -q '^  <releases>$' "$metainfo" || die "$metainfo has no <releases> to list it in"
    origin=$(git config --get remote.origin.url) || die "this clone has no origin to push to"
    repo=$(github_repo "$origin") || die "origin, $origin, isn't a repository on GitHub"
    gh auth status --hostname "${repo%%/*}" >/dev/null 2>&1 ||
        die "gh isn't signed in to ${repo%%/*}: run gh auth login"
    say "Fetching $origin"
    git_gh fetch --quiet --tags origin || die "couldn't fetch $origin"
    if git rev-parse --verify --quiet refs/remotes/origin/main >/dev/null &&
        ! git merge-base --is-ancestor refs/remotes/origin/main HEAD; then
        die "origin's main has commits this main lacks: pull them first"
    fi
    tag=v$version
    if git rev-parse --verify --quiet "refs/tags/$tag" >/dev/null; then
        die "$tag exists already"
    fi
    newest=$(git tag -l 'v*' | sed -n 's/^v\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)$/\1/p' |
        by_version | tail -n 1)
    if [ -n "$newest" ] && ! after "$version" "$newest"; then
        die "the newest release is $newest, and $version doesn't come after it"
    fi
    say "Running make test lint"
    # Without the variables make release was given, which make would hand on to the tests.
    (unset MAKEFLAGS MFLAGS VERSION REV NOTES && make test lint) || die "make test lint failed"
}

by_version() { sort -t . -k 1,1n -k 2,2n -k 3,3n; }

# Whether version $1 comes after version $2, each number compared as a number.
after() {
    [ "$1" != "$2" ] && [ "$(printf '%s\n%s\n' "$1" "$2" | by_version | tail -n 1)" = "$1" ]
}

# The [HOST/]OWNER/REPO that gh names the repository at the address $1 by, if it is on GitHub.
github_repo() {
    case $1 in
    https://* | ssh://*) path=${1#*://} ;;
    *@*:*) path=$(say "${1#*@}" | sed 's|:|/|') ;;
    *) return 1 ;;
    esac
    path=${path#*@}
    path=${path%/}
    path=${path%.git}
    case $path in
    */*/*/*) return 1 ;;
    ?*/?*/?*) say "$path" ;;
    *) return 1 ;;
    esac
}

# git with gh's credentials, which reach GitHub with no credential helper set up.
git_gh() {
    git -c credential.helper= -c 'credential.helper=!gh auth git-credential' "$@"
}

draft_notes() {
    if [ -z "$newest" ]; then
        say "The first release."
        return
    fi
    changes=$(git log --reverse --format=%s "v$newest..HEAD" | awk '
        match($0, /^(feat|fix|perf)(\([^)]*\))?!?: +/) {
            rest = substr($0, RLENGTH + 1)
            print "- " toupper(substr(rest, 1, 1)) substr(rest, 2)
        }')
    say "${changes:-No changes users will notice.}"
}

ask() {
    [ "$assume_yes" = 0 ] || return 0
    printf '%s [y/N] ' "$1" >/dev/tty
    read -r answer </dev/tty || answer=""
    case $answer in
    [yY]*) return 0 ;;
    *) return 1 ;;
    esac
}

release() {
    if [ "$current" != "$version" ]; then
        sed "s/^__version__ = \".*\"\$/__version__ = \"$version\"/" \
            src/media_tagger/__init__.py >"$work/init.py"
        cat "$work/init.py" >src/media_tagger/__init__.py
        awk -v release="    <release version=\"$version\" date=\"$(date -u +%Y-%m-%d)\"/>" \
            '{ print } /^  <releases>$/ { print release }' "$metainfo" >"$work/metainfo.xml"
        cat "$work/metainfo.xml" >"$metainfo"
        git commit --quiet --message "chore(release): $version" -- \
            src/media_tagger/__init__.py "$metainfo"
    fi
    git tag --annotate --message "Media Tagger $version" "$tag"
    say "Pushing main and $tag to $origin"
    if ! git_gh push --atomic origin main "refs/tags/$tag"; then
        git tag --delete "$tag" >/dev/null
        die "couldn't push to $origin, so nothing is released: run this again once it works"
    fi
    say "Publishing the release"
    gh release create "$tag" --repo "$repo" --verify-tag --latest --title "Media Tagger $version" \
        --notes-file "$work/notes.md" scripts/install.sh ||
        die "$tag is pushed, but its release isn't published. Publish it with:
  gh release create $tag --repo $repo --verify-tag --latest --title \"Media Tagger $version\" \
--notes-file NOTES scripts/install.sh"
    say "Released Media Tagger $version."
}

main "$@"
