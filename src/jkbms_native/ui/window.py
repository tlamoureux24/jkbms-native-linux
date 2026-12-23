"""The main window: choosing a port, and keeping the pages up to date."""

from __future__ import annotations

import copy

from PyQt6.QtCore import QSettings, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QStyle,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from serial.tools import list_ports

from ..demo import DemoLink
from ..i18n import t
from ..model import Battery
from ..monitor import QUIET_BEFORE_ASKING, Mode, Monitor, SerialLink, State
from .pages import BatteryPage, Overview, battery_name
from .widgets import MutedLabel, scaled

DEMO = "demo"
# A master repeats itself about every 15 s; a board that is asked, every 2 s.
STALE_LISTENING, STALE_ASKING = 45.0, 12.0

MODES = [
    (Mode.AUTO, "Automatic",
     "Listens first, and asks the BMS only if no master is using the bus."),
    (Mode.LISTEN, "Listen only",
     "Never sends anything. Shows what a master BMS exchanges with the others."),
    (Mode.ASK, "Ask the BMS",
     "Asks straight away. For the UART1 port, or a bus with no master."),
]


class MonitorThread(QThread):
    battery = pyqtSignal(object)
    state = pyqtSignal(object, str)

    def __init__(self, open_link, mode: Mode):
        super().__init__()
        self.monitor = Monitor(
            open_link, mode,
            # a copy: the monitor keeps changing its own from this thread
            lambda b: self.battery.emit(copy.deepcopy(b)),
            self.state.emit,
        )

    def run(self) -> None:
        self.monitor.run()

    def finish(self) -> None:
        self.monitor.stop()
        self.wait()


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.setWindowTitle(t("JK BMS monitor"))
        self.resize(1060, 760)
        self.saved = settings or QSettings("jkbms-native-linux", "jkbms-native-linux")
        self.thread_: MonitorThread | None = None
        self.batteries: dict[int, Battery] = {}
        self.pages: dict[int, BatteryPage] = {}
        self.stale_after = STALE_ASKING
        self.port_name = ""

        self.port = QComboBox()
        self.port.setMinimumWidth(260)
        refresh = QToolButton()
        refresh.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        refresh.setToolTip(t("Refresh the list of ports"))
        refresh.clicked.connect(self.list_ports)
        self.mode = QComboBox()
        for i, (mode, name, tip) in enumerate(MODES):
            self.mode.addItem(t(name), mode.value)
            self.mode.setItemData(i, t(tip), Qt.ItemDataRole.ToolTipRole)
        self.mode.currentIndexChanged.connect(
            lambda i: self.mode.setToolTip(t(MODES[i][2]))
        )
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.saved.value("mode", "auto"))))
        self.mode.setToolTip(t(MODES[self.mode.currentIndex()][2]))
        self.button = QPushButton(t("Connect"))
        self.button.setDefault(True)
        self.button.clicked.connect(self.toggle)
        bar = QHBoxLayout()
        bar.setContentsMargins(16, 12, 16, 8)
        bar.setSpacing(8)
        for widget in (QLabel(t("Port")), self.port, refresh, self.mode, self.button):
            bar.addWidget(widget)
        bar.addStretch(1)

        self.overview = Overview()
        self.overview.details.connect(lambda a: self.tabs.setCurrentWidget(self.pages[a]))
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self.refresh)
        self.tabs.addTab(self.overview, t("Overview"))
        self.empty = MutedLabel(wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setFont(scaled(self.font(), 1.15))
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.tabs)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(bar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.message = QLabel(t("Not connected"))
        self.message.setContentsMargins(12, 0, 0, 0)
        self.statusBar().addWidget(self.message, 1)
        self.statusBar().addPermanentWidget(
            MutedLabel(t("Read only: this version cannot change anything on a BMS."))
        )
        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self.refresh)
        if geometry := self.saved.value("geometry"):
            self.restoreGeometry(geometry)
        self.list_ports()
        self.show_empty()

    # -- connection -----------------------------------------------------------

    def list_ports(self) -> None:
        wanted = self.port.currentData() or self.saved.value("port", "")
        self.port.clear()
        for info in sorted(list_ports.comports()):
            if info.vid is not None:  # leaves out the motherboard's unused ttyS*
                self.port.addItem(f"{info.product or info.description} ({info.device})", info.device)
        if not self.port.count():
            self.port.addItem(t("No adapter found"), "")
        self.port.addItem(t("Demonstration (invented data)"), DEMO)
        self.port.setCurrentIndex(max(0, self.port.findData(wanted)))

    def toggle(self) -> None:
        if self.thread_:
            self.disconnect_()
        else:
            self.connect_()

    def connect_(self) -> None:
        port, mode = self.port.currentData(), Mode(self.mode.currentData())
        if not port:
            self.list_ports()
            return
        self.port_name = port
        self.batteries.clear()
        if port == DEMO:
            mode = Mode.ASK  # nobody else is on an invented bus
        else:  # a look at the demonstration must not forget the real adapter
            self.saved.setValue("port", port)
            self.saved.setValue("mode", mode.value)
        self.thread_ = MonitorThread(DemoLink if port == DEMO else lambda: SerialLink(port), mode)
        self.thread_.battery.connect(self.on_battery)
        self.thread_.state.connect(self.on_state)
        self.thread_.start()
        self.clock.start()
        self._connected(True)

    def disconnect_(self) -> None:
        if self.thread_:
            thread, self.thread_ = self.thread_, None
            thread.battery.disconnect()
            thread.state.disconnect()
            thread.finish()
        self.clock.stop()
        self.batteries.clear()
        self.message.setText(t("Not connected"))
        self._connected(False)

    def _connected(self, yes: bool) -> None:
        self.button.setText(t("Disconnect" if yes else "Connect"))
        self.port.setEnabled(not yes)
        self.mode.setEnabled(not yes)
        self.show_empty()

    def closeEvent(self, event) -> None:
        self.saved.setValue("geometry", self.saveGeometry())
        self.disconnect_()
        super().closeEvent(event)

    # -- what the monitor says --------------------------------------------------

    def on_state(self, state: State, detail: str) -> None:
        listening = state in (State.LISTENING, State.WAITING, State.UNKNOWN_TRAFFIC)
        self.stale_after = STALE_LISTENING if listening else STALE_ASKING
        if state is State.LOST:
            denied = "Permission denied" in detail or "Errno 13" in detail
            text = (
                t("Permission denied on {p}. Add your user to the group that owns it, "
                  "then log in again.", p=self.port_name)
                if denied else t("Port unavailable, trying again: {e}", e=detail)
            )
        else:
            text = {
                State.WAITING: t("Listening before asking, up to {s} seconds…",
                                 s=round(QUIET_BEFORE_ASKING)),
                State.LISTENING: t("Listening: nothing is sent" if self.mode.currentData() ==
                                   Mode.LISTEN.value else
                                   "Listening: a master is using the bus, nothing is sent"),
                State.UNKNOWN_TRAFFIC: t(
                    "Something is talking on the bus, but not like a JK BMS. Nothing is sent."),
                State.SCANNING: t("Looking for BMS…"),
                State.ASKING: t("Demonstration: these batteries are invented"
                                if self.port_name == DEMO else "Connected, asking the BMS"),
                State.NOBODY: t("No BMS answers. Check the cable and the RS485 port."),
            }[state]
        self.message.setText(text)
        self.show_empty()

    def on_battery(self, battery: Battery) -> None:
        self.batteries[battery.address] = battery
        self.refresh()

    def refresh(self) -> None:
        if not self.batteries:
            return
        batteries = [self.batteries[a] for a in sorted(self.batteries)]
        if [b.address for b in batteries] != list(self.pages):
            self._rebuild_pages(batteries)
        self.overview.show_batteries(batteries, self.stale_after)
        page = self.tabs.currentWidget()
        for battery in batteries:
            if self.pages[battery.address] is page:
                page.show_battery(battery, self.stale_after)
        self.stack.setCurrentWidget(self.tabs)

    def _rebuild_pages(self, batteries: list[Battery]) -> None:
        shown = next((a for a, p in self.pages.items() if p is self.tabs.currentWidget()), None)
        for page in self.pages.values():
            self.tabs.removeTab(self.tabs.indexOf(page))
            page.deleteLater()
        self.pages = {}
        for battery in batteries:
            page = BatteryPage(battery)
            page.show_battery(battery, self.stale_after)
            self.pages[battery.address] = page
            self.tabs.addTab(page, battery_name(battery))
        if shown in self.pages:
            self.tabs.setCurrentWidget(self.pages[shown])

    def show_empty(self) -> None:
        if self.batteries:
            return
        self.empty.setText(
            (self.message.text() if self.message.text() != t("Not connected")
             else t("Waiting for the first readings…"))
            if self.thread_ else t("Plug in the RS485 adapter, choose its port, then connect.")
        )
        self.stack.setCurrentWidget(self.empty)
