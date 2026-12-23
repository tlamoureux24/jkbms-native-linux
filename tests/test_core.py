import os
import pty
import select
import threading
import time
import tty

import pytest

from jkbms_native import protocol as P
from jkbms_native.demo import DemoBus, DemoLink, demo_packs, native_message
from jkbms_native.model import Battery, bank
from jkbms_native.monitor import Mode, Monitor, SerialLink, State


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


def test_passwords_are_never_requested():
    link = DemoLink()
    run_for(link, Mode.ASK, complete)
    for message in link.sent:
        start = int.from_bytes(message[2:4], "big") - 0x1400
        end = start + 2 * int.from_bytes(message[4:6], "big")
        for secret in (0x38, 0x70):
            assert end <= secret or start >= secret + 16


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
