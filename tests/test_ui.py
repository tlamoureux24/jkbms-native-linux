import re
import time
from pathlib import Path

import pytest
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from jkbms_native import i18n
from jkbms_native import protocol as P
from jkbms_native.demo import demo_packs
from jkbms_native.model import Battery
from jkbms_native.monitor import State
from jkbms_native.ui.window import DEMO, MainWindow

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
    battery = Battery(address)
    for table, values in demo_packs()[0].tables().items():
        battery.update(table, values)
    battery.runtime.update(changes)
    battery.updated -= age
    return battery


def test_every_text_has_a_french_version():
    used = set(i18n.ALARMS.values()) | set(i18n.WARNINGS.values())
    used |= {row[1] for row in i18n.SETTINGS}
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


def test_demonstration_from_connect_to_disconnect(app, window):
    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.toggle()
    pump(app, lambda: len(window.batteries) == 2 and all(b.settings for b in window.batteries.values()))
    assert window.stack.currentWidget() is window.tabs
    assert window.overview.total.isVisible()
    window.overview.cards[2].details.emit(2)
    window.refresh()
    assert window.tabs.currentWidget() is window.pages[2]
    assert window.pages[2].settings.rowCount() == len(i18n.SETTINGS)
    window.toggle()
    assert window.thread_ is None and window.stack.currentWidget() is window.empty


def test_the_demonstration_does_not_replace_the_saved_port(window):
    window.saved.setValue("port", "/dev/ttyUSB7")
    window.port.setCurrentIndex(window.port.findData(DEMO))
    window.toggle()
    window.toggle()
    assert window.saved.value("port") == "/dev/ttyUSB7"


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
    window.on_state(state, "[Errno 13] Permission denied" if state is State.LOST else "")
    assert window.message.text()
