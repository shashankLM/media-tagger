# Media Tagger: notes for working on the code

PySide6 desktop app that tags images and videos per file. Its own git repo inside
`my_repo/apps/`.

## Commands

```bash
PY=$(scripts/env-python.sh)     # the py311 conda env's Python, else python3; or name an env
make test                       # pytest, offscreen (tests/conftest.py sets QT_QPA_PLATFORM)
make lint                       # ruff check + format --check on src, tests, packaging, main.py
make bin && bin/media-tagger    # run this checkout
python main.py                  # the same, with any Python that has PySide6
make deb                        # dist/*.deb; slow, run it in the background
make install                    # this checkout as your user install; REV=HEAD: its commit
make install VERSION=0.1.0      # a release as your user install
make release VERSION=0.2.0      # tag main, push it with the tag, publish (needs gh)
```

The package is not installed in the env: pytest finds it through `pythonpath = ["src"]`.

## Layering

`core` (no Qt) -> `media` -> `theme` -> `ui` -> `app`. `tests/test_layering.py` holds the
modules that must never import Qt; a new Qt-free module goes on that list.

## Rules the code keeps

- **Storage.** Nothing is written until the first edit, so viewing leaves no trace.
  `tags.jsonl` is append-only and folded last-line-wins; undo appends, never rewrites.
  Every whole-file write goes through `core/atomic.write_text_atomic`. A read-only media
  folder falls back to `paths.data_dir() / "workspaces"`. A log whose header names a newer
  version opens read-only (`Folded.newer`), a newer tag set is refused, and the default tag
  set isn't saved over a newer one: the user install can go back to an older release, which
  mustn't misread or lose them. So a log stays at version 1 until its first comment, which
  `TagLog.append` writes after a version-2 header: releases up to 0.4.0 open it read-only.
- **Tag root.** A folder inside one with tag data uses that data: `workspace.tag_root`
  finds the nearest at or above it. `Workspace.root` is that folder, which every key is
  relative to; `Workspace.folder` is the one opened, which the title, recent folders, crop
  rules and export names follow. Pick files by path (`Workspace.item_at`), not by a key
  made from the folder opened.
- **One editing window per folder.** The open worker takes the tag root's lock
  (`ui/folder_lock.py`, in the runtime folder) before it reads the log. Without the lock
  the workspace is `read_only` and raises `ReadOnlyError` on any write. The window's
  `_view_only` is the user's toggle or that; a new edit path must check it.
- **Sizing.** No raw pixel sizes in widgets: ask `theme.metrics.px()` (or `pad()` for
  spacing) so interface zoom and density reach everything.
- **Keys.** Actions live on the main window. Line edits claim Return, Enter and Escape
  through `ui/keys.keep_keys`. The filter and add-tag fields take `ClickFocus`, so the
  digit keys tag instead of typing. The comment box claims Enter with any modifiers and
  Escape itself (`ui/comments.py`), and Tab leaves it.
- **Comments** are only added; undo takes one back. Text left in the comment box goes to
  the files it was typed for (`MainWindow._comment_on`) when the panel moves on or the keys
  leave the box. A new path that locks the window or replaces its workspace calls
  `_save_comment_draft()` first, as opening does before the log is read again.
- **Library filter.** Filter changes go through `_rows_filter_change()`
  (`beginFilterChange`/`endFilterChange(Direction.Rows)`, PySide6 6.10+). The current and
  selected files stay pinned, visible under any filter.
- **Crop rules.** `core/crop.py` checks a rule's syntax tree against a whitelist and walks
  it itself; nothing reaches `eval`. A rule is a view setting, kept per folder in
  `settings.ini`, so view-only windows can crop and the media folder sees no write. The
  canvas runs it once per frame size, and a size it fails on shows whole.
- **Themes.** `ThemeManager.set_appearance` debounces; pass `immediate=True` when the
  change must show now.
- **Video player.** The window gets its player from `media/playback.make_player`, never
  `VideoPlayer` itself: where Qt Multimedia can't be imported (Qt 6.12 without libva), a
  `NoVideoPlayer` stands in, so pictures still show and a video names the library to
  install. A new `VideoPlayer` member needs one on the stand-in; `tests/test_playback.py`
  checks that they answer alike.
- **Settings and reset.** Every settings write goes through `Settings._set`/`_remove`.
  Help > Reset calls `discard()`, which drops unwritten values and turns writes off, then
  removes the parts in `core/reset.py`. Tags and the cache's lock folder are never among
  them.
