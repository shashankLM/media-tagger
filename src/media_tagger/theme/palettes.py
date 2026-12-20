"""Colour families, each with a dark and a light variant.

The named families follow their published palettes (all MIT licensed): Nord, Gruvbox,
Solarized, Catppuccin (Mocha and Latte), Everforest and Rosé Pine (main and Dawn). Comfort
is this app's own warm, low-blue scheme for long sessions; High contrast is for poor
screens and poor eyesight. tests/test_palettes.py holds every pair that carries text to a
readable contrast.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Palette:
    #: Behind everything: menu bar, status bar, splitter gaps.
    window: str
    #: The side panels and lists.
    panel: str
    #: Controls, menus and popups that sit above a panel.
    raised: str
    border: str
    text: str
    #: Secondary text: counts, captions, placeholders.
    text_dim: str
    accent: str
    on_accent: str
    #: Selected rows.
    selection: str
    on_selection: str
    #: Behind the media itself.
    canvas: str
    success: str
    warning: str
    danger: str


@dataclass(frozen=True, slots=True)
class Family:
    key: str
    label: str
    dark: Palette
    light: Palette

    def variant(self, dark: bool) -> Palette:
        return self.dark if dark else self.light


_FAMILIES = (
    Family(
        "graphite",
        "Graphite",
        dark=Palette(
            window="#1c1d20", panel="#232529", raised="#2c2e33", border="#3b3e45",
            text="#e4e6ea", text_dim="#9ba1aa", accent="#4c9aff", on_accent="#0b1a2e",
            selection="#2b4466", on_selection="#ffffff", canvas="#121315",
            success="#3fb950", warning="#d29922", danger="#f85149",
        ),
        light=Palette(
            window="#eceef1", panel="#f8f9fa", raised="#ffffff", border="#cdd2d9",
            text="#1f2328", text_dim="#5b626c", accent="#0a64d6", on_accent="#ffffff",
            selection="#cbddfa", on_selection="#0d1b2e", canvas="#dfe2e6",
            success="#1a7f37", warning="#9a6700", danger="#cf222e",
        ),
    ),
    Family(
        "nord",
        "Nord",
        dark=Palette(
            window="#2e3440", panel="#3b4252", raised="#434c5e", border="#4c566a",
            text="#eceff4", text_dim="#aab4c6", accent="#88c0d0", on_accent="#2e3440",
            selection="#4c6082", on_selection="#eceff4", canvas="#242933",
            success="#a3be8c", warning="#ebcb8b", danger="#bf616a",
        ),
        light=Palette(
            window="#e5e9f0", panel="#eceff4", raised="#f8f9fb", border="#c8d0dc",
            text="#2e3440", text_dim="#4c566a", accent="#5778a0", on_accent="#ffffff",
            selection="#c6d5e8", on_selection="#2e3440", canvas="#d8dee9",
            success="#5d7f45", warning="#9a6b14", danger="#a5434d",
        ),
    ),
    Family(
        "gruvbox",
        "Gruvbox",
        dark=Palette(
            window="#282828", panel="#32302f", raised="#3c3836", border="#504945",
            text="#ebdbb2", text_dim="#a89984", accent="#fabd2f", on_accent="#282828",
            selection="#5a4c36", on_selection="#fbf1c7", canvas="#1d2021",
            success="#b8bb26", warning="#fe8019", danger="#fb4934",
        ),
        light=Palette(
            window="#f2e5bc", panel="#fbf1c7", raised="#f9f5d7", border="#d5c4a1",
            text="#3c3836", text_dim="#6c5f54", accent="#966211", on_accent="#fbf1c7",
            selection="#e3d2a1", on_selection="#282828", canvas="#ebdbb2",
            success="#79740e", warning="#af3a03", danger="#9d0006",
        ),
    ),
    Family(
        "solarized",
        "Solarized",
        dark=Palette(
            window="#002b36", panel="#073642", raised="#0e4150", border="#1f5260",
            text="#c4cdcd", text_dim="#8a9a9c", accent="#268bd2", on_accent="#00212a",
            selection="#14506a", on_selection="#fdf6e3", canvas="#00212a",
            success="#859900", warning="#b58900", danger="#dc322f",
        ),
        light=Palette(
            window="#eee8d5", panel="#fdf6e3", raised="#fffbf0", border="#d3cbb1",
            text="#3d4f56", text_dim="#66777d", accent="#1f6fa8", on_accent="#fdf6e3",
            selection="#dcd5bd", on_selection="#073642", canvas="#e4ddc8",
            success="#5f6e00", warning="#8a6800", danger="#c22c29",
        ),
    ),
    Family(
        "catppuccin",
        "Catppuccin",
        dark=Palette(
            window="#181825", panel="#1e1e2e", raised="#313244", border="#45475a",
            text="#cdd6f4", text_dim="#a6adc8", accent="#cba6f7", on_accent="#1e1e2e",
            selection="#45405f", on_selection="#f5e0dc", canvas="#11111b",
            success="#a6e3a1", warning="#f9e2af", danger="#f38ba8",
        ),
        light=Palette(
            window="#e6e9ef", panel="#eff1f5", raised="#ffffff", border="#ccd0da",
            text="#4c4f69", text_dim="#5c5f77", accent="#8839ef", on_accent="#ffffff",
            selection="#ddd0f5", on_selection="#4c4f69", canvas="#dce0e8",
            success="#40a02b", warning="#df8e1d", danger="#d20f39",
        ),
    ),
    Family(
        "everforest",
        "Everforest",
        dark=Palette(
            window="#272e33", panel="#2d353b", raised="#3d484d", border="#4f585e",
            text="#d3c6aa", text_dim="#9da9a0", accent="#a7c080", on_accent="#272e33",
            selection="#425047", on_selection="#e5dfc5", canvas="#1e2326",
            success="#a7c080", warning="#dbbc7f", danger="#e67e80",
        ),
        light=Palette(
            window="#efebd4", panel="#fdf6e3", raised="#fffbef", border="#ddd8be",
            text="#4f5b62", text_dim="#6a7a6c", accent="#687800", on_accent="#fdf6e3",
            selection="#d8dab5", on_selection="#3a454a", canvas="#e6e2cc",
            success="#6c7d00", warning="#b07d00", danger="#d63e3b",
        ),
    ),
    Family(
        "rose-pine",
        "Rosé Pine",
        dark=Palette(
            window="#191724", panel="#1f1d2e", raised="#26233a", border="#403d52",
            text="#e0def4", text_dim="#908caa", accent="#ebbcba", on_accent="#191724",
            selection="#403d52", on_selection="#e0def4", canvas="#12101b",
            success="#9ccfd8", warning="#f6c177", danger="#eb6f92",
        ),
        light=Palette(
            window="#f2e9e1", panel="#faf4ed", raised="#fffaf3", border="#dfdad9",
            text="#575279", text_dim="#6e6a86", accent="#a75c71", on_accent="#fffaf3",
            selection="#e3d4cd", on_selection="#575279", canvas="#f2e9e1",
            success="#286983", warning="#b0731f", danger="#b4637a",
        ),
    ),
    Family(
        "comfort",
        "Comfort (warm)",
        dark=Palette(
            window="#1d1813", panel="#241e18", raised="#2e2720", border="#433a2f",
            text="#e9dcc4", text_dim="#ad9c83", accent="#e3a453", on_accent="#1d1813",
            selection="#4d3c26", on_selection="#f6ead2", canvas="#15110d",
            success="#a3b56d", warning="#dbb46a", danger="#df7a60",
        ),
        light=Palette(
            window="#ede2c8", panel="#f6eedb", raised="#fbf6ea", border="#d6c8a6",
            text="#45372a", text_dim="#6e5f4c", accent="#9a5b22", on_accent="#fbf6ea",
            selection="#e6d3a8", on_selection="#3a2d20", canvas="#e1d4b6",
            success="#5c7a2b", warning="#8f6612", danger="#a3402b",
        ),
    ),
    Family(
        "high-contrast",
        "High contrast",
        dark=Palette(
            window="#000000", panel="#000000", raised="#141414", border="#ffffff",
            text="#ffffff", text_dim="#e6e6e6", accent="#ffd60a", on_accent="#000000",
            selection="#ffd60a", on_selection="#000000", canvas="#000000",
            success="#4dff7c", warning="#ffd60a", danger="#ff5c5c",
        ),
        light=Palette(
            window="#ffffff", panel="#ffffff", raised="#f2f2f2", border="#000000",
            text="#000000", text_dim="#1f1f1f", accent="#0033cc", on_accent="#ffffff",
            selection="#0033cc", on_selection="#ffffff", canvas="#ffffff",
            success="#006b1f", warning="#7a4f00", danger="#b3001b",
        ),
    ),
)  # fmt: skip

FAMILIES: dict[str, Family] = {family.key: family for family in _FAMILIES}
DEFAULT_FAMILY = "graphite"


def family(key: str) -> Family:
    return FAMILIES.get(key, FAMILIES[DEFAULT_FAMILY])
