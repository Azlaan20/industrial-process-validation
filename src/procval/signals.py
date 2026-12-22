"""Signal list: tags, units, ranges and quality codes. Single source for registers, telemetry and the HMI."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Quality(IntEnum):
    GOOD = 0
    HELD = 1  # last good value, not older than the hold time
    BAD = 2  # do not use


@dataclass(frozen=True)
class SignalDef:
    tag: str
    text: str
    unit: str
    lo: float  # plausible range, SI
    hi: float
    noise: float  # standard deviation of the sensor noise
    tau: float  # s, sensor lag
    delay: int  # scans, transport delay
    critical: bool  # loss of this signal stops the process


SIGNALS: tuple[SignalDef, ...] = (
    SignalDef("LT101", "Level tank 1", "m", -0.02, 1.10, 0.8e-3, 0.2, 0, True),
    SignalDef("LT102", "Level tank 2", "m", -0.02, 1.10, 0.8e-3, 0.2, 0, True),
    SignalDef("FT101", "Pump flow", "m3/s", -5e-5, 1.0e-3, 3.0e-6, 0.3, 2, False),
    SignalDef("FT102", "Transfer flow", "m3/s", -8e-4, 1.2e-3, 3.0e-6, 0.3, 2, False),
    SignalDef("FT103", "Outlet flow", "m3/s", -5e-5, 1.0e-3, 3.0e-6, 0.3, 2, False),
    SignalDef("PT101", "Pump discharge pressure", "Pa", -2e3, 1.2e5, 300.0, 0.1, 0, False),
    SignalDef("ST101", "Pump speed", "1", -0.02, 1.05, 1.0e-3, 0.05, 0, False),
    SignalDef("ZT101", "Valve position", "1", -0.02, 1.05, 1.0e-3, 0.05, 0, False),
)
TAGS: tuple[str, ...] = tuple(s.tag for s in SIGNALS)
BY_TAG: dict[str, SignalDef] = {s.tag: s for s in SIGNALS}

# Limits of the process. Switches are separate instruments and do not use the level transmitters.
LEVEL_HH = 0.90
LEVEL_H = 0.80
LEVEL_L = 0.10
LEVEL_LL = 0.05
RESERVOIR_LL = 0.015  # m^3
SETPOINT_MIN = 0.15
SETPOINT_MAX = 0.75


@dataclass
class Switches:
    lshh101: bool = False
    lshh102: bool = False
    lsll100: bool = False  # reservoir almost empty
    estop: bool = False


@dataclass
class InputFrame:
    """One sample as sent by the field device."""

    seq: int
    t_ms: int
    values: dict[str, float]
    ok: dict[str, bool]
    switches: Switches = field(default_factory=Switches)
    watchdog_tripped: bool = False


@dataclass
class OutputFrame:
    seq: int = 0
    pump: float = 0.0
    valve: float = 0.0
    enable: bool = False