- **User guide.** Help > User guide shows `resources/user-guide.md`, a page per `#`
  heading. Write keys as `{key:<action id>}` and places as `{path:<name>}`, inside code,
  never spelled out: shortcuts and XDG folders differ per person. `tests/test_guide.py`
  renders every page and checks its links.

## Tests

- Hold windows in a fixture: `qtbot.addWidget` keeps only a weak reference.
- Key tests need an active window: `with qtbot.waitActive(window): window.show()`.
- Use the `theme` fixture from `conftest.py`. It flushes deferred deletes before clearing
  the app style sheet; without that, Qt's style-sheet cache can touch freed widgets and
  crash a later test.
- `isolated_home` (autouse) points HOME and the XDG folders at a temp dir.
- `without_libva` makes Qt Multimedia's import fail as Qt 6.12's does without libva. `apt`
  runs a test twice, with apt-get on PATH and without; PATH is that one folder then.
- The install script's tests run it without a terminal, so its questions take their
  defaults; `_on_terminal` gives it one, in plain output unless the test empties `NO_COLOR`.
  A real install downloads Qt: try one by hand in a throwaway home, as a local build of this
  checkout (`make install` does the same in your own home). The cache it names keeps that to
  once: without one, pip keeps none. Downloading a release needs one on GitHub.

  ```bash
  env -i HOME=<dir>/home PATH=/usr/bin:/bin PIP_CACHE_DIR=$HOME/.cache/pip \
      sh scripts/install.sh --local
  ```
- `tests/venv_stand_in.py` makes the venv whose pip only takes notes: it installs the package
  and dist-infos for it and PySide6 6.11.3, no Qt, and a program that runs the real CLI, and
  answers `pip check` (failing while `pip-check-fails` is in the venv) and `pip list`; each
  install's options and `PIP_NO_CACHE_DIR` go to `pip-runs.json`. So the install's own checks
  run for real in it. The install script's tests stand python3 in (`_python_saying`: the
  version it claims, venvs with that pip), and uv (noting its runs after the `UV_` settings it
  got, and answering `python dir` and `python uninstall`) and astral.sh's installer, through a
  curl that passes other addresses on.
- `tests/fake_github.py` stands in for GitHub on localhost (API under `/api/v3`, releases,
  tag archives that redirect like codeload), for the install and its updates.
- `tests/test_release_script.py` runs `scripts/release.sh` on a clone whose GitHub origin
  git sends to a bare repository (`url.<path>.insteadOf`), with a stand-in for gh.

## Packaging

- `media-tagger --install-desktop`, Help > Add Media Tagger to the app menu and
  `scripts/install-desktop.sh` write the menu entry for the installation that runs
  (`desktop.launch_command`). The bin/ launcher passes its path in `MEDIA_TAGGER_EXEC`,
  main.py its whole command line.
- `scripts/install.sh` is the user install, without sudo: a release's files at
  `update.install_source()` (the script repeats that path), a venv beside it,
  `~/.local/bin/media-tagger` and the menu entry. It never clones, even where git is
  installed: it finds the newest release through the `releases/latest` redirect (no API)
  or takes `MEDIA_TAGGER_VERSION`, downloads the tag's archive with curl or wget, and
  hands it to that release's own `update.install_archive` (git names the commit in a zip's
  comment). So `install-archive ARCHIVE REPO [--version VERSION] [--local COMMIT]` must keep
  working in every release. pip builds a folder in place, so it gets a copy. The install writes
  `<venv>/media-tagger-install.json` (`repo`, `version`, `commit`; `local` for a local
  build), which `update.detect()` reads to tell how the app was installed. A record from
  before releases has no version: it reads as the version running, from its `repo` or its
  clone's origin. Their script hands over `install CLONE`, which `update.install_clone` keeps.
- `install.sh --local[=REV]` (`make install`) packs the clone it runs from with
  `git archive`: the working tree through an index of its own, or a commit. The newest
  release always counts as an update for a local build.
