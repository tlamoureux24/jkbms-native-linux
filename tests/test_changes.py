"""Changing a setting: what is sent, what is not, and what is said about it."""

import datetime
import threading
import time

import pytest

from jkbms_native import changes as C
from jkbms_native import i18n
from jkbms_native import protocol as P
from jkbms_native.changes import Change, Outcome
from jkbms_native.demo import DemoBus, DemoLink, DemoPack, demo_packs, encode, native_message
from jkbms_native.model import Locked
from jkbms_native.monitor import Mode, Monitor

SCREEN = Change(1, "switch_4", 1, 0)


def alone(address=1):
    return DemoLink([DemoPack(address, 280.0, 214.6, 31.0, seed=4)])


def writes(link):
    return [message for message in link.sent if message[1] != 0x03]


def ask(link, *changes, mode=Mode.ASK, quiet=0.0, ready=None, limit=8.0, open_=None, **more):
    """Run a monitor, ask for the changes once ready, and return the outcomes."""
    batteries, outcomes = {}, []
    monitor = Monitor(
        open_ or (lambda: link), mode, lambda b: batteries.__setitem__(b.address, b), lambda s, d: None,
        quiet_before_asking=quiet, poll_every=0.05, reply_timeout=0.05,
        on_change=lambda change, outcome: outcomes.append(outcome), **more,
    )
    thread = threading.Thread(target=monitor.run)
    thread.start()
    ready = ready or (lambda: any(b.changeable and b.settings for b in batteries.values()))
    end = time.monotonic() + limit
    while time.monotonic() < end and not ready():
        time.sleep(0.01)
    for change in changes:
        monitor.request(change)
    while time.monotonic() < end and len(outcomes) < len(changes):
        time.sleep(0.01)
    time.sleep(0.15)
    monitor.stop()
    thread.join(5)
    assert not thread.is_alive()
    return outcomes, batteries


def test_a_change_is_sent_once_and_read_back():
    link = alone()
    outcomes, batteries = ask(link, Change(1, "cell_ovp", 3.6, 3.55), SCREEN)
    assert outcomes == [Outcome.DONE] * 2 and len(writes(link)) == 2
    assert batteries[1].settings["cell_ovp"] == 3.55
    # the other switches of the same register have not moved
    assert batteries[1].settings["switches"] == 0b10_0101_0000 & ~(1 << 4)
    assert writes(link)[0][:11] == bytes.fromhex("01 10 100c 0002 04 00000dde")


def test_address_zero_and_a_setting_that_shares_its_register():
    link = alone(0)
    outcomes, batteries = ask(link, Change(0, "rcv_time", 1.0, 2.5),
                              ready=lambda: link.sent and len(link.sent) > 40)
    assert outcomes == [Outcome.DONE]
    assert (batteries[0].info["rcv_time"], batteries[0].info["rfv_time"]) == (2.5, 6.0)


@pytest.mark.parametrize("key", C.EDITABLE)
def test_every_listed_setting_can_be_written_at_both_limits(key):
    limits, pack = C.EDITABLE[key], demo_packs()[0]
    table, start, end = C.span(key)
    ends = {C.Text: ("1" * 6, "1" * getattr(limits, "longest", 0)), C.Choice: (0, 12)}
    for value in ends.get(type(limits)) or (limits.low, limits.high):
        assert C.problem({}, key, value) is None
        raw = encode(table, pack.tables()[table], ">")[start:end]
        data = C.patched(key, raw, value)
        assert C.read(key, data) == value and len(data) == end - start
        request = C.request(1, key, data)
        error = pack.write(table, start, request[7:-2])
        fixed = ("device_address", "precharge_time", "current_range", "uart2_protocol")
        assert error == (P.UNSUPPORTED if key in fixed else 0)


def test_everything_jk_shows_as_a_setting_can_be_changed():
    shown = {row[0] for row in i18n.SETTINGS + i18n.NAMING + i18n.OFFSETS}
    assert shown == set(C.EDITABLE)


