"""Transport between controller and field device.

``SimLink`` passes register blocks in memory and can disturb them. ``modbus.ModbusLink`` has the same interface
and uses a real Modbus TCP connection. Both carry exactly the same register words.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

import numpy as np

from .faults import Injector


class Link(Protocol):
    def read(self) -> list[list[int]]:
        """Input blocks that arrived since the last scan, oldest first."""

    def write(self, words: list[int]) -> bool: ...


class SimLink:
    def __init__(
        self, injector: Injector, rng: np.random.Generator, sink: Callable[[list[int], float], bool]
    ) -> None:
        self._injector = injector
        self._rng = rng
        self._sink = sink
        self._transit: list[tuple[float, list[int]]] = []
        self._held: list[int] | None = None
        self.t = 0.0

    def publish(self, words: list[int], t: float) -> None:
        self.t = t
        inj = self._injector
        if inj.active(t, "comm_interrupt"):
            return
        if (f := inj.active(t, "comm_drop")) and self._rng.random() < f.magnitude:
            return
        if (f := inj.active(t, "comm_corrupt")) and self._rng.random() < f.magnitude:
            words = list(words)
            words[int(self._rng.integers(len(words)))] ^= 1 << int(self._rng.integers(16))
        delay = f.magnitude if (f := inj.active(t, "comm_delay")) else 0.0
        due = t + delay
        if self._held is not None:  # the frame held back now arrives after its successor
            self._transit += [(due, words), (due, self._held)]
            self._held = None
        elif (f := inj.active(t, "comm_reorder")) and self._rng.random() < f.magnitude:
            self._held = words
        else:
            self._transit.append((due, words))
            if (f := inj.active(t, "comm_duplicate")) and self._rng.random() < f.magnitude:
                self._transit.append((due, words))

    def read(self) -> list[list[int]]:
        if self._injector.active(self.t, "comm_interrupt"):
            self._transit.clear()
            self._held = None
            return []
        due = [w for d, w in self._transit if d <= self.t + 1e-9]
        self._transit = [(d, w) for d, w in self._transit if d > self.t + 1e-9]
        return due

    def write(self, words: list[int]) -> bool:
        inj = self._injector
        if inj.active(self.t, "comm_interrupt"):
            return False
        if (f := inj.active(self.t, "comm_drop")) and self._rng.random() < f.magnitude:
            return False
        return self._sink(words, self.t)
