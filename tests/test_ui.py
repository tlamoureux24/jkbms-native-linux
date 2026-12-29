import dataclasses
import re
import time
from pathlib import Path

import pytest
from converter import Converter
from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QApplication, QPushButton

from jkbms_native import __version__, i18n
from jkbms_native import protocol as P
from jkbms_native.changes import EDITABLE, SECRET, SWITCH, Change, Command, Outcome
from jkbms_native.demo import DemoBus, DemoLink, DemoPack, demo_packs
from jkbms_native.firmware import Firmware, Flash
from jkbms_native.log import Record
from jkbms_native.model import Battery, Locked
from jkbms_native.monitor import Mode, State
from jkbms_native.ui import pages
from jkbms_native.ui.change import ChangeDialog, ask_command, outcome_text
from jkbms_native.ui.firmware import OBJECTIONS, FirmwareDialog, ProgressDialog
from jkbms_native.ui.network import Channel, NetworkDialog, as_url, from_text, to_text
from jkbms_native.ui.preferences import Preferences, PreferencesDialog
from jkbms_native.ui.window import DEMO, EDIT_NETWORK, NETWORK, MainWindow, MonitorThread, is_demo

SOURCE = Path(i18n.__file__).parent


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app, tmp_path):
    w = MainWindow(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat))
    w.show()
    yield w
    w.close()


def pump(app, until, limit=15.0):
    end = time.monotonic() + limit
    while time.monotonic() < end and not until():
        app.processEvents()
        time.sleep(0.01)
    assert until()


def demo_battery(address=1, age=0.0, **changes):
    battery = Battery(address, asked=True)
    for table, values in demo_packs()[0].tables().items():
        battery.update(table, values)
    battery.runtime.update(changes)
    battery.info["serial"] = f"DEMO-{address}"
    battery.updated -= age
    return battery


def test_every_text_has_a_french_version():
    used = set(i18n.ALARMS.values()) | set(i18n.WARNINGS.values())
    used |= {row[1] for row in i18n.SETTINGS + i18n.READINGS + i18n.NAMING + i18n.OFFSETS}
    used |= set(i18n.TRIGGERS) | set(OBJECTIONS.values()) | set(pages.STATES)
    used |= {text for command in i18n.COMMANDS.values() for text in command}
    used |= {"Must stay below “{n}” ({v}).", "Must stay above “{n}” ({v})."}
    for path in (SOURCE / "ui").glob("*.py"):
        code = path.read_text()
        for call in re.finditer(r"\bt\((.*?)\)", code, re.DOTALL):
            arguments = re.sub(r'get\("\w+"', "", call.group(1))  # data keys are not texts
            literals = re.findall(r'"((?:[^"\\]|\\.)*)"', arguments)
            joined = "".join(literals)
            used |= {joined} if joined in i18n.FRENCH else set(literals)
    missing = {u for u in used if u not in i18n.FRENCH}
    assert not missing
    for english, french in i18n.FRENCH.items():
        assert set(re.findall(r"{\w+}", english)) == set(re.findall(r"{\w+}", french))


def test_numbers(monkeypatch):
    monkeypatch.setattr(i18n, "language", "fr")
    assert i18n.number(-1234.56, "W", 1) == "−1\u202f234,6\u00a0W"
    assert i18n.number(None, "W") == "–"
    assert i18n.number(-0.01, "A", 1, signed=True) == "0,0\u00a0A"
    monkeypatch.setattr(i18n, "language", "en")
    assert i18n.number(1234.56, "W", 1, signed=True) == "+1,234.6\u00a0W"


def test_dates_and_bits(monkeypatch):
    monkeypatch.setattr(i18n, "language", "fr")
    assert i18n.moment(220_362_231) == "25/12/2026 11:43"
    assert i18n.moment(0) == i18n.moment(None) == i18n.day("") == "–"
    assert i18n.day("240619") == "19/06/2024" and i18n.day("abc") == "abc"
    assert i18n.ranges(0x67FF, 0) == "0–10, 13–14"
    assert i18n.ranges(0b101, 1) == "1, 3" and i18n.ranges(0, 1) == "Aucun"


