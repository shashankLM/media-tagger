"""scripts/release.sh, on a clone whose origin is a bare repository standing in for GitHub,
with a stand-in for gh and a Makefile whose tests only take notes: nothing reaches GitHub.
The script runs in a session of its own, without a terminal, so it needs --yes."""

from __future__ import annotations

import datetime
import json
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from unittest.mock import ANY
from xml.etree import ElementTree

import pytest

from media_tagger import __version__

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release.sh"
GITHUB = "https://github.com/someone/media-tagger.git"
REPO = "github.com/someone/media-tagger"

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="the script runs make")

_GH_STAND_IN = """\
#!{python}
import json, os, shutil, sys

args = sys.argv[1:]
with open(os.environ["GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")
if args[:2] == ["auth", "status"]:
    sys.exit(int(os.environ.get("GH_SIGNED_OUT", "0")))
if args[:2] == ["release", "create"]:
    shutil.copy(args[args.index("--notes-file") + 1], os.environ["GH_NOTES"])
    sys.exit(int(os.environ.get("GH_RELEASE_FAILS", "0")))
sys.exit(f"no stand-in for gh {{args}}")
"""

_METAINFO = """\
<?xml version="1.0" encoding="UTF-8"?>
<component type="desktop-application">
  <id>media-tagger</id>
  <releases>
    <release version="0.1.0" date="2026-12-20"/>
  </releases>
</component>
"""

_MAKEFILE = """\
release:
\t@sh scripts/release.sh $(VERSION) --yes
test:
\t@touch "$$TESTS_RAN"
\t@[ -z "$$TESTS_FAIL" ]
\t@[ -z "$(VERSION)$(NOTES)" ] || { echo "the tests got $(VERSION) $(NOTES)"; exit 1; }
lint:
\t@true
"""


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Tester")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "tester@example.com")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


