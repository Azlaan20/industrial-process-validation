"""Third evaluation: is the cause named correctly? New seeds, all earlier limits, and fault types never used before.

Controller and interlocks are those of the second evaluation, only the detector differs (``design=3``).
"""

from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import Any

import numpy as np

from . import evaluation as first
from . import evaluation2 as second
from .engine import Simulation
from .faults import Fault
from .scenarios import run_scenario
from .stochastic import FAULT_LENGTH, Case, build, cases, run_case

L_S = 1e-3  # m^3/s
# Faults on signals or of kinds that no run had used when the detector was made: kind, signal, smallest, largest, sign
UNSEEN: tuple[tuple[str, str, float, float, bool], ...] = (
    ("bias", "PT101", 5e3, 1.2e4, True),
    ("bias", "ST101", 0.10, 0.20, True),
    ("bias", "ZT101", 0.10, 0.20, True),
    ("scale", "FT101", 0.75, 0.88, False),
    ("scale", "FT103", 0.75, 0.88, False),
    ("scale", "LT102", 0.80, 0.92, False),
    ("drift", "FT102", 0.4e-3 * L_S, 1.0e-3 * L_S, True),
    ("stuck", "PT101", 0, 0, False),
    ("noise", "ZT101", 5, 10, False),
    ("saturation", "LT101", 0, 0, False),
)


def run_unseen(job: tuple[int, int]) -> dict[str, Any]:
    index, seed = job
    kind, tag, lo, hi, signed = UNSEEN[index]
    rng = np.random.default_rng([seed, index, 17])
    config = build(Case(seed, "medium", -1), design=3)
    start, size = float(rng.uniform(200, 330)), float(rng.uniform(lo, hi))
    fault = Fault(kind, start, start + FAULT_LENGTH, -size if signed and rng.random() < 0.5 else size, tag)
    config = replace(config, faults=(*config.faults, fault))
    sim = Simulation(config)
    sim.run()
    return {"seed": seed, "fault": fault.label, "size": fault.magnitude, **second._outcome(sim, config)}


def workload(p: dict[str, Any]) -> dict[str, tuple[Any, list[Any]]]:
    base = second.workload(p)
    seeds = second._seeds
    modes = ("healthy", "dead", "stuck_on", "transmitter_low", "transmitter_stuck", "double")
    return {
        **base,
        "scenarios": (partial(run_scenario, design=3), base["scenarios"][1]),
        "detection": (partial(run_case, design=3), cases(seeds(p["detection"]))),
        "detection_before": (partial(run_case, design=2), cases(seeds(p["detection"]))),
        "extended": (partial(second.run_extended, design=3), base["extended"][1]),
        "pairs": (partial(second.run_pair, design=3), base["pairs"][1]),
        "restore": (second.run_restore, [(n, 2) for n in seeds(p["restore"])]),
        "switches": (second.run_switch, [(n, 2, m) for m in modes for n in seeds(p["switches"])]),
        "unseen": (run_unseen, [(i, n) for i in range(len(UNSEEN)) for n in seeds(p["unseen"])]),
    }


def isolation(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """How often the named causes contain the true one, and how often they are only the true one."""
    out: dict[str, Any] = {}
    for fault, group in first._by([r for r in rows if r["fault"] != "none"], "fault").items():
        s = [r["strategies"]["combined"] for r in group]
        found = [x for x in s if x["detected"]]
        named = [x for x in found if x["status"] != "fault detected"]  # a cause was given at all
        out[fault] = {
            "runs": len(s),
            "found": len(found),
            "cause_named": sum(bool(x["correct"]) for x in found),
            "only_the_true_cause": sum(bool(x["correct"] and x["unique"]) for x in found),
            "wrong_cause": sum(not x["correct"] for x in named),
            "no_cause_given": len(found) - len(named),
        }
    return out


def summary(raw: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    s = second.summary(raw)
    s["isolation"], s["isolation_before"] = isolation(raw["detection"]), isolation(raw["detection_before"])
    s["unseen"] = {k: first.detection_summary(raw["unseen"], k) for k in second.STRATEGIES}
    s["unseen_isolation"] = isolation(raw["unseen"])
    s["demand_for_a_trip"] = {
        mode: {
            "runs": len(v),
            "needed": sum(r["max_h2"] >= 0.90 for r in v),
            "missed": sum(r["max_h2"] >= 0.905 and not r["tripped"] for r in v),
            "without_need": sum(r["max_h2"] < 0.895 and r["tripped"] for r in v),
            "highest_level_without_a_trip": max(
                (round(r["max_h2"], 3) for r in v if not r["tripped"]), default=None
            ),
        }
        for mode, v in first._by(raw["switches"], "mode").items()
    }
    return s


def gates(s: dict[str, Any], p: dict[str, Any]) -> list[dict[str, Any]]:
    """All 24 limits of the second evaluation, then those for the cause and for the trips."""
    x = p["isolation"]
    all_, worn, pressure = s["isolation"], s["isolation"]["pump_degradation"], s["isolation"]["scale:PT101"]
    found = sum(v["found"] for v in all_.values())
    single = [v for k, v in s["demand_for_a_trip"].items() if k != "double"]
    rows = [
        ("Worn pump: true cause named", worn["cause_named"] / max(worn["found"], 1), ">=", x["worn_pump"]),
        ("Pressure transmitter: true cause named", pressure["cause_named"] / max(pressure["found"], 1),
         ">=", x["pressure_transmitter"]),
        ("All faults: wrong cause named", sum(v["wrong_cause"] for v in all_.values()) / found, "<=", x["wrong_cause"]),
        ("One failed level channel: needed trips that did not come", sum(v["missed"] for v in single), "<=",
         x["missed_trips"]),
    ]  # fmt: skip
    return second.gates(s, p) + [
        {"gate": g, "value": round(v, 5), "relation": r, "limit": y, "met": bool(v >= y if r == ">=" else v <= y)}
        for g, v, r, y in rows
    ]  # fmt: skip


THIRD = second.Study(
    "third",
    second.FOLDER / "protocol_v3.yaml",
    second.FOLDER / "freeze_v3.json",
    second.FOLDER / "results" / "held_out_v3.json",
    workload,
    summary,
    gates,
)

__all__ = ["THIRD", "UNSEEN", "gates", "isolation", "run_unseen", "summary", "workload"]
