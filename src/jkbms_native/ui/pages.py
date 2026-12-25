"""The overview, and the page of one battery."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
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
from ..i18n import duration, number, t
from ..model import Battery, bank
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


def setting_text(value, unit: str, decimals: int | None) -> str:
    if decimals is None:
        return on_off(value)
    if isinstance(value, list):
        low, high = min(value), max(value)
        if low != high:
            return t("{a} to {b}", a=number(low, "", decimals), b=number(high, unit, decimals))
        value = low
    return number(value, unit, decimals)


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
    def __init__(self, battery: Battery):
        super().__init__()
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

        columns = QHBoxLayout()
        columns.setSpacing(14)
        self.status, self.temperatures, self.identity = Pairs(), Pairs(), Pairs()
        self.no_identity = MutedLabel(t("A listened bus does not carry this information."), wrap=True)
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

        settings = Card(t("Settings (read only)"))
        self.settings = QTableWidget(0, 2)
        self.settings.setHorizontalHeaderLabels([t("Setting"), t("Value")])
        self.settings.verticalHeader().hide()
        self.settings.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.settings.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.settings.setAlternatingRowColors(True)
        self.settings.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        settings.body.addWidget(self.settings)
        layout.addWidget(settings)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scrolling(content))
        self._shown_settings: dict = {}

    def show_battery(self, b: Battery) -> None:
        self.headline.show_battery(b)
        set_freshness(self.age, b)
        self._show_alarms(b)
        self._show_cells(b)
        balancing = on_off(b.get("balancing"))
        if b.get("balancing"):
            balancing += f" ({number(abs(b.get('balance_current') or 0), 'A', 2)})"
        phase = {0: "Bulk", 1: "Absorption", 2: "Float"}.get(b.get("charge_phase"), "–")
        self.status.set([
            (t("Charge allowed"), on_off(b.get("charge_on"))),
            (t("Discharge allowed"), on_off(b.get("discharge_on"))),
            (t("Balancing"), balancing),
            (t("Heating"), on_off(b.get("heating"))),
            (t("Precharge"), on_off(b.get("precharge"))),
            (t("Charge phase"), phase),
            (t("Cycles"), number(b.get("cycles"))),
            (t("Cycled amp-hours"), number(b.get("cycle_capacity"), "Ah")),
            (t("State of health"), number(b.get("soh"), "%")),
            (t("Running for"), duration(b.get("uptime"))),
        ])
        self.temperatures.set([
            (t("MOS") if key == "temp_mos" else t("Probe {n}", n=key[-1]), number(v, "°C", 1))
            for key, v in b.temperatures
        ])
        info = b.info
        self.no_identity.setVisible(not info)
        rows = [(t("RS485 address"), str(b.address))]
        if info:
            rows += [
                (t("Model"), info.get("model") or "–"),
                (t("Firmware"), info.get("firmware") or "–"),
                (t("Hardware"), info.get("hardware") or "–"),
                (t("Serial number"), info.get("serial") or "–"),
                *((t(name), number(info[key])) for key, name in (
                    ("uart1_protocol", "UART1 protocol"), ("uart2_protocol", "UART2 protocol"),
                    ("can_protocol", "CAN protocol")) if key in info),
                (t("Power-ons"), number(info.get("power_ons"))),
                (t("Total running time"), duration(info.get("total_runtime"))),
            ]
        self.identity.set(rows)
        timers = {k: info[k] for k in ("rcv_time", "rfv_time") if k in info}
        self._show_settings(b.settings | timers)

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
        wires = b.get("wire_resistances") or []
        for i, figure in enumerate(self._cell_labels):
            figure.setVisible(i < len(cells))
            if i >= len(cells):
                continue
            n, v = cells[i]
            mark = ""
            if max(volts) != min(volts):
                mark = " ▲" if v == max(volts) else " ▼" if v == min(volts) else ""
            figure.set(number(v, "V", 3), t("Cell {n}", n=n) + mark)
            tip = {" ▲": t("highest"), " ▼": t("lowest")}.get(mark)
            wire = f"{t('Wire resistance')} : {number(1000 * wires[n - 1], 'mΩ')}" if wires else ""
            figure.setToolTip("\n".join(filter(None, (tip, wire))))

    def _show_settings(self, values: dict) -> None:
        if values == self._shown_settings:
            return
        self._shown_settings = dict(values)
        table = self.settings
        if "switches" in values:
            values = values | {f"switch_{bit}": values["switches"] >> bit & 1 for bit in range(16)}
        if "wire_offsets" in values:
            count = values.get("cell_count") or len(values["wire_offsets"])
            values = values | {"wire_offsets": values["wire_offsets"][:count]}
        rows = [row for row in i18n.SETTINGS if row[0] in values]
        table.setRowCount(len(rows))
        for i, (key, name, unit, decimals) in enumerate(rows):
            item = QTableWidgetItem(setting_text(values[key], unit, decimals))
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(i, 0, QTableWidgetItem(t(name)))
            table.setItem(i, 1, item)
        table.resizeColumnToContents(1)
        height = table.horizontalHeader().sizeHint().height() + 2 * table.frameWidth()
        table.setFixedHeight(height + sum(table.rowHeight(i) for i in range(len(rows))))
