"""The main window: choosing a port, and keeping the pages up to date."""

from __future__ import annotations

import copy
from dataclasses import replace

from PyQt6.QtCore import QSettings, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStatusBar,
    QStyle,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from serial.tools import list_ports

from .. import __version__, i18n
from ..changes import Outcome
from ..demo import DemoLink, demo_packs
from ..firmware import Flash
from ..i18n import t
from ..model import Battery, distinct
from ..monitor import (
    POLL_EVERY,
    QUIET_BEFORE_ASKING,
    Mode,
    Monitor,
    NetworkLink,
    Request,
    SerialLink,
    State,
)
from . import theme
from .change import outcome_text
from .firmware import ProgressDialog
from .network import Channel, NetworkDialog, from_text, to_text
from .pages import BatteryPage, Overview, battery_name
from .preferences import Preferences, PreferencesDialog
from .widgets import MutedLabel, scaled

DEMO = "demo"  # each invented battery is alone on "demo 0", "demo 1"
NETWORK, EDIT_NETWORK = "network", "edit network"

MODES = [
    (Mode.AUTO, "Automatic",
     "Listens first, and asks the BMS only if no master is using the bus."),
    (Mode.LISTEN, "Listen only",
     "Never sends anything. Shows what a master BMS exchanges with the others."),
    (Mode.ASK, "Ask the BMS",
     "Asks straight away. For the UART1 port, or a bus with no master."),
]


PROBLEMS = (State.LOST, State.NOBODY, State.UNKNOWN_TRAFFIC)


def is_demo(channel: Channel) -> bool:
    return channel.port.startswith(DEMO)


def open_link(channel: Channel):
    if is_demo(channel):
        return DemoLink([demo_packs()[int(channel.port.split()[1])]])
    return NetworkLink(channel.port) if channel.is_network else SerialLink(channel.port)


