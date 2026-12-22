"""Simulated interlocks. They act last in the scan, use the level switches, the level signals and the data checks
only, and depend neither on the state machine nor on alarms, analytics, historian or HMI.

This is an educational simulation, not a safety instrumented system.
"""

from __future__ import annotations

from dataclasses import dataclass

from .acquisition import Image
from .signals import LEVEL_HH


@dataclass(frozen=True)
class InterlockDef:
    id: str
    text: str
    condition: str
    stops_pump: bool
    closes_valve: bool


INTERLOCKS: tuple[InterlockDef, ...] = (
    InterlockDef("I1", "Tank 1 high-high", "level switch LSHH101 or level LT101 (0.90 m)", True, False),
    InterlockDef("I2", "Tank 2 high-high", "level switch LSHH102 or level LT102 (0.90 m)", False, True),
    InterlockDef("I3", "Reservoir low-low", "level switch LSLL100 (15 L)", True, False),
    InterlockDef("I4", "Communication lost", "no valid fresh frame for 1.0 s", True, True),
    InterlockDef("I5", "Emergency stop", "simulated emergency stop pressed", True, True),
    InterlockDef("I6", "Level signal lost", "LT101 or LT102 BAD (0.5 s without a good value)", True, True),
)


class Interlocks:
    def __init__(self, vote: bool = True) -> None:
        # One out of two: the switch or the transmitter stops the process, so one failed switch is not enough
        # for an overflow. The first evaluated version used the switches alone.
        self.vote = vote
        self.tripped = [False] * len(INTERLOCKS)
        self.condition = [True] * len(INTERLOCKS)

    def update(self, img: Image, armed: bool, reset: bool) -> None:
        """Conditions latch once armed. A reset clears a latch only when its condition has gone."""
        s = img.switches
        high = [self.vote and img.good(tag) and img.values[tag] >= LEVEL_HH for tag in ("LT101", "LT102")]
        self.condition = [
            s.lshh101 or high[0],
            s.lshh102 or high[1],
            s.lsll100,
            not img.comm_ok,
            s.estop,
            not img.good("LT101", "LT102"),
        ]
        for i, c in enumerate(self.condition):
            self.tripped[i] = c or (self.tripped[i] and armed and not reset)

    def apply(self, pump: float, valve: float) -> tuple[float, float]:
        for d, tripped in zip(INTERLOCKS, self.tripped, strict=True):
            if tripped:
                pump = 0.0 if d.stops_pump else pump
                valve = 0.0 if d.closes_valve else valve
        return pump, valve

    @property
    def any(self) -> bool:
        return any(self.tripped)

    @property
    def bits(self) -> int:
        return sum(1 << i for i, t in enumerate(self.tripped) if t)
