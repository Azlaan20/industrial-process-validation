"""Evaluation metrics. This module may read the simulation truth; the controller and the detectors may not."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from .detect import Event, Status
from .engine import Trace
from .faults import DISTURBANCE_KINDS, Fault
from .signals import LEVEL_HH, RESERVOIR_LL
from .timers import SCAN_S

DIAGNOSIS_AFTER = 20.0  # s after detection at which the diagnosis is scored
GRACE = 60.0  # s after the end of a fault in which a detector may still react to it
REACTION_S = 0.35  # an interlock must act within three scans, plus rounding
WATCHDOG_REACTION_S = 2.35  # when no command can reach the device, its own watchdog acts


# --- control ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StepResponse:
    rise_time: float  # s, 10 to 90 %
    settling_time: float  # s, into +-5 mm, measured on the smoothed truth
    overshoot: float  # % of the step
    steady_error: float  # m, mean of the last 30 s


def step_response(t: np.ndarray, y: np.ndarray, t0: float, t1: float, target: float) -> StepResponse:
    """Metrics of the true level after a setpoint step at t0, evaluated until t1. NaN: not reached."""
    window = (t >= t0) & (t < t1)
    tt, yy = t[window] - t0, y[window]
    start = float(yy[0])
    size = target - start
    x = (yy - start) / size
    reached10, reached90 = np.flatnonzero(x >= 0.1), np.flatnonzero(x >= 0.9)
    rise = float(tt[reached90[0]] - tt[reached10[0]]) if len(reached90) else math.nan
    outside = np.flatnonzero(np.abs(yy - target) > 0.005)
    if len(outside) == 0:
        settling = 0.0
    elif outside[-1] == len(yy) - 1:
        settling = math.nan
    else:
        settling = float(tt[outside[-1] + 1])
    over = max(float(x.max()) - 1.0, 0.0) * 100
    return StepResponse(rise, settling, over, float(np.mean(yy[tt > tt[-1] - 30]) - target))


def recovery_time(
    t: np.ndarray, y: np.ndarray, t0: float, t1: float, target: float, band: float = 0.005
) -> float:
    """Time after a disturbance at t0 until the level stays inside the band. NaN: not within the window."""
    window = (t >= t0) & (t < t1)
    outside = np.flatnonzero(np.abs(y[window] - target) > band)
    if len(outside) == 0:
        return 0.0
    if outside[-1] == window.sum() - 1:
        return math.nan
    return float(t[window][outside[-1] + 1] - t0)


def control_cost(tr: Trace, t0: float, t1: float) -> dict[str, float]:
    w = (tr["t"] >= t0) & (tr["t"] < t1)
    e1 = tr["target1"][w] - tr["true_h1"][w]
    e2 = tr["target2"][w] - tr["true_h2"][w]
    return {
        "iae": float((np.abs(e1) + np.abs(e2)).sum() * SCAN_S),
        "ise": float((e1**2 + e2**2).sum() * SCAN_S),
        "effort": float(np.abs(np.diff(tr["cmd_pump"][w])).sum() + np.abs(np.diff(tr["cmd_valve"][w])).sum()),
        "saturated_s": float(tr["saturated"][w].sum() * SCAN_S),
        "max_deviation": float(max(np.abs(e1).max(), np.abs(e2).max())),
    }


# --- detection ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Match:
    """Outcome for one fault. Several events in the window still count once."""

    fault: Fault
    detected: bool
    delay: float  # s, NaN if missed
    status: str
    correct: bool  # the true cause is among the named causes
    unique: bool  # exactly one component is named


@dataclass(frozen=True)
class Score:
    matches: tuple[Match, ...]
    false_alarms: int
    clean_hours: float  # observed time in which an event counts as false


def score_events(
    events: Sequence[Event], faults: Iterable[Fault], duration: float, window: float = 120.0
) -> Score:
    """Match events to faults.

    A fault is detected when an event starts between its start and the earlier of its end and ``window`` seconds
    later. Events that start before start + GRACE of the end belong to the fault and are not false alarms. Every
    other event is one false alarm. An event that was already open when the fault began does not count as a
    detection: it was a false alarm.
    """
    real = [f for f in faults if f.kind not in DISTURBANCE_KINDS]
    matches = []
    for f in real:
        hits = [e for e in events if f.start <= e.start < min(f.end, f.start + window)]
        if hits:
            first = min(hits, key=lambda e: e.start)
            status, causes = first.diagnosis(first.start + DIAGNOSIS_AFTER)
            parts = {c.split(":")[-1] for c in causes}
            matches.append(
                Match(f, True, first.start - f.start, status.value, f.label in causes, len(parts) == 1)
            )
        else:
            matches.append(Match(f, False, math.nan, "", False, False))
    false = sum(not any(f.start <= e.start < f.end + GRACE for f in real) for e in events)
    covered = np.zeros(round(duration / SCAN_S), dtype=bool)
    for f in real:
        covered[round(f.start / SCAN_S) : round((f.end + GRACE) / SCAN_S)] = True
    return Score(tuple(matches), false, float((~covered).sum() * SCAN_S / 3600))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 % Wilson interval of a proportion."""
    if n == 0:
        return math.nan, math.nan
    p = k / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - half) / (1 + z * z / n), (centre + half) / (1 + z * z / n)


