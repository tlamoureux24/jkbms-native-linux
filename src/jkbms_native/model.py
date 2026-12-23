"""One battery, and several in parallel, as a person reads them."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .protocol import INFO, RUNTIME, SETTINGS

FULLY_CHARGED_BIT = 4  # a state reported among the alarms, not a fault
TEMPERATURES = ("temp_mos", "temp_1", "temp_2", "temp_3", "temp_4", "temp_5")


@dataclass
class Battery:
    address: int
    runtime: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)
    info: dict = field(default_factory=dict)
    updated: float = 0.0  # time.monotonic() of the last runtime table

    def update(self, table: int, values: dict) -> None:
        {RUNTIME: self.runtime, SETTINGS: self.settings, INFO: self.info}[table].update(values)
        if table == RUNTIME:
            self.updated = time.monotonic()

    def age(self) -> float:
        return time.monotonic() - self.updated if self.updated else float("inf")

    def get(self, key: str):
        return self.runtime.get(key)

    @property
    def cells(self) -> list[tuple[int, float]]:
        """(cell number from 1, volts), for the cells the board says it has."""
        present = self.get("cells_present") or 0
        volts = self.get("cell_voltages") or []
        return [(i + 1, v) for i, v in enumerate(volts) if present >> i & 1]

    @property
    def cell_average(self) -> float | None:
        cells = self.cells
        return sum(v for _, v in cells) / len(cells) if cells else None

    @property
    def cell_spread(self) -> float | None:
        volts = [v for _, v in self.cells]
        return max(volts) - min(volts) if volts else None

    @property
    def soc(self) -> float | None:
        """State of charge from the amp-hours, which the board keeps finer
        than the whole percentage it publishes."""
        return percentage(self.get("remaining"), self.get("capacity"))

    @property
    def to_charge(self) -> float | None:
        remaining, capacity = self.get("remaining"), self.get("capacity")
        if remaining is None or not capacity:
            return None
        return max(0.0, capacity - remaining)

    @property
    def power(self) -> float | None:
        """Signed like the current: positive while charging."""
        volts, amps = self.get("voltage"), self.get("current")
        return None if volts is None or amps is None else volts * amps

    @property
    def temperatures(self) -> list[tuple[str, float]]:
        """Only the probes the board says are connected."""
        connected = self.get("sensors") or 0
        return [
            (key, self.runtime[key])
            for bit, key in enumerate(TEMPERATURES)
            if connected >> bit & 1 and key in self.runtime
        ]

    @property
    def alarm_bits(self) -> list[int]:
        return [b for b in _bits(self.get("alarms")) if b != FULLY_CHARGED_BIT]

    @property
    def warning_bits(self) -> list[int]:
        return _bits(self.get("warnings"))

    @property
    def fully_charged(self) -> bool:
        return FULLY_CHARGED_BIT in _bits(self.get("alarms"))


@dataclass(frozen=True)
class Bank:
    """Batteries wired in parallel: amp-hours and amps add up, volts do not."""

    remaining: float
    capacity: float
    current: float
    power: float
    voltage: float

    @property
    def soc(self) -> float | None:
        return percentage(self.remaining, self.capacity)

    @property
    def to_charge(self) -> float:
        return max(0.0, self.capacity - self.remaining)


def bank(batteries: list[Battery]) -> Bank | None:
    """The total, or None as soon as one battery is missing a figure."""
    keys = ("remaining", "capacity", "current", "voltage")
    if not batteries or any(b.get(k) is None for b in batteries for k in keys):
        return None
    return Bank(
        remaining=sum(b.get("remaining") for b in batteries),
        capacity=sum(b.get("capacity") for b in batteries),
        current=sum(b.get("current") for b in batteries),
        power=sum(b.power for b in batteries),
        voltage=sum(b.get("voltage") for b in batteries) / len(batteries),
    )


def percentage(part: float | None, whole: float | None) -> float | None:
    if part is None or not whole:
        return None
    return min(100.0, max(0.0, 100.0 * part / whole))


def _bits(word: int | None) -> list[int]:
    return [i for i in range(32) if (word or 0) >> i & 1]
