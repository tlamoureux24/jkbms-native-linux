"""Choosing a firmware file, and following its way to the board."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QProcess
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..changes import loses_settings
from ..firmware import LARGEST, Firmware, FirmwareError, Flash, allowed, load, objections
from ..i18n import t
from ..model import Battery
from .widgets import Alert, MutedLabel

OBJECTIONS = {
    "model": "This file is for another model than this BMS.",
    "series": "This file is for another hardware series than this BMS.",
    "older": "This version is not newer than the one in the BMS.",
    "expired": "JK gave this file an expiry date, now past.",
}


class FirmwareDialog(QDialog):
    def __init__(self, battery: Battery, name: str, networked: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self.battery = battery
        self.firmware: Firmware | None = None
        self.setWindowTitle(f"{t('Firmware update')} – {name}")
        self.setMinimumWidth(600)
        model, version = battery.info.get("model") or "–", battery.info.get("firmware") or "–"
        choose = QPushButton(t("Choose a file…"))
        choose.clicked.connect(self._choose)
        self.file = MutedLabel(t("No file chosen"))
        row = QHBoxLayout()
        row.addWidget(choose)
        row.addWidget(self.file, 1)
        self.result = Alert()
        self.result.setWordWrap(True)
        self.result.hide()
        self.lost = Alert()
        self.lost.setWordWrap(True)
        self.lost.set("critical", t(
            "With this version, the BMS will lose ALL its settings: it does not accept its present heating "
            "temperatures, and replaces everything by JK's own settings for LTO cells: 40 Ah, 2.7 V per cell. "
            "Write yours down first, also unplug the CAN cable of the inverter, and put them all back before "
            "using the battery again."))
        self.lost.hide()
        self.force = QCheckBox(t("Install it all the same"))
        self.force.hide()
        warning = Alert()
        warning.setWordWrap(True)
        warning.set("critical", " ".join(filter(None, (
            t("If it is interrupted, the BMS can be left without a program. It then has to be opened to be "
              "repaired. During the update the battery is not protected."),
            t("Through a network converter this has never been tried on a real BMS: a USB adapter is safer.")
            if networked else ""))))
        self.ready = QCheckBox(t("The battery is isolated from the installation, and this computer and the "
                                 "wiring will not be touched"))
        self.go = QPushButton(t("Install"))
        cancel = QPushButton(t("Cancel"))
        cancel.setDefault(True)
        self.go.clicked.connect(self.accept)
        self.go.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        for box in (self.force, self.ready):
            box.toggled.connect(self._check)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.go)
        buttons.addWidget(cancel)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(QLabel(t("In the BMS: {m}, version {v}", m=model, v=version)))
        layout.addLayout(row)
        for widget in (self.result, self.lost, self.force, warning, self.ready):
            layout.addWidget(widget)
        layout.addLayout(buttons)
        self._check()

    def _choose(self) -> None:
        path = QFileDialog.getOpenFileName(self, t("Choose a file…"), "", f"{t('JK firmware')} (*.jkbms)")[0]
        if path:
            self.open(Path(path))

    def open(self, path: Path) -> None:
        self.firmware = None
        self.lost.hide()
        self.file.setText(path.name)
        self.force.setChecked(False)
        try:
            if path.stat().st_size > LARGEST:
                raise FirmwareError("size")
            self.firmware = load(path.read_bytes())
        except OSError as exc:
            self.result.set("critical", exc.strerror or str(exc))
        except FirmwareError:
            self.result.set("critical", t("This is not a JK firmware file, or it is damaged."))
        waivable = False
        if self.firmware:
            f = self.firmware
            found = self._objections()
            waivable = bool(found) and all(w for _, w in found)
            text = [t("In the file: {m}, version {v}, {d}", m=f.model, v=f.version, d=f.built)]
            self.result.set("good" if not found else "warning" if waivable else "critical",
                            "\n".join(text + [t(OBJECTIONS[key]) for key, _ in found]))
            lost = loses_settings(self.battery.settings | self.battery.info, f.version)
            self.lost.setVisible(lost and (not found or waivable))
        self.result.show()
        self.force.setVisible(waivable)
        self._check()

    def _objections(self) -> list[tuple[str, bool]]:
        info = self.battery.info
        return objections(self.firmware, info.get("model", ""), info.get("firmware", ""))

    def _check(self) -> None:
        info = self.battery.info
        self.go.setEnabled(self.ready.isChecked() and self.firmware is not None and allowed(
            self.firmware, info.get("model", ""), info.get("firmware", ""), self.force.isChecked()))

    def flash(self) -> Flash:
        return Flash(self.battery.address, self.firmware, self.force.isChecked())


class ProgressDialog(QDialog):
    """In front of everything, and cannot be closed, until the update is over."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.over = False
        self.setModal(True)
        self.setWindowTitle(t("Firmware update"))
        self.setMinimumWidth(520)
        self.text = Alert()
        self.text.setWordWrap(True)
        self.text.set("warning", t("Update in progress. Switch nothing off and unplug nothing."))
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.close_ = QPushButton(t("Close"))
        self.close_.setEnabled(False)
        self.close_.clicked.connect(self.accept)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(self.text)
        layout.addWidget(self.bar)
        layout.addWidget(self.close_)
        # keeps the computer awake; does nothing where systemd is not there
        self.awake = QProcess(self)
        self.awake.start("systemd-inhibit", [
            "--what=sleep:shutdown:idle:handle-lid-switch", "--who=JK BMS", "--why=Firmware update",
            "sleep", "3600"])

    def progress(self, sent: int, total: int) -> None:
        self.bar.setRange(0, total if sent else 0)
        self.bar.setValue(sent)

    def finish(self, level: str, text: str) -> None:
        self.over = True
        self.text.set(level, text)
        self.bar.hide()
        self.close_.setEnabled(True)
        self.awake.terminate()
        self.awake.waitForFinished(1000)

    def reject(self) -> None:  # the Escape key and the window's own button come here
        if self.over:
            super().reject()
