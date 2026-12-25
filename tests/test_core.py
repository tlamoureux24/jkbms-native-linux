import os
import pty
import select
import threading
import time
import tty

import pytest
from converter import Converter

from jkbms_native import protocol as P
from jkbms_native.demo import DemoBus, DemoLink, DemoPack, demo_packs, native_message
from jkbms_native.model import Battery, bank, distinct
from jkbms_native.monitor import Mode, Monitor, NetworkLink, SerialLink, State, network_address


def run_for(link, mode, until, quiet=0.3, limit=8.0):
    states, batteries = [], {}
    monitor = Monitor(
        lambda: link, mode, lambda b: batteries.__setitem__(b.address, b),
        lambda s, d: states.append(s), quiet_before_asking=quiet, poll_every=0.05, reply_timeout=0.05,
    )
    thread = threading.Thread(target=monitor.run)
    thread.start()
    end = time.monotonic() + limit
    while time.monotonic() < end and not until(states, batteries):
        time.sleep(0.02)
    monitor.stop()
    thread.join(5)
    assert not thread.is_alive()
    return states, batteries


def complete(_states, batteries):
    return len(batteries) == 2 and all(b.settings and b.info for b in batteries.values())


def test_asks_on_a_silent_bus_and_only_ever_reads():
    link = DemoLink()
    states, batteries = run_for(link, Mode.AUTO, complete)
    assert complete(states, batteries)
    assert states[:3] == [State.WAITING, State.SCANNING, State.ASKING]
    assert link.sent and {message[1] for message in link.sent} == {0x03}
    assert batteries[1].info["serial"] == "DEMO-0001"


def test_the_unreliable_end_of_the_identity_is_never_requested():
    link = DemoLink()
    _, batteries = run_for(link, Mode.ASK, complete)
    assert batteries[1].info["settings_password"] == "123456"
    for message in link.sent:
        start = int.from_bytes(message[2:4], "big") - 0x1400
        assert not 0 <= start < 0x200 or start + 2 * int.from_bytes(message[4:6], "big") <= 0x108


@pytest.mark.parametrize("mode", [Mode.AUTO, Mode.LISTEN])
def test_never_transmits_when_a_master_is_talking(mode):
    link = DemoBus(every=0.1)
    seen = time.monotonic() + 1.0
    states, batteries = run_for(link, mode, lambda s, b: time.monotonic() > seen)
    assert set(batteries) == {1, 2}
    assert states[-1] is State.LISTENING
    assert link.sent == []


def test_listen_only_stays_silent_on_a_silent_bus():
    link = DemoLink()
    seen = time.monotonic() + 1.0
    run_for(link, Mode.LISTEN, lambda s, b: time.monotonic() > seen, quiet=0.1)
    assert link.sent == []


def test_steps_back_when_a_master_appears_while_asking():
    class Joined(DemoLink):
        def read_available(self):
            if not self._out and len(self.sent) == 40:
                return native_message(3, P.RUNTIME, demo_packs()[0].tables()[P.RUNTIME])
            return super().read_available()

    states, _ = run_for(Joined(), Mode.AUTO, lambda s, b: State.LISTENING in s)
    assert states[-1] is State.LISTENING


def test_unknown_traffic_is_not_answered():
    class Noise(DemoLink):
        def read_available(self):
            return b"\x13\x37" * 200

    link = Noise()
    states, _ = run_for(link, Mode.AUTO, lambda s, b: State.UNKNOWN_TRAFFIC in s)
    assert State.UNKNOWN_TRAFFIC in states and link.sent == []


def test_port_failure_is_reported():
    def fail():
        raise OSError("unplugged")

    states = []
    monitor = Monitor(fail, Mode.AUTO, lambda b: None, lambda s, d: states.append((s, d)))
    thread = threading.Thread(target=monitor.run)
    thread.start()
    time.sleep(0.2)
    monitor.stop()
    thread.join(5)
    assert states == [(State.LOST, "unplugged")]


