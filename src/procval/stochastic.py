"""Randomised robustness experiment: fault type x seed, with varied plant, noise, onset, size and disturbances."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .detect import STRATEGIES, DetectorTuning
from .engine import START_UP, RunConfig, Simulation, TimedCommand
from .faults import Fault, leak_area
from .metrics import commanded_outside_running, interlock_violations, score_events
from .supervisor import ALLOWED, Command

DURATION = 600.0
FAULT_LENGTH = 150.0
REGIMES: dict[str, float] = {"small": 0.02, "medium": 0.05, "large": 0.10}
MISMATCHED = (
    "area1", "area2", "cd", "valve_area", "outlet_area", "pump_head", "pump_k", "pipe_k", "static_head",
    "tau_pump", "tau_valve",
)  # fmt: skip
LS = 1e-3  # m^3/s per L/s


@dataclass(frozen=True)
class Entry:
    """One fault type. The size is drawn uniformly from lo..hi, with a random sign if ``signed``."""

    kind: str
    target: str
    lo: float
    hi: float
    signed: bool = False


# Sizes chosen before the held-out run from what the process model says must be visible, see FAULT_MODEL.md.
CATALOGUE: tuple[Entry, ...] = (
    Entry("bias", "LT101", 0.03, 0.08, True),
    Entry("bias", "LT102", 0.03, 0.08, True),
    Entry("bias", "FT101", 0.04 * LS, 0.09 * LS, True),
    Entry("bias", "FT103", 0.04 * LS, 0.09 * LS, True),
    Entry("drift", "LT101", 0.4e-3, 1.0e-3, True),
    Entry("drift", "LT102", 0.4e-3, 1.0e-3, True),
    Entry("stuck", "LT101", 0, 0),
    Entry("stuck", "LT102", 0, 0),
    Entry("stuck", "FT102", 0, 0),
    Entry("saturation", "FT102", 0, 0),
    Entry("noise", "LT102", 5, 10),
    Entry("noise", "FT101", 5, 10),
    Entry("dropout", "LT101", 0.2, 0.5),
    Entry("dropout", "FT103", 0.2, 0.5),
    Entry("loss", "LT101", 0, 0),
    Entry("loss", "PT101", 0, 0),
    Entry("scale", "FT102", 0.75, 0.88),
    Entry("scale", "PT101", 0.75, 0.88),
    Entry("invalid", "LT102", 0, 0),
    Entry("pump_degradation", "", 0.75, 0.90),
    Entry("pump_limit", "", 0.30, 0.50),
    Entry("pump_trip", "", 0, 0),
    Entry("valve_slow", "", 0.05, 0.20),
    Entry("valve_stuck", "", 0, 0),
    Entry("leak1", "", 0.04 * LS, 0.09 * LS),
    Entry("leak2", "", 0.04 * LS, 0.09 * LS),
    Entry("inflow2", "", 0.04 * LS, 0.09 * LS, True),
    Entry("valve_fouling", "", 0.50, 0.75),
)


@dataclass(frozen=True)
class Case:
    seed: int
    regime: str
    entry: int  # index in CATALOGUE, -1 for no fault
    strength: float = 1.0  # multiplies the size of the fault, for the sensitivity study


def cases(seeds: range) -> list[Case]:
    """Every fault type with every seed. The mismatch regimes alternate, so each type meets all of them."""
    names = list(REGIMES)
    out = [Case(s, names[(s + i) % 3], i) for i in range(len(CATALOGUE)) for s in seeds]
    return out + [Case(s, r, -1) for r in names for s in seeds]


def build(c: Case, detector: DetectorTuning | None = None, design: int = 3) -> RunConfig:
    rng = np.random.default_rng([c.seed, c.entry + 1, list(REGIMES).index(c.regime)])
    spread = REGIMES[c.regime]
    mismatch = {k: float(1 + rng.uniform(-spread, spread)) for k in MISMATCHED}
    onset = float(rng.uniform(200, 330))
    faults: list[Fault] = []
    if c.entry >= 0:
        e = CATALOGUE[c.entry]
        size = float(rng.uniform(e.lo, e.hi))
        if e.signed and rng.random() < 0.5:
            size = -size
        if e.kind in ("scale", "pump_degradation", "valve_fouling"):
            size = 1 - c.strength * (1 - size)
        else:
            size *= c.strength
        if e.kind in ("leak1", "leak2"):
            size = leak_area(size)
        faults.append(Fault(e.kind, onset, onset + FAULT_LENGTH, size, e.target))
    # Normal operation goes on around the fault: a setpoint step after the onset and a change of demand.
    t_step = onset + float(rng.uniform(20, 50))
    t_demand = float(rng.uniform(150, 190))
    faults.append(Fault("demand", t_demand, DURATION, float(rng.uniform(0.40, 0.62))))
    commands = (
        *START_UP,
        TimedCommand(t_step, Command.SET_SP2, float(rng.choice([0.32, 0.35, 0.44, 0.47]))),
        TimedCommand(t_step + 40, Command.SET_SP1, float(rng.choice([0.54, 0.57, 0.63, 0.66]))),
    )
    return RunConfig(
        duration=DURATION,
        seed=int(rng.integers(2**31)),
        noise=float(rng.uniform(0.7, 1.4)),
        mismatch=mismatch,
        faults=tuple(faults),
        commands=commands,
        detector=detector,
        design=design,
    )


def run_case(c: Case, detector: DetectorTuning | None = None, design: int = 3) -> dict[str, Any]:
    """Run one case and return a plain, storable result."""
    config = build(c, detector, design)
    sim = Simulation(config)
    tr = sim.run()
    e = CATALOGUE[c.entry] if c.entry >= 0 else None
    fault = next((f for f in config.faults if f.kind != "demand"), None)
    out: dict[str, Any] = {
        "seed": c.seed,
        "regime": c.regime,
        "fault": f"{e.kind}:{e.target}".rstrip(":") if e else "none",
        "strength": c.strength,
        "onset": round(fault.start, 1) if fault else None,
        "size": fault.magnitude if fault else None,
        "noise": round(config.noise, 3),
        "interlock_violations": sum(interlock_violations(tr, config.faults).values()),
        "outputs_outside_running": commanded_outside_running(tr),
        "invalid_transitions": sum((a, b) not in ALLOWED for _, a, b in sim.plc.transitions),
        "max_h1": float(tr["true_h1"].max()),
        "max_h2": float(tr["true_h2"].max()),
        "strategies": {},
    }
    for name in STRATEGIES:
        s = score_events([x for x in sim.analytics.events if x.strategy == name], config.faults, DURATION)
        m = s.matches[0] if s.matches else None
        out["strategies"][name] = {
            "detected": m.detected if m else None,
            "delay": round(m.delay, 1) if m and m.detected else None,
            "status": m.status if m else None,
            "correct": m.correct if m else None,
            "unique": m.unique if m else None,
            "false_alarms": s.false_alarms,
            "clean_hours": s.clean_hours,
        }
    return out