- Run over the release it would install, install.sh looks the install over and repairs only
  what it lacks: the venv (Python 3.11 to 3.14 with pip), `update check-packages VERSION`
  (the release's dist, PySide6 below `_QT_BELOW`, `pip check`), the program, the release
  copy, the link, the menu entry, `update libraries --check`. Packages out of order get a new
  venv; a missing program or release copy, install-archive again in the same venv;
  libxcb-cursor, `update libraries`. With nothing to repair it says so and offers a reinstall
  in a new venv, default no; `--reinstall` asks with default yes, and `--yes` takes each
  question's default. Another release goes into the venv there, made again when the new
  release's check-packages then finds its packages out of order, as Qt 6.12 left them. The
  checks run the installed release's code, so `check-packages` and `libraries [--check]` must
  keep working too; releases from before them exit 2, which reads as nothing found.
- install.sh shows a line a step (`step`: `==> …`, as the step starts), paths under HOME as
  `~`, and how to start, update and remove the app only after a first install; URLs, paths,
  the venv's Python and why a venv is made again go to the log alone (`note`). Colors go out
  only when stdout and stderr are both terminals, without `NO_COLOR` or `TERM=dumb`. Every
  tool's full output goes to a log it makes with mktemp in `${TMPDIR:-/tmp}`, the script's own
  lines timed, named at the end of a run that changed something or failed and removed
  otherwise. install-archive gets the path in `MEDIA_TAGGER_INSTALL_LOG`
  (`update.INSTALL_LOG`) and writes pip's verbose output and its own lines there, leaving the
  terminal the libraries it added or found missing, and errors. Older releases ignore it and
  show pip.
- The user install stays below Qt 6.12 (`update._QT_REQUIREMENT`, handed to pip beside the
  release): 6.12's libQt6Multimedia links libva, which Ubuntu 22.04 and 24.04 desktops don't
  ship, so the app wouldn't start there; 6.11 reaches libva through Qt's stubs. pyproject
  keeps `PySide6>=6.10` for conda and the .deb. 6.11 takes Python up to 3.14, so install.sh
  makes the venv with 3.11 to 3.14: move both bounds together.
- After an install or `--update`, `update.missing_libraries()` runs ldd on the Qt files pip
  installed and names the system libraries it can't find, by what needs them, with the apt
  command (`core/system_libs.py`). PySide6's wheels need glibc 2.34: Ubuntu 22.04 and newer.
- Default Ubuntu desktops lack libxcb-cursor0, which Qt's X11 plugin links. Before that
  report, `update.add_xcb_cursor()` puts the library of the system's own package in the venv's
  `PySide6/Qt/lib`, where the plugin looks first: `system_libs.fetch` runs `apt-get download`
  and `dpkg-deb -x`, no root. Each install fetches it again while dpkg lacks the package, and
  drops it once dpkg has it. Only this library: what it needs ships on Ubuntu desktops, and a
  copy of a GL or EGL library would break the drivers'.
- install.sh makes the venv with uv, on a Python of uv's own (`UV_PYTHON_PREFERENCE=
  only-managed`) that apt or conda changing theirs can't break: the uv on PATH, in
  `~/.local/bin` or `~/.cargo/bin`, or one it downloads from astral.sh, which the summary
  before its question lists. python3 makes it only when uv can't be had (Ubuntu 22.04 and
  24.04 desktops have no python3-venv); `MEDIA_TAGGER_PYTHON` names one instead. A uv it
  downloads leaves `downloaded-uv` beside the venv: --uninstall then asks, default yes, to
  remove that uv, uvx, its installer's receipt and the Python the venv runs on (pyvenv.cfg's
  `home`, when it is in `uv python dir`), and never anything else of uv's. A uv kept is the
  user's from then on.
- The install keeps no cache of what it downloads (Qt alone is a few hundred MB): install.sh
  exports `PIP_NO_CACHE_DIR` and `UV_NO_CACHE`, which reach every release's pip, and
  `update._pip_install` passes `--no-cache-dir`, for in-app updates. A cache named in
  `PIP_CACHE_DIR` or `UV_CACHE_DIR` is used. uv copies pip into the venv (`UV_LINK_MODE=copy`)
  rather than link it to a cache that may go.
- Updates ask GitHub's API, which allows 60 unauthenticated requests an hour: a check asks
  for `releases/latest`, a typed version for `releases/tags/vX`, one request each. Requests
  send only `media-tagger/<version>` as the User-Agent.
- `update.py` (Qt-free) is behind Help > Update and `--update`, which say whether there is
  an update and never list versions. A checkout only fast-forwards and refuses
  to touch local work; the user install moves to the newest release and never back by
  itself, or installs the release the user types; the package and pip copies get the steps
  to follow by hand.
- `scripts/release.sh` (`make release VERSION=…`) makes a release: it sets `__version__`
  (pyproject reads it from there), tags, pushes main and the tag atomically and publishes
  with gh, attaching install.sh, which the README's one-liner downloads from the newest
  release. A version must come after every release's, or `releases/latest` would go back.
- `packaging/media-tagger.spec` keeps system libraries out of the PyInstaller bundle;
  `packaging/deb_depends.py` turns what the bundle loads into `Depends` with
  dpkg-shlibdeps. Bundling a system library (glibc's libmvec, OpenSSL) pins the package
  to one release and cuts it off from security updates.
