"""Light or dark, whatever the desktop uses.

Qt can be asked for a colour scheme, but some desktops, KDE among them, ignore
it: the colours are given here instead.
"""

from __future__ import annotations

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

THEMES = [("system", "Like the desktop"), ("light", "Light"), ("dark", "Dark")]

COLORS = {  # window, alternate rows, fields, buttons, text, faded text, link
    "light": ("#eff0f1", "#f7f7f7", "#ffffff", "#fcfcfc", "#232629", "#8c8f91", "#2574b4"),
    "dark": ("#202326", "#1d1f22", "#141618", "#292c30", "#fcfcfc", "#7c8083", "#4db3ee"),
}
HIGHLIGHT, HIGHLIGHTED = "#3daee9", "#ffffff"


def palette(theme: str) -> QPalette:
    """The colours of this theme; those of the desktop for any other name."""
    if theme not in COLORS:
        return QPalette()
    window, alternate, field, button, text, faded, link = map(QColor, COLORS[theme])
    role, off = QPalette.ColorRole, QPalette.ColorGroup.Disabled
    # the other shades, those of the frames, are worked out from these two
    colors = QPalette(button, window)
    for name, color in (
        (role.WindowText, text), (role.Text, text), (role.ButtonText, text), (role.BrightText, text),
        (role.Base, field), (role.AlternateBase, alternate), (role.ToolTipBase, button),
        (role.ToolTipText, text), (role.PlaceholderText, faded), (role.Link, link),
        (role.Highlight, QColor(HIGHLIGHT)), (role.HighlightedText, QColor(HIGHLIGHTED)),
    ):
        colors.setColor(name, color)
    for name in (role.WindowText, role.Text, role.ButtonText):
        colors.setColor(off, name, faded)
    colors.setColor(off, role.Highlight, button)
    colors.setColor(off, role.HighlightedText, faded)
    return colors


def use(theme: str) -> None:
    QApplication.setPalette(palette(theme))