def test_cells_are_counted_from_one_on_screen(app, window):
    window.on_battery(demo_battery(2, highest_cell=0, uptime=3700.5, total_uptime=90_000))
    window.tabs.setCurrentIndex(1)
    window.refresh()
    page = window.pages[2, 0, ""]
    shown = {page.readings.item(i, 0).text(): page.readings.item(i, 1).text()
             for i in range(page.readings.rowCount())}
    assert shown[i18n.t("Highest cell, according to the BMS")] == "1"
    status = {name.text(): value.text() for name, value in page.status._rows}
    assert status[i18n.t("Running for")] == i18n.t("{h} h {m} min", h=1, m=1)
    assert status[i18n.t("Total running time")] == i18n.t("{d} d {h} h", d=1, h=1)


def test_passwords_are_hidden_until_asked_for(window):
    window.on_battery(demo_battery(2))
    window.tabs.setCurrentIndex(1)
    window.refresh()
    page = window.pages[2, 0, ""]

    def shown():
        return [page.naming.item(i, 1).text() for i in range(page.naming.rowCount())]

    assert "Garage" in shown() and "1234" not in shown() and "123456" not in shown()
    page.passwords.setChecked(True)
    assert "1234" in shown() and "123456" in shown()
    window.refresh()
    assert "123456" in shown()
    page.passwords.setChecked(False)
    assert "123456" not in shown()


def test_the_sixteen_wire_resistances_are_in_sight(window):
    battery = demo_battery(2, wire_alarms=0b100)
    window.on_battery(battery)
    window.tabs.setCurrentIndex(1)
    window.refresh()
    page = window.pages[2, 0, ""]
    assert [f._value.text() for f in page._wire_labels] == [
        i18n.number(1000 * r, "mΩ") for r in battery.runtime["wire_resistances"][:16]]
    assert all(f.isVisibleTo(page) for f in page._wire_labels)
    assert [i for i, f in enumerate(page._wire_labels, 1) if i18n.t("in alarm") in f._label.text()] == [3]
    assert page.offsets.rowCount() == 16


def test_demonstration_from_connect_to_disconnect(app, window):
    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.toggle()
    pump(app, lambda: len(window.batteries) == 2 and all(b.settings for b in window.batteries.values()))
    assert window.stack.currentWidget() is window.tabs
    assert window.overview.total.isVisible()
    second = window.overview.cards[2, 1, ""]
    second.details.emit((2, 1, ""))
    window.refresh()
    assert window.tabs.currentWidget() is window.pages[2, 1, ""]
    assert window.pages[2, 1, ""].settings.rowCount() == len(i18n.SETTINGS)
    assert window.pages[2, 1, ""].readings.rowCount() == len(i18n.READINGS)
    window.toggle()
    assert not window.threads and window.stack.currentWidget() is window.empty


def test_the_demonstration_does_not_replace_the_saved_port(window):
    window.saved.setValue("port", "/dev/ttyUSB7")
    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.toggle()
    window.toggle()
    assert window.saved.value("port") == "/dev/ttyUSB7"


URLS = [f"tcp://192.168.1.{n}:4196" for n in (200, 201, 202)]
CHANNELS = [Channel(u, m) for u, m in zip(URLS, (Mode.LISTEN, Mode.ASK, Mode.ASK), strict=True)]


def test_network_converter_is_remembered(app, window):
    window.use_network(CHANNELS[:1])
    assert window.port.currentData() == NETWORK and "192.168.1.200:4196" in window.port.currentText()
    assert not window.mode.isVisible()
    window.use_network(CHANNELS)
    assert "3" in window.port.currentText()
    assert MainWindow(window.saved).network() == CHANNELS
    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.port_chosen(window.port.currentIndex())
    window.list_ports()
    assert window.port.currentData() == DEMO


def change_from_the_page(page, key):
    table = next((t for t in (page.settings, page.naming, page.offsets) if key in t.keys), None)
    if table:  # the board has only 16 cells
        table.activated.emit(table.model().index(table.keys.index(key), 0))


