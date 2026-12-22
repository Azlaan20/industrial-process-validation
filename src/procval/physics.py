"""Process truth model: reservoir, pump, two coupled tanks, control valve and demand valve.

Only the simulation engine and the evaluator may use this module. The controller and the detectors use
``design_model`` instead, which is simpler and knows neither the true parameters nor the true state.

All quantities are in SI units. Equations and assumptions: docs/PROCESS_MODEL.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

G = 9.81  # m/s^2


Q_REF = 3.3e-4  # m^3/s, where the alternative pipe law equals the default one
NEUTRAL_ZERO = ("droop", "taper", "linear_share", "dead_band")
# Plants with other equations, not only other numbers. The controller and the detectors know nothing about them.
VARIANTS: dict[str, dict[str, float]] = {
    "standard": {},
    "piping": {"pipe_exp": 1.75, "linear_share": 0.25, "dead_band": 0.005},
    "vessels": {"taper": 0.4, "droop": 2000.0},
}


@dataclass(frozen=True)
class PlantParams:
    area1: float = 0.060  # m^2, cross-section of tank 1
    area2: float = 0.050  # m^2, cross-section of tank 2
    height: float = 1.0  # m, rim of both tanks
    cd: float = 0.62  # discharge coefficient of all orifices
    valve_area: float = 9.7e-4  # m^2, fully open transfer valve
    valve_r: float = 20.0  # rangeability of the equal-percentage characteristic
    outlet_area: float = 3.45e-4  # m^2, fully open demand valve
    pump_head: float = 8.0  # m, shut-off head at full speed
    pump_k: float = 0.90e7  # s^2/m^5, internal loss of the pump curve
    pipe_k: float = 0.989e7  # s^2/m^5, loss of the feed line
    static_head: float = 1.2  # m, lift from the reservoir to the tank inlet
    tau_pump: float = 0.8  # s
    tau_valve: float = 1.5  # s
    valve_rate: float = 0.25  # 1/s, largest valve speed
    density: float = 998.0  # kg/m^3, water at about 20 degC
    reservoir0: float = 0.130  # m^3, initial reservoir content
    reservoir_min: float = 0.005  # m^3, below this the pump draws air
    weir: float = 1.0  # m^1.5/s, overflow coefficient
    dh_eps: float = 1.0e-3  # m, smooths the valve law around zero head
    # Structural differences, all neutral by default. See VARIANTS.
    pipe_exp: float = 2.0  # exponent of the loss of the feed line, equal to the default law at 0.33 L/s
    droop: float = 0.0  # m per (m^3/s), linear part of the pump curve at full speed
    taper: float = 0.0  # 1/m, both tanks get wider with the level: area * (1 + taper * (h - 0.5))
    linear_share: float = 0.0  # share of a linear valve characteristic
    dead_band: float = 0.0  # the valve positioner ignores smaller differences

    def __post_init__(self) -> None:
        for name, value in self.__dict__.items():
            if not math.isfinite(value) or value < 0 or (value == 0 and name not in NEUTRAL_ZERO):
                raise ValueError(f"{name} must be a positive number, got {value!r}")
        if self.valve_r <= 1:
            raise ValueError("valve_r must be larger than 1")
        if self.taper >= 2:
            raise ValueError("taper must be smaller than 2")

    def scaled(self, factors: dict[str, float]) -> PlantParams:
        """Copy with some parameters multiplied, used for model mismatch."""
        unknown = set(factors) - set(self.__dict__)
        if unknown:
            raise ValueError(f"unknown plant parameters: {sorted(unknown)}")
        return replace(self, **{k: getattr(self, k) * f for k, f in factors.items()})


@dataclass(frozen=True)
class PlantInputs:
    """Held constant over one integration step."""

    pump_cmd: float = 0.0  # 0..1, speed command
    valve_cmd: float = 0.0  # 0..1, opening command
    demand: float = 0.5  # 0..1, opening of the demand valve
    inflow2: float = 0.0  # m^3/s, unmeasured flow into (+) or out of (-) tank 2
    leak1: float = 0.0  # m^2, leak area at the bottom of tank 1
    leak2: float = 0.0  # m^2, leak area at the bottom of tank 2
    pump_gain: float = 1.0  # 1 = healthy; scales the shut-off head
    valve_speed: float = 1.0  # 1 = healthy; scales the valve response
    valve_stuck: bool = False
    pump_tripped: bool = False


@dataclass(frozen=True)
class PlantState:
    h1: float = 0.0  # m
    h2: float = 0.0  # m
    speed: float = 0.0  # 0..1
    valve: float = 0.0  # 0..1
    reservoir: float = 0.130  # m^3
    lost: float = 0.0  # m^3, leaked or overflowed since the start
    added: float = 0.0  # m^3, net unmeasured inflow since the start


@dataclass(frozen=True)
class Flows:
    q_in: float
    q12: float
    q_out: float
    q_leak: float
    q_over: float
    q_dist: float
    pressure: float


def valve_characteristic(x: float, r: float) -> float:
    """Modified equal-percentage characteristic with f(0) = 0 and f(1) = 1."""
    return float((r ** min(max(x, 0.0), 1.0) - 1.0) / (r - 1.0))


def pump_flow(p: PlantParams, speed: float, gain: float = 1.0) -> float:
    """Intersection of the pump curve (affinity laws) and the system curve. A check valve blocks backflow."""
    head = gain * p.pump_head * speed * speed - p.static_head
    q = math.sqrt(head / (p.pump_k + p.pipe_k)) if head > 0 else 0.0
    if q > 0 and (p.pipe_exp != 2.0 or p.droop > 0):
        c, n = p.pipe_k * Q_REF ** (2 - p.pipe_exp), p.pipe_exp
        for _ in range(4):  # Newton steps on a monotonic function
            f = p.pump_k * q * q + p.droop * speed * q + c * q**n - head
            q = max(q - f / (2 * p.pump_k * q + p.droop * speed + n * c * q ** (n - 1)), 1e-9)
    return q


def flows(p: PlantParams, s: PlantState, u: PlantInputs) -> Flows:
    q_in = pump_flow(p, s.speed, u.pump_gain) if s.reservoir > p.reservoir_min else 0.0
    pressure = (
        p.density
        * G
        * max(u.pump_gain * p.pump_head * s.speed**2 - p.droop * s.speed * q_in - p.pump_k * q_in**2, 0.0)
    )
    dh = s.h1 - s.h2
    root = math.sqrt(2 * G)
    q12 = (
        p.cd
        * p.valve_area
        * ((1 - p.linear_share) * valve_characteristic(s.valve, p.valve_r) + p.linear_share * s.valve)
        * root
        * dh
        / (dh * dh + p.dh_eps**2) ** 0.25
    )
    r1, r2 = math.sqrt(max(s.h1, 0.0)), math.sqrt(max(s.h2, 0.0))
    q_out = p.cd * p.outlet_area * u.demand * root * r2
    q_leak = p.cd * root * (u.leak1 * r1 + u.leak2 * r2)
    over1 = p.weir * max(s.h1 - p.height, 0.0) ** 1.5
    over2 = p.weir * max(s.h2 - p.height, 0.0) ** 1.5
    q_dist = u.inflow2 if (u.inflow2 >= 0 or s.h2 > 0.005) else 0.0
    return Flows(q_in, q12, q_out, q_leak, over1 + over2, q_dist, pressure)


def _derivative(p: PlantParams, s: PlantState, u: PlantInputs) -> tuple[float, ...]:
    f = flows(p, s, u)
    root = math.sqrt(2 * G)
    leak1 = p.cd * root * u.leak1 * math.sqrt(max(s.h1, 0.0))
    leak2 = f.q_leak - leak1
    over1 = p.weir * max(s.h1 - p.height, 0.0) ** 1.5
    over2 = f.q_over - over1
    target = 0.0 if u.pump_tripped else min(max(u.pump_cmd, 0.0), 1.0)
    d_speed = (target - s.speed) / p.tau_pump
    if u.valve_stuck or abs(min(max(u.valve_cmd, 0.0), 1.0) - s.valve) < p.dead_band:
        d_valve = 0.0
    else:
        rate = p.valve_rate * u.valve_speed
        d_valve = (min(max(u.valve_cmd, 0.0), 1.0) - s.valve) * u.valve_speed / p.tau_valve
        d_valve = min(max(d_valve, -rate), rate)
    return (
        (f.q_in - f.q12 - leak1 - over1) / (p.area1 * (1 + p.taper * (s.h1 - 0.5))),
        (f.q12 + f.q_dist - f.q_out - leak2 - over2) / (p.area2 * (1 + p.taper * (s.h2 - 0.5))),
        d_speed,
        d_valve,
        f.q_out - f.q_in,
        f.q_leak + f.q_over,
        f.q_dist,
    )


def step(p: PlantParams, s: PlantState, u: PlantInputs, dt: float) -> PlantState:
    """One step of the classical fourth-order Runge-Kutta method."""
    x = (s.h1, s.h2, s.speed, s.valve, s.reservoir, s.lost, s.added)

    def shifted(k: tuple[float, ...], c: float) -> PlantState:
        return PlantState(*[a + c * b for a, b in zip(x, k, strict=True)])

    k1 = _derivative(p, s, u)
    k2 = _derivative(p, shifted(k1, dt / 2), u)
    k3 = _derivative(p, shifted(k2, dt / 2), u)
    k4 = _derivative(p, shifted(k3, dt), u)
    return PlantState(
        *[a + dt / 6 * (b + 2 * c + 2 * d + e) for a, b, c, d, e in zip(x, k1, k2, k3, k4, strict=True)]
    )


def total_volume(p: PlantParams, s: PlantState) -> float:
    """Constant in time up to rounding: contents, plus losses, minus what was added from outside."""

    def content(area: float, h: float) -> float:
        return area * (h + p.taper * (h * h - h) / 2)

    return content(p.area1, s.h1) + content(p.area2, s.h2) + s.reservoir + s.lost - s.added