def test_a_write_is_one_entry_of_the_board_at_its_exact_length():
    for table, start, size in ((P.SETTINGS, 0x01, 4), (P.SETTINGS, 0x00, 8), (P.SETTINGS, 0x00, 0),
                               (P.SETTINGS, 0x6A, 4), (P.INFO, 0x38, 16), (P.INFO, 0x50, 12),
                               (P.RUNTIME, 0x00, 4), (4, 0x26, 2)):
        with pytest.raises(ValueError):
            P.write_request(1, table, start, bytes(size))


def test_texts_protocols_and_half_registers():
    link = alone()
    wanted = [Change(1, "bluetooth_name", "DEMO 1", "Garage 310Ah"), Change(1, "settings_password", "123456", "abc"),
              Change(1, "can_protocol", 4, 0), Change(1, "emergency_minutes", None, 10),
              Change(1, "wire_offset_16", 0.1, 0.25), Change(1, "heat_stop", 10, 12), Change(1, "switch_15", 0, 1)]
    outcomes, batteries = ask(link, *wanted, limit=15)
    b = batteries[1]
    assert outcomes == [Outcome.DONE] * 3 + [Outcome.ACCEPTED] + [Outcome.DONE] * 3
    assert (b.info["bluetooth_name"], b.info["settings_password"]) == ("Garage 310Ah", "abc")
    assert (b.info["uart1_protocol"], b.info["can_protocol"]) == (1, 0)
    assert b.info["can_library"] == 1 and link.packs[1].tables()[P.INFO]["emergency_minutes"] == 10
    assert "emergency_minutes" not in b.info  # what a reply holds there is a leftover
    assert b.settings["wire_offsets"][14:17] == [0.1, 0.25, 0.0]
    assert (b.settings["heat_start"], b.settings["heat_stop"]) == (0, 12)
    assert writes(link)[0] == P.write_request(1, P.INFO, 0x28, b"Garage 310Ah")


@pytest.mark.parametrize("key, bad", [
    ("bluetooth_name", ""), ("bluetooth_name", "treize lettre"), ("user_data", "été"), ("user_data", "a\nb"),
    ("made_on", "26010"), ("made_on", "26-1-5"), ("can_protocol", 200),
])
def test_texts_that_cannot_be_sent(key, bad):
    assert C.problem({}, key, bad)[0] == "range"


def test_a_value_that_cannot_be_read_back():
    change = Change(1, "emergency_minutes", None, 10)
    assert ask(Odd(refusal), change)[0] == [Outcome.REFUSED]
    link = Odd(lost_request)
    assert ask(link, change)[0] == [Outcome.UNKNOWN] and len(writes(link)) == 1


def test_the_board_says_what_it_does_not_have():
    link = alone()
    assert ask(link, Change(1, "device_address", 1, 2))[0] == [Outcome.UNSUPPORTED]
    assert len(writes(link)) == 1


# -- commands and log ---------------------------------------------------------


def test_commands():
    link = alone()
    wanted = [C.Command(1, "calibrate_voltage", 53_412), C.Command(1, "emergency"), C.Command(1, "set_clock"),
              C.Command(1, "calibrate_current", 0)]
    outcomes, batteries = ask(link, *wanted)
    assert outcomes == [Outcome.DONE] * 3 + [Outcome.REFUSED]
    seconds = (datetime.datetime.now() - datetime.datetime(2020, 1, 1)).total_seconds()
    done = link.packs[1].commands
    assert done[:2] == [("calibrate_voltage", 53_412), ("emergency", 1)] and abs(done[2][1] - seconds) < 5
    assert abs(batteries[1].runtime["clock"] - seconds) < 5
    assert [w[:11].hex(" ") for w in writes(link)[:2]] == ["01 10 16 00 00 02 04 00 00 d0 a4",
                                                         writes(link)[1][:11].hex(" ")]
    assert writes(link)[1][:9] == bytes.fromhex("01 10 1610 0001 02 0001")