def test_changing_a_setting_in_the_demonstration(app, window, monkeypatch):
    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.toggle()
    key = (2, 1, "")
    pump(app, lambda: key in window.pages and window.batteries[1, 2].changeable
         and window.batteries[1, 2].info and window.batteries[1, 2].settings)
    window.tabs.setCurrentWidget(window.pages[key])
    window.refresh()
    page, asked = window.pages[key], []

    def choose(value, dialog):
        asked.append(dialog.key)
        dialog.input.setValue(value)
        return dialog.ok.isEnabled()

    monkeypatch.setattr(ChangeDialog, "exec", lambda dialog: choose(3.55, dialog))
    monkeypatch.setattr(pages, "confirmed", lambda *a: False)
    change_from_the_page(page, "cell_ovp")
    assert asked == ["cell_ovp"] and page.outcome.isHidden()  # not confirmed
    monkeypatch.setattr(pages, "confirmed", lambda *a: True)
    change_from_the_page(page, "cell_ovp")
    assert page._waiting
    change_from_the_page(page, "cell_ovp")  # one at a time
    assert len(asked) == 2
    pump(app, lambda: not page._waiting)
    assert outcome_text(Change(2, "cell_ovp", 3.6, 3.55), Outcome.DONE)[1] in page.outcome.text()
    pump(app, lambda: window.batteries[1, 2].settings["cell_ovp"] == 3.55)
    assert all(button.isEnabled() for button in page.commands.values())
    monkeypatch.setattr("jkbms_native.ui.change._confirm", lambda *a: False)
    page.commands["power_off"].click()
    assert not page._waiting  # not confirmed
    monkeypatch.setattr("jkbms_native.ui.change._confirm", lambda *a: True)
    page.commands["restart"].click()
    assert page._waiting and not page.commands["restart"].isEnabled()
    pump(app, lambda: not page._waiting)
    page.read_log.click()
    pump(app, lambda: page.records.rowCount() == 14 and page.events.rowCount() == 50 and not page._waiting)
    window.grab()
    window.toggle()
    assert page.outcome.isHidden() and not page._waiting


def test_nothing_can_be_changed_from_a_bus(window, monkeypatch):
    monkeypatch.setattr(ChangeDialog, "exec", lambda dialog: pytest.fail("offered a change"))
    for asked in (False, True):
        battery = demo_battery(1)
        battery.asked = asked
        window.on_battery(battery)
        window.tabs.setCurrentIndex(1)
        window.refresh()
        page = window.pages[1, 0, ""]
        for key in EDITABLE:
            change_from_the_page(page, key)
        for button in (*page.commands.values(), page.read_log, page.update_button):
            assert not button.isEnabled()
        names = [page.settings.item(i, 0).text() for i in range(page.settings.rowCount())]
        assert not any("✎" in name for name in names) and page.changing.text()


def test_locked_buttons_say_why(window):
    said = set()
    for locked in (*Locked, None):
        battery = demo_battery(1)
        battery.locked, battery.unlocks_at = locked, time.monotonic() + 12.5
        window.on_battery(battery)
        window.tabs.setCurrentIndex(1)
        window.refresh()
        page = window.pages[1, 0, ""]
        assert page.read_log.isEnabled() == page.update_button.isEnabled() == (locked is None)
        for label in page.locked:
            assert label.isHidden() == (locked is None)
            assert not label.text() or label.text() == page.changing.text()
        said.add(page.changing.text())
        assert ("13" in page.changing.text()) == (locked is Locked.SOON)
    assert len(said) == len(Locked) + 1


def test_the_change_window_refuses_what_is_unsafe(app):
    battery = demo_battery(1)
    dialog = ChangeDialog(battery, "x", "cell_ovp")
    assert not dialog.ok.isEnabled()  # still the same value
    dialog.input.setValue(3.3)  # below its own recovery
    assert not dialog.ok.isEnabled() and not dialog.note.isHidden()
    dialog.input.setValue(3.62)
    assert dialog.ok.isEnabled() and dialog.note.isHidden()
    assert dialog.change() == Change(1, "cell_ovp", 3.6, 3.62)
    dialog = ChangeDialog(battery, "x", "discharge_enabled")
    assert dialog.change() == Change(1, "discharge_enabled", 1, 0)
    assert dialog.ok.isEnabled() and not dialog.note.isHidden()  # allowed, with a warning
    assert ChangeDialog(battery, "x", "switch_4").change() == Change(1, "switch_4", 1, 0)
    battery.info["model"] = "JK_PB2A16S20P"
    dialog = ChangeDialog(battery, "x", "charge_ocp")
    dialog.input.setValue(250)  # more than the 200 A of the model
    assert dialog.ok.isEnabled() and not dialog.note.isHidden()


