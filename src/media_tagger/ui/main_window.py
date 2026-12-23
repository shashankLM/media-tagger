"""The main window: one workspace seen through the library, canvas, transport and tag panel.

Every command is an action from ``ui.actions``; the window only decides what each one does.
Edits go straight to the workspace, which writes them before the screen changes, so there
is no "save" and nothing to lose on quit.

**Targets.** A tag key changes the selected files when more than one is selected, else the
current file. The tag panel shows the state of exactly those files, and copying a path or
name copies theirs.

**Comments** go to the file on screen, or to every selected file when asked. Text left in
the comment box is added to the files it was typed for (``_comment_on``) when the keys
leave the box, the panel moves to other files, the window locks or closes, and before a
folder opens, so that opening it again reads the comment back.

**Opening is off the GUI thread.** Scanning a large folder and folding its tag log take
seconds on a slow disk. Each open is a request object; a newer one cancels the older, and a
result arriving for anything but the latest request is dropped.

**One editing window per folder.** An open locks the folder before reading its log
(``ui.folder_lock``): the folder whose tags it uses, which for a folder inside a tagged
folder is the tagged one. A window that finds it locked by another gets a read-only
workspace: view-only is the user's own toggle or that, so the toggle can't lift it. Reload
tries the lock again; switching folders or closing lets it go. Tags a newer Media Tagger
wrote open read-only too, since this version may misread them.
"""

from __future__ import annotations

import itertools
import logging
import shlex
import threading
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QProcess, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from media_tagger import APP_NAME, __version__, desktop
from media_tagger.core import reset
from media_tagger.core.crop import CropRule
from media_tagger.core.defaults import load_default_tagset, save_default_tagset
from media_tagger.core.media import (
    IMAGE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    MediaItem,
    MediaKind,
    collect,
)
from media_tagger.core.tagset import MAX_HOTKEYS, TagSet, TagSetError, hotkey_for
from media_tagger.core.workspace import Change, Workspace, tag_root
from media_tagger.media.images import ImageLoader
from media_tagger.media.jobs import JobFailed, JobQueue
from media_tagger.media.playback import make_player
from media_tagger.media.thumbnails import ThumbnailCache
from media_tagger.theme import icons
from media_tagger.theme.manager import ThemeManager
from media_tagger.theme.palettes import FAMILIES
from media_tagger.ui.actions import EDITING, MENUS, Actions, Submenu
from media_tagger.ui.canvas import ZOOM_STEP, MediaCanvas, Overlay, OverlayTag
from media_tagger.ui.cheatsheet import ShortcutSheet
from media_tagger.ui.crop_dialog import CropRuleDialog
from media_tagger.ui.export_dialog import ExportDialog
from media_tagger.ui.folder_lock import FolderLock
from media_tagger.ui.guide import UserGuide
from media_tagger.ui.library import LibraryPanel
from media_tagger.ui.preferences import PreferencesDialog
from media_tagger.ui.reset_dialog import ResetDialog
from media_tagger.ui.settings import Settings
from media_tagger.ui.status import StatusBar
from media_tagger.ui.tag_panel import TagPanel, TagRow
from media_tagger.ui.tagset_editor import TagSetEditor
from media_tagger.ui.text import human_size, plural
from media_tagger.ui.transport import SPEEDS, Transport, format_time, speed_label
from media_tagger.ui.update_dialog import UpdateDialog

PREFETCH_AHEAD = 3
PREFETCH_BEHIND = 1
SEEK_MS = 1_000
SEEK_LONG_MS = 10_000
PANEL_WIDTH = 280
#: A side panel dragged narrower than this is treated as collapsed when shown again.
MIN_PANEL_WIDTH = 120
_PANELS = (("toggle_library", 0), ("toggle_tags", 2))

log = logging.getLogger(__name__)


@dataclass(frozen=True, eq=False)
class _OpenRequest:
    """One folder to open. Compared by identity: a newer request makes this one stale."""

    paths: tuple[Path, ...]
    recursive: bool
    default_tagset: TagSet
    #: The file to show, by the path the scan gives it.
    select: Path | None
    #: The window's lock, kept if the request opens the same folder again.
    lock: FolderLock | None
    #: Said with the outcome, as "Opening…" would replace anything said before it.
    notes: tuple[str, ...] = ()
    cancelled: threading.Event = field(default_factory=threading.Event)


@dataclass(frozen=True)
class _Opened:
    workspace: Workspace
    #: The window's lock on the folder: None when another window has it (the workspace is
    #: then read-only), or when no lock could be made, which ``lock_error`` says.
    lock: FolderLock | None
    lock_error: str = ""


def _open_workspace(request: _OpenRequest) -> _Opened | None:
    """Runs on a worker thread, so it reads nothing but ``request``.

    The lock comes before the log is read, so no other window can append between this
    read and this window's first edit.
    """
    folder, items = collect(
        request.paths, recursive=request.recursive, cancelled=request.cancelled.is_set
    )
    if request.cancelled.is_set():
        return None
    root = tag_root(folder)
    lock, error = _lock(root, request.lock)
    try:
        workspace = Workspace.open(
            folder,
            items,
            request.default_tagset,
            root=root,
            read_only=lock is None and not error,
        )
    except BaseException:
        if lock is not None and lock is not request.lock:
            lock.release()
        raise
    return _Opened(workspace, lock, error)


def _lock(root: Path, held: FolderLock | None) -> tuple[FolderLock | None, str]:
    if held is not None and held.root == root:
        return held, ""
    try:
        return FolderLock.acquire(root), ""
    except OSError as error:
        return None, str(error)


def _state(have: int, total: int) -> Qt.CheckState:
    if total and have == total:
        return Qt.CheckState.Checked
    return Qt.CheckState.PartiallyChecked if have else Qt.CheckState.Unchecked


def _files_suffix(count: int) -> str:
    return f"  ·  {count} files" if count > 1 else ""


#: The files the tag panel shows: the current one and the selection.
_Shown = tuple[str, tuple[str, ...]]


def _targets_of(current: str, selected: Sequence[str]) -> list[str]:
    """The files a key changes: the selected ones when more than one is, else the current."""
    if len(selected) > 1:
        return list(selected)
    return [current] if current else []


