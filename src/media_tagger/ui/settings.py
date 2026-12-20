"""Preferences and window state, kept in ``<config>/media-tagger/settings.ini``.

Every read falls back to the default when a value is missing or mangled: a hand-edited
settings file must never stop the app from starting. Lists and maps are stored as JSON,
because QSettings turns a one-item list back into a plain string.

Crop rules live here too, per folder, rather than in the folder's ``.media-tagger``: they
change only what this person sees, so a view-only window or a read-only share can crop.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields, replace
from enum import Enum
from pathlib import Path
from typing import Any, TypeVar

from PySide6.QtCore import QByteArray, QSettings

from media_tagger.core import paths
from media_tagger.core.crop import CropRule, CropRuleError
from media_tagger.theme.appearance import Appearance

T = TypeVar("T")
SETTINGS_FILE = "settings.ini"
MAX_RECENT = 10


@dataclass(frozen=True, slots=True)
class Behavior:
    autoplay: bool = True
    loop: bool = False
    muted: bool = False
    volume: float = 0.8
    scan_subfolders: bool = True
    reopen_last_folder: bool = True
    show_overlay: bool = True


class Settings:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.config_dir() / SETTINGS_FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._store = QSettings(str(self.path), QSettings.Format.IniFormat)
        self._discarded = False

    def appearance(self) -> Appearance:
        return self._read_dataclass("appearance", Appearance()).normalized()

    def set_appearance(self, appearance: Appearance) -> None:
        self._write_dataclass("appearance", appearance)

    def behavior(self) -> Behavior:
        return self._read_dataclass("behavior", Behavior())

    def set_behavior(self, behavior: Behavior) -> None:
        self._write_dataclass("behavior", behavior)

    def recent_folders(self) -> list[str]:
        value = self._json("recent/folders", [])
        return [item for item in value if isinstance(item, str)][:MAX_RECENT]

    def add_recent_folder(self, folder: Path) -> None:
        entry = str(folder)
        recent = [entry, *(item for item in self.recent_folders() if item != entry)]
        self._set("recent/folders", json.dumps(recent[:MAX_RECENT]))

    def clear_recent_folders(self) -> None:
        self._remove("recent/folders")

    def crop_rule(self, folder: Path) -> CropRule | None:
        return _crop_rule(self._json("crop/folders", {}).get(str(folder)))

    def set_crop_rule(self, folder: Path, rule: CropRule | None) -> None:
        folders = self._json("crop/folders", {})
        if rule is None:
            folders.pop(str(folder), None)
        else:
            folders[str(folder)] = _crop_json(rule)
        if folders:
            self._set("crop/folders", json.dumps(folders, sort_keys=True))
        else:
            self._remove("crop/folders")

    def recent_crop_rules(self) -> list[CropRule]:
        rules = (_crop_rule(item) for item in self._json("crop/recent", []))
        return [rule for rule in rules if rule is not None][:MAX_RECENT]

    def add_recent_crop_rule(self, rule: CropRule) -> None:
        """Put ``rule`` first, replacing an older entry with the same text."""
        recent = [rule, *(old for old in self.recent_crop_rules() if old.text != rule.text)]
        self._set("crop/recent", json.dumps([_crop_json(r) for r in recent[:MAX_RECENT]]))

    def shortcut_overrides(self) -> dict[str, list[str]]:
        value = self._json("shortcuts/overrides", {})
        return {
            key: [keys for keys in sequences if isinstance(keys, str)]
            for key, sequences in value.items()
            if isinstance(key, str) and isinstance(sequences, list)
        }

    def set_shortcut_overrides(self, overrides: dict[str, list[str]]) -> None:
        if overrides:
            self._set("shortcuts/overrides", json.dumps(overrides, sort_keys=True))
        else:
            self._remove("shortcuts/overrides")

    def window_state(self, name: str) -> QByteArray | None:
        value = self._store.value(f"window/{name}")
        return value if isinstance(value, QByteArray) and not value.isEmpty() else None

    def set_window_state(self, name: str, state: QByteArray) -> None:
        self._set(f"window/{name}", state)

    def window_flag(self, name: str, default: bool) -> bool:
        return _boolean(self._store.value(f"window/{name}"), default)

    def set_window_flag(self, name: str, value: bool) -> None:
        self._set(f"window/{name}", value)

    def sync(self) -> None:
        self._store.sync()

    def discard(self) -> None:
        """Forget every setting, those not yet written too, and write none from now on.

        A reset calls this before it removes the file, so that nothing writes it back.
        """
        self._store.clear()
        self._store.sync()
        self._discarded = True

    def _set(self, key: str, value: object) -> None:
        if not self._discarded:
            self._store.setValue(key, value)

    def _remove(self, key: str) -> None:
        if not self._discarded:
            self._store.remove(key)

    def _read_dataclass(self, group: str, default: Any) -> Any:
        values = {
            field.name: self._read(f"{group}/{field.name}", getattr(default, field.name))
            for field in fields(default)
        }
        return replace(default, **values)

    def _write_dataclass(self, group: str, value: Any) -> None:
        for field in fields(value):
            item = getattr(value, field.name)
            self._set(f"{group}/{field.name}", item.value if isinstance(item, Enum) else item)

    def _read(self, key: str, default: Any) -> Any:
        raw = self._store.value(key)
        if raw is None:
            return default
        try:
            if isinstance(default, bool):
                return _boolean(raw, default)
            if isinstance(default, Enum | int | float | str):
                return type(default)(raw)
        except (TypeError, ValueError):
            return default
        return default

    def _json(self, key: str, default: T) -> T:
        raw = self._store.value(key)
        if not isinstance(raw, str):
            return default
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return default
        return value if isinstance(value, type(default)) else default


def _crop_rule(entry: object) -> CropRule | None:
    if not isinstance(entry, dict):
        return None
    text, name = entry.get("text"), entry.get("name", "")
    if not isinstance(text, str) or not isinstance(name, str):
        return None
    try:
        return CropRule(text, name)
    except CropRuleError:
        return None


def _crop_json(rule: CropRule) -> dict[str, str]:
    return {"name": rule.name, "text": rule.text}


def _boolean(raw: object, default: bool) -> bool:
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in {"true", "1", "yes", "on"}:
        return True
    if text in {"false", "0", "no", "off"}:
        return False
    return default
