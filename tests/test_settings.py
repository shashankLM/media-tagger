"""Settings: what the window remembers between runs, and how damaged values fall back."""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QSettings

from media_tagger.core.crop import CropRule
from media_tagger.theme.appearance import Appearance, Backdrop, Density
from media_tagger.ui.settings import MAX_RECENT, Behavior, Settings


def _raw(settings: Settings) -> QSettings:
    return QSettings(str(settings.path), QSettings.Format.IniFormat)


def test_appearance_and_behaviour_survive_a_restart() -> None:
    appearance = Appearance(
        family="nord",
        dark=False,
        scale=1.4,
        font_family="Noto Serif",
        font_size=12.5,
        density=Density.SPACIOUS,
        backdrop=Backdrop.CHECKER,
    )
    behavior = Behavior(autoplay=False, loop=True, volume=0.25, scan_subfolders=False)
    settings = Settings()
    settings.set_appearance(appearance)
    settings.set_behavior(behavior)
    settings.sync()
    again = Settings()
    assert again.appearance() == appearance.normalized()
    assert again.behavior() == behavior


def test_damaged_values_fall_back_to_defaults() -> None:
    settings = Settings()
    raw = _raw(settings)
    raw.setValue("appearance/scale", "huge")
    raw.setValue("appearance/density", "roomy")
    raw.setValue("behavior/autoplay", "maybe")
    raw.setValue("recent/folders", "{not json")
    raw.setValue("shortcuts/overrides", '{"next": ["J", 3], "undo": "K"}')
    raw.sync()
    again = Settings()
    assert again.appearance().scale == Appearance().scale
    assert again.appearance().density is Appearance().density
    assert again.behavior().autoplay is Behavior().autoplay
    assert again.recent_folders() == []
    assert again.shortcut_overrides() == {"next": ["J"]}


def test_recent_folders_are_newest_first_without_repeats(tmp_path: Path) -> None:
    settings = Settings()
    for index in range(MAX_RECENT + 2):
        settings.add_recent_folder(tmp_path / f"f{index}")
    settings.add_recent_folder(tmp_path / "f5")
    recent = settings.recent_folders()
    assert len(recent) == MAX_RECENT
    assert recent[:2] == [str(tmp_path / "f5"), str(tmp_path / f"f{MAX_RECENT + 1}")]
    assert recent.count(str(tmp_path / "f5")) == 1
    settings.clear_recent_folders()
    assert settings.recent_folders() == []


def test_clearing_every_override_leaves_no_entry() -> None:
    settings = Settings()
    settings.set_shortcut_overrides({"next": ["J"]})
    settings.sync()
    assert Settings().shortcut_overrides() == {"next": ["J"]}
    settings.set_shortcut_overrides({})
    settings.sync()
    assert not _raw(settings).contains("shortcuts/overrides")


def test_window_state_and_flags_round_trip() -> None:
    settings = Settings()
    assert settings.window_state("geometry") is None
    assert settings.window_flag("library", True) is True
    settings.set_window_state("geometry", QByteArray(b"\x01\x02"))
    settings.set_window_flag("library", False)
    settings.sync()
    again = Settings()
    assert again.window_state("geometry") == QByteArray(b"\x01\x02")
    assert again.window_flag("library", True) is False


def test_each_folder_keeps_its_own_crop_rule(tmp_path: Path) -> None:
    left_half = CropRule("right = W // 2", "Left half")
    settings = Settings()
    settings.set_crop_rule(tmp_path / "a", left_half)
    settings.sync()
    again = Settings()
    assert again.crop_rule(tmp_path / "a") == left_half
    assert again.crop_rule(tmp_path / "b") is None
    again.set_crop_rule(tmp_path / "a", None)
    assert again.crop_rule(tmp_path / "a") is None
    assert not _raw(again).contains("crop/folders")


def test_recent_crop_rules_are_newest_first_and_unique_by_text() -> None:
    settings = Settings()
    rules = [CropRule(f"right = W // {n}") for n in range(2, MAX_RECENT + 4)]
    for rule in rules:
        settings.add_recent_crop_rule(rule)
    renamed = CropRule(rules[-2].text, "Renamed")
    settings.add_recent_crop_rule(renamed)
    recent = settings.recent_crop_rules()
    assert recent[:2] == [renamed, rules[-1]]
    assert len(recent) == MAX_RECENT
    assert [rule.text for rule in recent].count(rules[-2].text) == 1


def test_damaged_crop_rules_are_skipped(tmp_path: Path) -> None:
    settings = Settings()
    raw = _raw(settings)
    raw.setValue("crop/folders", json.dumps({str(tmp_path): {"text": "import os"}, "x": 3}))
    raw.setValue("crop/recent", '[{"text": "right = W // 2"}, "junk", {"text": 7}]')
    raw.sync()
    assert settings.crop_rule(tmp_path) is None
    assert settings.recent_crop_rules() == [CropRule("right = W // 2")]


def test_discarded_settings_are_gone_and_stay_gone(tmp_path: Path) -> None:
    path = tmp_path / "settings.ini"
    settings = Settings(path)
    settings.add_recent_folder(tmp_path / "photos")
    settings.sync()
    settings.set_window_flag("unsaved", True)
    settings.discard()
    settings.add_recent_folder(tmp_path / "videos")
    settings.set_shortcut_overrides({})
    settings.sync()
    again = Settings(path)
    assert again.recent_folders() == []
    assert again.window_flag("unsaved", False) is False