def test_listener_in_pieces_and_with_damage():
    values = demo_packs()[0].tables()[P.RUNTIME]
    good = native_message(5, P.RUNTIME, values)
    broken = bytearray(good)
    broken[50] ^= 0xFF
    orphan = good[: P.FRAME_LEN] + b"\0" * 8
    stream = b"\xaa\x55" + bytes(broken) + good + orphan + native_message(6, P.RUNTIME, values)
    for step in (1, 7, 308, 5000):
        listener = P.Listener()
        heard = [h for i in range(0, len(stream), step) for h in listener.feed(stream[i : i + step])]
        assert [h.address for h in heard] == [5, 6]
        assert heard[0].values["capacity"] == 280.0


def test_a_master_calling_an_empty_bus_is_noticed():
    body = bytes.fromhex("01101620000102 0000")
    listener = P.Listener()
    for byte in body + P.crc16(body):
        listener.feed(bytes([byte]))
    assert listener.master_seen


def test_every_field_is_asked_for():
    for table, fields in P.TABLES.items():
        for name, f in fields.items():
            assert any(a <= f.offset and f.offset + f.size <= b for a, b, _ in P.SPANS[table]), name
        for start, end, _ in P.SPANS[table]:
            assert start % 2 == end % 2 == 0 and end - start <= 240


def test_a_row_of_bits_reads_the_same_in_both_dialects():
    raw = bytes.fromhex("ff670000")
    for order in "<>":
        assert P.decode(P.INFO, raw, order, 0xB4) == {"uart1_offered": 0x67FF}


def battery(**runtime):
    b = Battery(1)
    b.update(P.RUNTIME, runtime)
    return b


def test_state_of_charge_has_decimals():
    b = battery(remaining=296.961, capacity=300.0, soc=99)
    assert b.soc == pytest.approx(98.987, abs=1e-3)
    assert b.to_charge == pytest.approx(3.039)


def test_discharge_is_negative():
    values = P.decode(P.RUNTIME, (-12345).to_bytes(4, "big", signed=True), ">", 0x98)
    assert values["current"] == -12.345
    assert battery(voltage=50.0, current=-2.0).power == -100.0


def test_a_fifth_probe_that_repeats_the_mos_is_not_one():
    probes = {"temp_mos": 11.7, "temp_1": 13.4, "temp_2": 12.8, "temp_3": 12.5, "temp_4": 11.7}
    four = battery(sensors=0xFF, temp_5=11.7, **probes)
    assert [k for k, _ in four.temperatures] == list(probes)
    five = battery(sensors=0xFF, temp_5=11.9, **probes)
    assert [k for k, _ in five.temperatures] == [*probes, "temp_5"]


def test_bank_adds_up_or_says_nothing():
    a = battery(remaining=100.0, capacity=300.0, current=-10.0, voltage=52.0)
    b = battery(remaining=200.0, capacity=314.0, current=-20.0, voltage=53.0)
    total = bank([a, b])
    assert (total.remaining, total.capacity, total.current) == (300.0, 614.0, -30.0)
    assert total.voltage == 52.5 and total.power == -1580.0
    assert bank([a, Battery(2)]) is None


def test_fully_charged_is_not_an_alarm():
    b = battery(alarms=1 << 4 | 1 << 11)
    assert b.fully_charged and b.alarm_bits == [11]


def test_through_a_real_serial_port():
    ours, theirs = pty.openpty()
    for end in (ours, theirs):
        tty.setraw(end)
    board, done = DemoLink(), threading.Event()

    def carry():
        while not done.is_set():
            if select.select([ours], [], [], 0.01)[0]:
                board.write(os.read(ours, 4096))
                os.write(ours, board.read_available())

    carrier = threading.Thread(target=carry)
    carrier.start()
    link = SerialLink(os.ttyname(theirs))
    with pytest.raises(OSError):
        SerialLink(os.ttyname(theirs))  # another program cannot join in
    states, batteries = run_for(link, Mode.ASK, complete)
    done.set()
    carrier.join()
    os.close(ours)
    os.close(theirs)
    assert complete(states, batteries)