def test_every_setting_that_can_be_changed_can_be_shown(app):
    battery = demo_battery(1)
    for key in EDITABLE:
        dialog = ChangeDialog(battery, "x", key)
        assert dialog.old is not None and (dialog.value() == dialog.old) == (dialog.input.metaObject()
            .className() != "QComboBox" or EDITABLE[key] is not SWITCH) or key in SECRET
        for outcome in Outcome:
            assert outcome_text(Change(1, key, dialog.old, dialog.value()), outcome)[1]


def test_passwords_do_not_stay_on_screen(app):
    text = outcome_text(Change(1, "settings_password", "123456", "topsecret"), Outcome.DONE)[1]
    assert "123456" not in text and "topsecret" not in text
    dialog = ChangeDialog(demo_battery(1), "x", "settings_password")
    assert dialog.input.text() == "" and not dialog.ok.isEnabled()


def test_a_board_that_starts_has_measured_nothing():
    blank = Record(1000, 1, 0, 0, 0, 0.0, 0.0, 0.0, 0.0, 214.6, 280.0, 0, 0, 0, 0.0)
    row = pages.record_row(blank)
    assert row[2:4] == ("–", "–") and "214" in row[4] and row[5:] == ("–",) * 4
    row = pages.record_row(dataclasses.replace(blank, voltage=53.1, highest=3.34, highest_cell=4, mos=20, states=3))
    assert "–" not in row and "(5)" in row[6]


def test_every_command_has_its_words(app, monkeypatch):
    battery, said = demo_battery(1), []
    monkeypatch.setattr("jkbms_native.ui.change._confirm", lambda *a: said.append(a) or True)
    monkeypatch.setattr("PyQt6.QtWidgets.QInputDialog.getDouble", lambda *a: (53.4, True))
    assert set(i18n.COMMANDS) | {"read_records", "read_events", "update"} == set(P.COMMANDS)
    for name in i18n.COMMANDS:
        command = ask_command(battery, "x", name)
        assert command == Command(1, name, 53_400 if "calibrate" in name else 1)
        assert all(outcome_text(command, outcome)[1] for outcome in Outcome)
    assert len(said) == len(i18n.COMMANDS)
    assert set(i18n.EVENTS) == set(range(1, 74)) and "3" in i18n.event(102) and "250" in i18n.event(250)


def test_firmware_window(app, tmp_path, monkeypatch):
    battery = demo_battery(1)
    dialog = FirmwareDialog(battery, "x", True)
    dialog.ready.setChecked(True)
    (tmp_path / "a.jkbms").write_bytes(b"no")
    dialog.open(tmp_path / "a.jkbms")
    assert not dialog.go.isEnabled() and dialog.firmware is None
    for model, version, go, waivable in (("DEMO-16S200A", "0.1", True, False), ("OTHER", "0.1", False, False),
                                         ("DEMO-16S200A", "0.0", False, True)):
        monkeypatch.setattr("jkbms_native.ui.firmware.load",
                            lambda data, m=model, v=version: Firmware(bytes(200), m, v, "today", None))
        dialog.open(tmp_path / "a.jkbms")
        assert dialog.go.isEnabled() == go and dialog.force.isHidden() != waivable
    dialog.force.setChecked(True)
    assert dialog.go.isEnabled() and dialog.flash().force
    dialog.ready.setChecked(False)
    assert not dialog.go.isEnabled()
    for outcome in Outcome:
        assert outcome_text(dialog.flash(), outcome)[1]


@pytest.mark.parametrize("now, new, lost", [("15.39", "15.41", True), ("15.41", "15.39", True),
                                            ("15.41", "15.42", False), ("19.10", "19.11", False)])
def test_the_firmware_window_says_when_the_settings_will_be_lost(app, tmp_path, monkeypatch, now, new, lost):
    battery = demo_battery(1)
    battery.info["firmware"] = now
    battery.settings |= {"heat_start": 60, "heat_stop": 50} if now == "15.39" else {}
    file = Firmware(bytes(200), battery.info["model"], new, "today", None)
    monkeypatch.setattr("jkbms_native.ui.firmware.load", lambda data: file)
    dialog = FirmwareDialog(battery, "x", False)
    assert dialog.lost.isHidden()
    (tmp_path / "a.jkbms").write_bytes(b"x")
    dialog.open(tmp_path / "a.jkbms")
    assert dialog.lost.isHidden() != lost
    dialog.open(tmp_path / "missing")
    assert dialog.lost.isHidden()


