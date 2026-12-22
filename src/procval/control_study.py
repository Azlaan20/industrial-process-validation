"""Controller comparison: one fixed operating sequence, five controllers, varied plant and noise."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .control import Tuning
from .engine import START_UP, RunConfig, Simulation, TimedCommand
from .faults import Fault
from .metrics import control_cost, recovery_time, step_response
from .stochastic import MISMATCHED, REGIMES
from .supervisor import Command

T_SP1, T_SP2, T_DEMAND, T_END = 300.0, 450.0, 600.0, 780.0
SP1, SP2 = 0.70, 0.48
SEQUENCE = (*START_UP, TimedCommand(T_SP1, Command.SET_SP1, SP1), TimedCommand(T_SP2, Command.SET_SP2, SP2))


def run_control(
    controller: str,
    seed: int = 1,
    regime: str | None = None,
    noise: float = 1.0,
    tuning: Tuning | None = None,
    poll_every: int = 1,
    design: int = 2,
) -> dict[str, Any]:
    """Setpoint step on tank 1, setpoint step on tank 2, demand step. ``regime`` None is the nominal plant."""
    mismatch: dict[str, float] = {}
    if regime is not None:
        rng = np.random.default_rng([seed, 77, list(REGIMES).index(regime)])
        spread = REGIMES[regime]
        mismatch = {k: float(1 + rng.uniform(-spread, spread)) for k in MISMATCHED}
    sim = Simulation(
        RunConfig(
            duration=T_END,
            seed=seed,
            controller=controller,
            noise=noise,
            mismatch=mismatch,
            tuning=tuning,
            poll_every=poll_every,
            design=design,
            commands=SEQUENCE,
            faults=(Fault("demand", T_DEMAND, T_END, 0.62),),
        )
    )
    tr = sim.run()
    t, h1, h2 = tr["t"], tr["true_h1"], tr["true_h2"]
    a = step_response(t, h1, T_SP1, T_SP2, SP1)
    b = step_response(t, h2, T_SP2, T_DEMAND, SP2)
    w = (t >= T_SP1) & (t < T_SP2)
    v = (t >= T_SP2) & (t < T_DEMAND)
    d = t >= T_DEMAND
    out: dict[str, Any] = {
        "controller": controller,
        "seed": seed,
        "regime": regime or "nominal",
        "noise": noise,
        "poll_every": poll_every,
        "final_state": int(tr["state"][-1]),
        **{f"tank1_{k}": x for k, x in vars(a).items()},
        **{f"tank2_{k}": x for k, x in vars(b).items()},
        "interaction_on_2": float(np.abs(h2[w] - 0.40).max()),
        "interaction_on_1": float(np.abs(h1[v] - SP1).max()),
        "disturbance_peak": float(max(np.abs(h2[d] - SP2).max(), np.abs(h1[d] - SP1).max())),
        "recovery_time": max_nan(
            recovery_time(t, h1, T_DEMAND, T_END, SP1), recovery_time(t, h2, T_DEMAND, T_END, SP2)
        ),
        **control_cost(tr, T_SP1, T_END),
    }
    return {k: None if isinstance(x, float) and math.isnan(x) else x for k, x in out.items()}


def max_nan(a: float, b: float) -> float:
    return math.nan if math.isnan(a) or math.isnan(b) else max(a, b)


def run_windup(anti_windup: bool, seed: int = 1, design: int = 2) -> dict[str, Any]:
    """Large setpoint step that drives the pump to its limit for a long time."""
    commands = (
        *START_UP,
        TimedCommand(5.0, Command.SET_SP1, 0.35),
        TimedCommand(250.0, Command.SET_SP1, 0.75),
    )
    sim = Simulation(
        RunConfig(duration=520, seed=seed, anti_windup=anti_windup, commands=commands, design=design)
    )
    tr = sim.run()
    r = step_response(tr["t"], tr["true_h1"], 250.0, 520.0, 0.75)
    return {
        "anti_windup": anti_windup,
        "overshoot": r.overshoot,
        "settling_time": None if math.isnan(r.settling_time) else r.settling_time,
        "saturated_s": control_cost(tr, 250.0, 520.0)["saturated_s"],
        "max_h1": float(tr["true_h1"].max()),
    }
