"""Nominal, simplified model for controller design and fault detection.

It holds static curves with nameplate values. It has no actuator or sensor lag, no overflow, no reservoir and
no access to the truth model, so a difference between this model and the plant is always present.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

G = 9.81


@dataclass(frozen=True)
class DesignModel:
    area1: float = 0.060
    area2: float = 0.050
    cd_valve: float = 0.62 * 9.7e-4
    valve_r: float = 20.0
    pump_head: float = 8.0
    static_head: float = 1.2
    pump_k: float = 0.90e7
    pipe_k: float = 0.989e7
    density: float = 998.0
    tau_pump: float = 0.8
    tau_valve: float = 1.5
    valve_rate: float = 0.25  # 1/s
    q_max: float = 6.0e-4  # m^3/s, about the flow at full speed

    def pump_flow(self, speed: float) -> float:
        head = self.pump_head * speed * speed - self.static_head
        return math.sqrt(head / (self.pump_k + self.pipe_k)) if head > 0 else 0.0

    def pump_speed(self, q: float) -> float:
        """Speed for a wanted flow (inverse pump and system curve). Zero flow means pump off."""
        if q <= 0:
            return 0.0
        return min(math.sqrt((self.static_head + (self.pump_k + self.pipe_k) * q * q) / self.pump_head), 1.0)

    def pressure(self, speed: float, q: float) -> float:
        return self.density * G * max(self.pump_head * speed * speed - self.pump_k * q * q, 0.0)

    def valve_flow(self, x: float, dh: float) -> float:
        f = (self.valve_r ** min(max(x, 0.0), 1.0) - 1) / (self.valve_r - 1)
        return math.copysign(self.cd_valve * f * math.sqrt(2 * G * abs(dh)), dh)

    def valve_opening(self, q: float, dh: float) -> float:
        """Opening for a wanted flow at the measured level difference (inverse valve law)."""
        if q <= 0 or dh <= 0:
            return 0.0
        f = min(q / (self.cd_valve * math.sqrt(2 * G * max(dh, 0.005))), 1.0)
        return math.log(1 + f * (self.valve_r - 1)) / math.log(self.valve_r)