class MonitorThread(QThread):
    battery = pyqtSignal(object)
    state = pyqtSignal(int, object, str)
    changed = pyqtSignal(int, object, object)
    log = pyqtSignal(int, int, object)
    progress = pyqtSignal(int, int)

    def __init__(self, number: int, channel: Channel, poll_every: float = POLL_EVERY):
        super().__init__()
        self.number, self.channel = number, channel
        self.monitor = Monitor(
            lambda: open_link(channel), channel.mode, self._battery,
            lambda state, detail: self.state.emit(number, state, detail),
            quiet_before_asking=0.0 if is_demo(channel) else QUIET_BEFORE_ASKING,
            poll_every=poll_every,
            on_change=lambda change, outcome: self.changed.emit(number, change, outcome),
            on_log=lambda address, log: self.log.emit(number, address, log),
            on_progress=self.progress.emit,
        )

    def _battery(self, battery: Battery) -> None:
        # a copy: the monitor keeps changing its own from this thread
        self.battery.emit(replace(copy.deepcopy(battery), source=self.number))

    def run(self) -> None:
        self.monitor.run()


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None):
        super().__init__()
        self.resize(1060, 760)
        self.saved = settings or QSettings("jkbms-native-linux", "jkbms-native-linux")
        self.threads: list[MonitorThread] = []
        self.states: dict[int, tuple[State, str]] = {}
        self.batteries: dict[tuple[int, int], Battery] = {}  # by connection and address
        self.pages: dict[tuple, BatteryPage] = {}
        self.updating: ProgressDialog | None = None  # while a firmware is being sent
        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self.refresh)
        self.preferences = Preferences.load(self.saved)
        theme.use(self.preferences.theme)
        i18n.use(self.preferences.language)
        self._build()
        if geometry := self.saved.value("geometry"):
            self.restoreGeometry(geometry)

    def _build(self) -> None:
        """Every widget, in the language of the moment."""
        self.setWindowTitle(f"{t('JK BMS monitor')} – {__version__}")
        self.pages = {}
        self.port = QComboBox()
        self.port.setMinimumWidth(260)
        self.port.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.port.activated.connect(self.port_chosen)
        self.port.currentIndexChanged.connect(self._mode_if_useful)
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
        preferences = QPushButton(t("Preferences…"))
        preferences.clicked.connect(self.ask_preferences)
        bar.addWidget(preferences)

        self.overview = Overview()
        self.overview.details.connect(lambda key: self.tabs.setCurrentWidget(self.pages[key]))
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
        # a long message must not widen the window: the rest is in its tooltip
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setStatusBar(QStatusBar())
        self.statusBar().addWidget(self.message, 1)
        self.statusBar().addPermanentWidget(
            MutedLabel(t("Nothing is ever changed through a bus between BMS."))
        )
        self.list_ports()
        self.show_empty()

    # -- preferences -----------------------------------------------------------

    def ask_preferences(self) -> None:
        dialog = PreferencesDialog(self.preferences, self)
        if dialog.exec():
            self.use_preferences(dialog.preferences())

    def use_preferences(self, new: Preferences) -> None:
        """Take them up at once, without disconnecting."""
        old, self.preferences = self.preferences, new
        new.save(self.saved)
        for thread in self.threads:
            thread.monitor.poll_every = new.poll_every
        if new.theme != old.theme:
            theme.use(new.theme)
        if new.language != old.language:
            i18n.use(new.language)
            self._rebuild()

    def _rebuild(self) -> None:
        port, mode, tab = self.port.currentData(), self.mode.currentIndex(), self.tabs.currentIndex()
        self._build()
        self.port.setCurrentIndex(max(0, self.port.findData(port)))
        self.chosen = self.port.currentIndex()
        self.mode.setCurrentIndex(mode)
        self._connected(bool(self.threads))
        for number, state in list(self.states.items()):
            self.on_state(number, *state)
        self.refresh()
        self.tabs.setCurrentIndex(tab)

    # -- connection -----------------------------------------------------------

    def list_ports(self) -> None:
        wanted = self.port.currentData() or self.saved.value("port", "")
        self.port.clear()
        for info in sorted(list_ports.comports()):
            if info.vid is not None:  # leaves out the motherboard's unused ttyS*
                self.port.addItem(f"{info.product or info.description} ({info.device})", info.device)
        if channels := self.network():
            name = (t("Network converter ({n} channels)", n=len(channels)) if len(channels) > 1
                    else t("Network converter ({a})", a=channels[0].name))
            self.port.addItem(name, NETWORK)
            self.port.setItemData(self.port.count() - 1, "\n".join(c.name for c in channels),
                                  Qt.ItemDataRole.ToolTipRole)
        if not self.port.count():
            self.port.addItem(t("No adapter found"), "")
        self.port.addItem(t("Network converter…"), EDIT_NETWORK)
        self.port.addItem(t("Demonstration (invented data)"), DEMO)
        self.port.setCurrentIndex(max(0, self.port.findData(wanted)))
        self.chosen = self.port.currentIndex()

    def network(self) -> list[Channel]:
        return from_text(self.saved.value("network", ""))

    def port_chosen(self, index: int) -> None:
        if self.port.itemData(index) != EDIT_NETWORK:
            self.chosen = index
            return
        self.port.setCurrentIndex(self.chosen)
        dialog = NetworkDialog(self.network(), self)
        if dialog.exec():
            self.use_network(dialog.channels())

    def use_network(self, channels: list[Channel]) -> None:
        self.saved.setValue("network", to_text(channels))
        self.list_ports()
        self.port.setCurrentIndex(self.port.findData(NETWORK))
        self.chosen = self.port.currentIndex()

    def _mode_if_useful(self) -> None:
        # each channel of a converter has its own, and the demonstration needs none
        self.mode.setVisible(self.port.currentData() not in (NETWORK, DEMO))

    def toggle(self) -> None:
        if self.threads:
            self.disconnect_()
        else:
            self.connect_()

    def connect_(self) -> None:
        port, mode = self.port.currentData(), Mode(self.mode.currentData())
        if not port:
            self.list_ports()
            return
        if port == NETWORK:
            channels = self.network()
        elif port == DEMO:
            channels = [Channel(f"{DEMO} {i}", Mode.ASK) for i in range(len(demo_packs()))]
        else:
            channels = [Channel(port, mode)]
            self.saved.setValue("mode", mode.value)
        if port != DEMO:  # a look at the demonstration must not forget the real port
            self.saved.setValue("port", port)
        self.batteries.clear()
        self.states.clear()
        self.threads = [MonitorThread(i, channel, self.preferences.poll_every) for i, channel in enumerate(channels)]
        for thread in self.threads:
            thread.battery.connect(self.on_battery)
            thread.state.connect(self.on_state)
            thread.changed.connect(self.on_change)
            thread.log.connect(self.on_log)
            thread.progress.connect(self.on_progress)
            thread.start()
        self.clock.start()
        self._connected(True)

    def disconnect_(self) -> None:
        if self.updating:
            return
        threads, self.threads = self.threads, []
        for thread in threads:
            thread.battery.disconnect()
            thread.state.disconnect()
            thread.changed.disconnect()
            thread.log.disconnect()
            thread.progress.disconnect()
            thread.monitor.stop()
        for thread in threads:
            thread.wait()
        for page in self.pages.values():
            page.forget_change()
        self.clock.stop()
        self.batteries.clear()
        self.states.clear()
        self._say(t("Not connected"))
        self._connected(False)

    def _connected(self, yes: bool) -> None:
        self.button.setText(t("Disconnect" if yes else "Connect"))
        self.port.setEnabled(not yes)
        self.mode.setEnabled(not yes)
        self.show_empty()

    def closeEvent(self, event) -> None:
        if self.updating:
            event.ignore()
            return
        self.saved.setValue("geometry", self.saveGeometry())
        self.disconnect_()
        super().closeEvent(event)

    # -- what the monitor says --------------------------------------------------

    def on_state(self, number: int, state: State, detail: str) -> None:
        self.states[number] = state, detail
        channels = [thread.channel for thread in self.threads]
        lines = {n: self.state_text(channels[n], *self.states[n]) for n in sorted(self.states)}
        if len(channels) == 1 or is_demo(channels[0]):
            self._say(lines[number])
        else:
            named = {n: line if channels[n].name in line else f"{channels[n].name} : {line}"
                     for n, line in lines.items()}
            problems = [named[n] for n, (s, _) in self.states.items() if s in PROBLEMS]
            asked = sum(s in (State.ASKING, State.SCANNING) for s, _ in self.states.values())
            heard = sum(s in (State.LISTENING, State.WAITING) for s, _ in self.states.values())
            self._say(" · ".join(problems)
                      or t("Channels: {a} asked, {l} listened to", a=asked, l=heard),
                      "\n".join(named.values()))
        self.show_empty()

    def state_text(self, channel: Channel, state: State, detail: str) -> str:
        if state is State.LOST:
            if channel.is_network:
                return t("Cannot reach {p}, trying again: {e}", p=channel.name, e=detail)
            if "Permission denied" in detail or "Errno 13" in detail:
                return t("Permission denied on {p}. Add your user to the group that owns it, "
                         "then log in again.", p=channel.name)
            return t("Port unavailable, trying again: {e}", e=detail)
        return {
            State.WAITING: t("Listening before asking, up to {s} seconds…",
                             s=round(QUIET_BEFORE_ASKING)),
            State.LISTENING: t("Listening: nothing is sent" if channel.mode is Mode.LISTEN else
                               "Listening: a master is using the bus, nothing is sent"),
            State.UNKNOWN_TRAFFIC: t(
                "Something is talking on the bus, but not like a JK BMS. Nothing is sent."),
            State.SCANNING: t("Looking for BMS…"),
            State.ASKING: t("Demonstration: these batteries are invented"
                            if is_demo(channel) else "Connected, asking the BMS"),
            State.NOBODY: t("No BMS answers. Check the cable and the RS485 port."),
        }[state]

    def _say(self, text: str, details: str = "") -> None:
        self.message.setText(text)
        self.message.setToolTip(details or text)

    def on_battery(self, battery: Battery) -> None:
        self.batteries[battery.source, battery.address] = battery
        self.refresh()

    def ask_change(self, key: tuple, wanted: Request) -> None:
        source = key[1]
        if source < len(self.threads):
            if isinstance(wanted, Flash):
                self.updating = ProgressDialog(self)
                self.updating.show()
            self.threads[source].monitor.request(wanted)

    def on_change(self, number: int, wanted: Request, outcome: Outcome) -> None:
        if isinstance(wanted, Flash) and self.updating:
            self.updating.finish(*outcome_text(wanted, outcome))
            self.updating = None
        for key, page in self.pages.items():
            if key[:2] == (wanted.address, number):
                page.show_outcome(wanted, outcome)

    def on_log(self, number: int, address: int, log) -> None:
        for key, page in self.pages.items():
            if key[:2] == (address, number):
                page.show_log(log)

    def on_progress(self, sent: int, total: int) -> None:
        if self.updating:
            self.updating.progress(sent, total)

    def refresh(self) -> None:
        if not self.batteries:
            return
        batteries = distinct(list(self.batteries.values()))
        addresses = [b.address for b in batteries]
        for b in batteries:
            twice = addresses.count(b.address) > 1 and b.source < len(self.threads)
            b.suffix = self.threads[b.source].channel.name if twice else ""
        if [b.key for b in batteries] != list(self.pages):
            self._rebuild_pages(batteries)
        self.overview.show_batteries(batteries)
        page = self.tabs.currentWidget()
        for battery in batteries:
            if self.pages[battery.key] is page:
                page.show_battery(battery)
        self.stack.setCurrentWidget(self.tabs)

    def _rebuild_pages(self, batteries: list[Battery]) -> None:
        # by address: the same battery may now come through another connection
        shown = next((k[0] for k, p in self.pages.items() if p is self.tabs.currentWidget()), None)
        self.tabs.blockSignals(True)  # or each removal would start this again
        for page in self.pages.values():
            self.tabs.removeTab(self.tabs.indexOf(page))
            page.deleteLater()
        self.pages = {}
        for battery in batteries:
            networked = battery.source < len(self.threads) and self.threads[battery.source].channel.is_network
            page = BatteryPage(battery, networked)
            page.show_battery(battery)
            page.change_wanted.connect(self.ask_change)
            self.pages[battery.key] = page
            self.tabs.addTab(page, battery_name(battery))
            if battery.address == shown:
                self.tabs.setCurrentWidget(page)
        self.tabs.blockSignals(False)

    def show_empty(self) -> None:
        if self.batteries:
            return
        self.empty.setText(
            (self.message.toolTip() if self.states else t("Waiting for the first readings…"))
            if self.threads else t("Plug in the RS485 adapter or choose a network converter, then connect.")
        )
        self.stack.setCurrentWidget(self.empty)
