# Media Tagger

Tag images and videos at the file level, from the keyboard. Pictures and videos share one
list, and a file can carry several tags. Open a folder and tag nothing, and it is a plain
viewer: nothing is written until the first tag.

**Contents:** [Install](#install) · [Using it](#using-it) · [Keys](#keys) ·
[Crop rules](#crop-rules) · [Looks](#looks) · [Where things are kept](#where-things-are-kept) ·
[Development](#development)

## Install

Pick one way to run it. They all share the same settings and tags, which live in your home
folder and next to the media rather than with the app
([Where things are kept](#where-things-are-kept)), so switching or updating loses nothing.

| Way | Start it with | Needs | How to update |
| --- | --- | --- | --- |
| [User install](#user-install) | `media-tagger` or the app menu | curl or wget; glibc 2.34+, as on Ubuntu 22.04+ | Help > Update Media Tagger… |
| [Run the checkout](#run-the-checkout) | `python main.py` | Python 3.11+ with PySide6 6.10+ | `git pull` or Help > Update |
| [bin launcher](#bin-launcher) | `bin/media-tagger` | the same, in a conda env or `python3` | `git pull` or Help > Update |
| [pip install](#pip-install) | `media-tagger` | Python 3.11+ | linked: as the checkout; a copy: `pip install .` again |
| [System package](#system-package) | `media-tagger` or the app menu | sudo | `make deb`, `sudo apt install --reinstall` |

Any of them can put itself in the app menu: see [App menu entry](#app-menu-entry). `ffmpeg`
on `PATH` is optional: it makes the video thumbnails, and playback works without it.

### User install

One command installs the newest release of Media Tagger for you, without sudo, and the app
updates itself from then on. It is the one to give people:

```bash
curl -fsSL https://github.com/shashankLM/media-tagger/releases/latest/download/install.sh | sh
```

Ubuntu comes with wget rather than curl, and with wget it is:

```bash
wget -qO- https://github.com/shashankLM/media-tagger/releases/latest/download/install.sh | sh
```

`scripts/install.sh` in a checkout does the same. The install says what it is about to do
and asks first, then puts the release's files and a Python
environment for them in `~/.local/share/media-tagger`, the `media-tagger` command in
`~/.local/bin`, and the app menu entry with its icon. The environment remembers which
release it holds and where it came from, which is how Help > Update knows what to do.

Run again, it looks the install over first. When the release it would install is there
already, it changes only what is missing or broken: the command, the menu entry, the
release's files, the Python environment and its packages, the copy of `libxcb-cursor0`. With
nothing to change it says so and offers to reinstall, in a new Python environment, which
`--reinstall` does in any case. Another release goes in place of the one there, in the same
Python environment unless its packages are out of order.

The terminal shows a line a step, in color where it can (`NO_COLOR=1` turns that off), and
after a first install how to start, update and remove the app. The full output of every tool,
pip's included, goes to a log in `/tmp` (or `$TMPDIR`), its steps timed, which the install
names at the end when it changed something or failed: that log is the one to look at, or to
send, when something goes wrong. A run that changes nothing leaves none.

It needs curl or wget; git isn't used. [uv](https://docs.astral.sh/uv/) makes the Python
environment, on a Python of uv's own that neither apt nor conda changing theirs can break:
the uv you have (on your PATH, in `~/.local/bin` or `~/.cargo/bin`), or one it gets from
astral.sh into `~/.local/bin`, without sudo. Only when uv can't be had does `python3` make
it, which takes Python 3.11 to 3.14 that can make a venv (Ubuntu keeps that in
`python3-venv`, which needs sudo). Neither pip nor uv keeps a cache of what it downloads, Qt's
few hundred MB among it, unless `PIP_CACHE_DIR` or `UV_CACHE_DIR` names one. Updates ask
GitHub's API for the newest release, which takes 60 requests an hour from each IP address; a
check costs one. `--yes` takes each question's default without asking, which is yes but for a
reinstall, and `… | MEDIA_TAGGER_VERSION=0.1.0 sh` installs that release in place of the newest;
`MEDIA_TAGGER_PYTHON` names the Python to use and `MEDIA_TAGGER_REPO` the GitHub repository to
install from.

It runs where Qt's wheels do: Linux with glibc 2.34 or newer, such as Ubuntu 22.04 and
24.04, Debian 12 and Fedora 35. Qt brings most of what it needs, and the install names any
system library Qt links that isn't installed, with the command that installs it. Default
Ubuntu desktops lack only `libxcb-cursor0`, which X11 sessions (Ubuntu on Xorg) need, so on
Debian and Ubuntu the install adds it to the app's own Qt, from apt and without sudo; once the
system has the package, the next install or update drops that copy. A video that can't play
for want of a library says which.

**Update:** Help > Update Media Tagger… says whether a newer release is out, installs it
when you say so and offers to restart into it. It never goes back by itself; Specific
version… installs the release you type, an older one too. Folders a newer version tagged
open view-only in an older one, or not at all if their tag set is newer too, so going back
changes none of them. `media-tagger --update` updates from a terminal, and so does running
the install command again.

**Remove:** `sh ~/.local/share/media-tagger/source/scripts/install.sh --uninstall`, or the
install command with `sh -s -- --uninstall` in place of `sh`. Settings and tags stay. When the
install downloaded uv, it offers to remove that too, with the Python uv got for Media Tagger;
anything else of uv's stays.

### Run the checkout

Any Python with PySide6 runs the app straight from the checkout and installs nothing:

```bash
python main.py ~/Pictures
```

**Update:** `git pull`, or Help > Update Media Tagger… (`python main.py --update` in a
terminal), which brings a checkout of `main` up to `origin`'s. It leaves alone a
checkout that is on another branch, has uncommitted changes or has commits of its own,
and says why. The next start runs the new code.

### bin launcher

```bash
scripts/make-bin.sh                # or: make bin. Writes bin/media-tagger (git-ignored)
bin/media-tagger ~/Pictures
```

The launcher runs the checkout with the `py311` conda env's Python, or `python3` when there
is no such env. Give `scripts/make-bin.sh` another env's name, or set
`MEDIA_TAGGER_PYTHON=/path/to/python`; `make dev` installs PySide6 into that Python.

**Update:** `git pull`, or Help > Update Media Tagger…, as for the checkout. Make the
launcher again only to switch it to another Python.

### pip install

```bash
python -m pip install -e .         # the media-tagger command, linked to the checkout
media-tagger ~/Pictures
```

`python -m pip install .` installs a copy of the code instead of linking to it.

**Update:** the linked (`-e`) install updates like the checkout: `git pull` or Help >
Update Media Tagger…. A copy needs `python -m pip install .` again after `git pull`, and
Help > Update shows those steps. When the dependencies in `pyproject.toml` change, run the
install again either way.

### System package

```bash
make deb                           # fresh venv, tests, PyInstaller
sudo apt install ./dist/media-tagger_<version>_amd64.deb    # the file make deb names
```

The package puts a self-contained bundle (Python, Qt and the app) in `/opt/media-tagger`,
the `media-tagger` command in `/usr/bin`, and the menu entry. Everything else comes from
the distribution through the package's dependencies, so build it on the release you
install it on.

**Update:** `make deb` packages the checked-out code. Get the code you want installed
(`git pull`, or check out a branch), build again, install over the old package and
restart the app. Help > Update Media Tagger… shows these steps too:

```bash
make deb
sudo apt install --reinstall ./dist/media-tagger_<version>_amd64.deb
```

apt skips a package whose version is already installed, hence `--reinstall` while the
version stays the same. A newer release has a newer version, so a plain `sudo apt install`
of a package built from it upgrades the old one.

### App menu entry

In the app, Help > Add Media Tagger to the app menu adds a menu entry and the app icon for
your user, and offers Media Tagger under "Open with" for images and videos. The entry
starts the installation the window runs from: main.py, bin/media-tagger, the pip command
or the system package, which also brings its own entry. Help > Remove Media Tagger from
the app menu takes it out again. From a terminal:

```bash
scripts/install-desktop.sh         # through bin/media-tagger, made if missing; --remove
media-tagger --install-desktop     # or: python main.py --install-desktop
media-tagger --uninstall-desktop
```

On GNOME under Wayland the dock shows the app's icon once the menu entry exists, since it
finds the icon through that entry.

**Update:** nothing to do. The entry starts the installation that added it, so updating
that installation updates what the menu opens. Add it again after moving the checkout, or
to make the menu start a different installation.

## Using it

Help > User guide (F1) explains all of this in the app, with the keys you have set.

- **Open** folders or files: `media-tagger PATH...`, File > Open folder (Ctrl+O), or drop
  them on the window. A folder brings its subfolders along; File > Include subfolders
  turns that off or on, for the open folder at once. Hidden files and folders are skipped.
  A single file opens its folder at that file, without subfolders. A folder inside a
  folder you've tagged uses that folder's tags, so they show there too.
- **Tag.** Ctrl+T edits the tag set and Ctrl+N adds a tag. The first twenty tags get the
  keys 1-9 and 0, then Alt+1 to Alt+0. A key turns its tag on or off for the current file,
  or for every selected file. A new folder starts with the tag set you edited last.
- **See the tags.** The tag panel lights up the current file's tags, H shows them over the
  media itself, and every row in the file list marks its tags, whether it is reviewed and
  whether it has comments.
- **Review.** Reviewed means you're done with a file. A reviewed file with no tags was
  checked and nothing applies; one not reviewed hasn't been looked at yet, and the exports
  keep the difference. Enter marks the file reviewed and moves to the next (Down only
  moves); N jumps to the next file not yet reviewed.
- **Comment.** Ctrl+M writes a comment on the file in the tag panel: Enter adds it,
  Shift+Enter starts a new line, and Ctrl+Enter adds it to every selected file. Each
  comment keeps who wrote it and when. Comments can't be edited; Ctrl+Z takes back the one
  just added.
- **Only look.** Ctrl+L locks tagging, so no key can change a tag.
- **Crop.** C opens the folder's [crop rule](#crop-rules), say to show one half of
  side-by-side video, and View > Crop switches between recent rules and none. Each folder
  keeps its own.
- **Two windows.** Only one window at a time can edit a folder. Another window opened on
  the same folder is view-only and says so; close the first, then press F5 in the second
  to edit there. A folder inside a tagged folder counts as that folder. This works within
  one computer: two computers tagging the same network folder aren't kept apart.
- **Filter** the list with Ctrl+F. Every term has to hold:

  | Term          | Keeps files that                                          |
  | ------------- | --------------------------------------------------------- |
  | `rain`        | have "rain" in their path (case is ignored)               |
  | `#night`      | have the tag named "night"                                |
  | `is:tagged`   | have a tag; also `untagged`, `reviewed`, `unreviewed`, `commented`, `uncommented`, `image`, `video` |
  | `comment:brake` | have "brake" in one of their comments                   |
  | `-rain`, `-#night`, `-is:reviewed` | don't                                |

- **Export** with Ctrl+E: CSV (a tag list per file, or a 0/1 column per tag), JSON, or a
  folder per tag holding links to its files, the class-folder layout training scripts read.
  The CSVs and JSON carry the comments too.

## Keys

F1 opens the user guide and Shift+F1 lists every shortcut. The ones used most:

| Keys                          | Action                                 |
| ----------------------------- | -------------------------------------- |
| 1-9, 0, Alt+1 to Alt+0        | Tag 1 to 20 on or off                  |
| Enter / Shift+Enter           | Reviewed and next / toggle reviewed    |
| Ctrl+M                        | Add a comment                          |
| `` ` ``                       | Copy the previous file's tags          |
| Backspace, Delete             | Clear the file's tags                  |
| Ctrl+Z / Ctrl+Shift+Z         | Undo / redo                            |
| Down / Up, PgDown / PgUp      | Next / previous file                   |
| Shift+Down / Shift+Up         | Extend the selection                   |
| N / Shift+N                   | Next / previous file not reviewed      |
| Ctrl+C / Ctrl+Shift+C         | Copy the file's path / name            |
| Space                         | Play / pause                           |
| Right / Left                  | Next / previous frame                  |
| Shift+Right / Shift+Left      | 1 second forward / back                |
| Ctrl+Right / Ctrl+Left        | 10 seconds forward / back              |
| Home / End                    | Start / end of the video               |
| `]` / `[` / `\`               | Faster / slower / normal speed         |
| R / M                         | Loop / mute                            |
| Z / Shift+Z                   | Fit / actual size                      |
| = / -                         | Zoom the media                         |
| C                             | Edit the folder's crop rule            |
| Ctrl+= / Ctrl+- / Ctrl+0      | Zoom the whole interface               |
| Ctrl+Shift+D                  | Dark / light                           |
| T / Shift+T                   | Next / previous theme                  |
| Ctrl+[ / Ctrl+]               | Show or hide the file list / tag panel |
| F / F11                       | Focus mode / full screen               |

## Crop rules

A crop rule works out from a frame's size which part of it to show. The canvas then shows,
fits and zooms only that part, for pictures and video alike. A rule is a few lines of
Python-style arithmetic:

- `W` and `H` are the frame's width and height.
- Set `left`, `top`, `right` and `bottom` to the edges to keep. Any you leave out stay at
  `0`, `0`, `W` and `H`: the whole frame.
- Names of your own hold values on the way. `if`, `elif`, `else`, comparisons, `and`, `or`,
  `not`, `+ - * / // %` and `min`, `max`, `abs`, `round` and `int` work as in Python, and
  nothing else does: no imports, attributes, strings or loops.

The left half of side-by-side video, twice as wide as 16:9:

```python
is_sbs = (W * 720) / (H * 1280) == 2
if is_sbs:
    right = W // 2
```

A 2560 × 720 frame shows as 1280 × 720, and a 1920 × 1080 frame shows whole. Edges are
rounded to whole pixels and kept inside the frame. The editor tries the rule on the frame
on show as you type, and names the line of a mistake. A frame size the rule fails on, say
by dividing by zero, shows whole while the status bar says why.

A folder's rule is kept in the settings file, not in the folder, so a view-only window can
crop too and the media folder stays untouched. View > Crop lists the last ten rules used,
ready for the next folder. Thumbnails always show the whole frame.

## Looks

Preferences (Ctrl+,) choose the theme, interface zoom, spacing and font. There are nine
colour families, each with a dark and a light variant: Graphite (the default), Nord,
Gruvbox, Solarized, Catppuccin, Everforest, Rosé Pine, Comfort and High contrast. Comfort
is warm and low in blue, for long sessions; Everforest, Gruvbox and Solarized are soft on
the eyes too. T and Shift+T step through the families, keeping dark or light, and
Ctrl+Shift+D switches between those.

## Where things are kept

| What                         | Where                                                  |
| ---------------------------- | ------------------------------------------------------ |
| A folder's tag set           | `<folder>/.media-tagger/tagset.json`                   |
| Its tags and comments        | `<folder>/.media-tagger/tags.jsonl`                    |
| The same, for a read-only folder | `~/.local/share/media-tagger/workspaces/<hash>/`   |
| Settings and crop rules      | `~/.config/media-tagger/settings.ini`                  |
| The tag set new folders get  | `~/.config/media-tagger/default-tagset.json`           |
| Thumbnails and theme images  | `~/.cache/media-tagger/` (safe to delete)              |
| The user install             | `~/.local/share/media-tagger/source` and `venv`        |

A folder inside a tagged folder has no `.media-tagger` of its own: it uses the tagged
folder's, and the status bar says so.

Help > Reset Media Tagger… removes the settings, the default tag set and the cache, then
starts again as if just installed. It never removes tags.

Media files are never changed. `tags.jsonl` only grows: each line is one file's state
after a change, and the last line for a file wins. Undo appends the earlier state again,
so the record of who tagged what, and when, is kept. Versions from before comments open a
folder with comments view-only, so they can't lose them.

## Development

```bash
make dev                      # pip install -e '.[dev]' into the env
make test                     # pytest, offscreen
make lint                     # ruff
make install                  # this checkout as your user install, to try it as users get it
make release VERSION=0.2.0    # tag main, push it and publish the release
make help                     # every target
```

A release is a tag `vX.Y.Z` on `main` and a GitHub release carrying `install.sh`; the user
install takes the newest. `make release` checks that `main` is checked out with nothing
uncommitted and isn't behind `origin`, that the version comes after every release's, that
`gh` is signed in and that `make test lint` passes. Then it asks, sets the version in
`src/media_tagger/__init__.py` and the app's metainfo, tags the commit, pushes `main` and
the tag together and publishes the release. The notes list the `feat`, `fix` and `perf`
commits since the last release; `NOTES=file` gives others. Keep that file outside the
checkout, since the checkout must have nothing uncommitted.

`make install` installs the checkout as it is, changes not yet committed included;
`REV=HEAD` installs only what is committed, and `VERSION=0.1.0` a release. Help > Update
calls such an install a local build and offers the newest release in its place.

[CLAUDE.md](CLAUDE.md) has the rules the code keeps: layering, storage, sizing and tests.
