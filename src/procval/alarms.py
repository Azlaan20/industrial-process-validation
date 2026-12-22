"""Alarm definitions and life cycle.

An alarm informs the operator. Acknowledging it records that it was seen and changes nothing else. A latched
alarm stays until its condition has gone, it was acknowledged and RESET was given.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .timers import TON


@dataclass(frozen=True)
class AlarmDef:
    id: str
    text: str
    severity: int  # 1 high, 2 medium, 3 low
    trigger: str
    hysteresis: str
    delay: float  # s
    latched: bool
    trips: bool  # takes the state machine to FAULT
    response: str


ALARMS: tuple[AlarmDef, ...] = (
    AlarmDef("LAHH101", "Tank 1 level high-high", 1, "LSHH101 closed", "none (switch)", 0, True, True, "I1 stops the pump, FAULT"),
    AlarmDef("LAHH102", "Tank 2 level high-high", 1, "LSHH102 closed", "none (switch)", 0, True, True, "I2 closes the valve, FAULT"),
    AlarmDef("LAH101", "Tank 1 level high", 2, "LT101 >= 0.80 m", "off below 0.78 m", 1, False, False, "message only"),
    AlarmDef("LAH102", "Tank 2 level high", 2, "LT102 >= 0.80 m", "off below 0.78 m", 1, False, False, "message only"),
    AlarmDef("LAL101", "Tank 1 level low", 3, "LT101 <= 0.10 m after 120 s in RUNNING", "off above 0.12 m", 5, False, False, "message only"),
    AlarmDef("LAL102", "Tank 2 level low", 3, "LT102 <= 0.10 m after 120 s in RUNNING", "off above 0.12 m", 5, False, False, "message only"),
    AlarmDef("LALL100", "Reservoir almost empty", 1, "LSLL100 closed", "none (switch)", 0, True, True, "I3 stops the pump, FAULT"),
    AlarmDef("SENSOR_LEVEL", "Level signal lost", 1, "LT101 or LT102 BAD", "none", 0, True, True, "I6 switches both outputs off, FAULT"),
    AlarmDef("SENSOR_AUX", "Flow, pressure or feedback signal lost", 3, "any other signal BAD", "none", 0.5, False, False, "control goes on without this signal"),
    AlarmDef("COMM_LOST", "Communication timeout", 1, "no valid fresh frame for 1.0 s", "none", 0, True, True, "I4 switches both outputs off, FAULT"),
    AlarmDef("PUMP_FAIL", "Pump does not follow", 1, "expected speed - ST101 > 0.15", "none", 5, True, True, "FAULT, outputs off"),
    AlarmDef("VALVE_FAIL", "Valve does not follow", 1, "|expected position - ZT101| > 0.10", "none", 5, True, True, "FAULT, outputs off"),
    AlarmDef("FLOW_ABNORMAL", "Pump flow too low for its speed", 2, "FT101 < 40 % of the pump curve at ST101 > 0.5", "off above 50 %", 5, False, False, "message only"),
    AlarmDef("DEVIATION", "Level far from its setpoint", 2, "|setpoint - level| > 0.08 m after 120 s in RUNNING", "off below 0.05 m", 60, False, False, "message only"),
    AlarmDef("CONTROLLER", "Controller fault", 1, "error in the scan, or the field device reports a watchdog trip in RUNNING", "none", 0.5, True, True, "FAULT, outputs off"),
    AlarmDef("ESTOP", "Emergency stop", 1, "simulated emergency stop pressed", "none", 0, True, True, "I5 switches both outputs off, FAULT"),
    AlarmDef("DIAGNOSIS", "Fault detection reports a fault", 2, "combined detector active", "off 20 s after the last finding", 0, False, False, "advice only, no effect on outputs"),
)  # fmt: skip
ALARM_IDS: tuple[str, ...] = tuple(a.id for a in ALARMS)


class AlarmState(Enum):
    NORMAL = "normal"
    UNACK = "active, not acknowledged"
    ACKED = "active, acknowledged"
    RTN_UNACK = "gone, not acknowledged"
    LATCHED = "gone, waiting for reset"


@dataclass
class AlarmEvent:
    t: float
    id: str
    change: str  # raised, cleared, acknowledged, reset


class AlarmManager:
    def __init__(self) -> None:
        self._timers = [TON(a.delay) for a in ALARMS]
        self.condition = [False] * len(ALARMS)
        self.active = [False] * len(ALARMS)
        self.unacked = [False] * len(ALARMS)
        self.events: list[AlarmEvent] = []

    def update(self, t: float, conditions: dict[str, bool], armed: bool = True) -> None:
        """Latching works once the controller is armed, as for the interlocks. Before that an alarm of the start
        phase, such as missing data in the first scans, clears by itself."""
        for i, a in enumerate(ALARMS):
            on = self._timers[i].update(conditions[a.id]) if a.delay else conditions[a.id]
            self.condition[i] = on
            if on and not self.active[i]:
                self.active[i] = self.unacked[i] = True
                self.events.append(AlarmEvent(t, a.id, "raised"))
            elif not on and self.active[i] and not (a.latched and armed):
                self.active[i] = False
                self.events.append(AlarmEvent(t, a.id, "cleared"))

    def acknowledge(self, t: float) -> None:
        for i, a in enumerate(ALARMS):
            if self.unacked[i]:
                self.unacked[i] = False
                self.events.append(AlarmEvent(t, a.id, "acknowledged"))

    def reset(self, t: float) -> None:
        for i, a in enumerate(ALARMS):
            if a.latched and self.active[i] and not self.condition[i] and not self.unacked[i]:
                self.active[i] = False
                self.events.append(AlarmEvent(t, a.id, "reset"))

    def state(self, i: int) -> AlarmState:
        if not self.active[i]:
            return AlarmState.RTN_UNACK if self.unacked[i] else AlarmState.NORMAL
        if not self.condition[i] and not self.unacked[i]:
            return AlarmState.LATCHED
        return AlarmState.UNACK if self.unacked[i] else AlarmState.ACKED

    @property
    def trip(self) -> bool:
        return any(act and a.trips for act, a in zip(self.active, ALARMS, strict=True))

    @property
    def active_bits(self) -> int:
        return sum(1 << i for i, x in enumerate(self.active) if x)

    @property
    def unacked_bits(self) -> int:
        return sum(1 << i for i, x in enumerate(self.unacked) if x)
