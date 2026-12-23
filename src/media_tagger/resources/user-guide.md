# Getting started

Media Tagger shows the pictures and videos of a folder in one list, and you tag each file
from the keyboard. A file can have several tags. If you never tag anything, it is a plain
viewer: nothing is written until the first tag.

## Open something

- File > Open folder ({key:open_folder}) or Open files ({key:open_files}).
- File > Open recent, for folders you had open before.
- Drop files or folders on the window.
- From a terminal: `media-tagger PATH...`

A folder brings its subfolders along, and hidden files and folders are skipped.
File > Include subfolders turns subfolders off or on, for the open folder at once. A
single file opens its folder at that file, without subfolders. Preferences > Behaviour
can reopen the last folder when Media Tagger starts.

A folder inside a folder you've tagged uses that folder's tags. Open `trips/2024` after
tagging `trips`, and the tags you made there show, and new ones are added to them.

Pictures: JPEG, PNG, BMP, GIF, WebP and TIFF. Videos: MP4, M4V, MOV, MKV, WebM, AVI, MPEG,
TS, MTS, M2TS, WMV, FLV and 3GP. Video thumbnails need `ffmpeg` installed; videos play
without it.

## The window

- **Left:** the file list. Each row shows a thumbnail, the file's tags, whether it is
  [reviewed](#reviewed) and whether it has [comments](#comments). {key:toggle_library}
  hides or shows it.
- **Middle:** the picture or video, with playback controls for a video.
- **Right:** the tag panel: the folder's tags with their keys, the file's comments and
  details of the file. {key:toggle_tags} hides or shows it.
- **Bottom:** the status bar counts the files, how many are tagged, how many reviewed and
  how many have comments.

{key:focus_mode} shows only the media, {key:fullscreen} fills the screen, and
{key:escape} goes back.

Every key named in this guide is the one bound now. Preferences > Shortcuts changes them,
and {key:shortcuts} lists them all.

# Tagging

## The tag set

Each folder has a tag set: the tags its files can have, in order. The first ten tags get
the keys {key:tag_1} to {key:tag_10} and the next ten {key:tag_11} to {key:tag_20}; the
tag panel shows each tag's key beside it. Tags after the twentieth have no key: click
them instead.

- **Add a tag:** type its name in the "Add a tag…" field under the tags and press Enter,
  or press {key:new_tag}.
- **Change the set:** {key:edit_tagset}, or the pencil at the top of the tag panel, opens
  the tag set editor: names, colours, descriptions (shown as the tag's tooltip) and
  order. The order gives each tag its key. Removing a tag that files have also takes it
  off those files, and that can't be undone.

A new folder starts with the tag set you edited last.

## Tag files

A tag's key turns the tag on or off for the current file. Clicking the tag in the panel
does the same.

To tag several files at once, select them: Shift-click or Ctrl-click in the file list,
extend the selection with {key:extend_next} and {key:extend_previous}, or select every
file with {key:select_all}. A tag's key, or a click on the tag, then turns it on or off
for all of them. {key:escape} clears the selection.

- {key:copy_previous} copies the tags of the file before.
- {key:clear_tags} clears the file's tags.
- {key:undo} undoes the last change, and {key:redo} brings it back.

## See the tags

The tag panel lights up the current file's tags, {key:overlay} shows them over the media,
and every row in the file list marks its tags.

To look without changing anything, {key:lock} locks tagging: no key or click changes a
tag or adds a comment until you press it again.

# Reviewed

Tags record what you saw; reviewed records that you have finished with the file. That
matters most for files with no tags:

- **Reviewed, no tags:** checked, and nothing applies. A negative example.
- **Not reviewed, no tags:** nobody has looked at it yet.

{key:review_next} marks the file reviewed and moves to the next one; {key:next} moves on
without marking it. {key:toggle_reviewed}, or the "Mark reviewed" button in the tag panel,
turns reviewed on or off. {key:next_unreviewed} jumps to the next file not yet reviewed
and {key:previous_unreviewed} to the one before, so you can stop and pick up where you
left off.

If every file gets at least one tag, you can ignore reviewed: give files where nothing
applies a tag such as "none".

## Keeping track

The status bar counts tagged and reviewed files. The drop-down beside the filter box
narrows the file list to Tagged, Untagged, Reviewed or Not reviewed files, and the
[filter](#filtering) takes `is:reviewed` and `-is:reviewed`.

The CSV and JSON [exports](#exporting) record whether each file is reviewed.

# Comments

A comment is a note in your own words on a file: what happens in a video, why a tag fits,
what to look at again. A file can have any number, each kept with who wrote it and when.

## Write one

{key:comment}, or a click in the "Add a comment…" box under Mark reviewed, starts a
comment, and a playing video pauses. Enter adds it to the file on screen and goes back to
the file list; Shift+Enter starts a new line and Escape throws the text away. Adding a
comment doesn't mark the file reviewed or move to the next one.

Text left in the box isn't lost. Going to another file, clicking elsewhere in the window,
locking it, closing it or opening a folder adds the comment to the file it was written
for. Switching to another app or opening a menu leaves the text waiting.

Comments can't be edited or deleted: once added, a comment stays, though {key:undo} takes
back the one just added.

## Several files

With several files selected, the panel shows the comments of the file on screen, and
Enter adds to that one. Ctrl+Enter adds the comment to every selected file instead, and
so does Enter while "All N selected" under the box is ticked; the tick goes when the
selection changes. Each file gets the comment after its own earlier ones.

## Finding them

Rows with comments show a speech bubble, and their tooltip shows the newest comments. The
status bar counts commented files, the drop-down beside the filter box picks Commented or
Not commented, and the [filter](#filtering) takes `is:commented` and `comment:brake`.

The CSV and JSON [exports](#exporting) include the comments.

# Moving around

## Files

{key:next} and {key:previous} go to the next and previous file, {key:first} and
{key:last} to the first and last. {key:next_unreviewed} skips to the next file not yet
reviewed. Or click a file in the list.

{key:copy_path} copies the file's full path and {key:copy_name} its name, for every
selected file when there are several, one per line.

## Zoom

- {key:zoom_fit} fits the media to the window, and {key:zoom_actual} shows it at actual
  size.
- {key:zoom_in} and {key:zoom_out} zoom in and out; so does the mouse wheel, about the
  pointer.
- Drag to move around a zoomed picture. A double-click switches between fit and actual
  size.

Preferences > Appearance > Behind the media chooses what shows around it: the theme's
colour, black, grey or a checkerboard.

## Videos

- {key:play_pause} plays or pauses.
- {key:step_forward} and {key:step_back} step one frame; hold the key to keep going.
- {key:seek_forward} and {key:seek_back} jump one second, {key:seek_forward_long} and
  {key:seek_back_long} ten seconds.
- {key:go_start} and {key:go_end} go to the start and the end.
- {key:faster}, {key:slower} and {key:normal_speed} change the speed.
- {key:loop} loops the video and {key:mute} mutes it.

Preferences > Behaviour chooses whether videos play as soon as they open, loop, and start
muted.

# Filtering

{key:filter} goes to the filter box above the file list. Type terms with spaces between
them; a file stays in the list only if every term holds:

| Term | Keeps files that |
| --- | --- |
| `rain` | have "rain" in their path (case is ignored) |
| `#night` | have the tag named "night" |
| `is:tagged` | have a tag |
| `is:untagged`, `is:reviewed`, `is:unreviewed`, `is:image`, `is:video` | are untagged, reviewed, not reviewed, pictures or videos |
| `is:commented`, `is:uncommented` | have a comment, or none |
| `comment:brake` | have "brake" in one of their comments (case is ignored) |
| `-rain`, `-#night`, `-is:reviewed`, `-comment:brake` | don't |

The drop-down beside the box picks All files, Untagged, Tagged, Not reviewed, Reviewed,
Commented, Not commented, Images or Videos, on top of the terms.

The file you are on and the selected files stay in the list even when they stop
matching, so tagging a file doesn't make it vanish.

# Crop rules

A crop rule shows only part of each frame, say one half of side-by-side video. The canvas
then shows, fits and zooms only that part, for pictures and videos alike.

{key:edit_crop} opens the folder's rule, and View > Crop switches between recent rules
and none. Each folder keeps its own rule.

## Writing a rule

A rule is a few lines of Python-style arithmetic that works out, from a frame's size,
which part of it to keep:

- `W` and `H` are the frame's width and height.
- Set `left`, `top`, `right` and `bottom` to the edges to keep. Any you leave out stay at
  `0`, `0`, `W` and `H`: the whole frame.
- Names of your own hold values on the way. `if`, `elif`, `else`, comparisons, `and`,
  `or`, `not`, `+ - * / // %` and `min`, `max`, `abs`, `round` and `int` work as in
  Python, and nothing else does: no imports, attributes, strings or loops.

The left half of side-by-side video, twice as wide as 16:9:

```python
is_sbs = (W * 720) / (H * 1280) == 2
if is_sbs:
    right = W // 2
```

A 2560 × 720 frame shows as 1280 × 720, and a 1920 × 1080 frame shows whole. Edges are
rounded to whole pixels and kept inside the frame.

The editor tries the rule on the frame on show as you type, and names the line of a
mistake. Its name field sets what View > Crop calls the rule. A frame size the rule fails
on, say by dividing by zero, shows whole while the status bar says why.

A folder's rule is kept in the settings, not in the folder, so a view-only window can
crop too and the media folder stays untouched. View > Crop lists the last ten rules used,
ready for the next folder. Thumbnails always show the whole frame.

# Exporting

{key:export} saves the folder's tags in one of four formats:

- **CSV, one row per file:** the file's tags in one column.
- **CSV, a 0/1 column per tag:** 1 where the file has the tag.
- **JSON:** the files, their tags and comments, and the tag set.
- **Folders:** a folder per tag, holding links to its files. This is the class-folder
  layout that training scripts read.

The CSV and JSON exports record whether each file is [reviewed](#reviewed). The folder
export puts reviewed files with no tags in `_no tags`, and leaves out untagged files
nobody reviewed.

They also hold each file's [comments](#comments). In JSON a file's `comments` list gives
each one's text, author (`by`) and time (`at`). The CSVs put them in a last column,
oldest first, each under a line such as `[2026-12-23T14:05:00.000+00:00 alex]` that gives
its time and author; a comment can run over several lines.

# Two windows and view-only

Only one window at a time can edit a folder. Another window opened on the same folder is
view-only and says so: close the first, then press {key:reload} in the second to edit
there. A folder inside a tagged folder shares that folder's tags, so it counts as the
same folder. This works within one computer: two computers tagging the same network folder
aren't kept apart.

A view-only window still shows, filters, crops and exports; it just can't change tags or
add comments.
{key:lock} makes a window view-only by choice, until you press it again.

## Folders you can't write to

Tags normally live next to the media, in a `.media-tagger` folder. When Media Tagger
can't write there, it keeps them in `{path:workspaces}` instead, so you can still tag
the folder. The media files themselves are never changed.

# Themes and zoom

Preferences ({key:preferences}) > Appearance sets the theme, dark or light, the
interface size, the font, the spacing and what shows behind the media.

There are nine colour families, each dark and light: Graphite (the default), Nord,
Gruvbox, Solarized, Catppuccin, Everforest, Rosé Pine, Comfort (warm) and High contrast.
Comfort is low in blue, for long sessions; Everforest, Gruvbox and Solarized are soft on
the eyes too.

- {key:next_theme} and {key:previous_theme} step through the families, keeping dark or
  light, and {key:toggle_dark} switches between those.
- {key:ui_zoom_in} and {key:ui_zoom_out} make the whole interface larger or smaller,
  and {key:ui_zoom_reset} sets it back.

Preferences > Shortcuts changes the keys of any command. This guide and the shortcut
list ({key:shortcuts}) always show the keys bound now.

# Where things are kept

| What | Where |
| --- | --- |
| A folder's tag set | `<folder>/.media-tagger/tagset.json` |
| Its tags and comments | `<folder>/.media-tagger/tags.jsonl` |
| The same, for a folder Media Tagger can't write to | `{path:workspaces}/<hash>/` |
| Settings and crop rules | `{path:settings}` |
| The tag set new folders get | `{path:default_tagset}` |
| Thumbnails and theme images | `{path:cache}` (safe to delete) |

A folder inside a tagged folder has no `.media-tagger` of its own: it uses the tagged
folder's, and the status bar says so.

Media files are never changed. `tags.jsonl` only grows: each line is one file's state
after a change, and the last line for a file wins. Undo adds the earlier state again, so
the record of who tagged what, and when, is kept.

Versions of Media Tagger from before comments open a folder with comments view-only, so
they can't lose them.

# Updating and resetting

## Update

Help > Update Media Tagger… checks for an update when it opens and says whether there is
one. Update to latest installs it, and the app offers to restart. `media-tagger --update`
does the same from a terminal. What it updates to depends on how Media Tagger was
installed:

- **With the install script:** the newest release. It never goes back by itself: to
  install a particular release, an older one too, choose Specific version… and type it,
  such as `0.1.0`. Folders a newer version tagged open view-only in an older one, or not
  at all if their tag set is newer too, so going back changes none of them. A local build, installed from a git checkout with
  `make install`, says so, and Update to latest puts the newest release in its place.
- **From a git checkout:** the newest main. It leaves alone a checkout with changes or
  commits of its own, or on another branch, and says why.
- **As a system package or a pip copy:** it shows the steps to update by hand.

## Reset

Help > Reset Media Tagger… removes the settings (theme, keys, layout, preferences,
recent folders, crop rules and the tag set new folders get) and the cached thumbnails,
then starts again as if just installed. Tags are never removed.

## The app menu

Help > Add Media Tagger to the app menu puts it among your desktop's applications, and
Help > Remove Media Tagger from the app menu takes it out again.

## Uninstall

If you installed with the install script, this removes Media Tagger and keeps your
settings and tags:

```sh
sh {path:install}/scripts/install.sh --uninstall
```

When the install downloaded uv, which made its Python environment, it offers to remove that
too, with the Python uv got for Media Tagger.

# Keys

The keys used most. {key:shortcuts} lists every one, and Preferences > Shortcuts changes
them.

| Keys | Does |
| --- | --- |
| {key:tag_1} to {key:tag_10}, {key:tag_11} to {key:tag_20} | Tag 1 to 20 on or off |
| {key:review_next} / {key:toggle_reviewed} | Reviewed and next / toggle reviewed |
| {key:comment} | Add a comment |
| {key:copy_previous} | Copy the previous file's tags |
| {key:clear_tags} | Clear the file's tags |
| {key:undo} / {key:redo} | Undo / redo |
| {key:next} / {key:previous} | Next / previous file |
| {key:extend_next} / {key:extend_previous} | Extend the selection |
| {key:next_unreviewed} / {key:previous_unreviewed} | Next / previous file not reviewed |
| {key:copy_path} / {key:copy_name} | Copy the file's path / name |
| {key:filter} | Filter the file list |
| {key:play_pause} | Play / pause |
| {key:step_forward} / {key:step_back} | Next / previous frame |
| {key:seek_forward} / {key:seek_back} | One second forward / back |
| {key:seek_forward_long} / {key:seek_back_long} | Ten seconds forward / back |
| {key:go_start} / {key:go_end} | Start / end of the video |
| {key:faster} / {key:slower} / {key:normal_speed} | Faster / slower / normal speed |
| {key:loop} / {key:mute} | Loop / mute |
| {key:zoom_fit} / {key:zoom_actual} | Fit / actual size |
| {key:zoom_in} / {key:zoom_out} | Zoom the media |
| {key:edit_crop} | Edit the folder's crop rule |
| {key:export} | Export the tags |
| {key:ui_zoom_in} / {key:ui_zoom_out} / {key:ui_zoom_reset} | Zoom the whole interface |
| {key:toggle_dark} | Dark / light |
| {key:next_theme} / {key:previous_theme} | Next / previous theme |
| {key:toggle_library} / {key:toggle_tags} | Show or hide the file list / tag panel |
| {key:focus_mode} / {key:fullscreen} | Focus mode / full screen |

## The mouse

- **Wheel:** zoom about the pointer.
- **Drag:** move around a zoomed picture.
- **Double-click:** switch between fit and actual size.
- **Click a tag:** turn it on or off, like its key.
- **Drop** files or folders on the window to open them.
