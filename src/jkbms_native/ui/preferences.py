"""The preferences of the application itself; nothing here goes to a BMS."""

from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import PAGE, __version__
from ..i18n import LANGUAGES, t
from ..monitor import POLL_EVERY
from .theme import THEMES
from .widgets import MutedLabel

FASTEST, SLOWEST = 1, 60  # seconds


@dataclass(frozen=True)
class Preferences:
    theme: str = "system"
    language: str = "system"
    poll_every: int = round(POLL_EVERY)

    @classmethod
    def load(cls, saved: QSettings) -> Preferences:
        """What was saved, or the usual value of whatever cannot be understood."""
        theme, language = saved.value("theme", cls.theme), saved.value("language", cls.language)
        try:
            every = min(max(int(saved.value("poll_every", cls.poll_every)), FASTEST), SLOWEST)
        except (TypeError, ValueError):
            every = cls.poll_every
        return cls(theme if theme in dict(THEMES) else cls.theme,
                   language if language in dict(LANGUAGES) else cls.language, every)

    def save(self, saved: QSettings) -> None:
        for name, value in vars(self).items():
            saved.setValue(name, value)


class PreferencesDialog(QDialog):
    def __init__(self, now: Preferences, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(t("Preferences"))
        self.theme, self.language = QComboBox(), QComboBox()
        for box, choices, value in ((self.theme, THEMES, now.theme), (self.language, LANGUAGES, now.language)):
            for key, name in choices:
                box.addItem(t(name), key)
            box.setCurrentIndex(box.findData(value))
        self.poll_every = QSpinBox()
        self.poll_every.setRange(FASTEST, SLOWEST)
        self.poll_every.setSuffix("\u00a0s")
        self.poll_every.setValue(now.poll_every)
        form = QFormLayout()
        form.addRow(t("Theme"), self.theme)
        form.addRow(t("Language"), self.language)
        form.addRow(t("Ask the BMS every"), self.poll_every)
        ok, cancel = QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Cancel
        buttons = QDialogButtonBox(ok | cancel)
        buttons.button(cancel).setText(t("Cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addLayout(form)
        layout.addWidget(MutedLabel(
            t("On a bus that is only listened to, the master BMS sets the pace, about every 15 seconds."),
            wrap=True))
        self.about = QLabel(f'JK BMS Native Linux – {t("version {v}", v=__version__)} – '
                            f'<a href="{PAGE}">{t("Web page")}</a>')
        self.about.setOpenExternalLinks(True)
        layout.addWidget(self.about)
        layout.addWidget(buttons)
        self.setMinimumWidth(440)

    def preferences(self) -> Preferences:
        return Preferences(self.theme.currentData(), self.language.currentData(), self.poll_every.value())
