"""The overview, and the page of one battery."""

from __future__ import annotations

import math
import time

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import i18n
from .. import protocol as P
from ..i18n import duration, number, t
from ..model import Battery, Locked, bank
from .change import (
    EDITABLE,
    HIDDEN,
    SECRET,
    ChangeDialog,
    ReadLog,
    ask_command,
    confirmed,
    outcome_text,
)
from .firmware import FirmwareDialog
from .widgets import (
    Alert,
    Card,
    CellChart,
    ChargeMeter,
    Figure,
    MutedLabel,
    Pairs,
    scaled,
)

IDLE_AMPS = 0.1
STATES = ("Charge", "Discharge", "Balancing", "Heating")  # in a record of the log


def battery_name(battery: Battery) -> str:
    text = "Battery {n}" if battery.address else "Battery {n} (master)"
    return t(text, n=battery.address) + (f" · {battery.suffix}" if battery.suffix else "")


def on_off(value: int | None) -> str:
    return "–" if value is None else t("On" if value else "Off")


def direction(amps: float | None) -> str:
    if amps is None:
        return t("Current")
    return t("Idle" if abs(amps) < IDLE_AMPS else "Charging" if amps > 0 else "Discharging")


def alarm_texts(battery: Battery) -> list[tuple[str, str]]:
    """(level, text) for each alarm, then each warning."""
    found = []
    for bits, names, level in (
        (battery.alarm_bits, i18n.ALARMS, "critical"),
        (battery.warning_bits, i18n.WARNINGS, "warning"),
    ):
        found += [(level, t(names[b]) if b in names else t("Unknown alarm (bit {n})", n=b)) for b in bits]
    return found


KINDS = {
    "cell": lambda index: number(index + 1),  # the board counts from 0
    "clock": i18n.moment,
    "duration": duration,
    "text": lambda text: text or "–",
    "day": i18n.day,
    **{names: lambda value, names=names: i18n.choice(names, value) for names in i18n.CHOICES},
    "wires": lambda mask: i18n.ranges(mask, 1),
    "protocols": lambda mask: i18n.ranges(mask, 0),
}


def value_text(value, unit: str, decimals: int | None) -> str:
    if value is None:
        return t("not given by the BMS")
    if unit in KINDS:
        return KINDS[unit](value)
    if decimals is None:
        return on_off(value)
    if isinstance(value, list):
        low, high = min(value), max(value)
        if low != high:
            return t("{a} to {b}", a=number(low, "", decimals), b=number(high, unit, decimals))
        value = low
    return number(value, unit, decimals)


def record_row(r) -> tuple:
    """A record of the log. A BMS that starts or stops has measured nothing and writes zeros: no value then."""
    measured, felt = r.voltage > 0, any((r.hottest, r.coldest, r.mos))
    return (
        i18n.moment(r.clock),
        i18n.event(r.code),
        number(r.voltage, "V", 2) if measured else "–",
        number(r.current, "A", 1, signed=True) if measured else "–",
        f"{number(r.remaining, '', 1)} / {number(r.capacity, 'Ah', 1)}",
        f"{number(r.lowest, 'V', 3)} ({r.lowest_cell + 1})" if measured else "–",
        f"{number(r.highest, 'V', 3)} ({r.highest_cell + 1})" if measured else "–",
        f"{number(r.coldest)} / {number(r.hottest)} °C, {t('MOS')} {number(r.mos, '°C')}" if felt else "–",
        ", ".join(t(name) for bit, name in enumerate(STATES) if r.states >> bit & 1) or "–",
    )


def set_freshness(label: QLabel, battery: Battery) -> None:
    age = round(battery.age())
    label.setText(
        t("Updated {s} s ago" if battery.fresh else "Out of date: nothing received for {s} s", s=age)
    )


