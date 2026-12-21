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
```

The package is not installed in the env: pytest finds it through `pythonpath = ["src"]`.

## Layering

`core` (no Qt) -> `media` -> `theme` -> `ui` -> `app`. `tests/test_layering.py` holds the
modules that must never import Qt; a new Qt-free module goes on that list.

## Rules the code keeps

- **Storage.** Nothing is written until the first edit, so viewing leaves no trace.
  `tags.jsonl` is append-only and folded last-line-wins; undo appends, never rewrites.
  Every whole-file write goes through `core/atomic.write_text_atomic`. A read-only media
  folder falls back to `paths.data_dir() / "workspaces"`.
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
  digit keys tag instead of typing.
- **Library filter.** Filter changes go through `_rows_filter_change()`
  (`beginFilterChange`/`endFilterChange(Direction.Rows)`, PySide6 6.10+). The current and
  selected files stay pinned, visible under any filter.
- **Crop rules.** `core/crop.py` checks a rule's syntax tree against a whitelist and walks
  it itself; nothing reaches `eval`. A rule is a view setting, kept per folder in
  `settings.ini`, so view-only windows can crop and the media folder sees no write. The
  canvas runs it once per frame size, and a size it fails on shows whole.
- **Themes.** `ThemeManager.set_appearance` debounces; pass `immediate=True` when the
  change must show now.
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
- The install script's tests run it without a terminal, so its questions take their
  defaults. A real install downloads Qt: try one by hand in a throwaway home, with HEAD
  served where GitHub keeps its archive of main (git names the commit in the zip's comment,
  as GitHub does). Updates need GitHub's API, which this doesn't serve.

  ```bash
  web=<dir>/web/o/media-tagger/archive/refs/heads && mkdir -p "$web"
  git archive --format=zip --prefix=media-tagger-main/ -o "$web/main.zip" HEAD
  python3 -m http.server -b 127.0.0.1 -d <dir>/web 8000 &
  env -i HOME=<dir>/home PATH=/usr/bin:/bin \
      MEDIA_TAGGER_REPO=http://127.0.0.1:8000/o/media-tagger sh scripts/install.sh
  ```
- `tests/fake_github.py` stands in for GitHub on localhost (API under `/api/v3`, archives
  that redirect like codeload), for the install and its updates.

## Packaging

- `media-tagger --install-desktop`, Help > Add Media Tagger to the app menu and
  `scripts/install-desktop.sh` write the menu entry for the installation that runs
  (`desktop.launch_command`). The bin/ launcher passes its path in `MEDIA_TAGGER_EXEC`,
  main.py its whole command line.
- `scripts/install.sh` is the user install, without sudo: GitHub's snapshot of main at
  `update.install_source()` (the script repeats that path), a venv beside it,
  `~/.local/bin/media-tagger` and the menu entry. It never clones, even where git is
  installed: it downloads GitHub's archive of main with curl or wget, and
  `update.install_archive` installs it (git names the commit in a zip's comment). pip
  builds a folder in place, so it gets a copy. The install writes
  `<venv>/media-tagger-install.json` (`repo` and `commit`), which `update.detect()` reads
  to tell how the app was installed. A record from a clone install names a `clone` instead
  and reads as unrecorded; running the script again makes that install a snapshot.
- Updates ask GitHub's API, which allows 60 unauthenticated requests an hour: a check asks
  for the newest sha, and compares only when it moved. Requests send only
  `media-tagger/<version>` as the User-Agent.
- `update.py` (Qt-free) is behind Help > Update and `--update`. A checkout only
  fast-forwards and refuses to touch local work; the user install downloads the new
  snapshot; the package and pip copies get the steps to follow by hand.
- `packaging/media-tagger.spec` keeps system libraries out of the PyInstaller bundle;
  `packaging/deb_depends.py` turns what the bundle loads into `Depends` with
  dpkg-shlibdeps. Bundling a system library (glibc's libmvec, OpenSSL) pins the package
  to one release and cuts it off from security updates.
