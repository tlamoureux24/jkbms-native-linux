"""Decides whether to listen or to ask, and keeps the batteries up to date.

A JK board set to address 0 is a bus master on its UART2 port: it polls the
other boards itself, about every 15 seconds. Two masters on one RS485 pair
talk over each other, so in automatic mode this listens first and only asks
when the bus has stayed silent for longer than that.
"""

from __future__ import annotations

import enum
import socket
import threading
import time
from collections.abc import Callable
from typing import Protocol
from urllib.parse import urlsplit

from . import protocol as P
from .model import Battery

QUIET_BEFORE_ASKING = 20.0
REPLY_TIMEOUT = 0.35
# The board does not hear a request sent right behind its previous answer.
TURNAROUND, TURNAROUND_MAX = 0.03, 0.40
POLL_EVERY, SETTINGS_EVERY, RESCAN_EVERY = 2.0, 60.0, 30.0
ATTEMPTS = 3
REOPEN_AFTER = 3.0
CONNECT_TIMEOUT = 3.0


class Mode(enum.Enum):
    AUTO = "auto"
    LISTEN = "listen"
    ASK = "ask"


class State(enum.Enum):
    WAITING = "waiting"  # listening before deciding
    LISTENING = "listening"
    UNKNOWN_TRAFFIC = "unknown_traffic"
    SCANNING = "scanning"
    ASKING = "asking"
    NOBODY = "nobody"
    LOST = "lost"  # the port failed; it is tried again


class Link(Protocol):
    def read_available(self) -> bytes: ...
    def write(self, data: bytes) -> object: ...
    def close(self) -> None: ...


class SerialLink:
    def __init__(self, port: str, baud: int = 115200):
        import serial

        # exclusive: refuse to share the port with another program.
        self._serial = serial.Serial(port, baud, timeout=0, exclusive=True)

    def read_available(self) -> bytes:
        return self._serial.read(4096)

    def write(self, data: bytes) -> None:
        self._serial.write(data)
        self._serial.flush()

    def close(self) -> None:
        self._serial.close()


def network_address(url: str) -> tuple[str, int]:
    """Host and port of ``tcp://host:port``; ValueError if it is not one."""
    parts = urlsplit(url)
    if parts.scheme != "tcp" or not parts.hostname or not parts.port or parts.path:
        raise ValueError(url)
    return parts.hostname, parts.port


class NetworkLink:
    """An RS485 to Ethernet converter that passes the bytes through unchanged."""

    # Added to the reply timeouts: the converter gathers bytes into packets.
    latency = 0.25

    def __init__(self, url: str):
        try:
            self._socket = socket.create_connection(network_address(url), CONNECT_TIMEOUT)
        except ValueError as exc:  # an address that cannot be one
            raise OSError(str(exc)) from exc
        self._socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        # While listening nothing is ever sent, so a converter that loses its
        # power would go unnoticed. These probes carry no data: the converter
        # answers them itself and puts nothing on the bus.
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        self._socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 10)
        self._socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 5)
        self._socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
        self._socket.setblocking(False)

    def read_available(self) -> bytes:
        try:
            data = self._socket.recv(4096)
        except BlockingIOError:
            return b""
        if not data:
            raise ConnectionError("connection closed by the converter")
        return data

    def write(self, data: bytes) -> None:
        self._socket.sendall(data)

    def close(self) -> None:
        self._socket.close()


