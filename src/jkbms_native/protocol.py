"""What travels on a JK BMS RS485 bus, and how to read it.

Two dialects share the wire and carry the same three tables:

* **Modbus RTU reads** (function 0x03). A table's registers are addressed by
  byte offset, at most 120 registers per read, numbers big-endian.
* **Native frames**, which a master BMS broadcasts and its slaves answer with:
  ``55 AA EB 90``, table number, counter, 293 payload bytes, one checksum byte.
  Numbers are little-endian. An 8-byte Modbus acknowledgement follows, and it
  is the only thing that says which address the frame came from.

This module contains no way to build a write to a settings register.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

SETTINGS, RUNTIME, INFO = 1, 2, 3
TABLE_BASE = {SETTINGS: 0x1000, RUNTIME: 0x1200, INFO: 0x1400}

HEADER = b"\x55\xaa\xeb\x90"
PAYLOAD_OFFSET = 6
FRAME_LEN = 300
ACK_LEN = 8
REQUEST_LEN = 11
MAX_CELLS = 32


@dataclass(frozen=True)
class Field:
    offset: int
    code: str  # struct code, or "s" for text
    scale: float = 1.0
    count: int = 1

    @property
    def size(self) -> int:
        return self.count if self.code == "s" else struct.calcsize(self.code) * self.count


MILLI, TENTH = 0.001, 0.1

TABLES: dict[int, dict[str, Field]] = {
    RUNTIME: {
        "cell_voltages": Field(0x00, "H", MILLI, MAX_CELLS),
        "cells_present": Field(0x40, "I"),
        "wire_resistances": Field(0x4A, "H", MILLI, MAX_CELLS),
        "temp_mos": Field(0x8A, "h", TENTH),
        "voltage": Field(0x90, "i", MILLI),
        "current": Field(0x98, "i", MILLI),
        "temp_1": Field(0x9C, "h", TENTH),
        "temp_2": Field(0x9E, "h", TENTH),
        "alarms": Field(0xA0, "I"),
        "balance_current": Field(0xA4, "h", MILLI),
        "balancing": Field(0xA6, "B"),
        "soc": Field(0xA7, "B"),
        "remaining": Field(0xA8, "I", MILLI),
        "capacity": Field(0xAC, "I", MILLI),
        "cycles": Field(0xB0, "I"),
        "cycle_capacity": Field(0xB4, "I", MILLI),
        "soh": Field(0xB8, "B"),
        "precharge": Field(0xB9, "B"),
        "uptime": Field(0xBC, "I"),
        "charge_on": Field(0xC0, "B"),
        "discharge_on": Field(0xC1, "B"),
        "warnings": Field(0xC2, "H"),
        "sensors": Field(0xD0, "B"),
        "heating": Field(0xD1, "B"),
        "temp_3": Field(0xF8, "h", TENTH),
        "temp_4": Field(0xFA, "h", TENTH),
        "temp_5": Field(0xFC, "h", TENTH),
        "charge_phase": Field(0x112, "B"),
    },
    # The Bluetooth and settings passwords live at 0x38 and 0x70. They are
    # deliberately neither listed here nor read (see SPANS).
    INFO: {
        "model": Field(0x00, "s", count=15),
        "hardware": Field(0x10, "s", count=8),
        "firmware": Field(0x18, "s", count=8),
        "total_runtime": Field(0x20, "I"),
        "power_ons": Field(0x24, "I"),
        "serial": Field(0x50, "s", count=16),
        "uart1_protocol": Field(0xB2, "B"),
        "can_protocol": Field(0xB3, "B"),
        "uart2_protocol": Field(0xD4, "B"),
        "rcv_time": Field(0x104, "B", TENTH),
        "rfv_time": Field(0x105, "B", TENTH),
    },
    SETTINGS: {
        "smart_sleep_v": Field(0x00, "I", MILLI),
        "cell_uvp": Field(0x04, "I", MILLI),
        "cell_uvpr": Field(0x08, "I", MILLI),
        "cell_ovp": Field(0x0C, "I", MILLI),
        "cell_ovpr": Field(0x10, "I", MILLI),
        "balance_trigger": Field(0x14, "I", MILLI),
        "soc_100_v": Field(0x18, "I", MILLI),
        "soc_0_v": Field(0x1C, "I", MILLI),
        "cell_rcv": Field(0x20, "I", MILLI),
        "cell_rfv": Field(0x24, "I", MILLI),
        "power_off_v": Field(0x28, "I", MILLI),
        "charge_ocp": Field(0x2C, "I", MILLI),
        "charge_ocp_delay": Field(0x30, "I"),
        "charge_ocp_release": Field(0x34, "I"),
        "discharge_ocp": Field(0x38, "I", MILLI),
        "discharge_ocp_delay": Field(0x3C, "I"),
        "discharge_ocp_release": Field(0x40, "I"),
        "short_circuit_release": Field(0x44, "I"),
        "balance_max": Field(0x48, "I", MILLI),
        "charge_otp": Field(0x4C, "i", TENTH),
        "charge_otpr": Field(0x50, "i", TENTH),
        "discharge_otp": Field(0x54, "i", TENTH),
        "discharge_otpr": Field(0x58, "i", TENTH),
        "charge_utp": Field(0x5C, "i", TENTH),
        "charge_utpr": Field(0x60, "i", TENTH),
        "mos_otp": Field(0x64, "i", TENTH),
        "mos_otpr": Field(0x68, "i", TENTH),
        "cell_count": Field(0x6C, "I"),
        "charge_enabled": Field(0x70, "I"),
        "discharge_enabled": Field(0x74, "I"),
        "balance_enabled": Field(0x78, "I"),
        "nominal_capacity": Field(0x7C, "I", MILLI),
        "short_circuit_delay": Field(0x80, "I"),
        "balance_start": Field(0x84, "I", MILLI),
        "wire_offsets": Field(0x88, "I", MILLI, MAX_CELLS),
        "device_address": Field(0x108, "I"),
        "precharge_time": Field(0x10C, "I"),
        "switches": Field(0x114, "H"),
        "smart_sleep_hours": Field(0x118, "B"),
    },
}

SERIAL_SPAN = (0x50, 0x60)

# Byte ranges fetched over Modbus: (start, end, required). A board whose table
# is shorter refuses the optional ones, which only leaves those fields unknown.
SPANS: dict[int, list[tuple[int, int, bool]]] = {
    RUNTIME: [(0x00, 0x8A, True), (0x8A, 0xFE, True), (0x112, 0x114, False)],
    INFO: [
        (0x00, 0x28, True), (0x50, 0x60, True),
        (0xB2, 0xB4, False), (0xD4, 0xD6, False), (0x104, 0x106, False),
    ],
    SETTINGS: [(0x00, 0x88, True), (0x88, 0x108, False), (0x108, 0x11A, False)],
}


class ProtocolError(Exception):
    """No answer, a damaged one, or a refusal."""

    def __init__(self, message: str, refused: bool = False):
        super().__init__(message)
        self.refused = refused


def crc16(data: bytes) -> bytes:
    """CRC-16/MODBUS, in the order it goes on the wire."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc.to_bytes(2, "little")