def test_the_window_stays_until_the_update_is_over(app, window):
    window.updating = ProgressDialog(window)
    window.updating.show()
    window.on_progress(3, 40)
    window.updating.reject()
    window.close()
    assert window.isVisible() and window.updating.isVisible() and window.updating.bar.value() == 3
    flash = Flash(1, Firmware(bytes(200), "m", "0.1", "", None))
    dialog = window.updating
    window.on_change(0, flash, Outcome.DONE)
    assert window.updating is None and dialog.close_.isEnabled()
    dialog.reject()
    assert not dialog.isVisible()


def test_unreadable_channels_are_forgotten():
    assert from_text(to_text(CHANNELS)) == CHANNELS
    for bad in ("", "tcp://a:1", "{}", "[1]", '[["tcp://a:1", "no"]]', '[["/dev/x", "ask"]]', "[[3, \"ask\"]]"):
        assert from_text(bad) == []


def test_leaving_the_address_window_keeps_the_choice(window, monkeypatch):
    before = window.port.currentIndex()
    monkeypatch.setattr(NetworkDialog, "exec", lambda self: 0)
    window.port.setCurrentIndex(window.port.findData(EDIT_NETWORK))
    window.port_chosen(window.port.currentIndex())
    assert window.port.currentIndex() == before and not window.saved.value("network")


@pytest.mark.parametrize("typed, url", [
    ("192.168.1.200", "tcp://192.168.1.200:4196"), (" barn.local ", "tcp://barn.local:4196"),
    ("fe80::1", "tcp://[fe80::1]:4196"), ("", ""), ("a b", ""), ("a/b", ""), ("[x", ""),
])
def test_addresses_as_typed(typed, url):
    assert as_url(typed, 4196) == url


def test_channels_window(app):
    dialog = NetworkDialog([])
    assert len(dialog.rows) == 1 and not dialog.ok.isEnabled()
    dialog.rows[0].host.setText("192.168.1.200")
    assert dialog.ok.isEnabled()
    dialog.add_row()  # starts as a copy of the first
    assert not dialog.ok.isEnabled() and not dialog.problem.isHidden()
    dialog.rows[1].host.setText("192.168.1.201")
    assert dialog.ok.isEnabled() and dialog.problem.isHidden()
    dialog.remove_row(dialog.rows[0])
    assert dialog.channels() == [Channel(URLS[1], Mode.AUTO)]
    assert NetworkDialog(CHANNELS).channels() == CHANNELS


def test_a_bus_and_two_boards_on_ports_of_their_own(app, window):
    packs = [DemoPack(0, 304.0, 237.7, 2.7, seed=4), DemoPack(1, 310.0, 242.5, 1.1, seed=11)]
    with (Converter(DemoBus(packs, every=0.3)) as bus, Converter(DemoLink(packs[:1])) as first,
          Converter(DemoLink(packs[1:])) as second):
        window.use_network([Channel(bus.url, Mode.LISTEN), Channel(first.url, Mode.ASK),
                            Channel(second.url, Mode.ASK)])
        window.toggle()
        pump(app, lambda: len(window.batteries) == 4
             and all(b.settings and b.info for k, b in window.batteries.items() if k[0]))
        window.refresh()
        assert list(window.pages) == [(0, 1, ""), (1, 2, "")]
        assert window.tabs.count() == 3 and window.overview.total.isVisible()
        assert bus.received == b"" and first.received and second.received
        assert "2" in window.message.text() and window.message.toolTip().count("\n") == 2
        window.toggle()


def test_two_batteries_of_the_same_address_are_told_apart(window):
    window.threads = [MonitorThread(i, c) for i, c in enumerate(CHANNELS[1:])]
    for source in (0, 1):
        battery = demo_battery(0)
        battery.source, battery.info["serial"] = source, f"S{source}"
        window.on_battery(battery)
    window.tabs.setCurrentIndex(2)
    assert [window.tabs.tabText(i).split(" · ")[1] for i in (1, 2)] == [c.name for c in CHANNELS[1:]]
    window.threads = []


def test_tabs_survive_a_battery_that_appears(window):
    window.on_battery(demo_battery(2))
    window.tabs.setCurrentIndex(1)
    window.on_battery(demo_battery(1))
    assert window.tabs.count() == 3 and window.tabs.currentIndex() == 2


