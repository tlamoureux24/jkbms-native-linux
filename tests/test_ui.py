import re
import time
from pathlib import Path

import pytest
from converter import Converter
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from jkbms_native import i18n
from jkbms_native import protocol as P
from jkbms_native.demo import DemoBus, DemoLink, DemoPack, demo_packs
from jkbms_native.model import Battery
from jkbms_native.monitor import Mode, State
from jkbms_native.ui.network import Channel, NetworkDialog, as_url, from_text, to_text
from jkbms_native.ui.window import DEMO, EDIT_NETWORK, NETWORK, MainWindow, MonitorThread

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
    used |= {row[1] for row in i18n.SETTINGS + i18n.READINGS} | set(i18n.TRIGGERS)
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
        return [value.text() for _, value in page.identity._rows]

    assert "Garage" in shown() and "1234" not in shown() and "123456" not in shown()
    page.passwords.setChecked(True)
    assert "1234" in shown() and "123456" in shown()
    window.refresh()
    assert "123456" in shown()
    page.passwords.setChecked(False)
    assert "123456" not in shown()


def test_demonstration_from_connect_to_disconnect(app, window):
    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.toggle()
    pump(app, lambda: len(window.batteries) == 2 and all(b.settings for b in window.batteries.values()))
    assert window.stack.currentWidget() is window.tabs
    assert window.overview.total.isVisible()
    second = window.overview.cards[2, 0, ""]
    second.details.emit((2, 0, ""))
    window.refresh()
    assert window.tabs.currentWidget() is window.pages[2, 0, ""]
    assert window.pages[2, 0, ""].settings.rowCount() == len(i18n.SETTINGS)
    assert window.pages[2, 0, ""].readings.rowCount() == len(i18n.READINGS)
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
    for channel in (Channel(DEMO, Mode.ASK), Channel("/dev/ttyUSB0", Mode.AUTO), CHANNELS[0]):
        text = window.state_text(channel, state, detail)
        assert text and (state is not State.LOST or channel.port == DEMO or channel.name in text)
    window.threads = [MonitorThread(i, c) for i, c in enumerate(CHANNELS)]
    for number in range(3):
        window.on_state(number, state, detail)
    assert window.message.text() and window.message.toolTip().count("\n") == 2
    window.threads = []
