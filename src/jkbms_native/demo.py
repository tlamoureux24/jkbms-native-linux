"""Two invented batteries, so the application can be tried with no hardware."""

from __future__ import annotations

import math
import random
import struct
import time

from . import protocol as P


def encode(table: int, values: dict, order: str) -> bytes:
    """A whole table payload; the inverse of :func:`protocol.decode`."""
    out = bytearray(293)
    for name, value in values.items():
        f = P.TABLES[table][name]
        if f.code == "s":
            raw = value.encode("ascii").ljust(f.count, b"\0")
        elif f.code == "m":
            raw = value.to_bytes(f.count, "little")
        else:
            many = list(value) if f.count > 1 else [value]
            many += [0] * (f.count - len(many))
            raw = struct.pack(f"{order}{f.count}{f.code}", *(v if f.code == "f" else round(v / f.scale) for v in many))
        out[f.offset : f.offset + f.size] = raw
    return bytes(out)


def native_message(address: int, table: int, values: dict, counter: int = 0) -> bytes:
    """A frame and its acknowledgement, as a board puts them on the bus."""
    frame = P.HEADER + bytes([table, counter & 0xFF]) + encode(table, values, "<")
    frame += bytes([sum(frame) & 0xFF])
    ack = bytes([address, 0x10, 0x16, {1: 0x1E, 2: 0x20, 3: 0x1C}[table], 0, 1])
    return frame + ack + P.crc16(ack)


class DemoPack:
    def __init__(self, address: int, capacity: float, remaining: float, amps: float, seed: int):
        self.address, self.capacity, self.amps = address, capacity, amps
        self._remaining, self._t0 = remaining, time.monotonic()
        rng = random.Random(seed)
        self._offsets = [rng.uniform(-0.004, 0.004) for _ in range(16)]
        self._wires = [rng.uniform(0.045, 0.062) for _ in range(16)]
        self._warm = rng.uniform(0, 3)

    def tables(self) -> dict[int, dict]:
        elapsed = time.monotonic() - self._t0
        amps = self.amps + 1.5 * math.sin(elapsed / 7 + self.address)
        remaining = min(self.capacity, self._remaining + self.amps * elapsed / 3600)
        cells = [3.336 + o + 0.0004 * math.sin(elapsed / 3 + i) for i, o in enumerate(self._offsets)]
        return {
            P.RUNTIME: {
                "cell_voltages": cells, "cells_present": 0xFFFF, "wire_resistances": self._wires,
                "temp_mos": 24.5 + self._warm, "voltage": sum(cells), "current": amps,
                "temp_1": 19.8 + self._warm, "temp_2": 20.3 + self._warm, "sensors": 0xFF,
                "temp_3": 20.1 + self._warm, "temp_4": 19.6 + self._warm, "temp_5": 24.5 + self._warm,
                "soc": int(100 * remaining / self.capacity), "remaining": remaining,
                "capacity": self.capacity, "cycles": 128, "soh": 100,
                "cycle_capacity": 35_840, "precharge": 0,
                "total_uptime": 21_600_000 + int(elapsed), "charge_on": 1, "discharge_on": 1,
                "balancing": int(self.address == 1), "balance_current": 0.62 * (self.address == 1),
                "published_average": sum(cells) / 16, "published_spread": max(cells) - min(cells),
                "highest_cell": cells.index(max(cells)), "lowest_cell": cells.index(min(cells)),
                "published_power": abs(amps * sum(cells)), "published_voltage": sum(cells),
                "current_factor": 950, "voltage_factor": 3.0, "charge_sensor": 24, "uptime": 1_900_800 + elapsed,
                "clock": int(time.time() - 1_577_836_800 - time.timezone), "log_entries": 31,
                "sleep_left": 86_400,
            },
            P.INFO: {
                "model": "DEMO-16S200A", "hardware": "DEMO", "firmware": "0.0",
                "serial": f"DEMO-{self.address:04d}", "total_runtime": 21_600_000, "power_ons": 9,
                "uart1_protocol": 1, "can_protocol": 4, "uart2_protocol": 15, "rcv_time": 1, "rfv_time": 6,
                "bluetooth_name": f"DEMO {self.address}", "made_on": "260105",
                "bluetooth_password": "1234", "settings_password": "123456",
                "user_data": "Garage", "user_data_2": "Demonstration",
                "uart1_offered": 0b11, "can_offered": 0b1_0001, "uart2_offered": 0b11,
                "buzzer_trigger": 1, "buzzer_from": 10, "buzzer_until": 15, "record_every": 3600,
                "uart_library": 1, "can_library": 1,
            },
            P.SETTINGS: {
                "smart_sleep_v": 3.4, "cell_uvp": 2.8, "cell_uvpr": 2.9, "cell_ovp": 3.6,
                "cell_ovpr": 3.5, "balance_trigger": 0.005, "soc_100_v": 3.45, "soc_0_v": 2.9,
                "cell_rcv": 3.45, "cell_rfv": 3.35, "power_off_v": 2.7, "charge_ocp": 150,
                "charge_ocp_delay": 10, "discharge_ocp": 180, "discharge_ocp_delay": 60,
                "balance_max": 2, "charge_otp": 55, "charge_otpr": 50, "discharge_otp": 60,
                "discharge_otpr": 55, "charge_utp": 2, "charge_utpr": 5, "mos_otp": 90,
                "mos_otpr": 75, "cell_count": 16, "charge_enabled": 1, "discharge_enabled": 1,
                "balance_enabled": 1, "nominal_capacity": self.capacity, "balance_start": 3.4,
                "charge_ocp_release": 60, "discharge_ocp_release": 60, "short_circuit_release": 60,
                "short_circuit_delay": 1500, "wire_offsets": [0.1] * 16, "device_address": self.address,
                "precharge_time": 5, "switches": 0b10_0101_0000, "smart_sleep_hours": 24, "hot_alarm": 60, "hot_alarm_end": 50,
            },
        }