def test_listens_through_a_network_converter_without_sending():
    with Converter(DemoBus(every=0.3)) as converter:
        link = NetworkLink(converter.url)
        states, batteries = run_for(link, Mode.AUTO, lambda s, b: len(b) == 2)
        assert len(batteries) == 2 and State.LISTENING in states
        assert converter.received == b""


def test_a_silent_converter_is_not_a_lost_one():
    with Converter(DemoBus(every=1000)) as converter:
        converter.board.read_available()
        link, started = NetworkLink(converter.url), time.monotonic()
        assert link.read_available() == b"" and time.monotonic() - started < 0.5
        link.close()


def test_asks_through_a_network_converter():
    with Converter(DemoLink()) as converter:
        states, batteries = run_for(NetworkLink(converter.url), Mode.ASK, complete, limit=20)
        assert complete(states, batteries)


def test_reconnects_when_the_converter_comes_back(monkeypatch):
    monkeypatch.setattr("jkbms_native.monitor.REOPEN_AFTER", 0.1)
    with Converter(DemoBus(every=0.2)) as converter:
        states, heard = [], []
        monitor = Monitor(lambda: NetworkLink(converter.url), Mode.LISTEN, heard.append,
                          lambda s, d: states.append((s, d)))
        thread = threading.Thread(target=monitor.run)
        thread.start()
        for wanted in (1, 2):
            count, end = len(heard), time.monotonic() + 5
            while time.monotonic() < end and (len(heard) <= count or converter.connections < wanted):
                time.sleep(0.02)
            assert len(heard) > count and converter.connections == wanted
            if wanted == 1:
                converter.cut()
        monitor.stop()
        thread.join(5)
        assert (State.LOST, "connection closed by the converter") in states


def test_network_addresses():
    assert network_address("tcp://192.168.1.200:4196") == ("192.168.1.200", 4196)
    assert network_address("tcp://[fe80::1]:23") == ("fe80::1", 23)
    for bad in ("tcp://192.168.1.200", "tcp://:4196", "/dev/ttyUSB0", "tcp://a:99999", "tcp://a:1/x"):
        with pytest.raises(ValueError):
            network_address(bad)
    with pytest.raises(OSError):
        NetworkLink("tcp://" + "a" * 70 + ".x:4196")


def test_a_board_that_also_answers_to_zero_is_shown_once():
    class Chatty(DemoLink):
        def write(self, data):
            if data[0] == 0:  # answered by board 1, under the address it was called by
                body = b"\x01" + data[1:-2]
                super().write(body + P.crc16(body))
                reply = b"\0" + bytes(self._out[1:-2])
                self._out = bytearray(reply + P.crc16(reply))
            else:
                super().write(data)

    link = Chatty([DemoPack(1, 280.0, 214.6, 31.0, seed=4)])
    _, batteries = run_for(link, Mode.ASK, lambda s, b: b and all(x.info for x in b.values()))
    assert list(batteries) == [1]


def seen(address, source, asked, serial=None, age=0.0):
    b = Battery(address, source=source, asked=asked, info={"serial": serial} if serial else {})
    b.updated = time.monotonic() - age
    return b


def test_the_same_battery_through_two_connections_is_shown_once():
    bus = [seen(0, 0, False), seen(1, 0, False)]
    own = [seen(0, 1, True, "A"), seen(1, 2, True, "B")]
    assert distinct(bus + own) == own
    assert distinct(bus) == bus
    # not known yet, or two boards that share an address
    assert distinct([bus[0], seen(0, 1, True)])[0].asked
    same_address = [seen(0, 1, True, "A"), seen(0, 2, True, "B")]
    assert distinct([*bus[:1], *same_address]) == same_address
    # the same board, reached twice
    assert len(distinct([seen(0, 1, True, "A"), seen(0, 2, True, "A")])) == 1


def test_the_bus_takes_over_from_a_channel_that_went_quiet():
    bus, own = seen(0, 0, False, age=16), seen(0, 1, True, "A", age=16)
    assert bus.fresh and not own.fresh
    assert distinct([bus, own]) == [bus]