class Monitor:
    """Runs until :meth:`stop`; call :meth:`run` from its own thread."""

    def __init__(
        self,
        open_link: Callable[[], Link],
        mode: Mode,
        on_battery: Callable[[Battery], None],
        on_state: Callable[[State, str], None],
        quiet_before_asking: float = QUIET_BEFORE_ASKING,
        poll_every: float = POLL_EVERY,
        reply_timeout: float = REPLY_TIMEOUT,
    ):
        self._open = open_link
        self._mode = mode
        self._on_battery = on_battery
        self._on_state = on_state
        self._quiet = quiet_before_asking
        self._poll_every = poll_every
        self._reply_timeout = reply_timeout
        self._stop = threading.Event()
        self._state: tuple[State, str] | None = None
        self._turnaround = TURNAROUND
        self._ready_at = 0.0
        self._answered: set[int] = set()
        self._listener = P.Listener()
        self.batteries: dict[int, Battery] = {}

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while not self._stop.is_set():
            link = None
            try:
                link = self._open()
                self._listener = P.Listener()
                self._session(link)
            except OSError as exc:  # pyserial's SerialException is one
                self._say(State.LOST, str(exc))
                self._stop.wait(REOPEN_AFTER)
            finally:
                if link is not None:
                    link.close()

    def _session(self, link: Link) -> None:
        asking = self._mode is Mode.ASK
        while not self._stop.is_set():
            if not asking:
                self._listen(link)
            if not self._stop.is_set():
                self._ask(link)
            asking = False  # _ask only returns early when a master shows up

    def _say(self, state: State, detail: str = "") -> None:
        if self._state != (state, detail):
            self._state = (state, detail)
            self._on_state(state, detail)

    # -- listening: nothing in here writes to the link ----------------------

    def _listen(self, link: Link) -> None:
        """Return only when asking is safe, or when stopped."""
        quiet_since = time.monotonic()
        undecided = self._mode is Mode.AUTO and not self._listener.master_seen
        self._say(State.WAITING if undecided else State.LISTENING)
        while not self._stop.wait(0.02):
            data = link.read_available()
            if data:
                quiet_since = time.monotonic()
                self._heard(data)
                if self._listener.master_seen:
                    self._say(State.LISTENING)
                elif self._listener.bytes_heard > 2 * (P.FRAME_LEN + P.ACK_LEN):
                    self._say(State.UNKNOWN_TRAFFIC)
            elif (
                self._mode is Mode.AUTO
                and not self._listener.master_seen
                and time.monotonic() - quiet_since > self._quiet
            ):
                return

    def _heard(self, data: bytes) -> None:
        for item in self._listener.feed(data):
            self._store(item.address, item.table, item.values, asked=False)

    def _store(self, address: int, table: int, values: dict, asked: bool) -> None:
        battery = self.batteries.setdefault(address, Battery(address))
        battery.asked = asked
        battery.update(table, values)
        if battery.updated:
            self._on_battery(battery)

    # -- asking: function 0x03 only ------------------------------------------

    def _ask(self, link: Link) -> None:
        """Poll until stopped, or until another master is heard in AUTO."""
        present: list[int] = []
        details_due = 0.0
        scan_due = 0.0
        while not self._stop.is_set():
            started = time.monotonic()
            if not present and started >= scan_due:
                self._say(State.SCANNING)
                present = self._scan(link)
                scan_due = time.monotonic() + RESCAN_EVERY
                details_due = 0.0
                self._say(State.ASKING if present else State.NOBODY)
            with_details = bool(present) and time.monotonic() >= details_due
            answered = False
            for address in present:
                if self._stop.is_set():
                    return
                tables = [P.RUNTIME] + ([P.INFO, P.SETTINGS] if with_details else [])
                for table in tables:
                    try:
                        self._store(address, table, self._read_table(link, address, table), asked=True)
                        answered = True
                    except P.ProtocolError:
                        break  # its card ages and says so; try again next time
            if with_details:
                details_due = time.monotonic() + SETTINGS_EVERY
            if present and not answered:
                present = []
            if self._must_step_back():
                return
            self._stop.wait(max(0.0, self._poll_every - (time.monotonic() - started)))

    def _must_step_back(self) -> bool:
        return self._mode is Mode.AUTO and self._listener.master_seen

    def _scan(self, link: Link) -> list[int]:
        found: dict[int, bytes] = {}
        for address in range(16):
            if self._stop.is_set():
                break
            try:
                found[address] = self._read_span(link, address, P.INFO, *P.SERIAL_SPAN, attempts=1)
            except P.ProtocolError:
                pass
        # Should a board alone on its port also answer to 0, Modbus's address
        # for everyone, it must not be shown twice.
        serial = found.get(0, b"").strip(b"\0")
        if serial and any(a and s.strip(b"\0") == serial for a, s in found.items()):
            del found[0]
        return list(found)

    def _read_table(self, link: Link, address: int, table: int) -> dict:
        values: dict = {}
        for start, end, required in P.SPANS[table]:
            try:
                raw = self._read_span(link, address, table, start, end)
            except P.ProtocolError:
                if required:
                    raise
                continue
            values.update(P.decode(table, raw, ">", start))
        return values

    def _read_span(
        self, link: Link, address: int, table: int, start: int, end: int, attempts: int = ATTEMPTS
    ) -> bytes:
        request = P.read_request(address, table, start, end)
        for attempt in range(attempts):
            reply = self._exchange(link, request, P.read_reply_length(start, end))
            try:
                raw = P.parse_read_reply(address, end - start, reply)
                self._answered.add(address)
                return raw
            except P.ProtocolError as exc:
                if reply and not exc.refused:
                    self._heard(reply)  # perhaps a master talking over us
                if not reply and address in self._answered:
                    self._turnaround = min(2 * self._turnaround, TURNAROUND_MAX)
                if exc.refused or attempt == attempts - 1 or self._stop.is_set():
                    raise
        raise AssertionError("unreachable")

    def _exchange(self, link: Link, request: bytes, expected: int) -> bytes:
        self._stop.wait(max(0.0, self._ready_at - time.monotonic()))
        stray = link.read_available()
        if stray:  # not an answer to us: someone else is talking
            self._heard(stray)
        if self._must_step_back():
            raise P.ProtocolError("another master is using the bus")
        latency = getattr(link, "latency", 0.0)
        link.write(request)
        reply = bytearray()
        deadline = time.monotonic() + self._reply_timeout + latency
        while len(reply) < expected and time.monotonic() < deadline:
            data = link.read_available()
            if data:
                reply += data
                deadline = time.monotonic() + 0.05 + latency
                if len(reply) >= 5 and reply[1] == 0x83:
                    break
            else:
                time.sleep(0.003)
        self._ready_at = time.monotonic() + self._turnaround
        return bytes(reply)
