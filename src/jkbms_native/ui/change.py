"""Asking for a new value of one setting, then for a confirmation."""

from __future__ import annotations

import re

from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from .. import i18n
from ..changes import (
    EDITABLE,
    SECRET,
    SWITCH,
    Change,
    Choice,
    Command,
    Outcome,
    ReadLog,
    Text,
    current,
    problem,
)
from ..firmware import Flash
from ..i18n import number, setting_name, t
from ..model import Battery
from .widgets import Alert, MutedLabel

UNITS = {key: unit for key, _, unit, _ in i18n.SETTINGS + i18n.NAMING + i18n.OFFSETS}
HIDDEN = "••••••"  # always as long: the length says something too


def shown(key: str, value: float | str | None) -> str:
    limits = EDITABLE[key]
    if value is None:
        return t("not given by the BMS")
    if limits is SWITCH:
        return t("On" if value else "Off")
    if isinstance(limits, Choice):
        return i18n.choice(limits.names, value)
    if isinstance(limits, Text):
        return HIDDEN if key in SECRET and value else f"“{value}”"
    return number(value, UNITS[key], limits.decimals)


def current_value(battery: Battery, key: str) -> float | str | None:
    return current(battery.settings | battery.info, key)


def rated_amps(model: str) -> int | None:
    """JK_PB2A16S20P: 16 cells, 200 A."""
    found = re.search(r"\d+S(\d+)P", model)
    return 10 * int(found[1]) if found else None


def caution(battery: Battery, key: str, new: float | str) -> str:
    """What the person should know before this change, or nothing."""
    if key in ("charge_enabled", "discharge_enabled") and not new:
        return t("The battery will stop charging or supplying. If nothing else feeds your "
                 "installation, it goes off.")
    if key == "balance_enabled" and not new:
        return t("The cells will slowly drift apart.")
    if key == "switch_1" and new:
        return t("The battery will no longer be protected against heat and cold.")
    if key == "nominal_capacity":
        return t("The state of charge is worked out from this capacity.")
    if key == "cell_count":
        return t("With a number other than that of the wired cells, the BMS stops the battery.")
    if key == "device_address":
        return t("The other BMS and this application find it by its address. On PB models, the switches on "
                 "the BMS set it.")
    if key in ("uart1_protocol", "uart2_protocol"):
        return t("With another protocol, this application may no longer reach the BMS through that port.")
    if key in ("can_protocol", "switch_3"):
        return t("The inverter reads the battery through this port: a wrong choice cuts it off.")
    if key in SECRET:
        return t("Write it down first: it is asked for in the smartphone application.")
    if key.startswith("wire_offset_"):
        return t("The BMS corrects the voltage of this cell with it: a wrong value misleads its protections.")
    amps = rated_amps(battery.info.get("model") or "")
    if key in ("charge_ocp", "discharge_ocp") and amps and new > amps:
        rating = number(amps, "A")
        return t("This model is made for {a}.", a=rating)
    return ""


