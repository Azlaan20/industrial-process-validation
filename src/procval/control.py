"""Level controllers. Tuning and derivation: docs/CONTROL_DESIGN.md."""

from __future__ import annotations

from dataclasses import dataclass

from .acquisition import Image
from .design_model import DesignModel

CONTROLLERS = ("open_loop", "on_off", "p", "pi", "pi_ff")


@dataclass
class PI:
    """PI controller with clamped output and back-calculation anti-windup."""

    kc: float
    ti: float  # s; 0 switches the integral off
    lo: float
    hi: float
    anti_windup: bool = True
    integral: float = 0.0
    saturated: bool = False

    def update(self, error: float, feedforward: float, dt: float) -> float:
        raw = self.kc * error + self.integral + feedforward
        out = min(max(raw, self.lo), self.hi)
        self.saturated = out != raw
        if self.ti > 0:
            self.integral += self.kc / self.ti * error * dt
            if self.anti_windup:
                # tracking time constant equal to the integral time
                self.integral += (out - raw) / self.ti * dt
        return out

    def reset(self) -> None:
        self.integral, self.saturated = 0.0, False


@dataclass(frozen=True)
class Tuning:
    """Closed-loop time constants for the SIMC rules for an integrating process, K = 1/A."""

    tc1: float = 12.0  # s, tank 1
    tc2: float = 8.0  # s, tank 2
    theta: float = 2.0  # s, sum of small lags and delays
    nominal_pump: float = 0.62
    nominal_valve: float = 0.58
    weight: float = 0.6  # setpoint weight of the proportional part (two-degree-of-freedom PI)
    band: float = 0.03  # m, half width of the on-off hysteresis


class LevelController:
    """Tank 1 is controlled by the pump, tank 2 by the transfer valve.

    ``pi_ff`` calculates flows and converts them with the inverse pump and valve curves. It adds the measured
    transfer flow to the pump demand and the measured outlet flow to the valve demand. The first term removes the
    interaction between the tanks to first order, the second rejects demand changes early.
    """

    def __init__(
        self,
        kind: str = "pi_ff",
        tuning: Tuning | None = None,
        model: DesignModel | None = None,
        anti_windup: bool = True,
    ) -> None:
        if kind not in CONTROLLERS:
            raise ValueError(f"unknown controller {kind!r}")
        self.kind = kind
        self.tuning = t = tuning or Tuning()
        self.model = m = model or DesignModel()
        kc1, ti1 = m.area1 / (t.tc1 + t.theta), 4 * (t.tc1 + t.theta)
        kc2, ti2 = m.area2 / (t.tc2 + t.theta), 4 * (t.tc2 + t.theta)
        if kind == "pi_ff":
            self.pi1 = PI(kc1, ti1, 0.0, m.q_max, anti_windup)
            self.pi2 = PI(kc2, ti2, 0.0, m.q_max, anti_windup)
        else:
            # Same design, divided by the slope of the actuator curves at the nominal point.
            slope1 = (m.pump_flow(t.nominal_pump + 0.01) - m.pump_flow(t.nominal_pump - 0.01)) / 0.02
            slope2 = (
                m.valve_flow(t.nominal_valve + 0.01, 0.2) - m.valve_flow(t.nominal_valve - 0.01, 0.2)
            ) / 0.02
            integral = kind == "pi"
            self.pi1 = PI(kc1 / slope1, ti1 if integral else 0.0, 0.0, 1.0, anti_windup)
            self.pi2 = PI(kc2 / slope2, ti2 if integral else 0.0, 0.0, 1.0, anti_windup)
        self._ff12 = self._ff_out = 0.0
        self._slow: list[float] | None = None  # low-pass filtered setpoints
        self._pump_on = self._valve_on = False
        self.feedforward_active = False

    def reset(self) -> None:
        """Called on every entry to RUNNING, so nothing wound up while the outputs were off."""
        self.pi1.reset()
        self.pi2.reset()
        self._ff12 = self._ff_out = 0.0
        self._slow = None
        self._pump_on = self._valve_on = False

    @property
    def saturated(self) -> bool:
        return self.pi1.saturated or self.pi2.saturated

    def update(self, img: Image, sp1: float, sp2: float, dt: float) -> tuple[float, float]:
        t, m = self.tuning, self.model
        h1, h2 = img.values["LT101"], img.values["LT102"]
        e1, e2 = sp1 - h1, sp2 - h2
        if self.kind == "open_loop":
            return t.nominal_pump, t.nominal_valve
        if self.kind == "on_off":
            self._pump_on = e1 > (-t.band if self._pump_on else t.band)
            self._valve_on = e2 > (-t.band if self._valve_on else t.band)
            return (0.85 if self._pump_on else 0.0), (0.75 if self._valve_on else 0.0)
        if self.kind != "p":
            # Setpoint weighting, written as a filter with the integral time so that it starts without a bump.
            if self._slow is None:
                self._slow = [h1, h2]
            self._slow[0] += (sp1 - self._slow[0]) * dt / self.pi1.ti
            self._slow[1] += (sp2 - self._slow[1]) * dt / self.pi2.ti
            e1 = t.weight * sp1 + (1 - t.weight) * self._slow[0] - h1
            e2 = t.weight * sp2 + (1 - t.weight) * self._slow[1] - h2
        if self.kind in ("p", "pi"):
            return self.pi1.update(e1, t.nominal_pump, dt), self.pi2.update(e2, t.nominal_valve, dt)
        # Without a usable flow signal its feedforward term fades out and the integral takes over.
        self.feedforward_active = img.good("FT102", "FT103")
        target12 = max(img.values["FT102"], 0.0) if img.good("FT102") else 0.0
        target_out = max(img.values["FT103"], 0.0) if img.good("FT103") else 0.0
        self._ff12 += (target12 - self._ff12) * dt / 1.0
        self._ff_out += (target_out - self._ff_out) * dt / 1.0
        q1 = self.pi1.update(e1, self._ff12, dt)
        q2 = self.pi2.update(e2, self._ff_out, dt)
        return m.pump_speed(q1), m.valve_opening(q2, h1 - h2)