@pytest.mark.parametrize("name", P.COMMANDS)
def test_no_command_on_a_bus(name):
    link = DemoBus(every=0.1)
    heard = time.monotonic() + 0.5
    outcomes, _ = ask(link, C.Command(1, name), C.ReadLog(1), mode=Mode.LISTEN,
                      ready=lambda: time.monotonic() > heard)
    assert outcomes == [Outcome.NOT_SENT] * 2 and link.sent == []


def test_a_board_that_restarts_without_answering_is_expected():
    link = Odd(lost_request)
    assert ask(link, C.Command(1, "restart"))[0] == [Outcome.SENT]
    link = Odd(lost_request)
    assert ask(link, C.Command(1, "emergency"))[0] == [Outcome.UNKNOWN]
    assert len(writes(link)) == 1


def test_the_log_of_a_board():
    logs = []
    link = alone()
    assert ask(link, C.ReadLog(1), on_log=lambda address, log: logs.append(log))[0] == [Outcome.DONE]
    records, events = logs[0].records, logs[0].events
    assert [r.code for r in records] == list(range(30, 16, -1))  # two frames, the newest first
    newest = records[0]
    assert (newest.voltage, newest.current, newest.remaining, newest.highest) == (54.42, -15.3, 214.6, 3.412)
    assert (newest.hottest, newest.coldest, newest.mos, newest.highest_cell) == (24, 19, 27, 4)
    assert len(events) == 50 and events[0].code == 53 and events[-1].code == 4
    assert events[0].uptime > events[1].uptime
    link = Odd(refusal)
    assert ask(link, C.ReadLog(1))[0] == [Outcome.REFUSED]


# -- when nothing may be sent ------------------------------------------------


@pytest.mark.parametrize("mode", [Mode.LISTEN, Mode.AUTO])
def test_never_on_a_bus(mode):
    link = DemoBus(every=0.1)
    heard = time.monotonic() + 0.8
    outcomes, batteries = ask(link, SCREEN, mode=mode, quiet=0.3, ready=lambda: time.monotonic() > heard)
    assert outcomes == [Outcome.NOT_SENT] and link.sent == []
    assert batteries and not any(b.changeable for b in batteries.values())


def test_never_on_a_connection_nobody_vouched_for():
    link = alone()
    outcomes, batteries = ask(link, SCREEN, mode=Mode.AUTO, quiet=0.1, ready=lambda: len(link.sent) > 40)
    assert outcomes == [Outcome.NOT_SENT] and not writes(link)
    assert batteries[1].locked is Locked.BUS


def test_never_when_two_boards_answer():
    link = DemoLink()
    outcomes, batteries = ask(link, SCREEN, ready=lambda: len(link.sent) > 60)
    assert outcomes == [Outcome.NOT_SENT] and not writes(link)
    assert [b.locked for b in batteries.values()] == [Locked.SEVERAL] * 2


def test_never_before_a_master_would_have_spoken():
    link = alone()
    outcomes, batteries = ask(link, SCREEN, quiet=60, ready=lambda: len(link.sent) > 40)
    assert outcomes == [Outcome.NOT_SENT] and not writes(link)
    assert batteries[1].locked is Locked.SOON and 50 < batteries[1].unlocks_at - time.monotonic() < 60


def test_never_once_a_master_was_heard_even_on_a_wrongly_described_channel():
    class Mislabelled(DemoLink):
        spoke = False

        def read_available(self):
            if not self._out and len(self.sent) > 40 and not self.spoke:
                self.spoke = True
                return native_message(3, P.RUNTIME, demo_packs()[0].tables()[P.RUNTIME])
            return super().read_available()

    link = Mislabelled([demo_packs()[0]])
    outcomes, _ = ask(link, SCREEN, ready=lambda: link.spoke)
    assert outcomes == [Outcome.NOT_SENT] and not writes(link)