class Clone:
    """A clone of Media Tagger 0.1.0 whose origin is on GitHub, as far as the script can
    tell: git sends it to a bare repository instead."""

    def __init__(self, root: Path, origin: str = GITHUB) -> None:
        self.origin = root / "origin.git"
        self.path = root / "clone"
        self.gh_log = root / "gh.log"
        self.notes = root / "notes.md"
        self.tests_ran = root / "tests-ran"
        tools = root / "tools"
        tools.mkdir()
        gh = tools / "gh"
        gh.write_text(_GH_STAND_IN.format(python=sys.executable), encoding="utf-8")
        gh.chmod(0o755)
        self.env = {
            "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
            "GH_LOG": str(self.gh_log),
            "GH_NOTES": str(self.notes),
            "TESTS_RAN": str(self.tests_ran),
        }
        files = {
            "src/media_tagger/__init__.py": '"""Media Tagger."""\n\n__version__ = "0.1.0"\n',
            "scripts/release.sh": SCRIPT.read_text(encoding="utf-8"),
            "scripts/install.sh": "#!/bin/sh\n",
            "packaging/media-tagger.metainfo.xml": _METAINFO,
            "Makefile": _MAKEFILE,
        }
        for name, content in files.items():
            path = self.path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        for repository in (["--bare", str(self.origin)], [str(self.path)]):
            init = ["git", "init", "--quiet", "--initial-branch", "main", *repository]
            subprocess.run(init, check=True)
        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", "feat: tag media")
        self.git("remote", "add", "origin", origin)
        self.git("config", f"url.{self.origin}.insteadOf", origin)
        self.git("push", "--quiet", "origin", "main")

    def git(self, *args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(self.path), *args], capture_output=True, text=True, check=True
        )
        return result.stdout.strip()

    def on_origin(self, ref: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(self.origin), "rev-parse", "--verify", "--quiet", ref],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip()

    def origin_refs(self) -> str:
        return subprocess.run(
            ["git", "-C", str(self.origin), "for-each-ref"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def commit(self, message: str) -> str:
        with (self.path / "changes.txt").open("a", encoding="utf-8") as changes:
            changes.write(f"{message}\n")
        self.git("add", "changes.txt")
        self.git("commit", "--quiet", "--message", message)
        return self.git("rev-parse", "HEAD")

    def released(self, version: str) -> None:
        """A release from before, tagged on origin too."""
        self.git("tag", "--annotate", "--message", f"Media Tagger {version}", f"v{version}")
        self.git("push", "--quiet", "origin", f"refs/tags/v{version}")

    def release(
        self, *args: str, cwd: Path | None = None, **env: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["sh", str(self.path / "scripts" / "release.sh"), *args],
            cwd=cwd or self.path,
            env={**os.environ, **self.env, **env},
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
            start_new_session=True,
        )

    def gh_calls(self) -> list[list[str]]:
        if not self.gh_log.exists():
            return []
        lines = self.gh_log.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]


@pytest.fixture
def clone(tmp_path: Path) -> Clone:
    return Clone(tmp_path)


def _created(version: str) -> list[str]:
    return [
        *("release", "create", f"v{version}", "--repo", REPO, "--verify-tag", "--latest"),
        *("--title", f"Media Tagger {version}", "--notes-file", ANY, "scripts/install.sh"),
    ]


@pytest.mark.parametrize(
    "origin",
    [
        GITHUB,
        "git@github.com:someone/media-tagger.git",
        "ssh://git@github.com/someone/media-tagger/",
    ],
    ids=["https", "scp", "ssh"],
)
def test_it_tags_main_pushes_it_and_publishes_the_release_with_the_install_script(
    tmp_path: Path, origin: str
) -> None:
    clone = Clone(tmp_path, origin)
    head = clone.git("rev-parse", "HEAD")
    result = clone.release("0.1.0", "--yes")
    assert result.returncode == 0, result.stderr
    assert clone.tests_ran.exists()
    assert "This releases Media Tagger 0.1.0:\n  tags main as v0.1.0\n" in result.stdout
    assert result.stdout.endswith("Released Media Tagger 0.1.0.\n")
    assert clone.git("rev-parse", "HEAD") == head
    assert clone.git("cat-file", "-t", "v0.1.0") == "tag"
    assert clone.git("tag", "--list", "--format=%(subject)", "v0.1.0") == "Media Tagger 0.1.0"
    assert clone.on_origin("v0.1.0^{commit}") == head
    assert clone.gh_calls() == [["auth", "status", "--hostname", "github.com"], _created("0.1.0")]
    assert clone.notes.read_text(encoding="utf-8") == "The first release.\n"


def test_the_first_push_to_an_empty_origin_takes_main_with_it(clone: Clone) -> None:
    subprocess.run(
        ["git", "-C", str(clone.origin), "update-ref", "-d", "refs/heads/main"], check=True
    )
    clone.git("update-ref", "-d", "refs/remotes/origin/main")
    result = clone.release("0.1.0", "--yes")
    assert result.returncode == 0, result.stderr
    assert clone.on_origin("main") == clone.git("rev-parse", "HEAD")


def test_make_release_keeps_its_variables_from_the_tests(clone: Clone) -> None:
    result = subprocess.run(
        ["make", "--no-print-directory", "release", "VERSION=0.2.0", "NOTES=unused.md"],
        cwd=clone.path,
        env={**os.environ, **clone.env},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        start_new_session=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert clone.on_origin("v0.2.0")


def test_it_finds_the_checkout_whatever_cdpath_says(clone: Clone, tmp_path: Path) -> None:
    (tmp_path / "decoy" / "scripts").mkdir(parents=True)
    result = subprocess.run(
        ["sh", "scripts/release.sh", "0.1.0", "--yes"],
        cwd=clone.path,
        env={**os.environ, **clone.env, "CDPATH": str(tmp_path / "decoy")},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        start_new_session=True,
    )
    assert result.returncode == 0, result.stderr
    assert clone.on_origin("v0.1.0")


def test_a_new_version_is_committed_and_the_notes_list_what_users_notice(clone: Clone) -> None:
    clone.released("0.1.0")
    clone.commit("feat(update): install a release the user names")
    clone.commit("docs: explain releases")
    clone.commit("fix: keep the window's size")
    clone.commit("perf(scan)!: read each folder once")
    result = clone.release("v0.2.0", "--yes")
    assert result.returncode == 0, result.stderr
    assert "  commits the version, 0.2.0, in place of 0.1.0\n" in result.stdout
    assert clone.git("log", "-1", "--format=%s") == "chore(release): 0.2.0"
    changed = clone.git("show", "--format=", "--name-only").splitlines()
    assert changed == ["packaging/media-tagger.metainfo.xml", "src/media_tagger/__init__.py"]
    init = (clone.path / "src" / "media_tagger" / "__init__.py").read_text(encoding="utf-8")
    assert init == '"""Media Tagger."""\n\n__version__ = "0.2.0"\n'
    metainfo = (clone.path / "packaging" / "media-tagger.metainfo.xml").read_text("utf-8")
    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    assert metainfo == _METAINFO.replace(
        "  <releases>\n", f'  <releases>\n    <release version="0.2.0" date="{today}"/>\n'
    )
    head = clone.git("rev-parse", "HEAD")
    assert clone.on_origin("main") == head == clone.on_origin("v0.2.0^{commit}")
    assert clone.notes.read_text(encoding="utf-8") == (
        "- Install a release the user names\n- Keep the window's size\n- Read each folder once\n"
    )
    assert clone.git("status", "--porcelain") == ""


def test_notes_say_when_users_notice_nothing_or_are_the_ones_given(
    clone: Clone, tmp_path: Path
) -> None:
    clone.released("0.1.0")
    clone.commit("docs: explain releases")
    assert clone.release("0.1.1", "--yes").returncode == 0
    assert clone.notes.read_text(encoding="utf-8") == "No changes users will notice.\n"
    clone.commit("fix: mend a thing")
    (tmp_path / "mine.md").write_text("Written by hand.\n", encoding="utf-8")
    result = clone.release("0.1.2", "--yes", "--notes", "mine.md", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert clone.notes.read_text(encoding="utf-8") == "Written by hand.\n"
    assert "Its notes:\n  Written by hand.\n" in result.stdout


def test_versions_compare_number_by_number(clone: Clone) -> None:
    clone.released("0.9.0")
    assert clone.release("0.10.0", "--yes").returncode == 0
    result = clone.release("0.9.1", "--yes")
    assert result.returncode == 1
    assert "the newest release is 0.10.0, and 0.9.1 doesn't come after it" in result.stderr


def _on_a_branch(clone: Clone) -> None:
    clone.git("checkout", "--quiet", "-b", "feature/more")


def _changed(clone: Clone) -> None:
    with (clone.path / "Makefile").open("a", encoding="utf-8") as makefile:
        makefile.write("# changed\n")


def _new_file(clone: Clone) -> None:
    (clone.path / "draft.txt").write_text("not added\n", encoding="utf-8")


def _no_version(clone: Clone) -> None:
    (clone.path / "src" / "media_tagger" / "__init__.py").write_text('"""Media Tagger."""\n')
    clone.git("commit", "--quiet", "--all", "--message", "refactor: lose the version")


def _no_releases(clone: Clone) -> None:
    metainfo = clone.path / "packaging" / "media-tagger.metainfo.xml"
    metainfo.write_text('<component type="desktop-application"/>\n', encoding="utf-8")
    clone.git("commit", "--quiet", "--all", "--message", "refactor: lose the releases")


def _not_on_github(clone: Clone) -> None:
    clone.git("remote", "set-url", "origin", str(clone.origin))


def _not_a_repository(clone: Clone) -> None:
    clone.git("remote", "set-url", "origin", "https://github.com/someone")


def _behind_origin(clone: Clone) -> None:
    clone.commit("fix: mend a thing")
    clone.git("push", "--quiet", "origin", "main")
    clone.git("reset", "--quiet", "--hard", "HEAD~1")


def _tagged(clone: Clone) -> None:
    clone.git("tag", "v0.2.0")


def _tagged_on_origin(clone: Clone) -> None:
    clone.released("0.2.0")
    clone.git("tag", "--delete", "v0.2.0")


def _released_later(clone: Clone) -> None:
    clone.released("0.3.0")


@pytest.mark.parametrize(
    ("arrange", "args", "env", "message"),
    [
        (None, ["0.2", "--yes"], {}, "0.2 isn't a version, such as 0.2.0"),
        (None, ["0.2.00", "--yes"], {}, "0.2.00 isn't a version"),
        (None, ["0.2.0"], {}, "there is no terminal to ask on: run it again with --yes"),
        (_on_a_branch, ["0.2.0", "--yes"], {}, "releases come from main: check it out"),
        (_changed, ["0.2.0", "--yes"], {}, "commit or stash the changes first"),
        (_new_file, ["0.2.0", "--yes"], {}, "commit or stash the changes first"),
        (_no_version, ["0.2.0", "--yes"], {}, "__init__.py doesn't say its __version__"),
        (_no_releases, ["0.2.0", "--yes"], {}, "metainfo.xml has no <releases> to list it in"),
        (_not_on_github, ["0.2.0", "--yes"], {}, "origin.git, isn't a repository on GitHub"),
        (_not_a_repository, ["0.2.0", "--yes"], {}, "someone, isn't a repository on GitHub"),
        (None, ["0.2.0", "--yes"], {"GH_SIGNED_OUT": "1"}, "gh isn't signed in to github.com"),
        (_behind_origin, ["0.2.0", "--yes"], {}, "origin's main has commits this main lacks"),
        (_tagged, ["0.2.0", "--yes"], {}, "v0.2.0 exists already"),
        (_tagged_on_origin, ["0.2.0", "--yes"], {}, "v0.2.0 exists already"),
        (_released_later, ["0.2.0", "--yes"], {}, "the newest release is 0.3.0, and 0.2.0"),
        (None, ["0.2.0", "--yes"], {"TESTS_FAIL": "1"}, "make test lint failed"),
    ],
    ids=[
        "not a version",
        "leading zero",
        "no terminal",
        "on a branch",
        "changes",
        "new file",
        "no version",
        "no releases",
        "not on GitHub",
        "not a repository",
        "gh signed out",
        "behind origin",
        "tagged",
        "tagged on origin",
        "released later",
        "tests fail",
    ],
)
def test_it_refuses_before_changing_anything(
    clone: Clone,
    arrange: Callable[[Clone], None] | None,
    args: list[str],
    env: dict[str, str],
    message: str,
) -> None:
    if arrange is not None:
        arrange(clone)
    head = clone.git("rev-parse", "HEAD")
    status = clone.git("status", "--porcelain")
    on_origin = clone.origin_refs()
    result = clone.release(*args, **env)
    assert result.returncode == 1
    assert message in result.stderr
    assert clone.git("rev-parse", "HEAD") == head
    assert clone.git("status", "--porcelain") == status
    assert clone.origin_refs() == on_origin
    assert all(call[0] != "release" for call in clone.gh_calls())


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
def test_saying_no_changes_nothing(clone: Clone) -> None:
    head = clone.git("rev-parse", "HEAD")
    result = subprocess.run(
        ["script", "-qec", f"sh {shlex.quote('scripts/release.sh')} 0.2.0", "/dev/null"],
        cwd=clone.path,
        input="n\n",
        env={**os.environ, **clone.env},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout
    assert "Release Media Tagger 0.2.0? [y/N]" in result.stdout
    assert "Nothing was changed." in result.stdout
    assert clone.git("rev-parse", "HEAD") == head
    assert not clone.git("tag", "--list")
    assert all(call[0] != "release" for call in clone.gh_calls())


def test_a_push_that_fails_releases_nothing_and_can_be_tried_again(clone: Clone) -> None:
    hook = clone.origin / "hooks" / "update"
    hook.write_text('#!/bin/sh\n[ "$1" != refs/heads/main ]\n', encoding="utf-8")
    hook.chmod(0o755)
    on_origin = clone.origin_refs()
    result = clone.release("0.2.0", "--yes")
    assert result.returncode == 1
    assert f"couldn't push to {GITHUB}, so nothing is released" in result.stderr
    assert not clone.git("tag", "--list")
    assert clone.origin_refs() == on_origin
    assert all(call[0] != "release" for call in clone.gh_calls())
    committed = clone.git("rev-parse", "HEAD")
    assert clone.git("log", "-1", "--format=%s") == "chore(release): 0.2.0"
    hook.unlink()
    result = clone.release("0.2.0", "--yes")
    assert result.returncode == 0, result.stderr
    assert clone.git("rev-parse", "HEAD") == committed
    assert clone.on_origin("main") == committed == clone.on_origin("v0.2.0^{commit}")


def test_a_release_that_fails_to_publish_says_how_to_publish_it(clone: Clone) -> None:
    result = clone.release("0.1.0", "--yes", GH_RELEASE_FAILS="1")
    assert result.returncode == 1
    assert clone.on_origin("v0.1.0")
    assert (
        "v0.1.0 is pushed, but its release isn't published. Publish it with:\n"
        f"  gh release create v0.1.0 --repo {REPO} --verify-tag --latest "
        '--title "Media Tagger 0.1.0" --notes-file NOTES scripts/install.sh\n'
    ) in result.stderr


@pytest.mark.parametrize(
    ("variables", "command"),
    [
        (["VERSION=0.2.0"], "sh scripts/release.sh 0.2.0"),
        (["VERSION=0.2.0", "NOTES=notes.md"], "sh scripts/release.sh 0.2.0 --notes notes.md"),
    ],
)
def test_make_release_runs_the_script(variables: list[str], command: str) -> None:
    result = subprocess.run(
        ["make", "--no-print-directory", "-n", "-C", str(ROOT), "release", *variables],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == command


def test_the_metainfo_lists_this_version_as_the_newest_release() -> None:
    metainfo = ElementTree.parse(ROOT / "packaging" / "media-tagger.metainfo.xml")
    newest = metainfo.find("releases/release")
    assert newest is not None and newest.get("version") == __version__


def test_the_package_takes_the_version_a_release_sets() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in project["project"]
    assert "version" in project["project"]["dynamic"]
    version = project["tool"]["setuptools"]["dynamic"]["version"]
    assert version == {"attr": "media_tagger.__version__"}
