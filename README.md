# Media Tagger

Tag images and videos at the file level, from the keyboard. Pictures and videos share one
list, and a file can carry several tags. Open a folder and tag nothing, and it is a plain
viewer: nothing is written until the first tag.

## Install

It needs Python 3.11+ and PySide6 6.10+. `ffmpeg` on `PATH` is optional: it makes the
video thumbnails, and playback works without it.

**From this checkout.** Any of these works straight away:

```bash
python main.py ~/Pictures          # any Python with PySide6; installs nothing
scripts/make-bin.sh                # writes bin/media-tagger (git-ignored), then:
bin/media-tagger ~/Pictures
python -m pip install -e .         # puts the media-tagger command in that Python
media-tagger ~/Pictures
```

`scripts/make-bin.sh` (or `make bin`) uses the `py311` conda env, or `python3` when there
is no such env; give it another env's name, or set `MEDIA_TAGGER_PYTHON=/path/to/python`.
`pip install .` installs a copy instead of linking to the checkout.

**In the app menu.** In the app, Help > Add Media Tagger to the app menu adds a menu entry
and the app icon for your user. The entry starts the installation the window runs from
(main.py, bin/media-tagger, the pip command or the .deb) and offers Media Tagger under
"Open with" for images and videos; Help > Remove Media Tagger from the app menu takes it
out again. From a terminal:

```bash
scripts/install-desktop.sh         # through bin/media-tagger, made if missing; --remove
media-tagger --install-desktop     # or: python main.py --install-desktop
media-tagger --uninstall-desktop
```

On GNOME under Wayland the dock shows the app's icon once the menu entry exists, since it
finds the icon through that entry.

**As a system package.**

```bash
make deb                           # fresh venv, tests, PyInstaller
sudo apt install ./dist/media-tagger_0.1.0_amd64.deb
```

The package puts a self-contained bundle (Python, Qt and the app) in `/opt/media-tagger`,
the `media-tagger` command in `/usr/bin`, and the menu entry. Everything else comes from
the distribution through the package's dependencies, so build it on the release you
install it on.

**Updating the package.** `make deb` packages the checked-out code, so check out what you
want installed, build it again and install it over the old package. Then restart the app:

```bash
git switch main
make deb
sudo apt install --reinstall ./dist/media-tagger_0.1.0_amd64.deb
```

apt skips a package whose version is already installed, hence `--reinstall` while the
version stays the same. After a version bump (in `pyproject.toml` and
`src/media_tagger/__init__.py`), a plain `sudo apt install` of the new file upgrades it.
Settings and tags are kept either way: they live in your home folder and next to the media
([Where things are kept](#where-things-are-kept)), not in the package.

## Using it

- **Open** folders or files: `media-tagger PATH...`, File > Open folder (Ctrl+O), or drop
  them on the window. A folder brings its subfolders along unless Preferences say not to;
  hidden files and folders are skipped. A single file opens its folder at that file.
- **Tag.** Ctrl+T edits the tag set and Ctrl+N adds a tag. The first twenty tags get the
  keys 1-9 and 0, then Alt+1 to Alt+0. A key turns its tag on or off for the current file,
  or for every selected file. A new folder starts with the tag set you edited last.
- **See the tags.** The tag panel lights up the current file's tags, H shows them over the
  media itself, and every row in the file list marks its tags and whether it is reviewed.
- **Review.** Reviewed means you're done with a file. A reviewed file with no tags was
  checked and nothing applies; one not reviewed hasn't been looked at yet, and the exports
  keep the difference. Enter marks the file reviewed and moves to the next (Down only
  moves); N jumps to the next file not yet reviewed. Help > How tagging works explains
  this in the app.
- **Only look.** Ctrl+L locks tagging, so no key can change a tag.
- **Crop.** C opens the folder's [crop rule](#crop-rules), say to show one half of
  side-by-side video, and View > Crop switches between recent rules and none. Each folder
  keeps its own.
- **Two windows.** Only one window at a time can edit a folder. Another window opened on
  the same folder is view-only and says so; close the first, then press F5 in the second
  to edit there. This works within one computer: two computers tagging the same network
  folder aren't kept apart.
- **Filter** the list with Ctrl+F. Every term has to hold:

  | Term          | Keeps files that                                          |
  | ------------- | --------------------------------------------------------- |
  | `rain`        | have "rain" in their path (case is ignored)               |
  | `#night`      | have the tag named "night"                                |
  | `is:tagged`   | have a tag; also `untagged`, `reviewed`, `unreviewed`, `image`, `video` |
  | `-rain`, `-#night`, `-is:reviewed` | don't                                |

- **Export** with Ctrl+E: CSV (a tag list per file, or a 0/1 column per tag), JSON, or a
  folder per tag holding links to its files, the class-folder layout training scripts read.

## Keys

F1 lists every shortcut. The ones used most:

| Keys                          | Action                                 |
| ----------------------------- | -------------------------------------- |
| 1-9, 0, Alt+1 to Alt+0        | Tag 1 to 20 on or off                  |
| Enter / Shift+Enter           | Reviewed and next / toggle reviewed    |
| `` ` ``                       | Copy the previous file's tags          |
| Backspace, Delete             | Clear the file's tags                  |
| Ctrl+Z / Ctrl+Shift+Z         | Undo / redo                            |
| Down / Up, PgDown / PgUp      | Next / previous file                   |
| Shift+Down / Shift+Up         | Extend the selection                   |
| N / Shift+N                   | Next / previous file not reviewed      |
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
| Its tags                     | `<folder>/.media-tagger/tags.jsonl`                    |
| The same, for a read-only folder | `~/.local/share/media-tagger/workspaces/<hash>/`   |
| Settings and crop rules      | `~/.config/media-tagger/settings.ini`                  |
| The tag set new folders get  | `~/.config/media-tagger/default-tagset.json`           |
| Thumbnails                   | `~/.cache/media-tagger/` (safe to delete)              |

Media files are never changed. `tags.jsonl` only grows: each line is one file's state
after a change, and the last line for a file wins. Undo appends the earlier state again,
so the record of who tagged what, and when, is kept.

## Development

```bash
make dev      # pip install -e '.[dev]' into the env
make test     # pytest, offscreen
make lint     # ruff
make help     # every target
```

[CLAUDE.md](CLAUDE.md) has the rules the code keeps: layering, storage, sizing and tests.