def scrolling(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setWidget(content)
    return area


class ValueTable(QTableWidget):
    """Two columns, as tall as its rows: the page scrolls, not the table."""

    def __init__(self, name: str):
        super().__init__(0, 2)
        self.setHorizontalHeaderLabels([t(name), t("Value")])
        self.verticalHeader().hide()
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._shown: list[tuple[str, str]] | None = None
        self.keys: list[str] = []  # of the rows, from the top

    def show_values(self, table: list[tuple], values: dict, marked: tuple = ()) -> None:
        """The rows of ``table`` whose value is known, in that order.

        Those in ``marked`` carry a pencil: they can be changed."""
        self.keys = [row[0] for row in table if row[0] in values]
        numbers = {key: key.rpartition("_")[2] for key in self.keys}  # of the cells
        rows = [(t(name, n=numbers[key]) + ("  ✎" if key in marked else ""), value_text(values[key], unit, decimals))
                for key, name, unit, decimals in table if key in values]
        if rows == self._shown:
            return
        same_names = self._shown and [r[0] for r in rows] == [r[0] for r in self._shown]
        self._shown = rows
        if same_names:  # keeps the selection
            for i, (_, text) in enumerate(rows):
                self.item(i, 1).setText(text)
        else:
            self.setRowCount(len(rows))
            for i, (name, text) in enumerate(rows):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.setItem(i, 0, QTableWidgetItem(name))
                self.setItem(i, 1, item)
        self.resizeColumnToContents(1)
        height = self.horizontalHeader().sizeHint().height() + 2 * self.frameWidth()
        self.setFixedHeight(height + sum(self.rowHeight(i) for i in range(len(rows))))


class LogTable(QTableWidget):
    def __init__(self, *names: str):
        super().__init__(0, len(names))
        self.setHorizontalHeaderLabels([t(name) for name in names])
        self.verticalHeader().hide()
        self.horizontalHeader().setStretchLastSection(True)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)

    def show_rows(self, rows: list[tuple]) -> None:
        self.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                self.setItem(i, j, QTableWidgetItem(text))
        self.resizeColumnsToContents()
        shown = sum(self.rowHeight(i) for i in range(min(len(rows), 12)))
        self.setFixedHeight(self.horizontalHeader().sizeHint().height() + shown + 2 * self.frameWidth()
                            + self.horizontalScrollBar().sizeHint().height())
        self.setVisible(bool(rows))


