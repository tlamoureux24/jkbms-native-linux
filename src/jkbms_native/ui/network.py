"""Where the channels of an RS485 to Ethernet converter are, and what each is wired to."""

from __future__ import annotations

import json
from dataclasses import dataclass

from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..i18n import t
from ..monitor import Mode, network_address
from .widgets import Alert, MutedLabel

SCHEME = "tcp://"
CONVERTER_PORT = 4196  # what Waveshare converters use
MAX_CHANNELS = 8

WIRED_TO = [
    (Mode.ASK, "One BMS, on its own port",
     "Asks for everything, including the identity and the settings."),
    (Mode.LISTEN, "The bus between the BMS", "Only listens. Never sends anything."),
    (Mode.AUTO, "I do not know",
     "Listens first, and asks the BMS only if no master is using the bus."),
]


@dataclass(frozen=True)
class Channel:
    """One connection: a serial port, a network address, or the demonstration."""

    port: str
    mode: Mode

    @property
    def name(self) -> str:
        return self.port.removeprefix(SCHEME)

    @property
    def is_network(self) -> bool:
        return self.port.startswith(SCHEME)


def to_text(channels: list[Channel]) -> str:
    return json.dumps([[c.port, c.mode.value] for c in channels])


def from_text(text: str) -> list[Channel]:
    """The saved channels; none if they cannot be understood."""
    try:
        channels = [Channel(port, Mode(mode)) for port, mode in json.loads(text or "[]")]
        for channel in channels:
            network_address(channel.port)
    except (ValueError, TypeError, AttributeError):
        return []
    return channels


def as_url(host: str, port: int) -> str:
    """The address as typed, or "" while it is not one."""
    host = host.strip()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"  # IPv6
    url = f"{SCHEME}{host}:{port}"
    try:
        network_address(url)
    except ValueError:
        return ""
    return "" if set(host) & set(" @?#") else url


class Row:
    def __init__(self, channel: Channel | None):
        host, port = network_address(channel.port) if channel else ("", CONVERTER_PORT)
        self.host = QLineEdit(host)
        self.host.setPlaceholderText("192.168.1.200")
        self.host.setMinimumWidth(170)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(port)
        self.wired_to = QComboBox()
        for mode, name, _ in WIRED_TO:
            self.wired_to.addItem(t(name), mode.value)
        self.wired_to.currentIndexChanged.connect(
            lambda i: self.wired_to.setToolTip(t(WIRED_TO[i][2])))
        self.wired_to.setCurrentIndex(
            self.wired_to.findData((channel.mode if channel else Mode.AUTO).value))
        self.remove = QPushButton(t("Remove"))
        self.widgets = (self.host, self.port, self.wired_to, self.remove)

    def url(self) -> str:
        return as_url(self.host.text(), self.port.value())


class NetworkDialog(QDialog):
    def __init__(self, channels: list[Channel], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(t("Network converter"))
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        for column, text in enumerate(("Address", "TCP port", "Connected to")):
            self.grid.addWidget(QLabel(t(text)), 0, column)
        self.grid.setColumnStretch(0, 1)
        self.rows: list[Row] = []
        self._next = 1
        self.add = QPushButton(t("Add a channel"))
        self.add.clicked.connect(lambda: self.add_row())
        self.problem = Alert()
        hint = MutedLabel(
            t("Each channel must be a TCP server that passes the data through unchanged, "
              "at 115200 baud, 8N1. Turn off its Modbus functions."), wrap=True)
        ok, cancel = QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Cancel
        self.buttons = QDialogButtonBox(ok | cancel)
        self.buttons.button(cancel).setText(t("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.ok = self.buttons.button(ok)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addLayout(self.grid)
        layout.addWidget(self.add)
        layout.addWidget(self.problem)
        layout.addWidget(hint)
        layout.addStretch(1)
        layout.addWidget(self.buttons)
        self.setMinimumWidth(620)
        for channel in channels or [None]:
            self.add_row(channel)

    def add_row(self, channel: Channel | None = None) -> None:
        row = Row(channel)
        if channel is None and self.rows:  # most likely the same box, or its neighbour
            row.host.setText(self.rows[-1].host.text())
            row.port.setValue(self.rows[-1].port.value())
        for column, widget in enumerate(row.widgets):
            self.grid.addWidget(widget, self._next, column)
        self._next += 1
        row.host.textChanged.connect(self._check)
        row.port.valueChanged.connect(self._check)
        row.remove.clicked.connect(lambda: self.remove_row(row))
        self.rows.append(row)
        row.host.setFocus()
        self._check()

    def remove_row(self, row: Row) -> None:
        self.rows.remove(row)
        for widget in row.widgets:
            self.grid.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
        self._check()

    def channels(self) -> list[Channel]:
        return [Channel(row.url(), Mode(row.wired_to.currentData())) for row in self.rows]

    def _check(self) -> None:
        urls = [row.url() for row in self.rows]
        twice = len(set(filter(None, urls))) < len(list(filter(None, urls)))
        self.problem.setVisible(twice)
        if twice:
            self.problem.set("warning", t("Two channels have the same address and port."))
        self.ok.setEnabled(all(urls) and not twice)
        self.add.setEnabled(len(self.rows) < MAX_CHANNELS)
        for row in self.rows:
            row.remove.setEnabled(len(self.rows) > 1)
