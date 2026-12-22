"""PLC-style building blocks. They count scans, so their behaviour does not depend on the computer clock."""

from __future__ import annotations

from dataclasses import dataclass

SCAN_S = 0.1


def scans(seconds: float) -> int:
    return round(seconds / SCAN_S)


@dataclass
class TON:
    """On-delay timer: the output follows the input once it has been true for ``preset`` seconds."""

    preset: float
    count: int = 0

    def update(self, x: bool) -> bool:
        self.count = min(self.count + 1, scans(self.preset) + 1) if x else 0
        return x and self.count > scans(self.preset)


@dataclass
class Hysteresis:
    """Two-point switch. With on > off it reacts to high values, with on < off to low values."""

    on: float
    off: float
    state: bool = False

    def update(self, x: float) -> bool:
        if self.on > self.off:
            self.state = x >= (self.off if self.state else self.on)
        else:
            self.state = x <= (self.off if self.state else self.on)
        return self.state