def test_a_master_that_speaks_right_before_the_write_stops_it():
    class Late(DemoLink):
        reads = 0  # of the switches alone, which comes last before the write

        def write(self, data):
            super().write(data)
            if data[2:6] == bytes.fromhex("1114 0001"):
                frame = native_message(3, P.RUNTIME, demo_packs()[0].tables()[P.RUNTIME])
                self.late = time.monotonic() + 0.02, frame

        late = None

        def read_available(self):
            if self.late and not self._out and time.monotonic() > self.late[0]:
                (_, frame), self.late = self.late, None
                return frame
            return super().read_available()

    link = Late([demo_packs()[0]])
    outcomes, _ = ask(link, SCREEN)
    assert outcomes == [Outcome.NOT_SENT] and not writes(link)


def test_not_when_the_value_is_no_longer_the_one_shown():
    link = alone()
    assert ask(link, Change(1, "cell_ovp", 3.65, 3.55))[0] == [Outcome.MOVED] and not writes(link)


def test_not_when_the_board_would_be_left_inconsistent():
    link = alone()
    wrong = [Change(1, "cell_ovp", 3.6, 3.4), Change(1, "cell_uvp", 2.8, 2.95),
             Change(1, "charge_ocp", 150, 700), Change(1, "charge_utp", 2, 9)]
    assert ask(link, *wrong)[0] == [Outcome.INVALID] * 4 and not writes(link)


def test_an_old_request_never_surfaces_after_a_lost_connection(monkeypatch):
    monkeypatch.setattr("jkbms_native.monitor.REOPEN_AFTER", 0.1)
    link, outcomes, tries = alone(), [], []

    def open_():
        tries.append(1)
        if len(tries) < 3:
            raise OSError("unplugged")
        return link

    monitor = Monitor(open_, Mode.ASK, lambda b: None, lambda s, d: None, quiet_before_asking=0.0,
                      poll_every=0.05, reply_timeout=0.05, on_change=lambda c, o: outcomes.append(o))
    monitor.request(SCREEN)
    thread = threading.Thread(target=monitor.run)
    thread.start()
    time.sleep(1.5)
    monitor.stop()
    thread.join(5)
    assert outcomes == [Outcome.NOT_SENT] and link.sent and not writes(link)


# -- when the board or the wire misbehaves --------------------------------------


class Odd(DemoLink):
    """A board that does something else with a write."""

    def __init__(self, on_write):
        super().__init__([DemoPack(1, 280.0, 214.6, 31.0, seed=4)])
        self.on_write = on_write

    def write(self, data):
        if data[1] == 0x10:
            self.on_write(self, data)
        else:
            super().write(data)


def lost_request(link, data):
    link.sent.append(data)


def lost_answer(link, data):
    DemoLink.write(link, data)
    link._out.clear()


def refusal(link, data):
    link.sent.append(data)
    link._out += b"\x01\x90\x03" + P.crc16(b"\x01\x90\x03")


def lying_answer(link, data):
    link.sent.append(data)
    link._out += data[:6] + P.crc16(data[:6])


def other_value(link, data):
    body = data[:-3] + bytes([data[-3] ^ 1])
    DemoLink.write(link, body + P.crc16(body))


def silence(link, data):
    link.sent.append(data)
    link.packs.clear()


def unplugged(link, data):
    link.sent.append(data)
    raise OSError("unplugged")


@pytest.mark.parametrize("fault, outcome", [
    (lost_request, Outcome.UNCHANGED), (lost_answer, Outcome.DONE), (refusal, Outcome.REFUSED),
    (lying_answer, Outcome.UNCHANGED), (other_value, Outcome.DIFFERENT), (silence, Outcome.UNKNOWN),
    (unplugged, Outcome.UNKNOWN),
])
def test_what_is_read_back_decides_and_nothing_is_sent_twice(fault, outcome):
    link = Odd(fault)
    assert ask(link, Change(1, "cell_ovp", 3.6, 3.55))[0] == [outcome]
    assert len(writes(link)) == 1


