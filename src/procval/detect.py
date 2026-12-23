"""Fault detection and isolation from operational data. Methods, thresholds and signatures: docs/FAULT_MODEL.md.

Three strategies run side by side on the same data:
``threshold``  limits on single signals, the baseline
``residual``   CUSUM on differences between signals and the simple design model
``combined``   residual, plus checks on the signals themselves, plus lost signals
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from enum import Enum

from .acquisition import Image
from .design_model import DesignModel, G
from .signals import BY_TAG, TAGS, Quality
from .supervisor import State
from .timers import SCAN_S, TON

STRATEGIES = ("threshold", "residual", "combined")
LEVELS_FLOWS = ("LT101", "LT102", "FT101", "FT102", "FT103", "PT101", "ST101", "ZT101")


class Status(Enum):
    DETECTED = "fault detected"
    SUSPECTED = "fault suspected"
    ISOLATED = "fault isolated"
    NOT_IDENTIFIABLE = "fault not identifiable"
    UNAVAILABLE = "measurement unavailable"


@dataclass(frozen=True)
class DetectorTuning:
    """Set on development and detector-tuning runs only."""

    observer: float = 1 / 40  # 1/s, gain of the volume balance observers
    # residual scale: one unit is about the largest deviation seen without a fault
    scale: tuple[float, ...] = (0.011, 0.011, 2.2e-5, 2.8e-5, 3.5e3, 0.06, 0.05)
    learn_from: float = 60.0  # s in RUNNING, start of the commissioning window
    learn_to: float = 120.0
    learn_limit: float = 0.25  # largest correction that commissioning may learn
    unlearned: float = 3.0  # the curve residuals count this much less before commissioning
    k: float = 1.0  # CUSUM allowance, in units
    h: float = 5.0  # CUSUM limit, in units x seconds
    stuck_scans: int = 30
    noise_ratio: float = 3.0
    window: int = 50  # scans
    hold_off: float = 20.0  # s without evidence that ends an event
    settle: float = 120.0  # s after entry to RUNNING before the level limits count
    deviation: float = 0.05  # m
    deviation_delay: float = 30.0  # s
    design: int = (
        3  # 1: rules of the first scored evaluation. Everything below belongs to design 2 and later.
    )
    slow_speed: float = 0.15  # relative speed of the slow valve that is compared with the healthy one
    slow_noise: float = 0.006  # allowance for a healthy valve that differs from the design model
    slow_h: float = 40.0
    fine_scale: float = 1.2e3  # Pa, scale of the pump head once it has been learned
    fine_h: float = 20.0
    fine_error: float = 0.05
    learn_limit_2: float = 0.4
    # The design model is trusted less when the plant moves away from the point where it was commissioned.
    area_error: float = 0.12  # share of the level change that a wrong tank area may explain
    curve_error: tuple[float, float, float] = (0.12, 0.35, 0.2)  # share of the change since commissioning
    # Design 3: a low pump pressure is a worn pump or a wrong transmitter. Only wear also costs flow.
    wear_scale: float = 1.0e-5  # m^3/s, spread of the filtered flow residual
    wear_h: float = 20.0  # log likelihood ratio that decides


@dataclass
class Event:
    strategy: str
    start: float
    end: float | None = None
    evidence: list[tuple[float, str]] = field(default_factory=list)
    design: int = 3

    def diagnosis(self, until: float = math.inf) -> tuple[Status, tuple[str, ...]]:
        return isolate({e for t, e in self.evidence if t <= until}, self.design)


def _sensor(tag: str) -> tuple[str, ...]:
    return tuple(f"{k}:{tag}" for k in ("bias", "drift", "scale"))


def isolate(evidence: set[str], design: int = 3) -> tuple[Status, tuple[str, ...]]:
    """Map evidence to causes. Several causes with the same signature are all returned."""
    for prefix, kinds, status in (
        ("LOST", ("loss", "dropout", "invalid"), Status.UNAVAILABLE),
        ("STUCK", ("stuck",), Status.ISOLATED),
        ("TOP", ("saturation",), Status.ISOLATED),
        ("NOISE", ("noise",), Status.ISOLATED),
    ):
        tags = sorted(e.split(":")[1] for e in evidence if e.startswith(prefix + ":"))
        if len(tags) == 1:
            return status, tuple(f"{k}:{tags[0]}" for k in kinds)
        if len(tags) > 1:
            return Status.DETECTED, ()
    r = {e[:2] for e in evidence if e[0] == "R"}
    if "R7" in r:
        if r & {"R3", "R5"}:
            return Status.ISOLATED, _sensor("ST101")
        return Status.NOT_IDENTIFIABLE, ("pump_trip", "pump_limit")
    if "R6" in r:
        if "R4" in r:
            return Status.ISOLATED, _sensor("ZT101")
        return Status.NOT_IDENTIFIABLE, ("valve_stuck", "valve_slow")
    if "R1" in r and "R3" in r:
        return Status.ISOLATED, _sensor("FT101")
    if "R1" in r and "R2" in r:
        return Status.ISOLATED, _sensor("FT102")
    if "R3" in r:
        if design >= 2 and "R5" not in r:  # a worn pump also loses pressure, a wrong flow meter hardly does
            return Status.NOT_IDENTIFIABLE, ("pump_degradation", *_sensor("FT101"))
        return Status.ISOLATED, ("pump_degradation",)
    if r & {"R1", "R2"} and "R4" in r:
        level = _sensor("LT101" if "R1" in r else "LT102")
        if (
            design >= 2
        ):  # the other balance would tell a wrong transfer flow from a wrong level, but it is slow
            return Status.NOT_IDENTIFIABLE, (*level, *_sensor("FT102"))
        return Status.ISOLATED, level
    if r == {"R1"}:
        return Status.SUSPECTED, ("leak1", *_sensor("LT101"))
    if r == {"R2"}:
        return Status.NOT_IDENTIFIABLE, ("leak2", "inflow2", *_sensor("FT103"), *_sensor("LT102"))
    if r == {"R4"}:
        return Status.SUSPECTED, ("valve_fouling",)
    if design >= 3 and r <= {"R5"} and evidence & {"R5-", "F5-"}:  # low pressure and no other clear sign
        if "WEAR" in evidence:
            return Status.ISOLATED, ("pump_degradation",)
        if "NO_WEAR" not in evidence:
            return Status.NOT_IDENTIFIABLE, ("pump_degradation", *_sensor("PT101"))
    if r == {"R5"} or (not r and any(e.startswith("F5") for e in evidence)):
        return Status.ISOLATED, _sensor("PT101")
    return Status.DETECTED, ()


class Cusum:
    """Two-sided cumulative sum of a scaled residual, in units x seconds."""

    def __init__(self) -> None:
        self.hi = self.lo = 0.0

    def update(self, z: float, k: float, h: float) -> bool:
        cap = 2 * h  # so the alarm also ends in finite time
        self.hi = min(max(self.hi + (z - k) * SCAN_S, 0.0), cap)
        self.lo = min(max(self.lo + (-z - k) * SCAN_S, 0.0), cap)
        return self.hi > h or self.lo > h

    def reset(self) -> None:
        self.hi = self.lo = 0.0


class Analytics:
    def __init__(self, tuning: DetectorTuning | None = None, model: DesignModel | None = None) -> None:
        self.t = tuning or DetectorTuning()
        self.m = model or DesignModel()
        self.residuals = [0.0] * 7  # in units of their scale, for the HMI and the plots
        self.events: list[Event] = []
        self._open: dict[str, Event | None] = dict.fromkeys(STRATEGIES)
        self._last: dict[str, float] = dict.fromkeys(STRATEGIES, -1e9)
        self._cusum = [Cusum() for _ in range(7)]
        self._h_hat: list[float] | None = None
        self._f3 = self._f4 = self._f5 = 0.0
        self._pump_lag = self._valve_lag = self._slow_lag = 0.0
        self._slow_sum = 0.0
        self._fine = Cusum()
        self._wear = 0.0
        self.gain = [1.0, 1.0, 1.0]  # learned correction of pump curve, valve law and pump head
        self.learned = False
        self._sums = [[0.0, 0.0] for _ in range(3)]
        self._count = 0
        self._point = [0.0, 0.0, 0.0]  # flow, transfer flow and pressure at commissioning
        self._band = [0.0, 0.0]  # m, level error that a wrong tank area may cause now
        self._valve_history: deque[float] = deque([0.0] * 6, maxlen=6)
        self._speed_history: deque[float] = deque([0.0] * 6, maxlen=6)
        self._head_history: deque[float] = deque([0.0] * 6, maxlen=6)
        self._prev = dict.fromkeys(TAGS, math.nan)
        self._same = dict.fromkeys(TAGS, 0)
        self._step = dict.fromkeys(TAGS, 0.0)
        self._power = dict.fromkeys(TAGS, 0.0)
        self._lost: dict[str, deque[bool]] = {t: deque(maxlen=100) for t in TAGS}
        self._level_past: deque[tuple[float, float]] = deque(maxlen=11)
        self._running = 0.0
        self._timers = {
            "DEV": TON(self.t.deviation_delay),
            "LIMIT": TON(2.0),
            "RATE": TON(0.3),
            "PUMP": TON(5.0),
            "VALVE": TON(5.0),
            "FLOW": TON(5.0),
        }

    def active(self, strategy: str = "combined") -> bool:
        return self._open[strategy] is not None

    def current(self, strategy: str = "combined") -> Event | None:
        return self._open[strategy]

    def update(self, img: Image, pump: float, valve: float, sp: list[float], state: State) -> None:
        self._running = self._running + SCAN_S if state == State.RUNNING else 0.0
        if not img.comm_ok:  # communication has its own alarm; without data there is nothing to judge
            self._restart()
            evidence_s: set[str] = set()
            evidence_r: set[str] = set()
            evidence_t: set[str] = set()
        else:
            lost = self._lost_signals(img)
            evidence_t = self._threshold(img, pump, valve, sp) | lost
            evidence_r = self._residual(img, pump, valve) | lost
            evidence_s = self._signal_checks(img) if img.fresh else set()
        self._track("threshold", img.t, evidence_t)
        self._track("residual", img.t, evidence_r)
        self._track("combined", img.t, evidence_r | evidence_s)

    def _track(self, name: str, t: float, evidence: set[str]) -> None:
        ev = self._open[name]
        if evidence:
            self._last[name] = t
            if ev is None:
                ev = self._open[name] = Event(name, t, design=self.t.design)
                self.events.append(ev)
            known = {e for _, e in ev.evidence}
            ev.evidence += [(t, e) for e in sorted(evidence - known)]
        elif ev is not None and t - self._last[name] > self.t.hold_off:
            ev.end = t
            self._open[name] = None

    def _restart(self) -> None:
        self._h_hat = None
        for c in self._cusum:
            c.reset()
        self._same = dict.fromkeys(TAGS, 0)
        self._fine.reset()
        self._slow_sum = self._wear = 0.0
        self._band = [0.0, 0.0]

    def _lost_signals(self, img: Image) -> set[str]:
        out = set()
        for tag in TAGS:
            d = self._lost[tag]
            if img.fresh:
                d.append(img.quality[tag] is not Quality.GOOD)
            if img.quality[tag] is Quality.BAD or sum(d) >= 5:
                out.add(f"LOST:{tag}")
        return out

    def _threshold(self, img: Image, pump: float, valve: float, sp: list[float]) -> set[str]:
        v, g, t = img.values, img.good, self._timers
        out: set[str] = set()
        h = (v["LT101"], v["LT102"])
        judge = g("LT101", "LT102") and self._running > self.t.settle
        if t["LIMIT"].update(judge and (min(h) < 0.08 or max(h) > 0.82)):
            out.add("LIMIT")
        if t["DEV"].update(judge and max(abs(sp[0] - h[0]), abs(sp[1] - h[1])) > self.t.deviation):
            out.add("DEVIATION")
        self._level_past.append(h)
        past = self._level_past[0]
        rate = max(abs(h[0] - past[0]), abs(h[1] - past[1])) / (max(len(self._level_past) - 1, 1) * SCAN_S)
        if t["RATE"].update(judge and rate > 0.03):
            out.add("RATE")
        if self.t.design >= 2:  # where a healthy drive is by now. The raw command alarms at every start.
            pump, valve = self._pump_lag, self._valve_lag
        if t["PUMP"].update(g("ST101") and abs(pump - v["ST101"]) > 0.10):
            out.add("PUMP_FEEDBACK")
        if t["VALVE"].update(g("ZT101") and abs(valve - v["ZT101"]) > 0.10):
            out.add("VALVE_FEEDBACK")
        low = g("ST101", "FT101") and v["ST101"] > 0.5 and v["FT101"] < 0.5 * self.m.pump_flow(v["ST101"])
        if t["FLOW"].update(low):
            out.add("FLOW")
        return out

    def _residual(self, img: Image, pump: float, valve: float) -> set[str]:
        v, m, g, t = img.values, self.m, img.good, self.t
        h1, h2 = v["LT101"], v["LT102"]
        if self._h_hat is None:
            self._h_hat = [h1, h2]
            self._pump_lag, self._valve_lag = v["ST101"], v["ZT101"]
            self._slow_lag = v["ZT101"]
        hat = self._h_hat
        r: list[float | None] = [None] * 7
        # R1, R2: volume balance of each tank, as a slow observer that is corrected by the measured level
        if g("LT101", "FT101", "FT102"):
            e1 = r[0] = h1 - hat[0]
            hat[0] += SCAN_S * ((v["FT101"] - v["FT102"]) / m.area1 + t.observer * e1)
            self._widen(0, (v["FT101"] - v["FT102"]) / m.area1)
        else:
            hat[0] = h1
        if g("LT102", "FT102", "FT103"):
            e2 = r[1] = h2 - hat[1]
            hat[1] += SCAN_S * ((v["FT102"] - v["FT103"]) / m.area2 + t.observer * e2)
            self._widen(1, (v["FT102"] - v["FT103"]) / m.area2)
        else:
            hat[1] = h2
        # The flow transmitters are about 0.5 s slower than the drives, so the other inputs wait 5 scans.
        self._speed_history.append(v["ST101"])
        self._valve_history.append(v["ZT101"])
        self._head_history.append(h1 - h2)
        speed, position, dh = self._speed_history[0], self._valve_history[0], self._head_history[0]
        c = SCAN_S / 2.0
        flow = max(v["FT101"], 0.0)
        self._learn(img, m.pump_flow(speed), m.valve_flow(position, dh), m.pressure(v["ST101"], flow))
        if g("FT101", "ST101"):  # R3: pump curve
            self._f3 += c * (v["FT101"] - self.gain[0] * m.pump_flow(speed) - self._f3)
            r[2] = self._f3
        if g("FT102", "ZT101", "LT101", "LT102") and dh > 0.02:  # R4: valve law
            self._f4 += c * (v["FT102"] - self.gain[1] * m.valve_flow(position, dh) - self._f4)
            r[3] = self._f4
        if g("PT101", "ST101", "FT101"):  # R5: pump head
            self._f5 += c * (v["PT101"] - self.gain[2] * m.pressure(v["ST101"], flow) - self._f5)
            r[4] = self._f5
        # R6, R7: actuator feedback against the lagged command
        self._valve_lag += SCAN_S * min(
            max((valve - self._valve_lag) / m.tau_valve, -m.valve_rate), m.valve_rate
        )
        self._pump_lag += SCAN_S / m.tau_pump * (pump - self._pump_lag)
        if g("ZT101"):
            r[5] = v["ZT101"] - self._valve_lag
        if g("ST101"):
            r[6] = v["ST101"] - self._pump_lag
        if (
            t.design >= 2 and not self.learned
        ):  # the curves of an unknown plant say nothing before commissioning
            r[2] = r[3] = r[4] = None
        now = (m.pump_flow(speed), m.valve_flow(position, dh), m.pressure(v["ST101"], flow))
        out = set()
        for i, x in enumerate(r):
            if x is None:
                self._cusum[i].reset()
                self.residuals[i] = 0.0
                continue
            scale = t.scale[i] * (t.unlearned if 2 <= i <= 4 and not self.learned else 1.0)
            if t.design >= 2:
                scale += self._doubt(i, now)
            z = self.residuals[i] = x / scale
            if self._cusum[i].update(z, t.k, t.h):
                out.add(f"R{i + 1}{'+' if self._cusum[i].hi > t.h else '-'}")
        if t.design >= 2:
            out |= self._long_term(
                r, img, valve, t.fine_scale + t.fine_error * abs(self.gain[2] * now[2] - self._point[2])
            )
        if t.design >= 3 and out & {"R5-", "F5-"}:
            out |= self._wear_or_transmitter(r[2], v["PT101"], v["ST101"], flow, self._doubt(2, now))
        else:
            self._wear = 0.0
        return out

    def _wear_or_transmitter(
        self, residual: float | None, p: float, speed: float, q: float, doubt: float
    ) -> set[str]:
        """Compare two explanations of a low pump pressure by the flow: a worn pump gives the flow that belongs to the
        measured head, a wrong transmitter gives the full flow. Used to name the cause, never to raise an alarm."""
        m, t = self.m, self.t
        if residual is None or speed < 0.4:
            return set()
        head = (p / (self.gain[2] * m.density * G) + m.pump_k * q * q) / (m.pump_head * speed * speed)
        worn = m.pump_flow(speed * math.sqrt(min(max(head, 0.0), 1.0)))  # the static head stays as it is
        lost = self.gain[0] * (worn - m.pump_flow(speed))
        sigma = t.wear_scale + doubt
        ratio = (residual * residual - (residual - lost) ** 2) / (2 * sigma * sigma)
        self._wear = min(max(self._wear + SCAN_S * min(max(ratio, -5.0), 5.0), -2 * t.wear_h), 2 * t.wear_h)
        return {"WEAR"} if self._wear > t.wear_h else {"NO_WEAR"} if self._wear < -t.wear_h else set()

    def _widen(self, i: int, rate: float) -> None:
        """The observer error that a wrong tank area causes follows the same dynamics as the observer itself."""
        self._band[i] += SCAN_S * (self.t.area_error * abs(rate) - self.t.observer * self._band[i])

    def _doubt(self, i: int, now: tuple[float, float, float]) -> float:
        """What the residual may show without a fault, because the plant is not where it was commissioned."""
        if i < 2:
            return self._band[i]
        if i > 4:
            return 0.0
        j = i - 2
        return self.t.curve_error[j] * abs(self.gain[j] * now[j] - self._point[j])

    def _long_term(self, r: list[float | None], img: Image, valve: float, fine: float) -> set[str]:
        """Two checks that need more time, for faults that stay inside the limits of R5 and R6."""
        t, m, out = self.t, self.m, set()
        # pump head with a tighter scale, only after its factor has been learned
        if r[4] is None or not self.learned:
            self._fine.reset()
        elif self._fine.update(r[4] / fine, t.k, t.fine_h):
            out.add("F5" + ("+" if self._fine.hi > t.fine_h else "-"))
        # Does the valve follow like a healthy one or like a slow one? A likelihood ratio of the two models.
        rate = t.slow_speed * m.valve_rate
        self._slow_lag += SCAN_S * min(
            max((valve - self._slow_lag) * t.slow_speed / m.tau_valve, -rate), rate
        )
        if img.good("ZT101"):
            z, n = img.values["ZT101"], t.slow_noise
            step = ((z - self._valve_lag) ** 2 - (z - self._slow_lag) ** 2) / (2 * n * n)
            self._slow_sum = min(max(self._slow_sum + min(max(step, -5.0), 5.0) - 0.05, 0.0), 2 * t.slow_h)
            if self._slow_sum > t.slow_h:
                out.add("R6s")
        return out

    def _learn(self, img: Image, pump: float, valve: float, head: float) -> None:
        """Commissioning: one fixed factor per curve from a healthy, settled minute after the first start.

        It removes the constant part of the model error. It assumes that the plant is healthy in this minute; a
        fault that is already there would be learned as normal, up to ``learn_limit``.
        """
        t = self.t
        if self.learned or self._running < t.learn_from:
            return
        if self._running <= t.learn_to:
            if img.good(*TAGS):
                self._count += 1
                measured = (img.values["FT101"], img.values["FT102"], img.values["PT101"])
                for s, y, x in zip(self._sums, measured, (pump, valve, head), strict=True):
                    s[0] += y
                    s[1] += x
            return
        for i, (y, x) in enumerate(self._sums):
            if x > 0:
                limit = t.learn_limit if t.design < 2 else t.learn_limit_2
                self.gain[i] = min(max(y / x, 1 - limit), 1 + limit)
                self._point[i] = y / self._count
        self.learned = True

    def _signal_checks(self, img: Image) -> set[str]:
        out = set()
        n = self.t.window
        for tag in TAGS:
            if img.quality[tag] is not Quality.GOOD:
                self._same[tag] = 0
                self._prev[tag] = math.nan
                continue
            s, x = BY_TAG[tag], img.values[tag]
            d = x - self._prev[tag]
            self._prev[tag] = x
            if math.isnan(d):
                continue
            # A live signal always carries noise. The same number again and again means it is frozen.
            self._same[tag] = self._same[tag] + 1 if d == 0 else 0
            if x >= 0.99 * s.hi:
                if self._same[tag] >= 10:
                    out.add(f"TOP:{tag}")
            elif self._same[tag] >= self.t.stuck_scans:
                out.add(f"STUCK:{tag}")
            # Two differences in a row have opposite signs for noise and the same sign for real movement, so their
            # negative product estimates the noise power alone. The cap limits the weight of a single step.
            cap = (12 * s.noise) ** 2
            product = -d * self._step[tag]
            self._step[tag] = d
            self._power[tag] += (min(max(product, -cap), cap) - self._power[tag]) / n
            if self._power[tag] > (self.t.noise_ratio * s.noise) ** 2:
                out.add(f"NOISE:{tag}")
        return out


__all__ = ["STRATEGIES", "Analytics", "DetectorTuning", "Event", "G", "Status", "isolate"]