def test_no_total_when_one_battery_is_out_of_date(window):
    window.on_battery(demo_battery(1))
    window.on_battery(demo_battery(2, age=100))
    assert not window.overview.total.isVisible() and window.overview.no_total.isVisible()
    window.on_battery(demo_battery(2))
    assert window.overview.total.isVisible() and not window.overview.no_total.isVisible()


def test_odd_batteries_do_not_break_the_pages(window):
    window.on_battery(demo_battery(0, cells_present=0, sensors=0, alarms=0xFFFFFFFF, warnings=0xFFFF))
    window.tabs.setCurrentIndex(1)
    window.refresh()
    bare = Battery(3)
    bare.update(P.RUNTIME, {"voltage": 51.0})
    window.on_battery(bare)
    window.tabs.setCurrentIndex(2)
    window.refresh()
    window.grab()


@pytest.mark.parametrize("state", list(State))
def test_every_state_has_a_message(window, state):
    detail = "[Errno 13] Permission denied" if state is State.LOST else ""
    for channel in (Channel(f"{DEMO} 0", Mode.ASK), Channel("/dev/ttyUSB0", Mode.AUTO), CHANNELS[0]):
        text = window.state_text(channel, state, detail)
        assert text and (state is not State.LOST or is_demo(channel) or channel.name in text)
    window.threads = [MonitorThread(i, c) for i, c in enumerate(CHANNELS)]
    for number in range(3):
        window.on_state(number, state, detail)
    assert window.message.text() and window.message.toolTip().count("\n") == 2
    window.threads = []


# -- the preferences ------------------------------------------------------------


@pytest.fixture
def as_before(app):
    yield
    i18n.use("system")
    app.setPalette(QPalette())


def test_preferences_are_kept_and_nonsense_is_not(app, tmp_path):
    saved = QSettings(str(tmp_path / "p.ini"), QSettings.Format.IniFormat)
    assert Preferences.load(saved) == Preferences()
    wanted = Preferences("dark", "fr", 10)
    wanted.save(saved)
    saved.sync()
    again = QSettings(str(tmp_path / "p.ini"), QSettings.Format.IniFormat)
    assert Preferences.load(again) == wanted == PreferencesDialog(wanted).preferences()
    for name, value in (("theme", "pink"), ("language", "xx"), ("poll_every", "often")):
        again.setValue(name, value)
    assert Preferences.load(again) == Preferences()
    again.setValue("poll_every", 0)
    assert Preferences.load(again).poll_every == 1


def test_preferences_are_taken_up_without_disconnecting(app, window, as_before):
    def background():
        app.processEvents()  # the windows hear of new colours a little later
        return window.palette().color(QPalette.ColorRole.Window).lightness()

    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.connect_()
    pump(app, lambda: len(window.pages) == 2)
    window.tabs.setCurrentIndex(2)
    threads, desktop = list(window.threads), background()
    for language, word, theme in (("fr", "Déconnecter", "dark"), ("en", "Disconnect", "light")):
        window.use_preferences(Preferences(theme, language, 7))
        assert window.button.text() == word and window.threads == threads
        assert window.port.currentData() == DEMO and not window.port.isEnabled()
        assert window.tabs.currentIndex() == 2 and len(window.pages) == 2
        assert window.stack.currentWidget() is window.tabs and window.message.text()
        assert (background() < 128) == (theme == "dark")
        assert all(thread.monitor.poll_every == 7 for thread in threads)
    window.use_preferences(Preferences(language="en"))
    assert background() == desktop
    before = max(b.updated for b in window.batteries.values())
    pump(app, lambda: any(b.updated > before for b in window.batteries.values()))
    window.toggle()
    assert window.button.text() == "Connect" and window.port.isEnabled()


def test_the_window_opens_with_the_saved_preferences(app, tmp_path, as_before):
    saved = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    Preferences("dark", "fr", 30).save(saved)
    window = MainWindow(saved)
    texts = [button.text() for button in window.findChildren(QPushButton)]
    app.processEvents()
    assert __version__ in window.windowTitle()
    assert __version__ in PreferencesDialog(window.preferences).about.text()
    assert "Préférences…" in texts and window.palette().color(QPalette.ColorRole.Window).lightness() < 128
    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.connect_()
    assert all(thread.monitor.poll_every == 30 for thread in window.threads)
    window.close()
