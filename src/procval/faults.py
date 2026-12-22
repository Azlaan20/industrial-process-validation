"""Fault definitions with ground truth, and the injector that applies them inside the simulation."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from .physics import PlantInputs, PlantParams
from .signals import BY_TAG, TAGS

SENSOR_KINDS = (
    "bias", "drift", "stuck", "saturation", "noise", "dropout", "loss", "scale", "invalid",
)  # fmt: skip
ACTUATOR_KINDS = ("pump_degradation", "pump_limit", "pump_trip", "valve_slow", "valve_stuck")
PROCESS_KINDS = ("leak1", "leak2", "inflow2", "valve_fouling", "demand")
COMM_KINDS = ("comm_delay", "comm_drop", "comm_duplicate", "comm_reorder", "comm_corrupt", "comm_interrupt")
SWITCH_KINDS = ("switch_off", "switch_on")  # a level switch that never reports, or always reports
SWITCHES = ("LSHH101", "LSHH102", "LSLL100")
SOFTWARE_KINDS = ("controller_restart", "historian_down", "analytics_crash", "estop")
# A changed demand is normal operation. Every other kind counts as a fault.
DISTURBANCE_KINDS = ("demand",)
ALL_KINDS = SENSOR_KINDS + ACTUATOR_KINDS + PROCESS_KINDS + SWITCH_KINDS + COMM_KINDS + SOFTWARE_KINDS


@dataclass(frozen=True)
class Fault:
    """``magnitude`` is in SI units or a factor, see docs/FAULT_MODEL.md. Active in start <= t < end."""

    kind: str
    start: float
    end: float
    magnitude: float = 0.0
    target: str = ""

    def __post_init__(self) -> None:
        if self.kind not in ALL_KINDS:
            raise ValueError(f"unknown fault kind {self.kind!r}")
        if not (math.isfinite(self.start) and math.isfinite(self.end) and 0 <= self.start < self.end):
            raise ValueError("a fault needs 0 <= start < end")
        if not math.isfinite(self.magnitude):
            raise ValueError("magnitude must be finite")
        if self.kind in SENSOR_KINDS and self.target not in BY_TAG:
            raise ValueError(f"sensor fault needs a sensor tag, got {self.target!r}")
        if self.kind in SWITCH_KINDS and self.target not in SWITCHES:
            raise ValueError(f"switch fault needs a level switch, got {self.target!r}")

    @property
    def label(self) -> str:
        return f"{self.kind}:{self.target}" if self.target else self.kind

    def active(self, t: float) -> bool:
        return self.start <= t < self.end

    @staticmethod
    def from_dict(d: dict[str, Any]) -> Fault:
        return Fault(
            str(d["kind"]),
            float(d["start"]),
            float(d["end"]),
            float(d.get("magnitude", 0)),
            str(d.get("target", "")),
        )


class Injector:
    """Applies the active faults. Each random effect has its own seeded generator."""

    def __init__(self, faults: Iterable[Fault], rng: np.random.Generator) -> None:
        self.faults = tuple(faults)
        self._rng = rng
        self._frozen: dict[Fault, float] = {}
        self._sensor = {
            t: tuple(f for f in self.faults if f.target == t and f.kind in SENSOR_KINDS) for t in TAGS
        }

    def active(self, t: float, kind: str) -> Fault | None:
        for f in self.faults:
            if f.kind == kind and f.start <= t < f.end:
                return f
        return None

    def sensor(self, tag: str, t: float, value: float) -> tuple[float, bool]:
        """Changed reading and the device's own quality bit."""
        ok = True
        for f in self._sensor[tag]:
            if not f.start <= t < f.end:
                continue
            k = f.kind
            if k == "bias":
                value += f.magnitude
            elif k == "drift":
                value += f.magnitude * (t - f.start)
            elif k == "scale":
                value *= f.magnitude
            elif k == "stuck":
                value = self._frozen.setdefault(f, value)
            elif k == "saturation":
                value = BY_TAG[tag].hi * 0.999
            elif k == "noise":
                value += f.magnitude * BY_TAG[tag].noise * float(self._rng.standard_normal())
            elif k == "dropout":
                ok = float(self._rng.random()) >= f.magnitude and ok
            elif k == "loss":
                value, ok = BY_TAG[tag].lo, False
            elif k == "invalid":  # the device claims a good reading but sends an impossible value
                value = BY_TAG[tag].hi * 2
        return value, ok

    def switch(self, tag: str, t: float, value: bool) -> bool:
        for f in self.faults:
            if f.kind in SWITCH_KINDS and f.target == tag and f.start <= t < f.end:
                value = f.kind == "switch_on"
        return value

    def plant(self, t: float, p: PlantParams, u: PlantInputs) -> tuple[PlantParams, PlantInputs]:
        for f in self.faults:
            if not f.start <= t < f.end:
                continue
            k, m = f.kind, f.magnitude
            if k == "pump_degradation":
                u = replace(u, pump_gain=m)
            elif k == "pump_limit":
                u = replace(u, pump_cmd=min(u.pump_cmd, m))
            elif k == "pump_trip":
                u = replace(u, pump_tripped=True)
            elif k == "valve_slow":
                u = replace(u, valve_speed=m)
            elif k == "valve_stuck":
                u = replace(u, valve_stuck=True)
            elif k == "leak1":
                u = replace(u, leak1=m)
            elif k == "leak2":
                u = replace(u, leak2=m)
            elif k == "inflow2":
                u = replace(u, inflow2=m)
            elif k == "demand":
                u = replace(u, demand=m)
            elif k == "valve_fouling":
                p = replace(p, valve_area=p.valve_area * m)
        return p, u


def leak_area(flow_at_half_metre: float) -> float:
    """Leak area that lets the given flow (m^3/s) out at a level of 0.5 m."""
    return flow_at_half_metre / (0.62 * math.sqrt(2 * 9.81 * 0.5))
