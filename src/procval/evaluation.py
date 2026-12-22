"""Evaluation protocol: freeze, run the held-out set once, and reproduce it.

``freeze`` stores the hash of every file that can influence a result. ``run`` refuses to score when one of them
has changed or when a result exists already, so the first scored result cannot be replaced unnoticed.

This is the first protocol. The code has been developed further since then. ``design=1`` selects the controller, the
detector and the interlocks of that time, so ``reproduce`` still gives the stored result. New work is scored by the
second protocol in ``evaluation2.py``.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from functools import partial
from importlib import metadata
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from .control_study import run_control, run_windup
from .faults import Fault
from .metrics import Match, Score, summarise
from .scenarios import load, run_scenario
from .stochastic import CATALOGUE, REGIMES, Case, cases, run_case

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "evaluation"
PROTOCOL = FOLDER / "protocol.yaml"
LOCK = FOLDER / "freeze.json"
RESULT = FOLDER / "results" / "held_out.json"
# Files without influence on a scored number.
NOT_FROZEN = {
    "api.py",
    "live.py",
    "cli.py",
    "replay.py",
    "report.py",
    "evaluation.py",
    "performance.py",
    "modbus.py",
}


def protocol() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(PROTOCOL.read_text(encoding="utf-8"))
    return data


def frozen_files() -> dict[str, str]:
    files = [
        p
        for p in (ROOT / "src" / "procval").glob("*")
        if p.suffix in (".py", ".yaml") and p.name not in NOT_FROZEN
    ]
    return {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for p in sorted([*files, PROTOCOL])
    }


def freeze() -> None:
    if LOCK.exists():
        raise SystemExit("already frozen")
    LOCK.write_text(
        json.dumps({"frozen_at": _now(), "files": frozen_files()}, indent=1) + "\n", encoding="utf-8"
    )


def changed_since_freeze() -> list[str]:
    old = json.loads(LOCK.read_text(encoding="utf-8"))["files"]
    new = frozen_files()
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603, S607


def environment() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "system": platform.platform(terse=True),
        "machine": platform.machine(),
        "cpu": platform.processor() or "unknown",
        "logical_cpus": os.cpu_count(),
        "packages": {p: metadata.version(p) for p in ("numpy", "pymodbus", "fastapi", "pydantic")},
    }


# --- run ----------------------------------------------------------------------------------------------------


def _control(args: tuple[str, int, str | None, float, int]) -> dict[str, Any]:
    name, seed, regime, noise, poll = args
    return run_control(name, seed, regime, noise, poll_every=poll, design=1)


def _windup(args: tuple[bool, int]) -> dict[str, Any]:
    return run_windup(*args, design=1)


def workload(p: dict[str, Any]) -> dict[str, tuple[Callable[[Any], Any], list[Any]]]:
    d, c, s = p["detection"], p["control"], p["sensitivity"]
    seeds = range(d["first_seed"], d["first_seed"] + d["seeds"])
    c_seeds = range(c["first_seed"], c["first_seed"] + c["seeds"])
    s_seeds = range(s["first_seed"], s["first_seed"] + s["seeds"])
    chosen = [i for i, e in enumerate(CATALOGUE) if f"{e.kind}:{e.target}".rstrip(":") in s["faults"]]
    if len(chosen) != len(s["faults"]):
        raise ValueError("unknown fault in the sensitivity study")
    return {
        "scenarios": (partial(run_scenario, design=1), [x for x in load() if x.group == "held_out"]),
        "detection": (partial(run_case, design=1), cases(seeds)),
        "control": (
            _control,
            [(k, n, r, 1.0, 1) for k in c["controllers"] for r in REGIMES for n in c_seeds],
        ),
        "windup": (_windup, [(a, n) for a in (True, False) for n in c_seeds]),
        "strength": (
            partial(run_case, design=1),
            [Case(n, "medium", i, x) for i in chosen for x in s["strengths"] for n in s_seeds],
        ),
        "noise": (
            _control,
            [(k, n, "medium", x, 1) for k in ("pi", "pi_ff") for x in s["noise"] for n in s_seeds],
        ),
        "poll": (_control, [("pi_ff", n, "medium", 1.0, x) for x in s["poll_every"] for n in s_seeds]),
    }


def execute(jobs: dict[str, tuple[Callable[[Any], Any], list[Any]]], workers: int) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {}
    with ProcessPoolExecutor(workers) as pool:
        for name, (f, items) in jobs.items():
            start = time.perf_counter()
            out[name] = list(pool.map(f, items, chunksize=2))
            print(
                f"{name}: {len(items)} runs in {time.perf_counter() - start:.0f} s",
                file=sys.stderr,
                flush=True,
            )
    return out


def run(workers: int) -> dict[str, Any]:
    if RESULT.exists():
        raise SystemExit("a scored result exists; use 'reproduce' to compare with it")
    if changed := changed_since_freeze():
        raise SystemExit(f"changed since the freeze: {', '.join(changed)}")
    if git("status", "--porcelain"):
        raise SystemExit("commit all changes before scoring")
    p = protocol()
    head = {"kind": "held-out, first scored run", "commit": git("rev-parse", "HEAD"), "started_at": _now()}
    raw = execute(workload(p), workers)
    result: dict[str, Any] = {**head, "finished_at": _now(), "environment": environment(), "raw": raw}
    # The runs are saved first, so an error in the summary cannot lose or repeat them.
    RESULT.parent.mkdir(parents=True, exist_ok=True)
    RESULT.write_text(dump(result), encoding="utf-8", newline="\n")
    result["summary"] = summary(raw)
    result["gates"] = gates(result["summary"], p["acceptance"])
    RESULT.write_text(dump(result), encoding="utf-8", newline="\n")
    return result


def dump(result: dict[str, Any]) -> str:
    """Readable JSON with one line per run."""
    head = {k: v for k, v in result.items() if k != "raw"}
    lines = [json.dumps(head, indent=1, default=str)[:-2] + ',\n "raw": {']
    blocks = []
    for name, rows in result["raw"].items():
        body = ",\n   ".join(json.dumps(r, separators=(",", ":")) for r in rows)
        blocks.append(f'  "{name}": [\n   {body}\n  ]')
    return "\n".join(lines) + "\n" + ",\n".join(blocks) + "\n }\n}\n"


# --- summary ------------------------------------------------------------------------------------------------


# The stored rows hold no fault object. The scores do not use it.
PLACEHOLDER = Fault("estop", 0, 1)


def _score(row: dict[str, Any], strategy: str) -> Score:
    s = row["strategies"][strategy]
    match: tuple[Match, ...] = ()
    if s["detected"] is not None:
        delay = math.nan if s["delay"] is None else s["delay"]
        m = Match(PLACEHOLDER, s["detected"], delay, s["status"], bool(s["correct"]), bool(s["unique"]))
        match = (m,)
    return Score(match, s["false_alarms"], s["clean_hours"])


def detection_summary(rows: Iterable[dict[str, Any]], strategy: str) -> dict[str, float | None]:
    return {k: _clean(v) for k, v in summarise([_score(r, strategy) for r in rows]).items()}


def _clean(x: float) -> float | None:
    return None if isinstance(x, float) and math.isnan(x) else round(x, 6)


CONTROL_KEYS = (
    "tank1_rise_time", "tank1_settling_time", "tank1_overshoot", "tank1_steady_error", "tank2_rise_time",
    "tank2_settling_time", "tank2_overshoot", "tank2_steady_error", "interaction_on_1", "interaction_on_2",
    "disturbance_peak", "recovery_time", "iae", "ise", "effort", "saturated_s",
)  # fmt: skip


def control_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"runs": len(rows), "running_at_end": sum(r["final_state"] == 3 for r in rows)}
    for k in CONTROL_KEYS:
        reached = np.array([abs(r[k]) if "error" in k else r[k] for r in rows if r[k] is not None])
        out[k] = {
            "reached": len(reached),
            "median": round(float(np.median(reached)), 6) if len(reached) else None,
            "p95": round(float(np.quantile(reached, 0.95)), 6) if len(reached) else None,
            "max": round(float(reached.max()), 6) if len(reached) else None,
        }
    return out


def _by(rows: list[dict[str, Any]], *keys: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault("|".join(str(r[k]) for k in keys), []).append(r)
    return out


def summary(raw: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    d = raw["detection"]
    strategies = list(d[0]["strategies"])
    everything = [*d, *raw["strength"]]
    checks = [c for r in raw["scenarios"] for c in r["checks"]]
    names = ("no invalid transition", "no interlock violation", "no output outside RUNNING", "no overflow")
    standing = {n: sum(not c["passed"] for c in checks if c["name"] == n) for n in names}
    pi = {(r["seed"], r["regime"]): r["iae"] for r in raw["control"] if r["controller"] == "pi"}
    ff = [r for r in raw["control"] if r["controller"] == "pi_ff"]
    return {
        "scenarios": {
            "total": len(raw["scenarios"]),
            "passed": sum(r["passed"] for r in raw["scenarios"]),
            "critical": sum(r["critical"] for r in raw["scenarios"]),
            "critical_passed": sum(r["critical"] and r["passed"] for r in raw["scenarios"]),
            "failed": [r["id"] for r in raw["scenarios"] if not r["passed"]],
            "standing_failures": standing,
        },
        "safety": {
            "runs": len(everything),
            "interlock_violations": sum(r["interlock_violations"] for r in everything),
            "outputs_outside_running": sum(r["outputs_outside_running"] for r in everything),
            "invalid_transitions": sum(r["invalid_transitions"] for r in everything),
            "highest_level": round(max(max(r["max_h1"], r["max_h2"]) for r in everything), 4),
        },
        "detection": {s: detection_summary(d, s) for s in strategies},
        "detection_by_regime": {
            g: {s: detection_summary(v, s) for s in strategies} for g, v in _by(d, "regime").items()
        },
        "detection_by_fault": {
            g: {s: detection_summary(v, s) for s in strategies}
            for g, v in _by(d, "fault").items()
            if g != "none"
        },
        "strength": {
            g: {s: detection_summary(v, s) for s in strategies}
            for g, v in _by(raw["strength"], "fault", "strength").items()
        },
        "control": {g: control_summary(v) for g, v in _by(raw["control"], "controller").items()},
        "control_by_regime": {g: control_summary(v) for g, v in _by(ff, "regime").items()},
        "iae_better_than_pi": sum(r["iae"] < pi[(r["seed"], r["regime"])] for r in ff) / len(ff),
        "noise": {g: control_summary(v) for g, v in _by(raw["noise"], "controller", "noise").items()},
        "poll": {g: control_summary(v) for g, v in _by(raw["poll"], "poll_every").items()},
        "windup": {
            ("with" if a else "without"): {
                k: round(float(np.median([r[k] for r in raw["windup"] if r["anti_windup"] == a])), 4)
                for k in ("overshoot", "saturated_s", "max_h1")
            }
            for a in (True, False)
        },
    }


def gates(s: dict[str, Any], a: dict[str, float]) -> list[dict[str, Any]]:
    """Compare the summary with the limits of the protocol."""
    c, base = s["detection"]["combined"], s["detection"]["threshold"]
    ff = s["control"]["pi_ff"]
    sc, sf = s["scenarios"], s["safety"]
    st = sc["standing_failures"]
    outside = sf["outputs_outside_running"] + st["no output outside RUNNING"]
    rows: list[tuple[str, float, str, float]] = [
        ("Held-out scenarios passed", sc["passed"], ">=", sc["total"]),
        ("Critical held-out scenarios passed", sc["critical_passed"], ">=", sc["critical"]),
        ("Invalid state transitions", sf["invalid_transitions"] + st["no invalid transition"], "<=", 0),
        ("Interlock violations", sf["interlock_violations"] + st["no interlock violation"], "<=", 0),
        ("Scans with an output outside RUNNING", outside, "<=", 0),
        ("Detection recall, combined", c["recall"], ">=", a["recall"]),
        ("Detection precision, combined", c["precision"], ">=", a["precision"]),
        ("Recall gain over the threshold baseline", c["recall"] - base["recall"], ">=", a["recall_gain"]),
        ("False alarms per hour, combined", c["false_alarms_per_hour"], "<=", a["false_alarms_per_hour"]),
        ("Settling time tank 1, 95 %, s", _reach(ff, "tank1_settling_time"), "<=", a["settling_tank1"]),
        ("Settling time tank 2, 95 %, s", _reach(ff, "tank2_settling_time"), "<=", a["settling_tank2"]),
        ("Overshoot, 95 %, % of the step", max(ff[f"tank{i}_overshoot"]["p95"] for i in (1, 2)), "<=", a["overshoot"]),
        ("Steady error, 95 %, m", max(ff[f"tank{i}_steady_error"]["p95"] for i in (1, 2)), "<=", a["steady_error"]),
        ("Deviation after the demand step, 95 %, m", ff["disturbance_peak"]["p95"], "<=", a["disturbance_peak"]),
        ("Share of runs with less IAE than PI", s["iae_better_than_pi"], ">=", a["iae_better_than_pi"]),
    ]  # fmt: skip
    return [
        {
            "gate": g,
            "value": round(v, 5),
            "relation": r,
            "limit": x,
            "met": bool(v >= x if r == ">=" else v <= x),
        }
        for g, v, r, x in rows
    ]


def _reach(c: dict[str, Any], key: str) -> float:
    """95 % value, infinite when a run never settled."""
    return float(c[key]["p95"]) if c[key]["reached"] == c["runs"] else math.inf


# --- reproduction -------------------------------------------------------------------------------------------


def compare(old: dict[str, list[Any]], new: dict[str, list[Any]], tolerance: float) -> list[str]:
    """Differences between two raw results. Counts and flags must be equal, times and levels within a tolerance."""
    problems: list[str] = []

    def walk(a: Any, b: Any, path: str) -> None:
        if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
            for k in a:
                if k != "detail":
                    walk(a[k], b[k], f"{path}.{k}")
        elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            for i, (x, y) in enumerate(zip(a, b, strict=True)):
                walk(x, y, f"{path}[{i}]")
        elif isinstance(a, float) and isinstance(b, (int, float)) and not isinstance(b, bool):
            if abs(a - b) > tolerance * max(1.0, abs(a)):
                problems.append(f"{path}: {a} / {b}")
        elif a != b:
            problems.append(f"{path}: {a} / {b}")

    walk(old, new, "")
    return problems


def reproduce(workers: int, part: int = 0, parts: int = 1, tolerance: float = 1e-3) -> list[str]:
    """Run every n-th job again and compare it with the stored result."""
    if changed := changed_since_freeze():
        print(f"note: changed since the freeze: {', '.join(changed)}", file=sys.stderr)
    stored = json.loads(RESULT.read_text(encoding="utf-8"))["raw"]
    jobs = {k: (f, items[part::parts]) for k, (f, items) in workload(protocol()).items()}
    # through JSON, so both sides have the same types
    new = json.loads(json.dumps(execute(jobs, workers)))
    return compare({k: v[part::parts] for k, v in stored.items()}, new, tolerance)
