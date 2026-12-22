"""Simulated field side: sensors, switches and the remote I/O device with its output watchdog."""

from __future__ import annotations

from collections import deque

import numpy as np

from .faults import Injector
from .physics import PlantInputs, PlantParams, PlantState, flows
from .registers import FrameError, decode_output, encode_input
from .signals import LEVEL_HH, RESERVOIR_LL, SIGNALS, InputFrame, OutputFrame, Switches

WATCHDOG_S = 2.0


class Sensors:
    """Lag, transport delay, noise and faults for each transmitter."""

    def __init__(self, injector: Injector, rng: np.random.Generator, noise_factor: float = 1.0) -> None:
        self._injector = injector
        self._rng = rng
        self._noise = noise_factor
        self._lag: list[float] | None = None
        self._delay = [deque([0.0] * d, maxlen=d) if d else None for d in (s.delay for s in SIGNALS)]
        self._pool: list[float] = []

    def switch(self, tag: str, t: float, value: bool) -> bool:
        return self._injector.switch(tag, t, value)

    def read(self, t: float, dt: float, truth: tuple[float, ...]) -> tuple[dict[str, float], dict[str, bool]]:
        if self._lag is None:
            self._lag = list(truth)
        if not self._pool:
            self._pool = self._rng.standard_normal(8 * 512).tolist()
        values: dict[str, float] = {}
        ok: dict[str, bool] = {}
        for i, s in enumerate(SIGNALS):
            self._lag[i] += (truth[i] - self._lag[i]) * dt / (s.tau + dt)
            value = self._lag[i]
            line = self._delay[i]
            if line is not None:
                oldest = line[0]
                line.append(value)
                value = oldest
            value += self._noise * s.noise * self._pool.pop()
            values[s.tag], ok[s.tag] = self._injector.sensor(s.tag, t, value)
        return values, ok


class FieldDevice:
    """Remote I/O. Holds the last valid command and switches the outputs off when commands stop coming."""

    def __init__(self, sensors: Sensors) -> None:
        self.sensors = sensors
        self.seq = 0
        self.output = OutputFrame()
        self.watchdog_tripped = True
        self.rejected_writes = 0
        self._last_write = -1e9
        self._last_seq: int | None = None

    def write(self, words: list[int], t: float) -> bool:
        try:
            out = decode_output(words)
        except FrameError:
            self.rejected_writes += 1
            return False
        if out.seq != self._last_seq:  # a repeated sequence number does not feed the watchdog
            self._last_seq = out.seq
            self._last_write = t
            self.watchdog_tripped = False
            self.output = out
        return True

    def commands(self, t: float) -> tuple[float, float]:
        if t - self._last_write > WATCHDOG_S:
            self.watchdog_tripped = True
        if self.watchdog_tripped or not self.output.enable:
            return 0.0, 0.0
        return self.output.pump, self.output.valve

    def sample(
        self, t: float, dt: float, p: PlantParams, s: PlantState, u: PlantInputs, estop: bool
    ) -> list[int]:
        f = flows(p, s, u)
        truth = (s.h1, s.h2, f.q_in, f.q12, f.q_out, f.pressure, s.speed, s.valve)
        values, ok = self.sensors.read(t, dt, truth)
        self.seq += 1
        sw = self.sensors.switch
        switches = Switches(
            sw("LSHH101", t, s.h1 >= LEVEL_HH),
            sw("LSHH102", t, s.h2 >= LEVEL_HH),
            sw("LSLL100", t, s.reservoir <= RESERVOIR_LL),
            estop,
        )
        return encode_input(
            InputFrame(self.seq, round(t * 1000), values, ok, switches, self.watchdog_tripped)
        )