def test_answers_to_a_write():
    request = P.write_request(1, P.SETTINGS, 0x0C, bytes(4))
    P.check_write_reply(request, request[:6] + P.crc16(request[:6]))
    refused = b"\x01\x90\x02" + P.crc16(b"\x01\x90\x02")
    with pytest.raises(P.ProtocolError) as caught:
        P.check_write_reply(request, refused)
    assert caught.value.refused
    for bad in (b"", refused[:-1], request[:8], b"\x02" + refused[1:]):
        with pytest.raises(P.ProtocolError) as caught:
            P.check_write_reply(request, bad)
        assert not caught.value.refused


# -- the heating temperatures, whose order depends on the firmware ------------


@pytest.mark.parametrize("version, start, stop, fits", [
    ("15.39", 60, 50, True), ("15.39", 0, 10, False), ("15.39", 50, 50, False),
    ("15.41", 60, 50, False), ("15.41", 0, 10, True), ("15.41", 50, 50, False),
    ("19.10", 60, 50, True), ("19.10", 0, 10, True), (None, 60, 50, True), (None, 0, 10, True),
])
def test_heating_temperatures_in_the_order_of_the_firmware(version, start, stop, fits):
    values = {"heat_start": start, "heat_stop": stop, "firmware": version}
    assert (C.problem(values, "heat_start", start) is None) == fits
    assert (C.problem(values, "heat_stop", stop) is None) == fits


@pytest.mark.parametrize("now, start, stop, new, lost", [
    ("15.39", 60, 50, "15.41", True), ("15.41", 0, 10, "15.39", True), ("15.39", 60, 50, "15.38", False),
    ("15.41", 0, 10, "15.42", False), ("15.41", 60, 50, "15.42", True), ("15.39", None, None, "15.41", True),
    ("15.41", None, None, "15.42", False), ("19.10", 60, 50, "19.11", False), (None, None, None, "15.41", False),
])
def test_an_update_that_costs_the_settings_is_foreseen(now, start, stop, new, lost):
    assert C.loses_settings({"firmware": now, "heat_start": start, "heat_stop": stop}, new) == lost


def test_a_board_never_gets_heating_temperatures_that_would_erase_its_settings():
    pack = DemoPack(1, 280.0, 214.6, 31.0, seed=4)
    pack.changed[P.INFO]["firmware"] = "15.41"  # it holds 0 and 10
    link = DemoLink([pack])
    outcomes, batteries = ask(link, Change(1, "heat_start", 0, 60), Change(1, "heat_stop", 10, 50))
    assert outcomes == [Outcome.INVALID, Outcome.DONE] and len(writes(link)) == 1
    assert (batteries[1].settings["heat_start"], batteries[1].settings["heat_stop"]) == (0, 50)


# -- how often it asks ---------------------------------------------------------


def test_a_slow_pace_delays_neither_the_unlocking_nor_a_new_pace():
    link, seen, reads = alone(), {}, []

    def read(battery):
        seen[battery.address] = battery
        reads.append(battery.updated)

    monitor = Monitor(lambda: link, Mode.ASK, read, lambda s, d: None, quiet_before_asking=1.5,
                      poll_every=60, reply_timeout=0.05)
    thread = threading.Thread(target=monitor.run)
    thread.start()

    def wait(until, limit):
        end = time.monotonic() + limit
        while time.monotonic() < end and not until():
            time.sleep(0.01)
        return until()

    try:
        assert wait(lambda: seen and seen[1].locked is Locked.SOON, 1.4)
        assert wait(lambda: seen[1].changeable, 3)
        assert seen[1].every == 60
        time.sleep(0.2)
        before = len(reads)
        time.sleep(0.3)
        assert len(reads) == before
        seen[1].updated -= 100
        assert seen[1].fresh  # one late answer is not a lost battery
        monitor.poll_every = 0.05
        assert wait(lambda: len(reads) > before + 5, 3)
    finally:
        monitor.stop()
        thread.join(5)