class MainWindow(QMainWindow):
    #: An open request finished, whether it succeeded or failed.
    open_finished = Signal()

    def __init__(self, theme: ThemeManager, settings: Settings) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self._theme = theme
        self._settings = settings
        self._behavior = settings.behavior()
        self._default_tagset = load_default_tagset()
        self._workspace: Workspace | None = None
        self._folder_lock: FolderLock | None = None
        self._request: _OpenRequest | None = None
        self._last_open: tuple[tuple[Path, ...], bool] | None = None
        self._current: MediaItem | None = None
        self._comment_on: _Shown = ("", ())
        self._previous_rel = ""
        self._shown_path = ""
        self._first_frame = False
        self._media_size: QSize | None = None
        self._locked = False
        self._was_maximized = False
        self._panel_scale = theme.appearance.scale
        self._sheet: ShortcutSheet | None = None
        self._guide: UserGuide | None = None
        self._updates: UpdateDialog | None = None

        self._thumbnails = ThumbnailCache(self)
        self._images = ImageLoader(self)
        self._player = make_player(self)
        self._opener = JobQueue(_open_workspace, self._opened, threads=1, parent=self)

        self.commands = Actions(self, settings.shortcut_overrides())
        self._library = LibraryPanel(theme, self._thumbnails)
        self._canvas = MediaCanvas(theme)
        self._transport = Transport(theme, self.commands)
        self._tags = TagPanel(theme)
        self._status = StatusBar()
        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._overlay_timer = QTimer(self)
        self._overlay_timer.setSingleShot(True)
        self._overlay_timer.setInterval(0)
        self._overlay_timer.timeout.connect(self._refresh_overlay)

        self._build_layout()
        self._submenus = self._build_menus()
        self._theme_group = self._build_theme_menu(self._submenus["themes"])
        self._crop_choices = QActionGroup(self)
        self._connect()
        self._refresh_key_hints()
        self._restore_layout()
        self._apply_behavior()
        self._apply_theme()
        self._show_media(None)
        self._refresh_panels()
        self._refresh_counts()
        self._update_actions()
        self._library.view_focus()

    # -- public ---------------------------------------------------------------------------

    @property
    def workspace(self) -> Workspace | None:
        return self._workspace

    @property
    def current(self) -> MediaItem | None:
        return self._current

    @property
    def library(self) -> LibraryPanel:
        return self._library

    @property
    def canvas(self) -> MediaCanvas:
        return self._canvas

    @property
    def tag_panel(self) -> TagPanel:
        return self._tags

    def open_paths(self, paths: Sequence[Path], *, select: Path | None = None) -> None:
        """Open files and folders. A single file opens its folder, showing that file."""
        candidates = [path.expanduser() for path in paths]
        existing = [path for path in candidates if path.exists()]
        notes: tuple[str, ...] = ()
        if len(existing) < len(candidates):
            missing = next(path for path in candidates if not path.exists())
            notes = (f"Not found: {missing}",)
        if not existing:
            self._say_notes(notes)
            return
        if len(existing) == 1 and existing[0].is_file():
            # The scan resolves the folder but keeps a linked file's own name.
            folder = existing[0].parent.resolve()
            file = folder / existing[0].name
            self._start_open((folder,), recursive=False, select=file, notes=notes)
        else:
            recursive = self._behavior.scan_subfolders
            self._start_open(tuple(existing), recursive=recursive, select=select, notes=notes)

    def reopen_last(self) -> None:
        recent = self._settings.recent_folders()
        if recent and Path(recent[0]).is_dir():
            self.open_paths([Path(recent[0])])

    def reload(self) -> None:
        if self._last_open is None:
            return
        paths, recursive = self._last_open
        self._thumbnails.retry_failed()
        self._images.clear()
        select = self._current.path if self._current is not None else None
        self._start_open(paths, recursive=recursive, select=select)

    # -- building ---------------------------------------------------------------------------

    def _build_layout(self) -> None:
        center = QWidget()
        column = QVBoxLayout(center)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._canvas, 1)
        column.addWidget(self._transport)
        for widget in (self._library, center, self._tags):
            self._splitter.addWidget(widget)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setCollapsible(1, False)
        panel = self._theme.metrics.px(PANEL_WIDTH)
        self._splitter.setSizes([panel, 4 * panel, panel])
        self.setCentralWidget(self._splitter)
        self.setStatusBar(self._status)

    def _build_menus(self) -> dict[str, QMenu]:
        submenus: dict[str, QMenu] = {}
        for title, entries in MENUS:
            menu = self.menuBar().addMenu(title)
            for entry in entries:
                if entry is None:
                    menu.addSeparator()
                elif isinstance(entry, Submenu):
                    submenus[entry.id] = menu.addMenu(entry.text)
                else:
                    menu.addAction(self.commands[entry.id])
        submenus["recent"].aboutToShow.connect(self._fill_recent)
        submenus["crop"].aboutToShow.connect(self._fill_crop_menu)
        submenus["crop"].setToolTipsVisible(True)
        return submenus

    def _build_theme_menu(self, menu: QMenu) -> QActionGroup:
        group = QActionGroup(self)
        for key, family in FAMILIES.items():
            action = menu.addAction(family.label)
            action.setCheckable(True)
            action.setData(key)
            group.addAction(action)
        group.triggered.connect(self._choose_family)
        return group

    def _connect(self) -> None:
        commands, library, player = self.commands, self._library, self._player
        handlers: dict[str, Callable[[], object]] = {
            "open_folder": self._choose_folder,
            "open_files": self._choose_files,
            "reload": self.reload,
            "export": self._export,
            "quit": self.close,
            "undo": lambda: self._history("Undo", Workspace.undo),
            "redo": lambda: self._history("Redo", Workspace.redo),
            "copy_path": lambda: self._copy_targets("path", lambda item: str(item.path)),
            "copy_name": lambda: self._copy_targets("name", lambda item: item.name),
            "copy_previous": self.copy_previous,
            "clear_tags": self.clear_tags,
            "review_next": self.review_and_next,
            "toggle_reviewed": self.toggle_reviewed,
            "comment": self._tags.focus_comment,
            "select_all": library.select_all,
            "preferences": self._preferences,
            "zoom_fit": self._canvas.zoom_fit,
            "zoom_actual": self._canvas.zoom_actual,
            "zoom_in": lambda: self._canvas.zoom_by(ZOOM_STEP),
            "zoom_out": lambda: self._canvas.zoom_by(1 / ZOOM_STEP),
            "ui_zoom_in": lambda: self._theme.zoom(1),
            "ui_zoom_out": lambda: self._theme.zoom(-1),
            "ui_zoom_reset": self._theme.reset_zoom,
            "toggle_dark": self._theme.toggle_dark,
            "next_theme": lambda: self._cycle_theme(1),
            "previous_theme": lambda: self._cycle_theme(-1),
            "next": lambda: self.go_by(1),
            "previous": lambda: self.go_by(-1),
            "extend_next": lambda: self.go_by(1, extend=True),
            "extend_previous": lambda: self.go_by(-1, extend=True),
            "first": lambda: library.set_current_row(0),
            "last": lambda: library.set_current_row(library.row_count() - 1),
            "next_unreviewed": lambda: self.go_unreviewed(1),
            "previous_unreviewed": lambda: self.go_unreviewed(-1),
            "filter": library.focus_filter,
            "play_pause": self.play_pause,
            "step_forward": lambda: self.step(1),
            "step_back": lambda: self.step(-1),
            "seek_forward": lambda: self._seek_by(SEEK_MS),
            "seek_back": lambda: self._seek_by(-SEEK_MS),
            "seek_forward_long": lambda: self._seek_by(SEEK_LONG_MS),
            "seek_back_long": lambda: self._seek_by(-SEEK_LONG_MS),
            "go_start": lambda: self._seek_to(0),
            "go_end": lambda: self._seek_to(player.duration),
            "faster": lambda: self._step_speed(1),
            "slower": lambda: self._step_speed(-1),
            "normal_speed": lambda: self._set_speed(1.0),
            "new_tag": self._tags.focus_add,
            "edit_tagset": self._edit_tagset,
            "edit_crop": self._edit_crop,
            "guide": self._show_guide,
            "shortcuts": self._show_shortcuts,
            "update": self._show_updates,
            "add_to_app_menu": self._add_to_app_menu,
            "remove_from_app_menu": self._remove_from_app_menu,
            "reset": self._reset,
            "about": self._about,
            "escape": self._escape,
        }
        for action_id, handler in handlers.items():
            commands[action_id].triggered.connect(handler)
        for index in range(MAX_HOTKEYS):
            commands[f"tag_{index + 1}"].triggered.connect(
                lambda _checked=False, i=index: self.toggle_tag_at(i)
            )
        for action_id, _ in _PANELS:
            commands[action_id].toggled.connect(
                lambda visible, a=action_id: self._toggle_panel(a, visible)
            )
        commands["focus_mode"].toggled.connect(self._apply_panels)
        commands["fullscreen"].toggled.connect(self._set_fullscreen)
        commands["overlay"].toggled.connect(self._set_overlay)
        commands["lock"].toggled.connect(self._set_locked)
        commands["loop"].toggled.connect(self._set_loop)
        commands["mute"].toggled.connect(self._set_muted)
        commands["subfolders"].toggled.connect(self._set_subfolders)

        library.current_changed.connect(self._on_current_changed)
        library.selection_changed.connect(self._refresh_tag_panel)
        for signal in (
            library.proxy.rowsInserted,
            library.proxy.rowsRemoved,
            library.proxy.layoutChanged,
            library.proxy.modelReset,
        ):
            signal.connect(lambda *_: self._overlay_timer.start())
        self._canvas.zoom_changed.connect(self._status.set_zoom)
        self._canvas.crop_changed.connect(self._on_crop_changed)
        self._tags.toggled.connect(self.toggle_tag)
        self._tags.add_requested.connect(self.add_tag)
        self._tags.reviewed_clicked.connect(self.toggle_reviewed)
        self._tags.edit_requested.connect(self._edit_tagset)
        box = self._tags.comment_box
        box.submitted.connect(self._submit_comment)
        box.cancelled.connect(self._drop_comment)
        box.left.connect(self._save_comment_draft)
        box.entered.connect(self._pause_for_comment)
        self._transport.seek_requested.connect(player.seek)
        self._transport.rate_requested.connect(self._set_speed)
        self._transport.volume_changed.connect(self._set_volume)
        self._images.loaded.connect(self._on_image_loaded)
        self._images.failed.connect(self._on_image_failed)
        player.frame_ready.connect(self._on_frame)
        player.position_changed.connect(self._transport.set_position)
        player.duration_changed.connect(self._transport.set_duration)
        player.playing_changed.connect(self._playback_icons)
        player.rate_changed.connect(self._transport.set_rate)
        player.media_ready.connect(self._on_video_ready)
        player.failed.connect(self._on_video_failed)
        self._theme.changed.connect(self._apply_theme)

    def _restore_layout(self) -> None:
        geometry = self._settings.window_state("geometry")
        if geometry is None or not self.restoreGeometry(geometry):
            available = self.screen().availableGeometry()
            self.resize(
                min(1440, round(available.width() * 0.85)),
                min(900, round(available.height() * 0.85)),
            )
        splitter = self._settings.window_state("splitter")
        if splitter is not None:
            self._splitter.restoreState(splitter)
        for action_id, _ in _PANELS:
            self.commands[action_id].setChecked(self._settings.window_flag(action_id, True))
        self._apply_panels()

    def _apply_behavior(self) -> None:
        behavior = self._behavior
        self.commands["loop"].setChecked(behavior.loop)
        self.commands["mute"].setChecked(behavior.muted)
        self.commands["overlay"].setChecked(behavior.show_overlay)
        self.commands["subfolders"].setChecked(behavior.scan_subfolders)
        self._player.set_looping(behavior.loop)
        self._player.set_muted(behavior.muted)
        self._player.set_volume(behavior.volume)
        self._transport.set_volume(behavior.volume)
        self._canvas.set_overlay_visible(behavior.show_overlay)

    def _apply_theme(self) -> None:
        appearance = self._theme.appearance
        self.commands.apply_icons(self._theme.palette.text, self._theme.metrics.px(20))
        self._playback_icons()
        self._refresh_tag_actions()
        for action in self._theme_group.actions():
            action.setChecked(action.data() == appearance.family)
        self._status.set_ui_scale(appearance.scale)
        self._scale_panels(appearance.scale)
        for panel in (self._library, self._tags):
            panel.setMinimumWidth(self._theme.metrics.px(200))
        self._settings.set_appearance(appearance)

    def _scale_panels(self, scale: float) -> None:
        """Keep the side panels' share of the window as the interface grows or shrinks."""
        ratio, self._panel_scale = scale / self._panel_scale, scale
        sizes = self._splitter.sizes()
        if ratio == 1 or sum(sizes) == 0:
            return
        for index in (0, 2):
            grown = round(sizes[index] * ratio)
            sizes[1] = max(sizes[1] - (grown - sizes[index]), 0)
            sizes[index] = grown
        self._splitter.setSizes(sizes)

    def _playback_icons(self) -> None:
        color, size = self._theme.palette.text, self._theme.metrics.px(20)
        playing, muted = self._player.is_playing, self._player.muted
        self.commands["play_pause"].setIcon(icons.icon("pause" if playing else "play", color, size))
        self.commands["mute"].setIcon(icons.icon("mute" if muted else "volume", color, size))

    def _refresh_tag_actions(self) -> None:
        tags = self._tagset().tags
        size = self._theme.metrics.px(14)
        for index in range(MAX_HOTKEYS):
            action = self.commands[f"tag_{index + 1}"]
            action.setVisible(index < len(tags))
            if index < len(tags):
                action.setText(tags[index].name.replace("&", "&&"))
                action.setIcon(icons.swatch(tags[index].color, size))

    # -- opening ----------------------------------------------------------------------------

    def _start_open(
        self,
        paths: tuple[Path, ...],
        *,
        recursive: bool,
        select: Path | None,
        notes: tuple[str, ...] = (),
    ) -> None:
        self._save_comment_draft()
        if self._request is not None:
            self._request.cancelled.set()
        request = _OpenRequest(
            paths, recursive, self._default_tagset.copy(), select, self._folder_lock, notes
        )
        self._request = request
        self._last_open = (paths, recursive)
        name = (paths[0].name or str(paths[0])) if len(paths) == 1 else f"{len(paths)} items"
        self._status.showMessage(f"Opening {name}…")
        if self._workspace is None:
            self._canvas.show_message(f"Opening {name}…", str(paths[0]), icon="folder")
        self._opener.submit(request, urgent=True)

    def _opened(self, request: _OpenRequest, result: _Opened | JobFailed | None) -> None:
        if request is not self._request:
            lock = result.lock if isinstance(result, _Opened) else None
            if lock is not None and lock is not self._folder_lock:
                lock.release()
            return
        self._request = None
        self._status.clearMessage()
        notes = list(request.notes)
        if isinstance(result, JobFailed):
            notes.append(f"Couldn't open {request.paths[0]}: {result.message}")
            if self._workspace is None:
                self._canvas.show_message("Couldn't open the folder", result.message, icon="broken")
        elif result is not None:
            notes += self._set_workspace(result, request.select)
        self._say_notes(notes)
        self.open_finished.emit()

    def _say_notes(self, notes: Sequence[str]) -> None:
        """Say ``notes`` as one message: said one by one, each would replace the last."""
        if notes:
            self._status.say("  ·  ".join(notes))

    def _set_workspace(self, opened: _Opened, select: Path | None) -> list[str]:
        """Show ``opened`` and return the notes about it the user should read."""
        self._save_comment_draft()
        self._comment_on = ("", ())
        workspace = opened.workspace
        notes = []
        self._keep_lock(opened.lock)
        self._workspace = workspace
        self._current = None
        self._previous_rel = ""
        self._library.set_workspace(workspace)
        self._show_media(None)
        self._canvas.set_crop_rule(self._settings.crop_rule(workspace.folder))
        self._settings.add_recent_folder(workspace.folder)
        if workspace.skipped_lines:
            lines = plural(workspace.skipped_lines, "damaged line")
            notes.append(f"Skipped {lines} in the tag log")
        shown = workspace.item_at(select) if select is not None else None
        if not (shown and self._library.set_current(shown.rel)):
            self._library.set_current_row(0)
        # A model reset emits no currentChanged.
        self._on_current_changed(self._library.current_rel())
        self._refresh_tag_actions()
        self._refresh_counts()
        self._refresh_title()
        self._apply_view_only()
        if workspace.read_only:
            notes.append(self._read_only_note())
        elif opened.lock_error:
            notes.append(f"Couldn't guard this folder against a second window: {opened.lock_error}")
        if not isinstance(QApplication.focusWidget(), QLineEdit):
            self._library.view_focus()
        return notes

    def _keep_lock(self, lock: FolderLock | None) -> None:
        """Hold ``lock`` from now on, letting the previous folder's go."""
        if self._folder_lock is not None and self._folder_lock is not lock:
            self._folder_lock.release()
        self._folder_lock = lock

    @property
    def _read_only(self) -> bool:
        return self._workspace is not None and self._workspace.read_only

    @property
    def _view_only(self) -> bool:
        """No tagging: the user's own choice, another window edits this folder, or a newer
        Media Tagger wrote its tags."""
        return self._locked or self._read_only

    @property
    def _newer_tags(self) -> bool:
        return self._workspace is not None and self._workspace.newer

    def _read_only_note(self) -> str:
        """Why the workspace refuses edits, which the user's toggle can't lift."""
        if self._newer_tags:
            return (
                f"A newer {APP_NAME} wrote these tags, so this window is view-only. Update "
                f"{APP_NAME} to edit them."
            )
        return self._held_elsewhere_note()

    def _held_elsewhere_note(self) -> str:
        keys = self.commands["reload"].shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        reload = f"press {keys}" if keys else "reload it"
        workspace = self._workspace
        if workspace is not None and workspace.folder != workspace.root:
            held = f"Another Media Tagger window is editing the tags kept in {workspace.root}"
        else:
            held = "This folder is open in another Media Tagger window"
        return f"{held}, so this one is view-only. Close it there, then {reload} to edit here."

    def _choose_folder(self) -> None:
        start = str(self._workspace.folder) if self._workspace is not None else str(Path.home())
        folder = QFileDialog.getExistingDirectory(self, "Open folder", start)
        if folder:
            self.open_paths([Path(folder)])

    def _choose_files(self) -> None:
        extensions = sorted(IMAGE_EXTENSIONS | VIDEO_EXTENSIONS)
        patterns = " ".join(f"*{ext} *{ext.upper()}" for ext in extensions)
        start = str(self._workspace.folder) if self._workspace is not None else str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(
            self, "Open files", start, f"Images and videos ({patterns});;All files (*)"
        )
        if files:
            self.open_paths([Path(file) for file in files])

    def _fill_recent(self) -> None:
        menu = self._submenus["recent"]
        menu.clear()
        folders = [folder for folder in self._settings.recent_folders() if Path(folder).is_dir()]
        for folder in folders:
            menu.addAction(folder.replace("&", "&&")).triggered.connect(
                lambda _checked=False, f=folder: self.open_paths([Path(f)])
            )
        if not folders:
            menu.addAction("No recent folders").setEnabled(False)
        menu.addSeparator()
        clear = menu.addAction("Clear list")
        clear.setEnabled(bool(folders))
        clear.triggered.connect(self._settings.clear_recent_folders)

    def _set_subfolders(self, include: bool) -> None:
        """Remember the choice, and show what is open that way now, at the same file."""
        self._update_behavior(scan_subfolders=include)
        if self._last_open is not None and self._last_open[1] != include:
            paths, _ = self._last_open
            select = self._current.path if self._current is not None else None
            self._start_open(paths, recursive=include, select=select)

    # -- crop ---------------------------------------------------------------------------------

    def _fill_crop_menu(self) -> None:
        menu = self._submenus["crop"]
        menu.clear()
        current = self._canvas.crop_rule
        rules: list[CropRule | None] = [None, *self._settings.recent_crop_rules()]
        if current not in rules:
            rules.insert(1, current)
        for rule in rules:
            action = menu.addAction("No crop" if rule is None else rule.label.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(rule == current)
            if rule is not None:
                action.setToolTip(rule.text)
            action.triggered.connect(lambda _checked=False, r=rule: self._set_crop_rule(r))
            self._crop_choices.addAction(action)

    def _edit_crop(self) -> None:
        if self._workspace is None:
            return
        image = self._canvas.image
        frame = None if image is None or image.isNull() else (image.width(), image.height())
        dialog = CropRuleDialog(
            self._theme,
            self._canvas.crop_rule,
            self._settings.recent_crop_rules(),
            frame,
            self,
        )
        try:
            if dialog.exec():
                self._set_crop_rule(dialog.rule())
        finally:
            dialog.deleteLater()

    def _set_crop_rule(self, rule: CropRule | None) -> None:
        """Crop this folder with ``rule``, or show whole frames for None, from now on.

        No view-only check: a crop changes only what this person sees, and it is kept in
        the app's settings, not in the folder.
        """
        if self._workspace is None:
            return
        self._settings.set_crop_rule(self._workspace.folder, rule)
        if rule is not None:
            self._settings.add_recent_crop_rule(rule)
        self._canvas.set_crop_rule(rule)
        if rule is None:
            self._status.say("No crop for this folder")
        elif self._canvas.crop_error:
            self._status.say(f"The crop rule fails on this frame: {self._canvas.crop_error}")
        else:
            self._status.say(f"Cropping this folder with “{rule.label}”")

    def _on_crop_changed(self) -> None:
        crop, error, rule = self._canvas.crop, self._canvas.crop_error, self._canvas.crop_rule
        label = rule.label if rule is not None else ""
        if error:
            self._status.set_crop("Crop failed", f"{label}: {error}")
        elif crop is not None:
            right, bottom = crop.x() + crop.width(), crop.y() + crop.height()
            self._status.set_crop(
                f"Crop {crop.width()} × {crop.height()}",
                f"{label}: left {crop.x()}, top {crop.y()}, right {right}, bottom {bottom}",
            )
        else:
            self._status.set_crop("")

    # -- navigation ---------------------------------------------------------------------------

    def go_by(self, delta: int, *, extend: bool = False) -> None:
        count = self._library.row_count()
        if count == 0:
            return
        row = self._library.current_row()
        target = row + delta if row >= 0 else 0
        if 0 <= target < count:
            self._library.set_current_row(target, extend=extend)
        elif not extend:
            self._canvas.toast("Last file" if delta > 0 else "First file")

    def go_unreviewed(self, direction: int) -> None:
        workspace = self._workspace
        if workspace is None:
            return
        start = self._library.current_row() + direction
        found = next(
            (
                rel
                for rel in self._library.rels_from(start, direction)
                if not workspace.annotation(rel).reviewed
            ),
            None,
        )
        if found is None:
            self._canvas.toast(f"No unreviewed files {'below' if direction > 0 else 'above'}")
        else:
            self._library.set_current(found)

    # -- copying ------------------------------------------------------------------------------

    def _copy_targets(self, what: str, text: Callable[[MediaItem], str]) -> None:
        """Put ``text`` of each target on the clipboard, a line each, in list order."""
        workspace = self._workspace
        items = [workspace.item(rel) for rel in self._targets()] if workspace is not None else []
        lines = [text(item) for item in items if item is not None]
        if not lines:
            return
        QApplication.clipboard().setText("\n".join(lines))
        copied = plural(len(lines), what) if len(lines) > 1 else f"the {what}"
        self._canvas.toast(f"Copied {copied}")

    # -- tagging ------------------------------------------------------------------------------

    def toggle_tag_at(self, index: int) -> None:
        tags = self._tagset().tags
        if 0 <= index < len(tags):
            self.toggle_tag(tags[index].id)

    def toggle_tag(self, tag_id: str) -> None:
        targets = self._targets()
        tag = self._tagset().get(tag_id)
        if not targets or tag is None:
            return
        change = self._edit(lambda workspace: workspace.toggle_tag(targets, tag_id))
        if change is not None:
            added = tag_id in next(iter(change.after.values())).tags
            sign = "+" if added else "−"
            self._canvas.toast(f"{sign} {tag.name}{_files_suffix(len(targets))}", tag.color)

    def add_tag(self, name: str) -> None:
        """Add a tag named ``name`` (or reuse the one by that name) and put it on the targets."""
        if self._view_only:
            return
        tagset = self._tagset()
        tag = next((tag for tag in tagset if tag.name.casefold() == name.casefold()), None)
        if tag is None:
            edited = tagset.copy()
            try:
                tag = edited.add(name)
            except TagSetError as error:
                self._status.say(str(error))
                return
            if not self._set_tagset(edited):
                return
        workspace, targets = self._workspace, self._targets()
        if workspace is None or not targets:
            return
        if not all(tag.id in workspace.annotation(rel).tags for rel in targets):
            self.toggle_tag(tag.id)

    def clear_tags(self) -> None:
        targets = self._targets()
        if self._edit(lambda workspace: workspace.clear_tags(targets)) is not None:
            self._canvas.toast(f"Tags cleared{_files_suffix(len(targets))}")

    def copy_previous(self) -> None:
        workspace = self._workspace
        targets = [rel for rel in self._targets() if rel != self._previous_rel]
        if workspace is None or self._view_only or not targets:
            return
        previous = workspace.item(self._previous_rel) if self._previous_rel else None
        if previous is None:
            self._canvas.toast("No previous file yet")
            return
        tags = workspace.annotation(previous.rel).tags
        if not tags:
            self._canvas.toast("The previous file has no tags")
        elif all(workspace.annotation(rel).tags == tags for rel in targets):
            self._canvas.toast("Already tagged the same")
        elif self._edit(lambda ws: ws.set_tags(targets, tags)) is not None:
            self._canvas.toast(f"Copied tags from {previous.name}")

    def review_and_next(self) -> None:
        workspace, targets = self._workspace, self._targets()
        if not targets or workspace is None or self._view_only:
            return
        reviewed = all(workspace.annotation(rel).reviewed for rel in targets)
        if not reviewed and self._edit(lambda ws: ws.set_reviewed(targets, True)) is None:
            return  # Not saved: moving on would leave the file looking done.
        last = max(self._library.selected_rows(), default=self._library.current_row())
        if last + 1 < self._library.row_count():
            self._library.set_current_row(last + 1)
        else:
            self._canvas.toast("Reviewed  ·  that was the last file")

    def toggle_reviewed(self) -> None:
        workspace, targets = self._workspace, self._targets()
        if workspace is not None and targets:
            reviewed = not all(workspace.annotation(rel).reviewed for rel in targets)
            if self._edit(lambda ws: ws.set_reviewed(targets, reviewed)) is not None:
                self._canvas.toast("✓ Reviewed" if reviewed else "Not reviewed")
        self._refresh_tag_panel()

    def _history(self, label: str, step: Callable[[Workspace], Change | None]) -> None:
        change = self._edit(step)
        if change is None:
            return
        if len(change.paths) == 1 and change.paths[0] != self._library.current_rel():
            self._library.set_current(change.paths[0])
        self._canvas.toast(f"{label}{_files_suffix(len(change.paths))}")

    def _targets(self) -> list[str]:
        return _targets_of(self._library.current_rel(), self._library.selected_rels())

    def _tagset(self) -> TagSet:
        return self._workspace.tagset if self._workspace is not None else self._default_tagset

    def _tag_counts(self) -> Counter[str]:
        return self._workspace.tag_counts() if self._workspace is not None else Counter()

    def _edit(self, edit: Callable[[Workspace], Change | None]) -> Change | None:
        workspace = self._workspace
        if workspace is None or self._view_only:
            return None
        try:
            change = edit(workspace)
        except OSError as error:
            self._status.say(f"Couldn't save the tags: {error.strerror or error}")
            return None
        if change is not None:
            self._library.refresh(change.paths)
            self._refresh_panels()
            self._refresh_counts()
            self._update_actions()
        return change

    def _set_tagset(self, tagset: TagSet) -> bool:
        try:
            save_default_tagset(tagset)
            change = self._workspace.update_tagset(tagset) if self._workspace else None
        except OSError as error:
            self._status.say(f"Couldn't save the tag set: {error.strerror or error}")
            return False
        self._default_tagset = tagset.copy()
        if change is not None:
            self._library.refresh(change.paths)
        self._library.tagset_changed()
        self._refresh_tag_actions()
        self._refresh_panels()
        self._refresh_counts()
        self._update_actions()
        return True

    def _edit_tagset(self) -> None:
        if self._view_only:
            return
        editor = TagSetEditor(self._tagset(), self._tag_counts(), self)
        try:
            if editor.exec():
                self._set_tagset(editor.tagset())
        finally:
            editor.deleteLater()

    def _set_locked(self, locked: bool) -> None:
        if locked:
            self._save_comment_draft()
        self._locked = locked
        self._apply_view_only()
        if not locked and self._read_only:
            self._status.say(self._read_only_note())
        else:
            self._canvas.toast("View only: tagging is locked" if locked else "Tagging unlocked")

    def _apply_view_only(self) -> None:
        view_only = self._view_only
        why = ""
        if self._read_only:
            why = "tags from a newer version" if self._newer_tags else "open in another window"
        self._status.set_locked(view_only, why)
        self._tags.set_editable(not view_only)
        self._update_actions()
        self._refresh_tag_panel()

    # -- commenting --------------------------------------------------------------------------

    def _submit_comment(self, everywhere: bool) -> None:
        """Enter in the comment box: add the comment, to every selected file when asked or
        ticked, and hand the keys back to the list. Unsaved, it keeps the text and the keys."""
        box = self._tags.comment_box
        if box.text().strip():
            everywhere = everywhere or self._tags.comment_everywhere()
            if not self._save_comment(self._comment_on, everywhere):
                return
        box.clear()
        self._library.view_focus()

    def _drop_comment(self) -> None:
        self._tags.comment_box.clear()
        self._library.view_focus()

    def _save_comment_draft(self) -> None:
        self._save_comment(self._comment_on, self._tags.comment_everywhere())

    def _move_comment_on(self, shown: _Shown) -> None:
        """The panel shows other files: what the box holds goes to the ones it was typed for,
        and a new selection unticks "All N selected"."""
        typed_for, self._comment_on = self._comment_on, shown
        self._save_comment(typed_for, self._tags.comment_everywhere())
        if shown[1] != typed_for[1]:
            self._tags.all_selected.setChecked(False)

    def _save_comment(self, on: _Shown, everywhere: bool) -> bool:
        """Add the box's text to the file ``on`` showed, or to every selected one, and empty
        the box; whether it was saved."""
        box = self._tags.comment_box
        text = box.text()
        current, selected = on
        rels = _targets_of(current, selected if everywhere else ())
        if not text.strip() or not rels:
            return False
        if self._edit(lambda workspace: workspace.add_comment(rels, text)) is None:
            return False
        box.clear()
        self._canvas.toast(self._comment_added(rels))
        return True

    def _comment_added(self, rels: Sequence[str]) -> str:
        """The toast for a comment added to ``rels``, naming the file once it is off screen."""
        workspace = self._workspace
        if len(rels) == 1 and rels[0] != self._library.current_rel() and workspace is not None:
            item = workspace.item(rels[0])
            if item is not None:
                return f"Comment added to {item.name}"
        return f"Comment added{_files_suffix(len(rels))}"

    def _pause_for_comment(self) -> None:
        if self._is_video() and self._player.is_playing:
            self._player.pause()

    # -- playback ----------------------------------------------------------------------------

    def _is_video(self) -> bool:
        return self._current is not None and self._current.kind is MediaKind.VIDEO

    def play_pause(self) -> None:
        if self._is_video():
            self._player.toggle_playing()

    def step(self, frames: int) -> None:
        """Step frames in a video; on an image, go to the next or previous file instead."""
        if self._is_video():
            self._player.step(frames)
        else:
            self.go_by(frames)

    def _seek_by(self, ms: int) -> None:
        if self._is_video():
            self._player.seek_by(ms)

    def _seek_to(self, ms: int) -> None:
        if self._is_video():
            self._player.seek(ms)

    def _step_speed(self, direction: int) -> None:
        rate = self._player.rate
        faster = [speed for speed in SPEEDS if speed > rate + 1e-6]
        slower = [speed for speed in SPEEDS if speed < rate - 1e-6]
        if direction > 0:
            self._set_speed(faster[0] if faster else SPEEDS[-1])
        else:
            self._set_speed(slower[-1] if slower else SPEEDS[0])

    def _set_speed(self, rate: float) -> None:
        self._player.set_rate(rate)
        self._transport.set_rate(rate)
        self._canvas.toast(speed_label(rate))

    def _set_loop(self, looping: bool) -> None:
        self._player.set_looping(looping)
        self._update_behavior(loop=looping)

    def _set_muted(self, muted: bool) -> None:
        self._player.set_muted(muted)
        self._playback_icons()
        self._update_behavior(muted=muted)

    def _set_volume(self, volume: float) -> None:
        self._player.set_volume(volume)
        self._update_behavior(volume=volume)

    def _update_behavior(self, **changes: bool | float) -> None:
        self._behavior = replace(self._behavior, **changes)
        self._settings.set_behavior(self._behavior)

    # -- view ---------------------------------------------------------------------------------

    def _choose_family(self, action: QAction) -> None:
        family = str(action.data())
        self._theme.set_appearance(replace(self._theme.appearance, family=family), immediate=True)

    def _cycle_theme(self, steps: int) -> None:
        self._theme.cycle_family(steps)
        self._canvas.toast(f"{FAMILIES[self._theme.appearance.family].label} theme")

    def _toggle_panel(self, action_id: str, visible: bool) -> None:
        if visible and self.commands["focus_mode"].isChecked():
            self.commands["focus_mode"].setChecked(False)
        self._settings.set_window_flag(action_id, visible)
        self._apply_panels()

    def _apply_panels(self) -> None:
        focus = self.commands["focus_mode"].isChecked()
        self.menuBar().setVisible(not focus)
        self._status.setVisible(not focus)
        visible = {
            index: not focus and self.commands[action_id].isChecked()
            for action_id, index in _PANELS
        }
        for index, shown in visible.items():
            self._splitter.widget(index).setVisible(shown)
        # A re-shown panel gets its old width back, but sizes() reports it only after this.
        self._splitter.refresh()
        sizes = self._splitter.sizes()
        for index, shown in visible.items():
            if shown and sum(sizes) > 0 and sizes[index] < MIN_PANEL_WIDTH:
                width = self._theme.metrics.px(PANEL_WIDTH)
                sizes[index], sizes[1] = width, max(sizes[1] - width, 0)
                self._splitter.setSizes(sizes)

    def _set_fullscreen(self, fullscreen: bool) -> None:
        if fullscreen:
            self._was_maximized = self.isMaximized()
            self.showFullScreen()
        elif self._was_maximized:
            self.showMaximized()
        else:
            self.showNormal()

    def _set_overlay(self, visible: bool) -> None:
        self._canvas.set_overlay_visible(visible)
        self._update_behavior(show_overlay=visible)

    def _escape(self) -> None:
        for action_id in ("focus_mode", "fullscreen"):
            if self.commands[action_id].isChecked():
                self.commands[action_id].setChecked(False)
                return
        if len(self._library.selected_rows()) > 1:
            self._library.set_current(self._library.current_rel())

    def _refresh_key_hints(self) -> None:
        """Hints that name keys name the ones bound now, not the defaults."""
        key = self.commands.key_text
        self._tags.set_key_hints(key("edit_tagset"), key("review_next"), key("toggle_reviewed"))
        self._transport.set_speed_keys(key("slower"), key("faster"), key("normal_speed"))

    def _preferences(self) -> None:
        overrides = self._settings.shortcut_overrides()
        dialog = PreferencesDialog(self._theme, self._behavior, self.commands, overrides, self)
        try:
            if not dialog.exec():
                return
            self._behavior = dialog.behavior()
            self._settings.set_behavior(self._behavior)
            self._apply_behavior()
            overrides = dialog.overrides()
            self._settings.set_shortcut_overrides(overrides)
            self.commands.apply_shortcuts(overrides)
            self._refresh_key_hints()
            if self._current is None:
                self._show_placeholder()
        finally:
            dialog.deleteLater()

    def _export(self) -> None:
        if self._workspace is None:
            return
        dialog = ExportDialog(self._workspace, self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _show_guide(self) -> None:
        if self._guide is None:
            self._guide = UserGuide(self._theme, self.commands, self)
        self._guide.refresh()
        self._guide.show()
        self._guide.raise_()
        self._guide.activateWindow()

    def _show_shortcuts(self) -> None:
        if self._sheet is None:
            self._sheet = ShortcutSheet(self.commands, self)
        self._sheet.refresh()
        self._sheet.show()
        self._sheet.raise_()
        self._sheet.activateWindow()

    def _show_updates(self) -> None:
        if self._updates is None:
            self._updates = UpdateDialog(self._theme, self)
            self._updates.restart_requested.connect(self._restart)
        self._updates.start()
        self._updates.show()
        self._updates.raise_()
        self._updates.activateWindow()

    def _restart(self) -> None:
        """Start this installation again in the folder open now, then close this window."""
        command = desktop.launch_command()
        folders = [str(path) for path in self._last_open[0]] if self._last_open else []
        started, _ = QProcess.startDetached(command[0], [*command[1:], *folders])
        if not started:
            self._status.say(f"Couldn't start {shlex.join(command)}: start {APP_NAME} again")
            return
        self.close()

    def _reset(self) -> None:
        dialog = ResetDialog(self._theme, self)
        try:
            if not dialog.exec():
                return
            settings, cache = dialog.settings_box.isChecked(), dialog.cache_box.isChecked()
        finally:
            dialog.deleteLater()
        self._reset_and_restart(settings=settings, cache=cache)

    def _reset_and_restart(self, *, settings: bool, cache: bool) -> None:
        """Close, forget what was chosen, and start a fresh Media Tagger.

        Closing first stops the background work that writes to the cache and lets the folder
        lock go.
        """
        self.close()
        try:
            if settings:
                self._settings.discard()
                reset.settings().remove()
            if cache:
                reset.cache().remove()
        except OSError as error:
            log.warning("the reset left files behind: %s", error)
        command = desktop.launch_command()
        started, _ = QProcess.startDetached(command[0], command[1:])
        if not started:
            log.warning("couldn't start %s after the reset", shlex.join(command))

    def _about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>Tag images and videos at the file level, or just view them.</p>"
            "<p>Tags are saved next to the media, in a <code>.media-tagger</code> folder.</p>",
        )

    def _add_to_app_menu(self) -> None:
        entry, _ = desktop.installed_files()
        updating = entry.is_file()
        try:
            desktop.install()
        except OSError as error:
            self._status.say(f"Couldn't add {APP_NAME} to the app menu: {error}")
            return
        command = shlex.join(desktop.launch_command())
        done = f"Updated {APP_NAME} in" if updating else f"Added {APP_NAME} to"
        self._status.say(f"{done} the app menu: it starts {command}")

    def _remove_from_app_menu(self) -> None:
        try:
            removed = desktop.uninstall()
        except OSError as error:
            self._status.say(f"Couldn't remove {APP_NAME} from the app menu: {error}")
            return
        self._status.say(
            f"Removed {APP_NAME} from the app menu"
            if removed
            else f"{APP_NAME} wasn't in the app menu"
        )

    # -- showing the current file ---------------------------------------------------------------

    def _on_current_changed(self, rel: str) -> None:
        workspace = self._workspace
        item = workspace.item(rel) if workspace is not None and rel else None
        if item != self._current:
            if self._current is not None:
                self._previous_rel = self._current.rel
            self._current = item
            self._show_media(item)
            self._refresh_info()
        self._refresh_panels()

    def _show_media(self, item: MediaItem | None) -> None:
        self._shown_path = ""
        self._media_size = None
        video = item is not None and item.kind is MediaKind.VIDEO
        self._transport.set_video_mode(video)
        self._transport.set_info("")
        if not video and self._player.source is not None:
            self._player.unload()
        if item is None:
            self._show_placeholder()
        elif video:
            self._first_frame = True
            self._canvas.show_loading()
            self._transport.set_duration(0)
            self._transport.set_frame(-1, 0)
            self._player.load(item.path, autoplay=self._behavior.autoplay)
        else:
            image = self._images.request(str(item.path))
            if image is None:
                self._canvas.show_loading()
            else:
                self._display_image(item, image)
        self._prefetch()

    def _show_placeholder(self) -> None:
        workspace = self._workspace
        if workspace is None:
            keys = self.commands.shortcut_text("open_folder")
            how = f"Press {keys}" if keys else "Use File › Open folder"
            detail = f"{how}, or drop files and folders here"
            self._canvas.show_message("Open a folder to start", detail, icon="folder")
        elif not workspace.items:
            self._canvas.show_message(
                "No images or videos here", str(workspace.folder), icon="image"
            )
        else:
            detail = "Change or clear the filter to see more files"
            self._canvas.show_message("Nothing matches the filter", detail, icon="filter")

    def _display_image(self, item: MediaItem, image: QImage) -> None:
        self._shown_path = str(item.path)
        self._media_size = image.size()
        self._canvas.show_image(image, new_media=True)
        size = f"{image.width()} × {image.height()}"
        self._transport.set_info(f"{size}  ·  {human_size(item.size)}")
        self._refresh_info()

    def _prefetch(self) -> None:
        workspace, row = self._workspace, self._library.current_row()
        if workspace is None or row < 0:
            return
        rels = itertools.chain(
            itertools.islice(self._library.rels_from(row + 1, 1), PREFETCH_AHEAD),
            itertools.islice(self._library.rels_from(row - 1, -1), PREFETCH_BEHIND),
        )
        items = [workspace.item(rel) for rel in rels]
        self._images.prefetch(
            [str(item.path) for item in items if item is not None and item.kind is MediaKind.IMAGE]
        )

    def _on_image_loaded(self, path: str, image: QImage) -> None:
        item = self._current
        if item is None or item.kind is not MediaKind.IMAGE:
            return
        if str(item.path) == path and self._shown_path != path:
            self._display_image(item, image)

    def _on_image_failed(self, path: str, message: str) -> None:
        if self._current is not None and str(self._current.path) == path:
            self._canvas.show_error(message)

    def _on_frame(self, image: QImage) -> None:
        item = self._current
        if item is None or item.kind is not MediaKind.VIDEO or self._player.source != item.path:
            return
        first, self._first_frame = self._first_frame, False
        self._canvas.show_image(image, new_media=first)
        self._transport.set_frame(self._player.frame_index, self._player.frame_count)
        if first:
            self._media_size = image.size()
            self._refresh_info()

    def _on_video_ready(self) -> None:
        self._transport.set_duration(self._player.duration)
        self._transport.set_frame(self._player.frame_index, self._player.frame_count)
        self._refresh_info()

    def _on_video_failed(self, message: str) -> None:
        if self._is_video():
            self._canvas.show_error(message)

    # -- refreshing ---------------------------------------------------------------------------

    def _refresh_panels(self) -> None:
        self._refresh_tag_panel()
        self._refresh_overlay()

    def _refresh_tag_panel(self) -> None:
        shown = (self._library.current_rel(), tuple(self._library.selected_rels()))
        if shown != self._comment_on:
            self._move_comment_on(shown)
        current, selected = shown
        workspace, tagset = self._workspace, self._tagset()
        targets = _targets_of(current, selected)
        annotations = [workspace.annotation(rel) for rel in targets] if workspace else []
        counts = self._tag_counts()
        rows = [
            TagRow(
                tag,
                hotkey_for(index),
                _state(sum(tag.id in a.tags for a in annotations), len(annotations)),
                counts[tag.id],
            )
            for index, tag in enumerate(tagset)
        ]
        self._tags.set_tags(rows, tagset.name)
        reviewed = _state(sum(a.reviewed for a in annotations), len(annotations))
        self._tags.set_targets(len(targets), reviewed)
        comments = workspace.annotation(current).comments if workspace and current else ()
        self._tags.set_comments(comments, len(selected))

    def _refresh_overlay(self) -> None:
        workspace, item = self._workspace, self._current
        if workspace is None or item is None:
            self._canvas.set_overlay(None)
            return
        annotation = workspace.annotation(item.rel)
        tags = tuple(
            OverlayTag(tag.name, tag.color, hotkey_for(index))
            for index, tag in enumerate(workspace.tagset)
            if tag.id in annotation.tags
        )
        row, count = self._library.current_row(), self._library.row_count()
        position = f"{row + 1} / {count}" if row >= 0 else ""
        self._canvas.set_overlay(Overlay(tags, annotation.reviewed, position, item.rel))

    def _refresh_info(self) -> None:
        item = self._current
        if item is None:
            self._tags.set_info([])
            return
        kind = "video" if item.kind is MediaKind.VIDEO else "image"
        modified = datetime.fromtimestamp(item.mtime).strftime("%Y-%m-%d %H:%M")
        rows = [
            ("Name", item.name),
            ("Folder", item.folder or "(top level)"),
            ("Type", f"{item.path.suffix.lstrip('.').upper()} {kind}"),
            ("Size", human_size(item.size)),
            ("Modified", modified),
        ]
        if self._media_size is not None:
            rows.append(("Dimensions", f"{self._media_size.width()} × {self._media_size.height()}"))
        player = self._player
        if item.kind is MediaKind.VIDEO and player.source == item.path and player.duration > 0:
            rows.append(("Duration", format_time(player.duration)))
            if player.fps > 0:
                fps = f"{player.fps:.3f}".rstrip("0").rstrip(".")
                rows += [("Frames", str(player.frame_count)), ("Frame rate", f"{fps} fps")]
        self._tags.set_info(rows)

    def _refresh_counts(self) -> None:
        workspace = self._workspace
        if workspace is None:
            self._status.set_counts(0, 0, 0, 0)
            self._status.set_location("")
            return
        self._status.set_counts(len(workspace.items), *workspace.counts())
        root = workspace.root
        if workspace.folder != root:
            location = f"Using the tags of {root.name or root}"
            self._status.set_location(location, str(workspace.data_dir or root))
        elif workspace.uses_fallback:
            location = "Read-only folder: tags kept in app data"
            self._status.set_location(location, str(workspace.data_dir))
        else:
            self._status.set_location("")

    def _refresh_title(self) -> None:
        workspace = self._workspace
        name = (workspace.folder.name or str(workspace.folder)) if workspace is not None else ""
        self.setWindowTitle(f"{name} — {APP_NAME}" if name else APP_NAME)

    def _update_actions(self) -> None:
        workspace = self._workspace
        editing = workspace is not None and not self._view_only
        for action_id in EDITING:
            self.commands[action_id].setEnabled(editing)
        can_undo = can_redo = False
        if workspace is not None and not self._view_only:
            can_undo, can_redo = workspace.can_undo, workspace.can_redo
        self.commands["undo"].setEnabled(can_undo)
        self.commands["redo"].setEnabled(can_redo)
        self.commands["new_tag"].setEnabled(not self._view_only)
        self.commands["edit_tagset"].setEnabled(not self._view_only)
        for action_id in ("reload", "export", "edit_crop", "copy_path", "copy_name"):
            self.commands[action_id].setEnabled(workspace is not None)
        self._submenus["crop"].menuAction().setEnabled(workspace is not None)

    # -- events -------------------------------------------------------------------------------

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            action = self.commands["fullscreen"]
            if action.isChecked() != self.isFullScreen():
                action.blockSignals(True)
                action.setChecked(self.isFullScreen())
                action.blockSignals(False)
        super().changeEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.open_paths(paths)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._save_comment_draft()
        self._settings.set_window_state("geometry", self.saveGeometry())
        self._settings.set_window_state("splitter", self._splitter.saveState())
        self._settings.sync()
        if self._request is not None:
            self._request.cancelled.set()
            self._request = None
        self._keep_lock(None)
        if self._player.source is not None:
            self._player.unload()
        self._opener.shutdown()
        self._images.shutdown()
        self._thumbnails.shutdown()
        if self._updates is not None:
            self._updates.shutdown()
        super().closeEvent(event)