def crc_ok(message: bytes) -> bool:
    return len(message) > 2 and crc16(message[:-2]) == message[-2:]


def decode(table: int, payload: bytes, order: str, start: int = 0) -> dict:
    """Decode every field wholly inside ``payload``, which begins at ``start``."""
    out = {}
    for name, f in TABLES[table].items():
        at = f.offset - start
        if at < 0 or at + f.size > len(payload):
            continue
        raw = payload[at : at + f.size]
        if f.code == "s":
            out[name] = raw.split(b"\0", 1)[0].decode("ascii", "replace").strip()
            continue
        values = [
            v if f.scale == 1.0 else round(v * f.scale, 3)
            for v in struct.unpack(f"{order}{f.count}{f.code}", raw)
        ]
        out[name] = values if f.count > 1 else values[0]
    return out


# --- Modbus reads -----------------------------------------------------------


def read_request(address: int, table: int, start: int, end: int) -> bytes:
    body = struct.pack(">BBHH", address, 3, TABLE_BASE[table] + start, (end - start) // 2)
    return body + crc16(body)


def read_reply_length(start: int, end: int) -> int:
    return 5 + end - start


def parse_read_reply(address: int, size: int, reply: bytes) -> bytes:
    if len(reply) < 5:
        raise ProtocolError("no answer")
    if reply[0] != address:
        raise ProtocolError("answer from another address")
    if reply[1] == 0x83 and crc_ok(reply[:5]):
        raise ProtocolError(f"refused, Modbus exception {reply[2]}", refused=True)
    if reply[1] != 3 or reply[2] != size or len(reply) < 5 + size:
        raise ProtocolError("incomplete answer")
    if not crc_ok(reply[: 5 + size]):
        raise ProtocolError("damaged answer")
    return reply[3 : 3 + size]


# --- Listening --------------------------------------------------------------


@dataclass(frozen=True)
class Heard:
    """One complete native frame, and the address it came from."""

    address: int
    table: int
    values: dict


def frame_ok(frame: bytes) -> bool:
    return (
        len(frame) == FRAME_LEN
        and frame.startswith(HEADER)
        and sum(frame[:-1]) & 0xFF == frame[-1]
    )


class Listener:
    """Turns whatever is heard on the bus into frames, without ever sending.

    A frame whose sender cannot be established is dropped: showing one
    battery's numbers under another's name is worse than showing nothing.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.bytes_heard = 0
        self.master_seen = False

    def feed(self, data: bytes) -> list[Heard]:
        self.bytes_heard += len(data)
        self._buffer += data
        found = []
        while True:
            at = self._buffer.find(HEADER)
            if at < 0:
                self._look_for_requests(bytes(self._buffer))
                del self._buffer[: -(REQUEST_LEN + len(HEADER))]
                return found
            if at:
                self._look_for_requests(bytes(self._buffer[:at]))
                del self._buffer[:at]
            if len(self._buffer) < FRAME_LEN + ACK_LEN:
                return found
            frame = bytes(self._buffer[:FRAME_LEN])
            ack = bytes(self._buffer[FRAME_LEN : FRAME_LEN + ACK_LEN])
            if not frame_ok(frame):
                del self._buffer[: len(HEADER)]
                continue
            self.master_seen = True
            if not (ack[1:3] == b"\x10\x16" and ack[0] <= 15 and crc_ok(ack)):
                del self._buffer[:FRAME_LEN]
                continue
            del self._buffer[: FRAME_LEN + ACK_LEN]
            if frame[4] in TABLES:
                payload = frame[PAYLOAD_OFFSET:-1]
                found.append(Heard(ack[0], frame[4], decode(frame[4], payload, "<")))

    def _look_for_requests(self, data: bytes) -> None:
        """Notice a master calling its slaves, even if none of them answers."""
        at = data.find(b"\x10\x16")
        while at >= 1 and not self.master_seen:
            self.master_seen = crc_ok(data[at - 1 : at - 1 + REQUEST_LEN]) and (
                len(data) >= at - 1 + REQUEST_LEN
            )
            at = data.find(b"\x10\x16", at + 1)