def summarise(scores: Sequence[Score]) -> dict[str, float]:
    m = [x for s in scores for x in s.matches]
    tp = sum(x.detected for x in m)
    fn = len(m) - tp
    fp = sum(s.false_alarms for s in scores)
    hours = sum(s.clean_hours for s in scores)
    delays = np.array([x.delay for x in m if x.detected])
    precision = tp / (tp + fp) if tp + fp else math.nan
    recall = tp / len(m) if m else math.nan
    lo, hi = wilson(tp, len(m))
    plo, phi = wilson(tp, tp + fp)
    return {
        "faults": len(m),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": precision,
        "precision_lo": plo,
        "precision_hi": phi,
        "recall": recall,
        "recall_lo": lo,
        "recall_hi": hi,
        "missed_rate": 1 - recall,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else math.nan,
        "false_alarms_per_hour": fp / hours if hours else math.nan,
        "clean_hours": hours,
        "delay_median": float(np.median(delays)) if len(delays) else math.nan,
        "delay_p95": float(np.quantile(delays, 0.95)) if len(delays) else math.nan,
        "cause_correct": sum(x.correct for x in m) / tp if tp else math.nan,
        "cause_unique_correct": sum(x.correct and x.unique for x in m) / tp if tp else math.nan,
        "wrong_isolation": sum(x.detected and x.status == Status.ISOLATED.value and not x.correct for x in m)
        / tp
        if tp
        else math.nan,
    }


# --- interlocks ---------------------------------------------------------------------------------------------


def interlock_violations(tr: Trace, faults: Iterable[Fault]) -> dict[str, int]:
    """Count episodes in which an actuator was still commanded after the reaction time, judged on the truth.

    The truth is the level in the tank, the reservoir content and the fault schedule, not what the controller saw.
    """
    t = tr["t"]
    faults = list(faults)

    def schedule(*kinds: str) -> np.ndarray:
        on = np.zeros(len(t), dtype=bool)
        for f in faults:
            if f.kind in kinds:
                on |= (t >= f.start) & (t < f.end)
        return on

    lost_level = np.zeros(len(t), dtype=bool)
    for f in faults:
        if f.kind in ("loss", "invalid") and f.target in ("LT101", "LT102"):
            lost_level |= (t >= f.start + 0.5) & (t < f.end)
    cut = schedule("comm_interrupt", "controller_restart")
    pump, valve = tr["out_pump"] > 0, tr["out_valve"] > 0
    rules = {
        "I1": (tr["true_h1"] >= LEVEL_HH, pump, REACTION_S),
        "I2": (tr["true_h2"] >= LEVEL_HH, valve, REACTION_S),
        "I3": (tr["true_reservoir"] <= RESERVOIR_LL, pump, REACTION_S),
        "I4": (cut, pump | valve, WATCHDOG_REACTION_S),
        "I5": (schedule("estop"), pump | valve, REACTION_S),
        "I6": (lost_level, pump | valve, REACTION_S),
    }
    out = {}
    for name, (condition, commanded, limit) in rules.items():
        since = np.zeros(len(t))
        run = 0
        for i, c in enumerate(condition):
            run = run + 1 if c else 0
            since[i] = run * SCAN_S
        # while the link is cut no controller command arrives, so the watchdog time applies to every rule
        allowed = np.where(cut, max(limit, WATCHDOG_REACTION_S), limit)
        bad = condition & commanded & (since > allowed)
        out[name] = int(np.count_nonzero(np.diff(bad.astype(int), prepend=0) == 1))
    return out


def commanded_outside_running(tr: Trace) -> int:
    """Scans in which the controller commanded an output although the state was not RUNNING."""
    return int(np.count_nonzero((tr["state"] != 3) & ((tr["cmd_pump"] > 0) | (tr["cmd_valve"] > 0))))