def demo_packs() -> list[DemoPack]:
    return [DemoPack(1, 280.0, 214.6, 31.0, seed=4), DemoPack(2, 280.0, 209.3, 29.0, seed=11)]


class DemoLink:
    """Boards that answer reads, and refuse what a real one refuses."""

    def __init__(self, packs: list[DemoPack] | None = None):
        self.packs = {p.address: p for p in packs or demo_packs()}
        self.sent: list[bytes] = []
        self._out = bytearray()

    def write(self, data: bytes) -> None:
        self.sent.append(bytes(data))
        if not P.crc_ok(data) or data[0] not in self.packs:
            return
        address, function, register, count = struct.unpack(">BBHH", data[:6])
        table = {base: t for t, base in P.TABLE_BASE.items()}.get(register & 0xFE00)
        start = register & 0x1FF
        if function != 3 or table is None or start % 2 or count > 120 or start + 2 * count > 293:
            body = bytes([address, function | 0x80, 2])
        else:
            payload = encode(table, self.packs[address].tables()[table], ">")
            body = bytes([address, 3, 2 * count]) + payload[start : start + 2 * count]
        self._out += body + P.crc16(body)

    def read_available(self) -> bytes:
        data, self._out = bytes(self._out), bytearray()
        return data

    def close(self) -> None:
        pass


class DemoBus(DemoLink):
    """The same boards behind a master: they talk, whatever we do."""

    def __init__(self, packs: list[DemoPack] | None = None, every: float = 15.0):
        super().__init__(packs)
        self._every, self._next = every, 0.0

    def write(self, data: bytes) -> None:
        self.sent.append(bytes(data))

    def read_available(self) -> bytes:
        if time.monotonic() < self._next:
            return b""
        self._next = time.monotonic() + self._every
        out = b""
        for pack in self.packs.values():
            for table in (P.RUNTIME, P.SETTINGS):
                out += native_message(pack.address, table, pack.tables()[table])
        return out
