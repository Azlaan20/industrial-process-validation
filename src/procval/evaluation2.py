"""Second evaluation. New seeds, other plants, combined faults, failed switches and a corrected baseline.

It uses the same rules as ``evaluation.py``: the files are frozen, the held-out set is run once, and the raw runs
are stored so that anybody can calculate the summary again.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from . import evaluation as first
from .control_study import run_control, run_windup
from .engine import RunConfig, Simulation
from .faults import DISTURBANCE_KINDS, Fault
from .metrics import commanded_outside_running, interlock_violations, score_events
from .physics import VARIANTS
from .scenarios import load, run_scenario
from .stochastic import CATALOGUE, DURATION, MISMATCHED, REGIMES, Case, build, cases, run_case
from .supervisor import ALLOWED

ROOT = first.ROOT
FOLDER = first.FOLDER
PROTOCOL = FOLDER / "protocol_v2.yaml"
LOCK = FOLDER / "freeze_v2.json"
RESULT = FOLDER / "results" / "held_out_v2.json"
NOT_FROZEN = first.NOT_FROZEN - {"evaluation.py"}  # this time the scoring is frozen too
STRATEGIES = ("threshold", "combined")


def protocol(path: Path = PROTOCOL) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def frozen_files(path: Path = PROTOCOL) -> dict[str, str]:
    files = [
        p
        for p in (ROOT / "src" / "procval").glob("*")
        if p.suffix in (".py", ".yaml") and p.name not in NOT_FROZEN
    ]
    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for p in sorted([*files, path, ROOT / "uv.lock"])
    }


def freeze(path: Path = PROTOCOL, lock: Path = LOCK) -> None:
    if lock.exists():
        raise SystemExit("already frozen")
    data = {"frozen_at": first._now(), "files": frozen_files(path)}
    lock.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")


def changed_since_freeze(path: Path = PROTOCOL, lock: Path = LOCK) -> list[str]:
    old = json.loads(lock.read_text(encoding="utf-8"))["files"]
    new = frozen_files(path)
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


# --- single runs --------------------------------------------------------------------------------------------


def _outcome(sim: Simulation, config: RunConfig) -> dict[str, Any]:
    tr = sim.trace()
    out: dict[str, Any] = {
        "interlock_violations": sum(interlock_violations(tr, config.faults).values()),
        "outputs_outside_running": commanded_outside_running(tr),
        "invalid_transitions": sum((a, b) not in ALLOWED for _, a, b in sim.plc.transitions),
        "max_h1": float(tr["true_h1"].max()),
        "max_h2": float(tr["true_h2"].max()),
        "strategies": {},
    }
    for name in STRATEGIES:
        s = score_events(
            [x for x in sim.analytics.events if x.strategy == name], config.faults, config.duration
        )
        m = min(s.matches, key=lambda x: x.delay if x.detected else math.inf) if s.matches else None
        found = m is not None and m.detected
        out["strategies"][name] = {
            "detected": found if m else None,
            "delay": round(m.delay, 1) if m and found else None,
            "status": m.status if m else None,
            "correct": any(x.correct for x in s.matches) if m else None,
            "unique": m.unique if m else None,
            "false_alarms": s.false_alarms,
            "clean_hours": s.clean_hours,
        }
    return out


def run_extended(job: tuple[str, int, int, float], design: int = 2) -> dict[str, Any]:
    """``group`` is a variant of the plant, or ``far`` for a larger mismatch of the parameters."""
    group, seed, entry, spread = job
    config = build(Case(seed, "medium", entry), design=design)
    if group == "far":
        rng = np.random.default_rng([seed, entry + 1, 15])
        # at the edge of the range, not somewhere in it
        size = rng.uniform(0.10, spread, len(MISMATCHED)) * rng.choice([-1, 1], len(MISMATCHED))
        mismatch = {k: float(1 + x) for k, x in zip(MISMATCHED, size, strict=True)}
        config = replace(config, mismatch=mismatch)
    else:
        config = replace(config, variant=group)
    sim = Simulation(config)
    sim.run()
    e = CATALOGUE[entry] if entry >= 0 else None
    label = f"{e.kind}:{e.target}".rstrip(":") if e else "none"
    return {"group": group, "seed": seed, "fault": label, **_outcome(sim, config)}


def run_pair(seed: int, design: int = 2) -> dict[str, Any]:
    """Two different faults. The second one starts up to 30 s after the first."""
    rng = np.random.default_rng([seed, 2])
    a, b = (int(i) for i in rng.choice(len(CATALOGUE), 2, replace=False))
    config, other = build(Case(seed, "medium", a), design=design), build(Case(seed + 10_000, "medium", b))
    one = next(f for f in config.faults if f.kind not in DISTURBANCE_KINDS)
    two = next(f for f in other.faults if f.kind not in DISTURBANCE_KINDS)
    start = one.start + float(rng.uniform(0, 30))
    second = Fault(two.kind, start, one.end, two.magnitude, two.target)
    config = replace(config, faults=(*config.faults, second))
    sim = Simulation(config)
    sim.run()
    return {"seed": seed, "fault": f"{one.label} + {two.label}", **_outcome(sim, config)}


def run_restore(job: tuple[int, int]) -> dict[str, Any]:
    """Largest deviation of tank 2 while the valve is fouled and after it suddenly becomes free."""
    seed, design = job
    rng = np.random.default_rng([seed, 11])
    spread = REGIMES["medium"]
    start = float(rng.uniform(220, 280))
    end = start + float(rng.uniform(80, 200))
    size = float(rng.uniform(0.5, 0.75))
    config = RunConfig(
        duration=end + 120,
        seed=seed,
        demand=float(rng.uniform(0.40, 0.60)),
        noise=float(rng.uniform(0.7, 1.4)),
        mismatch={k: float(1 + rng.uniform(-spread, spread)) for k in MISMATCHED},
        faults=(Fault("valve_fouling", start, end, size),),
        design=design,
    )
    tr = Simulation(config).run()
    t, e = tr["t"], np.abs(tr["true_h2"] - tr["target2"])
    return {
        "seed": seed,
        "design": design,
        "size": size,
        "fouled": float(e[(t >= start) & (t < end)].max()),
        "restored": float(e[t >= end].max()),
        "tank1": float(np.abs(tr["true_h1"] - tr["target1"])[t >= start].max()),
    }


def run_switch(job: tuple[int, int, str]) -> dict[str, Any]:
    """Tank 2 fills from outside. Its switch is healthy, dead or stuck on. "double" is a double failure, and in the last
    two modes only the transmitter is wrong."""
    seed, design, mode = job
    rng = np.random.default_rng([seed, 13])
    start = float(rng.uniform(180, 240))
    faults = [Fault("inflow2", start, 460, float(rng.uniform(4.5e-4, 7e-4)))]
    if mode in ("dead", "double"):
        faults.append(Fault("switch_off", 0, 460, 0, "LSHH102"))
    if mode == "stuck_on":
        faults.append(Fault("switch_on", start, 460, 0, "LSHH102"))
    if mode == "double":  # the transmitter reads too low as well, so neither of the two channels works
        faults.append(Fault("scale", start, 460, 0.7, "LT102"))
    if mode == "transmitter_low":
        faults.append(Fault("scale", start, 460, 0.7, "LT102"))
    if mode == "transmitter_stuck":
        faults.append(Fault("stuck", start, 460, 0, "LT102"))
    config = RunConfig(duration=460, seed=seed, faults=tuple(faults), design=design)
    sim = Simulation(config)
    tr = sim.run()
    tripped = tr["t"][(tr["interlocks"].astype(int) & 2 > 0) & (tr["t"] > 30)]
    level = tr["true_h2"]
    return {
        "seed": seed,
        "design": design,
        "mode": mode,
        "max_h2": float(level.max()),
        "level_at_trip": float(level[tr["t"] == tripped[0]][0]) if len(tripped) else None,
        "tripped": len(tripped) > 0,
        "valve_open_above_limit_s": float(((tr["out_valve"] > 0) & (level >= 0.905)).sum() * 0.1),
    }


def _control(job: tuple[str, int, str, int]) -> dict[str, Any]:
    name, seed, regime, design = job
    label = f"{name}_v{design}" if name == "pi_ff" else name
    return {**run_control(name, seed, regime, design=design), "controller": label}


# --- workload -----------------------------------------------------------------------------------------------


def scenarios() -> list[Any]:
    """The 16 held-out scenarios of the first evaluation and the new ones."""
    new = load(Path(str(resources.files("procval") / "scenarios_v2.yaml")))
    return [*(s for s in load() if s.group == "held_out"), *new]


def _seeds(p: dict[str, Any], n: int | None = None) -> range:
    return range(p["first_seed"], p["first_seed"] + (n or p["seeds"]))


def workload(p: dict[str, Any]) -> dict[str, tuple[Any, list[Any]]]:
    x = p["extended"]
    kinds = range(-1, len(CATALOGUE))
    groups = ["far", *x["variants"]]
    if unknown := set(x["variants"]) - set(VARIANTS):
        raise ValueError(f"unknown variants: {unknown}")
    c = _seeds(p["control"])
    controllers = (("pi", 2), ("pi_ff", 1), ("pi_ff", 2))
    extended = [(g, s, i, x["far_mismatch"]) for g in groups for i in kinds for s in _seeds(x)]
    # more runs without a fault, so that false alarms can be counted
    extended += [
        (g, x["first_seed"] + 50 + k, -1, x["far_mismatch"]) for g in groups for k in range(3 * x["seeds"])
    ]
    return {
        "scenarios": (partial(run_scenario, design=2), scenarios()),
        "detection": (partial(run_case, design=2), cases(_seeds(p["detection"]))),
        "control": (_control, [(k, n, r, d) for k, d in controllers for r in REGIMES for n in c]),
        "windup": (_windup, [(a, n) for a in (True, False) for n in c]),
        "restore": (run_restore, [(n, d) for d in (1, 2) for n in _seeds(p["restore"])]),
        "extended": (run_extended, extended),
        "pairs": (run_pair, list(_seeds(x, x["pairs"]))),
        "switches": (
            run_switch,
            [
                (n, d, m)
                for d in (1, 2)
                for m in ("healthy", "dead", "stuck_on", "double")
                for n in _seeds(p["switches"])
            ],
        ),
    }


def _windup(job: tuple[bool, int]) -> dict[str, Any]:
    return run_windup(*job, design=2)


# --- summary ------------------------------------------------------------------------------------------------


def _quantiles(values: list[float]) -> dict[str, float]:
    a = np.array(values)
    return {
        "median": round(float(np.median(a)), 5),
        "p95": round(float(np.quantile(a, 0.95)), 5),
        "max": round(float(a.max()), 5),
    }


def summary(raw: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    d = raw["detection"]
    detect = first.detection_summary
    everything = [*d, *raw["extended"], *raw["pairs"]]
    checks = [c for r in raw["scenarios"] for c in r["checks"]]
    names = ("no invalid transition", "no interlock violation", "no output outside RUNNING", "no overflow")
    pi = {(r["seed"], r["regime"]): r["iae"] for r in raw["control"] if r["controller"] == "pi"}
    ff = [r for r in raw["control"] if r["controller"] == "pi_ff_v2"]
    by = first._by
    return {
        "scenarios": {
            "total": len(raw["scenarios"]),
            "passed": sum(r["passed"] for r in raw["scenarios"]),
            "critical": sum(r["critical"] for r in raw["scenarios"]),
            "critical_passed": sum(r["critical"] and r["passed"] for r in raw["scenarios"]),
            "failed": [r["id"] for r in raw["scenarios"] if not r["passed"]],
            "standing_failures": {
                n: sum(not c["passed"] for c in checks if c["name"] == n) for n in names
            },
        },
        "safety": {
            "runs": len(everything),
            "interlock_violations": sum(r["interlock_violations"] for r in everything),
            "outputs_outside_running": sum(r["outputs_outside_running"] for r in everything),
            "invalid_transitions": sum(r["invalid_transitions"] for r in everything),
            "highest_level": round(max(max(r["max_h1"], r["max_h2"]) for r in everything), 4),
        },
        "detection": {s: detect(d, s) for s in STRATEGIES},
        "detection_by_regime": {
            g: {s: detect(v, s) for s in STRATEGIES} for g, v in by(d, "regime").items()
        },
        "detection_by_fault": {
            g: {s: detect(v, s) for s in STRATEGIES} for g, v in by(d, "fault").items() if g != "none"
        },
        "extended": {
            g: {s: detect(v, s) for s in STRATEGIES} for g, v in by(raw["extended"], "group").items()
        },
        "pairs": {s: detect(raw["pairs"], s) for s in STRATEGIES},
        "control": {g: first.control_summary(v) for g, v in by(raw["control"], "controller").items()},
        "iae_better_than_pi": sum(r["iae"] < pi[(r["seed"], r["regime"])] for r in ff) / len(ff),
        "windup": {
            ("with" if a else "without"): {
                k: round(float(np.median([r[k] for r in raw["windup"] if r["anti_windup"] == a])), 4)
                for k in ("overshoot", "saturated_s", "max_h1")
            }
            for a in (True, False)
        },
        "restore": {
            f"version {g}": {
                k: _quantiles([r[k] for r in v]) for k in ("fouled", "restored", "tank1")
            }
            for g, v in by(raw["restore"], "design").items()
        },
        "switches": {
            f"version {g.split('|')[0]}, {g.split('|')[1]}": {
                "runs": len(v),
                "tripped": sum(r["tripped"] for r in v),
                "overflows": sum(r["max_h2"] >= 1.0 for r in v),
                "valve_open_above_limit": sum(r["valve_open_above_limit_s"] > 0.5 for r in v),
            }
            for g, v in by(raw["switches"], "design", "mode").items()
        },
    }  # fmt: skip


def gates(s: dict[str, Any], p: dict[str, Any]) -> list[dict[str, Any]]:
    """The 15 limits of the first protocol, then the additional ones."""
    a, x = p["acceptance"], p["additional"]
    rows = first.gates({**s, "control": {"pi_ff": s["control"]["pi_ff_v2"]}}, a)
    base, ext, pairs = s["detection"]["threshold"], s["extended"], s["pairs"]["combined"]
    variants = [ext[v]["combined"] for v in p["extended"]["variants"]]
    single = [v for k, v in s["switches"].items() if k.startswith("version 2") and "double" not in k]
    worst = max(s["restore"]["version 2"][k]["p95"] for k in ("fouled", "restored"))
    more: list[tuple[str, float, str, float]] = [
        ("Fouled valve that becomes free: deviation, 95 %, m", worst, "<=", x["restore_deviation"]),
        ("False alarms per hour, baseline", base["false_alarms_per_hour"], "<=", x["baseline_false_alarms"]),
        ("Detection precision, baseline", base["precision"], ">=", x["baseline_precision"]),
        ("Mismatch of 10 to 15 %: recall", ext["far"]["combined"]["recall"], ">=", x["far_recall"]),
        ("Mismatch of 10 to 15 %: false alarms per hour", ext["far"]["combined"]["false_alarms_per_hour"], "<=",
         x["far_false_alarms"]),
        ("Other plant equations: lowest recall", min(v["recall"] for v in variants), ">=", x["variant_recall"]),
        ("Other plant equations: most false alarms per hour", max(v["false_alarms_per_hour"] for v in variants),
         "<=", x["variant_false_alarms"]),
        ("Two faults at once: one is reported", pairs["recall"], ">=", x["pair_recall"]),
        ("One failed level switch: valve not closed at the limit", sum(v["valve_open_above_limit"] for v in single),
         "<=", x["switch_open"]),
    ]  # fmt: skip
    return rows + [
        {"gate": g, "value": round(v, 5), "relation": r, "limit": y, "met": bool(v >= y if r == ">=" else v <= y)}
        for g, v, r, y in more
    ]  # fmt: skip


# --- run and reproduce --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Study:
    """One frozen evaluation: its files and its functions."""

    kind: str
    protocol: Path
    lock: Path
    result: Path
    workload: Callable[[dict[str, Any]], dict[str, tuple[Any, list[Any]]]]
    summary: Callable[[dict[str, list[dict[str, Any]]]], dict[str, Any]]
    gates: Callable[[dict[str, Any], dict[str, Any]], list[dict[str, Any]]]


SECOND = Study("second", PROTOCOL, LOCK, RESULT, workload, summary, gates)


def run(workers: int, study: Study = SECOND) -> dict[str, Any]:
    if study.result.exists():
        raise SystemExit("a scored result exists; use 'reproduce' to compare with it")
    if changed := changed_since_freeze(study.protocol, study.lock):
        raise SystemExit(f"changed since the freeze: {', '.join(changed)}")
    if first.git("status", "--porcelain"):
        raise SystemExit("commit all changes before scoring")
    p = protocol(study.protocol)
    head = {
        "kind": f"{study.kind} protocol, held-out, first scored run",
        "commit": first.git("rev-parse", "HEAD"),
        "started_at": first._now(),
    }
    raw = json.loads(json.dumps(first.execute(study.workload(p), workers)))
    result: dict[str, Any] = {
        **head,
        "finished_at": first._now(),
        "environment": first.environment(),
        "raw": raw,
    }
    study.result.write_text(first.dump(result), encoding="utf-8", newline="\n")
    result["summary"] = study.summary(raw)
    result["gates"] = study.gates(result["summary"], p)
    study.result.write_text(first.dump(result), encoding="utf-8", newline="\n")
    return result


def reproduce(
    workers: int, part: int = 0, parts: int = 1, tolerance: float = 1e-3, study: Study = SECOND
) -> list[str]:
    if changed := changed_since_freeze(study.protocol, study.lock):
        print(f"note: changed since the freeze: {', '.join(changed)}", file=sys.stderr)
    stored = json.loads(study.result.read_text(encoding="utf-8"))["raw"]
    jobs = {k: (f, items[part::parts]) for k, (f, items) in study.workload(protocol(study.protocol)).items()}
    new = json.loads(json.dumps(first.execute(jobs, workers)))
    return first.compare({k: v[part::parts] for k, v in stored.items()}, new, tolerance)


__all__ = ["DURATION", "changed_since_freeze", "freeze", "gates", "reproduce", "run", "summary", "workload"]
