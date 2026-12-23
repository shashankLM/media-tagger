"""Every command, once: its text, default keys, icon and menu.

Menus, keyboard shortcuts, the shortcut cheat sheet and the shortcut editor all read this
table, so they cannot drift apart. Each action is also added to the main window itself,
which keeps its shortcut working while the menu bar is hidden in focus mode.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import QWidget

from media_tagger.core.tagset import MAX_HOTKEYS, hotkey_for
from media_tagger.theme import icons


@dataclass(frozen=True, slots=True)
class Spec:
    id: str
    text: str
    keys: tuple[str, ...] = ()
    icon: str | None = None
    checkable: bool = False
    #: Repeats while the key is held (stepping, navigation, zoom), not for toggles.
    repeat: bool = False


#: A submenu the main window fills in itself.
@dataclass(frozen=True, slots=True)
class Submenu:
    id: str
    text: str


SEPARATOR = None
Entry = Spec | Submenu | None

_TAG_SPECS = tuple(
    Spec(f"tag_{n}", f"Tag {n}", (key,) if (key := hotkey_for(n - 1)) else ())
    for n in range(1, MAX_HOTKEYS + 1)
)

MENUS: tuple[tuple[str, tuple[Entry, ...]], ...] = (
    (
        "&File",
        (
            Spec("open_folder", "Open folder…", ("Ctrl+O",), icon="folder"),
            Spec("open_files", "Open files…", ("Ctrl+Shift+O",)),
            Submenu("recent", "Open recent"),
            SEPARATOR,
            Spec("reload", "Reload folder", ("F5",)),
            Spec("subfolders", "Include subfolders", checkable=True),
            SEPARATOR,
            Spec("export", "Export tags…", ("Ctrl+E",)),
            SEPARATOR,
            Spec("quit", "Quit", ("Ctrl+Q",)),
        ),
    ),
    (
        "&Edit",
        (
            Spec("undo", "Undo", ("Ctrl+Z",), icon="undo", repeat=True),
            Spec("redo", "Redo", ("Ctrl+Shift+Z", "Ctrl+Y"), icon="redo", repeat=True),
            SEPARATOR,
            Spec("copy_path", "Copy file path", ("Ctrl+C",)),
            Spec("copy_name", "Copy file name", ("Ctrl+Shift+C",)),
            SEPARATOR,
            Spec("copy_previous", "Copy tags from previous file", ("`",)),
            Spec("clear_tags", "Clear tags", ("Backspace", "Delete")),
            SEPARATOR,
            Spec("review_next", "Mark reviewed and go to next", ("Return", "Enter"), icon="check"),
            Spec("toggle_reviewed", "Toggle reviewed", ("Shift+Return", "Shift+Enter")),
            Spec("comment", "Add a comment…", ("Ctrl+M",), icon="comment"),
            SEPARATOR,
            Spec("select_all", "Select all files", ("Ctrl+A",)),
            SEPARATOR,
            Spec("lock", "View only (lock tagging)", ("Ctrl+L",), icon="lock", checkable=True),
            SEPARATOR,
            Spec("preferences", "Preferences…", ("Ctrl+,",), icon="settings"),
        ),
    ),
    (
        "&View",
        (
            Spec("toggle_library", "Library panel", ("Ctrl+[",), icon="panel-left", checkable=True),
            Spec("toggle_tags", "Tags panel", ("Ctrl+]",), icon="panel-right", checkable=True),
            Spec("focus_mode", "Focus mode", ("F",), checkable=True),
            Spec("fullscreen", "Full screen", ("F11",), checkable=True),
            SEPARATOR,
            Spec("overlay", "Show tags on the media", ("H",), checkable=True),
            SEPARATOR,
            Spec("zoom_fit", "Fit to window", ("Z",), icon="fit"),
            Spec("zoom_actual", "Actual size (1:1)", ("Shift+Z",)),
            Spec("zoom_in", "Zoom in", ("=", "+"), icon="zoom-in", repeat=True),
            Spec("zoom_out", "Zoom out", ("-",), icon="zoom-out", repeat=True),
            SEPARATOR,
            Submenu("crop", "Crop"),
            Spec("edit_crop", "Edit crop rule…", ("C",)),
            SEPARATOR,
            Spec("ui_zoom_in", "Larger interface", ("Ctrl+=", "Ctrl++"), repeat=True),
            Spec("ui_zoom_out", "Smaller interface", ("Ctrl+-",), repeat=True),
            Spec("ui_zoom_reset", "Reset interface size", ("Ctrl+0",)),
            SEPARATOR,
            Spec("toggle_dark", "Switch dark / light", ("Ctrl+Shift+D",)),
            Spec("next_theme", "Next theme", ("T",)),
            Spec("previous_theme", "Previous theme", ("Shift+T",)),
            Submenu("themes", "Theme"),
        ),
    ),
    (
        "&Go",
        (
            Spec("next", "Next file", ("Down", "PgDown"), icon="next", repeat=True),
            Spec("previous", "Previous file", ("Up", "PgUp"), icon="previous", repeat=True),
            Spec("extend_next", "Extend selection down", ("Shift+Down",), repeat=True),
            Spec("extend_previous", "Extend selection up", ("Shift+Up",), repeat=True),
            Spec("first", "First file", ("Ctrl+Home",)),
            Spec("last", "Last file", ("Ctrl+End",)),
            SEPARATOR,
            Spec("next_unreviewed", "Next unreviewed file", ("N",)),
            Spec("previous_unreviewed", "Previous unreviewed file", ("Shift+N",)),
            SEPARATOR,
            Spec("filter", "Filter files…", ("Ctrl+F",), icon="filter"),
        ),
    ),
    (
        "&Playback",
        (
            Spec("play_pause", "Play / pause", ("Space",), icon="play"),
            SEPARATOR,
            Spec("step_forward", "Next frame", ("Right",), icon="step-forward", repeat=True),
            Spec("step_back", "Previous frame", ("Left",), icon="step-back", repeat=True),
            Spec("seek_forward", "Forward 1 second", ("Shift+Right",), repeat=True),
            Spec("seek_back", "Back 1 second", ("Shift+Left",), repeat=True),
            Spec("seek_forward_long", "Forward 10 seconds", ("Ctrl+Right",), repeat=True),
            Spec("seek_back_long", "Back 10 seconds", ("Ctrl+Left",), repeat=True),
            Spec("go_start", "Go to start", ("Home",)),
            Spec("go_end", "Go to end", ("End",)),
            SEPARATOR,
            Spec("faster", "Faster", ("]",)),
            Spec("slower", "Slower", ("[",)),
            Spec("normal_speed", "Normal speed", ("\\",)),
            SEPARATOR,
            Spec("loop", "Loop", ("R",), icon="loop", checkable=True),
            Spec("mute", "Mute", ("M",), icon="mute", checkable=True),
        ),
    ),
    (
        "&Tags",
        (
            *_TAG_SPECS,
            SEPARATOR,
            Spec("new_tag", "Add a tag…", ("Ctrl+N",), icon="plus"),
            Spec("edit_tagset", "Edit tag set…", ("Ctrl+T",), icon="edit"),
        ),
    ),
    (
        "&Help",
        (
            Spec("guide", "User guide", ("F1",)),
            Spec("shortcuts", "Keyboard shortcuts", ("Shift+F1",), icon="keyboard"),
            SEPARATOR,
            Spec("update", "Update Media Tagger…"),
            Spec("add_to_app_menu", "Add Media Tagger to the app menu"),
            Spec("remove_from_app_menu", "Remove Media Tagger from the app menu"),
            Spec("reset", "Reset Media Tagger…"),
            SEPARATOR,
            Spec("about", "About Media Tagger"),
        ),
    ),
)

#: Commands with a shortcut but no menu entry.
HIDDEN = (Spec("escape", "Leave focus mode, full screen or the selection", ("Escape",)),)

#: These change tags, so view-only mode disables them.
EDITING = frozenset(
    {
        "undo", "redo", "copy_previous", "clear_tags", "review_next", "toggle_reviewed",
        "comment", "new_tag", *(spec.id for spec in _TAG_SPECS),
    }
)  # fmt: skip


def specs() -> Iterator[Spec]:
    for _, entries in MENUS:
        yield from (entry for entry in entries if isinstance(entry, Spec))
    yield from HIDDEN


def menu_of(action_id: str) -> str:
    for title, entries in MENUS:
        if any(isinstance(e, Spec) and e.id == action_id for e in entries):
            return title.replace("&", "")
    return "Other"


class Actions:
    """The QActions for every spec, owned by ``window``."""

    def __init__(self, window: QWidget, overrides: Mapping[str, Sequence[str]]) -> None:
        self._actions: dict[str, QAction] = {}
        self._specs = {spec.id: spec for spec in specs()}
        for spec in self._specs.values():
            action = QAction(spec.text, window)
            action.setCheckable(spec.checkable)
            action.setAutoRepeat(spec.repeat)
            window.addAction(action)
            self._actions[spec.id] = action
        self.apply_shortcuts(overrides)

    def __getitem__(self, action_id: str) -> QAction:
        return self._actions[action_id]

    def spec(self, action_id: str) -> Spec:
        return self._specs[action_id]

    def apply_shortcuts(self, overrides: Mapping[str, Sequence[str]]) -> None:
        for action_id, action in self._actions.items():
            keys = overrides.get(action_id, self._specs[action_id].keys)
            action.setShortcuts([QKeySequence(key) for key in keys])

    def key_text(self, action_id: str) -> str:
        """The first key bound to ``action_id``, as the user sees it; "" for none."""
        return self._actions[action_id].shortcut().toString(QKeySequence.SequenceFormat.NativeText)

    def shortcut_text(self, action_id: str) -> str:
        return ", ".join(
            sequence.toString(QKeySequence.SequenceFormat.NativeText)
            for sequence in self._actions[action_id].shortcuts()
        )

    def apply_icons(self, color: QColor | str, size: int) -> None:
        for action_id, spec in self._specs.items():
            if spec.icon:
                self._actions[action_id].setIcon(icons.icon(spec.icon, color, size))