class ChangeDialog(QDialog):
    def __init__(self, battery: Battery, name: str, key: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.battery, self.key = battery, key
        self.old = current_value(battery, key)
        self.limits = EDITABLE[key]
        self.setWindowTitle(name)
        accepted = ""
        if self.limits is SWITCH or isinstance(self.limits, Choice):
            self.input = QComboBox()
            for value in self._choices():
                self.input.addItem(shown(key, value), value)
            wanted = int(not self.old) if self.limits is SWITCH else self.old  # there is only one other
            self.input.setCurrentIndex(self.input.findData(wanted))
            self.input.currentIndexChanged.connect(self._check)
        elif isinstance(self.limits, Text):
            self.input = QLineEdit("" if key in SECRET else self.old)
            self.input.setMaxLength(self.limits.longest)
            self.input.textChanged.connect(self._check)
            accepted = (t("Year, month and day, two digits each. A BMS that already has a date refuses it.")
                        if self.limits.digits else
                        t("Up to {n} characters, without accents.", n=self.limits.longest))
        else:
            self.input = QDoubleSpinBox()
            self.input.setDecimals(self.limits.decimals)
            self.input.setRange(self.limits.low, self.limits.high)
            self.input.setSingleStep(10 ** -self.limits.decimals)
            self.input.setSuffix(f"\u00a0{UNITS[key]}" if UNITS[key] else "")
            self.input.setValue(self.limits.low if self.old is None else self.old)
            self.input.valueChanged.connect(self._check)
            accepted = t("Accepted: {a} to {b}", a=shown(key, self.limits.low), b=shown(key, self.limits.high))
        title = QLabel(setting_name(key))
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        form = QFormLayout()
        form.addRow(t("Current value"), QLabel(shown(key, self.old)))
        form.addRow(t("New value"), self.input)
        self.note = Alert()
        self.note.setWordWrap(True)
        ok, cancel = QDialogButtonBox.StandardButton.Ok, QDialogButtonBox.StandardButton.Cancel
        self.buttons = QDialogButtonBox(ok | cancel)
        self.buttons.button(cancel).setText(t("Cancel"))
        self.ok = self.buttons.button(ok)
        self.ok.setText(t("Continue…"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(title)
        layout.addLayout(form)
        if accepted:
            layout.addWidget(MutedLabel(accepted, wrap=True))
        layout.addWidget(self.note)
        layout.addWidget(self.buttons)
        self.setMinimumWidth(460)
        self._check()

    def _choices(self) -> list[int]:
        """The values the board says it takes, and the one it has."""
        if self.limits is SWITCH:
            return [0, 1]
        known = range(len(i18n.CHOICES[self.limits.names]))
        offered = self.battery.info.get(self.limits.offered) if self.limits.offered else None
        return sorted({v for v in known if not offered or offered >> v & 1} | {self.old})

    def value(self) -> float | str:
        if isinstance(self.input, QComboBox):
            return self.input.currentData()
        if isinstance(self.input, QLineEdit):
            return self.input.text().strip()
        value = round(self.input.value(), self.limits.decimals)
        return int(value) if self.limits.decimals == 0 else value

    def _check(self) -> None:
        new = self.value()
        wrong = problem(self.battery.settings | self.battery.info, self.key, new)
        warning = caution(self.battery, self.key, new)
        if wrong and wrong[1]:
            kind, other, value = wrong
            text = "Must stay below “{n}” ({v})." if kind == "below" else "Must stay above “{n}” ({v})."
            self.note.set("critical", t(text, n=setting_name(other), v=shown(other, value)))
        elif warning:
            self.note.set("warning", warning)
        self.note.setVisible(bool(wrong and wrong[1] or warning))
        self.ok.setEnabled(not wrong and new != self.old)

    def change(self) -> Change:
        return Change(self.battery.address, self.key, self.old, self.value())


def _confirm(name: str, question: str, text: str, button: str, parent: QWidget | None) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(name)
    box.setText(question)
    box.setInformativeText(f"{name}\n\n{text}")
    yes = box.addButton(button, QMessageBox.ButtonRole.AcceptRole)
    no = box.addButton(t("Cancel"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no)
    box.setEscapeButton(no)
    box.exec()
    return box.clickedButton() is yes


def _new(change: Change) -> str:
    """The new value; a password in clear, so that a slip can be seen."""
    return f"“{change.new}”" if change.key in SECRET else shown(change.key, change.new)


def confirmed(name: str, change: Change, parent: QWidget | None = None) -> bool:
    what = f"{setting_name(change.key)} : {shown(change.key, change.old)} → {_new(change)}"
    return _confirm(name, t("Change this setting on the BMS?"), what, t("Change it"), parent)


def ask_command(battery: Battery, name: str, command: str, parent: QWidget | None = None) -> Command | None:
    """The command to send once its number is known and the person agrees, or None."""
    label, effect = i18n.COMMANDS[command]
    value = 1
    if command in ("calibrate_voltage", "calibrate_current"):
        volts = command == "calibrate_voltage"
        unit = "V" if volts else "A"
        now = abs(battery.get("voltage" if volts else "current") or 0)
        text = f"{t(effect)}\n\n{t('Value measured with a meter, in {u}', u=unit)}"
        measured, agreed = QInputDialog.getDouble(
            parent, name, text, now, 1 if volts else 0.1, 200 if volts else 1200, 3 if volts else 2)
        if not agreed:
            return None
        value = round(1000 * measured)
        effect_text = f"{number(now, unit, 3 if volts else 2)} → {number(measured, unit, 3 if volts else 2)}"
    else:
        effect_text = t(effect)
    if not _confirm(name, f"{t(label)} ?" if i18n.language == "fr" else f"{label}?", effect_text,
                    t("Send the command"), parent):
        return None
    return Command(battery.address, command, value)


def outcome_text(asked: Change | Command | ReadLog | Flash, outcome: Outcome) -> tuple[str, str]:
    """(level, what became of it)"""
    level = {Outcome.DONE: "good", Outcome.ACCEPTED: "good", Outcome.SENT: "good", Outcome.UNKNOWN: "critical",
             Outcome.DIFFERENT: "critical", Outcome.BROKEN: "critical",
             Outcome.INCOMPLETE: "critical"}.get(outcome, "warning")
    if isinstance(asked, Change):
        what = f"{setting_name(asked.key)} : {shown(asked.key, asked.old)} → {shown(asked.key, asked.new)}"
    elif isinstance(asked, Command):
        what = t(i18n.COMMANDS[asked.name][0])
    else:
        what = t("Log of the BMS") if isinstance(asked, ReadLog) else t("Firmware update")
    text = {
        Outcome.DONE: t("Changed, and read back from the BMS.") if isinstance(asked, Change)
        else " ".join((t("Done: version {v} is running.", v=asked.firmware.version),
                       t("Check all its settings before using the battery again."))) if isinstance(asked, Flash)
        else t("Read.") if isinstance(asked, ReadLog) else t("The BMS accepted the command."),
        Outcome.ACCEPTED: t("The BMS accepted it, but does not let this value be read back."),
        Outcome.NOT_SENT: t("Nothing was sent: the BMS is not alone on this connection, or was lost."),
        Outcome.MOVED: t("Nothing was sent: this setting has changed meanwhile."),
        Outcome.INVALID: t("Nothing was sent: this firmware does not suit this BMS.")
        if isinstance(asked, Flash)
        else t("Nothing was sent: this value conflicts with another setting of the BMS."),
        Outcome.REFUSED: t("The BMS refused. The old value is still there.") if isinstance(asked, Change)
        else t("The BMS refused."),
        Outcome.UNSUPPORTED: t("This BMS does not allow it: its firmware has no such command."),
        Outcome.UNCHANGED: t("The BMS did not start it. Its former firmware is still running.")
        if isinstance(asked, Flash) else t("The BMS did not take it. The old value is still there."),
        Outcome.DIFFERENT: t("The BMS now has another value than the one asked for. Check it."),
        Outcome.SENT: t("Sent. The BMS did not answer, which is expected when it restarts or switches off."),
        Outcome.UNKNOWN: t("Sent, but the BMS does not answer any more. Check the value.")
        if isinstance(asked, Change) else t("Sent, but the BMS does not answer. Check it."),
        Outcome.BROKEN: t("Interrupted: the BMS may have no working firmware. Do not use this battery before "
                          "it has been checked."),
        Outcome.INCOMPLETE: t("The new version is running, but the BMS did not confirm the whole file. Do not use this "
                              "battery before you have installed the same file again."),
    }[outcome]
    return level, f"{what}. {text}"