class Headline(Card):
    """State of charge, amp-hours and power: for one battery or for all."""

    def __init__(self, title: str):
        super().__init__(title)
        row = QHBoxLayout()
        row.setSpacing(28)
        self.soc = Figure(t("State of charge"), 2.3)
        self.remaining = Figure(t("Remaining"))
        self.to_charge = Figure(t("Left to charge"))
        self.current = Figure(t("Current"))
        self.power = Figure(t("Power"))
        self.voltage = Figure(t("Voltage"))
        row.addWidget(self.soc)
        for figure in (self.remaining, self.to_charge, self.current, self.power, self.voltage):
            row.addWidget(figure, alignment=Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        self.body.addLayout(row)
        self.meter = ChargeMeter()
        self.body.addWidget(self.meter)

    def set(self, soc, remaining, capacity, to_charge, current, power, voltage) -> None:
        self.soc.set(number(soc, "%", 1))
        self.remaining.set(f"{number(remaining, '', 1)} / {number(capacity, 'Ah', 0)}")
        self.to_charge.set(number(to_charge, "Ah", 2))
        self.current.set(number(current, "A", 1, signed=True), direction(current))
        self.power.set(number(power, "W", 0, signed=True))
        self.voltage.set(number(voltage, "V", 2))
        self.meter.set(soc)

    def show_battery(self, b: Battery) -> None:
        self.set(b.soc, b.get("remaining"), b.get("capacity"), b.to_charge,
                 b.get("current"), b.power, b.get("voltage"))
        self.soc.setToolTip(
            t("Whole percentage published by the BMS: {v}", v=number(b.get("soc"), "%"))
        )


class BatteryCard(Card):
    details = pyqtSignal(object)

    def __init__(self, battery: Battery):
        super().__init__()
        top = QHBoxLayout()
        name = QLabel(battery_name(battery))
        name.setFont(scaled(self.font(), 1.1, bold=True))
        self.age = MutedLabel()
        top.addWidget(name)
        top.addStretch(1)
        top.addWidget(self.age)
        self.body.addLayout(top)

        self.soc = Figure(t("State of charge"), 1.9)
        self.body.addWidget(self.soc)
        self.meter = ChargeMeter()
        self.body.addWidget(self.meter)
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(10)
        labels = ("Remaining", "Left to charge", "Current", "Power", "Voltage", "Cell spread")
        self.figures = {key: Figure(t(key), 1.15) for key in labels}
        for i, figure in enumerate(self.figures.values()):
            grid.addWidget(figure, i // 2, i % 2)
        self.body.addLayout(grid)
        self.body.addStretch(1)
        bottom = QHBoxLayout()
        self.alert = Alert()
        more = QPushButton(t("Details"))
        more.clicked.connect(lambda: self.details.emit(battery.key))
        bottom.addWidget(self.alert, 1)
        bottom.addWidget(more)
        self.body.addLayout(bottom)

    def show_battery(self, b: Battery) -> None:
        self.soc.set(number(b.soc, "%", 1))
        self.meter.set(b.soc)
        amps, spread = b.get("current"), b.cell_spread
        f = self.figures
        f["Remaining"].set(f"{number(b.get('remaining'), '', 1)} / {number(b.get('capacity'), 'Ah')}")
        f["Left to charge"].set(number(b.to_charge, "Ah", 2))
        f["Current"].set(number(amps, "A", 1, signed=True), direction(amps))
        f["Power"].set(number(b.power, "W", 0, signed=True))
        f["Voltage"].set(number(b.get("voltage"), "V", 2))
        f["Cell spread"].set(number(None if spread is None else 1000 * spread, "mV"))
        set_freshness(self.age, b)
        texts = alarm_texts(b)
        if not b.fresh:
            self.alert.set("warning", t("Out of date: nothing received for {s} s", s=round(b.age())))
        elif len(texts) == 1:
            self.alert.set(*texts[0])
        elif texts:
            self.alert.set(texts[0][0], t("{n} alarm(s)", n=len(texts)))
        else:
            self.alert.set("good", t("Fully charged" if b.fully_charged else "No alarm"))


class Overview(QWidget):
    details = pyqtSignal(object)
    COLUMNS = 2

    def __init__(self) -> None:
        super().__init__()
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)
        self.total = Headline(t("Total, batteries in parallel"))
        self.no_total = MutedLabel(t("Total unavailable: a battery is no longer up to date."))
        self.cards_grid = QGridLayout()
        self.cards_grid.setSpacing(14)
        layout.addWidget(self.total)
        layout.addWidget(self.no_total)
        layout.addLayout(self.cards_grid)
        layout.addStretch(1)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scrolling(content))
        self.cards: dict[tuple, BatteryCard] = {}

    def show_batteries(self, batteries: list[Battery]) -> None:
        if [b.key for b in batteries] != list(self.cards):
            self._rebuild(batteries)
        for battery in batteries:
            self.cards[battery.key].show_battery(battery)
        fresh = all(b.fresh for b in batteries)
        total = bank(batteries) if fresh and len(batteries) > 1 else None
        self.total.setVisible(total is not None)
        self.no_total.setVisible(len(batteries) > 1 and not fresh)
        if total:
            self.total.set(total.soc, total.remaining, total.capacity, total.to_charge,
                           total.current, total.power, total.voltage)

    def _rebuild(self, batteries: list[Battery]) -> None:
        for card in self.cards.values():
            self.cards_grid.removeWidget(card)
            card.deleteLater()
        self.cards = {}
        for i, battery in enumerate(batteries):
            card = BatteryCard(battery)
            card.details.connect(self.details)
            self.cards[battery.key] = card
            self.cards_grid.addWidget(card, i // self.COLUMNS, i % self.COLUMNS)


class BatteryPage(QWidget):
    change_wanted = pyqtSignal(tuple, object)

    def __init__(self, battery: Battery, networked: bool = False):
        super().__init__()
        self._networked = networked
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(14)
        self.headline = Headline(battery_name(battery))
        self.age = MutedLabel()
        self.headline.body.addWidget(self.age)
        layout.addWidget(self.headline)

        alarms = Card(t("Alarms"))
        self.alarms_box = QVBoxLayout()
        alarms.body.addLayout(self.alarms_box)
        self._alerts: list[Alert] = []
        layout.addWidget(alarms)

        cells = Card(t("Cells"))
        self.chart_title = MutedLabel()
        self.chart = CellChart()
        self.cell_grid = QGridLayout()
        self.cell_grid.setHorizontalSpacing(18)
        self.cell_grid.setVerticalSpacing(8)
        self._cell_labels: list[Figure] = []
        cells.body.addWidget(self.chart_title)
        cells.body.addWidget(self.chart)
        cells.body.addLayout(self.cell_grid)
        layout.addWidget(cells)

        wires = Card(t("Balancing wire resistances"))
        self.wire_grid = QGridLayout()
        self.wire_grid.setHorizontalSpacing(18)
        self.wire_grid.setVerticalSpacing(8)
        self._wire_labels: list[Figure] = []
        wires.body.addLayout(self.wire_grid)
        layout.addWidget(wires)

        columns = QHBoxLayout()
        columns.setSpacing(14)
        self.status, self.temperatures, self.identity = Pairs(), Pairs(), Pairs()
        self.no_identity = MutedLabel(t("A listened bus does not carry this information."), wrap=True)
        self.passwords = QCheckBox(t("Show the passwords"))
        self.passwords.toggled.connect(lambda: self._show_settings(self._battery))
        self._battery = battery
        for title, *widgets in (
            ("Status", self.status), ("Temperatures", self.temperatures),
            ("Identity", self.identity, self.no_identity),
        ):
            card = Card(t(title))
            for widget in widgets:
                card.body.addWidget(widget)
            card.body.addStretch(1)
            columns.addWidget(card, 1)
        layout.addLayout(columns)

        self.changing = MutedLabel(wrap=True)
        self.locked = [MutedLabel(wrap=True), MutedLabel(wrap=True)]  # above the commands and the log
        self.outcome = Alert()
        self.outcome.setWordWrap(True)
        self.outcome.setContentsMargins(16, 10, 16, 6)
        self.outcome.hide()
        self._waiting = False  # a change is on its way
        self.readings, self.settings = ValueTable("Reading"), ValueTable("Setting")
        self.naming, self.offsets = ValueTable("Setting"), ValueTable("Setting")
        actions = QWidget()
        grid = QGridLayout(actions)
        grid.setContentsMargins(0, 0, 0, 0)
        self.commands: dict[str, QPushButton] = {}
        for i, (name, (label, effect)) in enumerate(i18n.COMMANDS.items()):
            button = QPushButton(t(label))
            button.setToolTip(t(effect))
            button.clicked.connect(lambda _, name=name: self._command(name))
            grid.addWidget(button, i // 4, i % 4)
            self.commands[name] = button
        self.update_button = QPushButton(t("Update the firmware…"))
        self.update_button.clicked.connect(self._update)
        grid.addWidget(self.update_button, len(self.commands) // 4, len(self.commands) % 4)
        self.read_log = QPushButton(t("Read the log"))
        self.read_log.clicked.connect(self._read_log)
        self.records = LogTable("When", "Event", "Voltage", "Current", "Remaining", "Lowest cell",
                                "Highest cell", "Temperatures", "Status")
        self.events = LogTable("When", "Last events")
        for table in (self.records, self.events):
            table.hide()
        for title, *widgets in (
            ("Settings", self.changing, self.settings),
            ("Names, passwords and protocols", self.passwords, self.naming),
            ("Connection resistances between cells", self.offsets),
            ("Commands", self.locked[0], actions),
            ("Log of the BMS", self.locked[1], self.read_log, self.records, self.events),
            ("Other readings", self.readings),
        ):
            card = Card(t(title))
            for widget in widgets:
                left = Qt.AlignmentFlag.AlignLeft if widget is self.read_log else Qt.AlignmentFlag(0)
                card.body.addWidget(widget, alignment=left)
            layout.addWidget(card)
        for table in (self.settings, self.naming, self.offsets):
            table.activated.connect(lambda index, table=table: self._change(table.keys[index.row()]))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.outcome)  # stays in sight whatever is scrolled
        outer.addWidget(scrolling(content))

    def _name(self) -> str:
        battery = self._battery
        return " · ".join(filter(None, (battery_name(battery), battery.info.get("bluetooth_name"))))

    def _may_ask(self) -> bool:
        return self._battery.changeable and not self._waiting

    def _ask(self, wanted, text: str) -> None:
        self._waiting = True
        self._enable()
        self.outcome.set("warning", text)
        self.outcome.show()
        self.change_wanted.emit(self._battery.key, wanted)

    def _change(self, key: str) -> None:
        """Ask for a new value, a confirmation, then hand it over."""
        if key not in EDITABLE or not self._may_ask():
            return
        dialog = ChangeDialog(self._battery, self._name(), key, self)
        if dialog.exec() and confirmed(self._name(), dialog.change(), self):
            self._ask(dialog.change(), t("Changing the setting…"))

    def _command(self, name: str) -> None:
        if self._may_ask() and (command := ask_command(self._battery, self._name(), name, self)):
            self._ask(command, t("Sending the command…"))

    def _read_log(self) -> None:
        if self._may_ask():
            self._ask(ReadLog(self._battery.address), t("Reading the log…"))

    def _update(self) -> None:
        if self._may_ask():
            dialog = FirmwareDialog(self._battery, self._name(), self._networked, self)
            if dialog.exec():
                self._ask(dialog.flash(), t("Update in progress. Switch nothing off and unplug nothing."))

    def _enable(self) -> None:
        for button in (*self.commands.values(), self.update_button, self.read_log):
            button.setEnabled(self._may_ask())

    def show_log(self, log) -> None:
        self.records.show_rows([record_row(r) for r in log.records])
        now = self._battery.get("total_uptime") or 0
        self.events.show_rows([(t("{d} ago", d=duration(max(0, now - e.uptime))), i18n.event(e.code))
                               for e in log.events])
        if not log.records and not log.events:
            self.outcome.set("good", t("The log is empty."))

    def forget_change(self) -> None:
        self._waiting = False
        self._enable()
        self.outcome.hide()

    def show_outcome(self, change, outcome) -> None:
        self._waiting = False
        self._enable()
        self.outcome.set(*outcome_text(change, outcome))
        self.outcome.show()

    def show_battery(self, b: Battery) -> None:
        self.headline.show_battery(b)
        set_freshness(self.age, b)
        self._show_alarms(b)
        self._show_cells(b)
        balancing = on_off(b.get("balancing"))
        if b.get("balancing"):
            balancing += f" ({number(abs(b.get('balance_current') or 0), 'A', 2)})"
        phase = {0: "Bulk", 1: "Absorption", 2: "Float"}.get(b.get("charge_phase"), "–")
        outputs = b.get("outputs")
        self.status.set([
            (t("Charge allowed"), on_off(b.get("charge_on"))),
            (t("Discharge allowed"), on_off(b.get("discharge_on"))),
            (t("Balancing"), balancing),
            (t("Heating"), on_off(b.get("heating"))),
            (t("Precharge"), on_off(b.get("precharge"))),
            (t("Charger plugged in"), on_off(b.get("charger_plugged"))),
            (t("Parallel current limiter"), on_off(b.get("limiter_on"))),
            *((name, on_off(None if outputs is None else outputs >> bit & 1)) for bit, name in enumerate(
                (t("Buzzer"), t("Dry contact {n}", n=1), t("Dry contact {n}", n=2)))),
            (t("Charge phase"), phase),
            (t("Cycles"), number(b.get("cycles"))),
            (t("Cycled amp-hours"), number(b.get("cycle_capacity"), "Ah")),
            (t("State of health"), number(b.get("soh"), "%")),
            (t("Running for"), duration(b.get("uptime"))),
            (t("Total running time"), duration(b.get("total_uptime"))),
        ])
        self.temperatures.set([
            (t("MOS") if key == "temp_mos" else t("Probe {n}", n=key[-1]), number(v, "°C", 1))
            for key, v in b.temperatures
        ])
        self._battery = b
        self._show_identity(b)
        self._enable()
        self.readings.show_values(i18n.READINGS, b.runtime | b.info)
        self._show_settings(b)

    def _show_identity(self, b: Battery) -> None:
        info = b.info
        self.no_identity.setVisible(not info)
        kind = b.get("battery_type")
        rows = [
            (t("RS485 address"), str(b.address)),
            (t("Battery type"), "–" if kind is None else i18n.BATTERY_TYPES.get(kind, str(kind))),
        ]
        if info:
            rows += [
                (t("Model"), info.get("model") or "–"),
                (t("Firmware"), info.get("firmware") or "–"),
                (t("Hardware"), info.get("hardware") or "–"),
                (t("Serial number"), info.get("serial") or "–"),
                (t("Power-ons"), number(info.get("power_ons"))),
            ]
        self.identity.set(rows)

    def _show_alarms(self, b: Battery) -> None:
        texts = alarm_texts(b) or [("good", t("Fully charged" if b.fully_charged else "No alarm"))]
        while len(self._alerts) < len(texts):
            alert = Alert()
            self.alarms_box.addWidget(alert)
            self._alerts.append(alert)
        for i, alert in enumerate(self._alerts):
            alert.setVisible(i < len(texts))
            if i < len(texts):
                alert.set(*texts[i])

    def _show_cells(self, b: Battery) -> None:
        cells = b.cells
        average = number(b.cell_average, "V", 3)
        self.chart_title.setText(t("Difference from the average cell ({v})", v=average))
        self.chart.set(cells)
        while len(self._cell_labels) < len(cells):
            figure = Figure("", 1.0)
            i = len(self._cell_labels)
            self.cell_grid.addWidget(figure, i // 8, i % 8)
            self._cell_labels.append(figure)
        volts = [v for _, v in cells]
        for i, figure in enumerate(self._cell_labels):
            figure.setVisible(i < len(cells))
            if i >= len(cells):
                continue
            n, v = cells[i]
            mark = ""
            if max(volts) != min(volts):
                mark = " ▲" if v == max(volts) else " ▼" if v == min(volts) else ""
            figure.set(number(v, "V", 3), t("Cell {n}", n=n) + mark)
            figure.setToolTip({" ▲": t("highest"), " ▼": t("lowest")}.get(mark, ""))
        wires, alarms = b.get("wire_resistances") or [], b.get("wire_alarms") or 0
        count = len(cells) if wires else 0
        while len(self._wire_labels) < count:
            figure = Figure("", 1.0)
            i = len(self._wire_labels)
            self.wire_grid.addWidget(figure, i // 8, i % 8)
            self._wire_labels.append(figure)
        for i, figure in enumerate(self._wire_labels):
            figure.setVisible(i < count)
            if i < count:
                n = cells[i][0]
                bad = f" – {t('in alarm')}" if alarms >> n - 1 & 1 else ""
                figure.set(number(1000 * wires[n - 1], "mΩ"), t("Cell {n}", n=n) + bad)

    def _why_locked(self, b: Battery) -> str:
        """Why the buttons are off and what to do about it, or nothing when they are not."""
        if b.changeable:
            return ""
        if not b.asked:
            return t("Nothing can be changed through the bus between the BMS, only on a BMS's own port.")
        if b.locked is Locked.SOON:
            return t("Locked for {s} more seconds, to make sure that no other master is on this connection.",
                     s=max(1, math.ceil(b.unlocks_at - time.monotonic())))
        if b.locked is Locked.MASTER:
            return t("Locked: another master is asking on this connection. Unplug the link to the other BMS, "
                     "then connect again.")
        if b.locked is Locked.SEVERAL:
            return t("Locked: several BMS answer on this connection. Connect to a single one, on its own port.")
        choice = t("One BMS, on its own port") if self._networked else t("Ask the BMS")
        return t("Locked: this connection is not set to a single BMS. Disconnect, choose “{m}”, then connect "
                 "again.", m=choice)

    def _show_settings(self, b: Battery) -> None:
        values = b.settings | b.info
        why = self._why_locked(b)
        self.changing.setText(why or t("Double-click a setting marked ✎ to change it."))
        for label in self.locked:
            label.setText(why)
            label.setVisible(bool(why))
        if "switches" in values:
            values = values | {f"switch_{bit}": values["switches"] >> bit & 1 for bit in range(16)}
        if b.info:
            values = dict.fromkeys(P.NOT_IN_REPLIES) | values
        offsets = (values.get("wire_offsets") or [])[: values.get("cell_count")]
        values |= {f"wire_offset_{n}": v for n, v in enumerate(offsets, 1)}
        if not self.passwords.isChecked():
            values |= {key: HIDDEN for key in SECRET if values.get(key)}
        marked = tuple(EDITABLE) if b.changeable else ()
        for table, rows in ((self.settings, i18n.SETTINGS), (self.naming, i18n.NAMING),
                            (self.offsets, i18n.OFFSETS)):
            table.show_values(rows, values, marked)
        self.passwords.setVisible(bool(b.info))
