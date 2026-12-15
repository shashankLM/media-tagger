"""Every colour pair that carries text stays readable, in every family and variant.

Thresholds follow WCAG 2: 4.5:1 for body text, 3:1 for secondary text and large or
non-text elements.
"""

from __future__ import annotations

import pytest

from media_tagger.theme.palettes import FAMILIES, Palette

VARIANTS = [
    pytest.param(variant, id=f"{key}-{name}")
    for key, family in FAMILIES.items()
    for name, variant in (("dark", family.dark), ("light", family.light))
]

#: (foreground, background, minimum contrast)
PAIRS = [
    ("text", "window", 4.5),
    ("text", "panel", 4.5),
    ("text", "raised", 4.5),
    ("text_dim", "window", 3.0),
    ("text_dim", "panel", 3.0),
    ("text_dim", "raised", 3.0),
    ("on_accent", "accent", 4.5),
    ("on_selection", "selection", 4.5),
    ("accent", "panel", 3.0),
    ("selection", "panel", 1.25),
    ("border", "panel", 1.15),
]


def _luminance(color: str) -> float:
    def channel(index: int) -> float:
        value = int(color[1 + 2 * index : 3 + 2 * index], 16) / 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(i) for i in range(3))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize("palette", VARIANTS)
def test_text_and_controls_have_enough_contrast(palette: Palette) -> None:
    failures = [
        f"{fg} on {bg}: {contrast(getattr(palette, fg), getattr(palette, bg)):.2f} < {minimum}"
        for fg, bg, minimum in PAIRS
        if contrast(getattr(palette, fg), getattr(palette, bg)) < minimum
    ]
    assert failures == []


def test_every_family_has_a_distinct_label() -> None:
    labels = [family.label for family in FAMILIES.values()]
    assert len(set(labels)) == len(labels) == 9
