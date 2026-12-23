"""Third look at the measured data: does knowing the operating point or waiting for persistence help the residuals?

    python -I scripts/skab_operating_point.py skab.tar.gz

Every file was scored before, so this is an analysis and no fresh test. Folds, scoring and the choice of settings on the
other folds are those of skab_investigation.py. Compared with the better simple method, limits on averaged rows.
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("skab_investigation", HERE / "skab_investigation.py")
if spec is None or spec.loader is None:
    raise ImportError("scripts/skab_investigation.py is missing")
inv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inv)

OUT = HERE.parent / "evaluation" / "results" / "skab_operating_point.json"
SIMPLE = "limits, mean of n rows"
LIMITS, ROWS = (2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0), (5, 15, 30)


def curved(x: np.ndarray, ridge: float) -> np.ndarray:
    """Every signal minus its prediction from the others and their squares, so the relation may bend with the load."""
    n = inv.FIT
    z = np.clip((x - x[:n].mean(0)) / (x[:n].std(0) + 1e-9), -20, 20)
    r = np.empty_like(z)
    for i in range(z.shape[1]):
        a = np.delete(z, i, 1)
        a = np.hstack([a, a**2 - (a[:n] ** 2).mean(0)])
        w = np.linalg.solve(a[:n].T @ a[:n] + ridge * n * np.eye(a.shape[1]), a[:n].T @ z[:n, i])
        r[:, i] = z[:, i] - a @ w
    return np.asarray(r)


def lasting(alarm: np.ndarray, n: int) -> np.ndarray:
    """True where the alarm was on in every one of the last n rows."""
    return np.asarray(inv.smooth(alarm[:, None].astype(float), n)[:, 0] > 1 - 1e-9)


def peak(r: np.ndarray, n: int) -> np.ndarray:
    """Largest scaled deviation of the averaged signals in each row."""
    return np.asarray(np.abs(inv.scaled(inv.smooth(r, n), False)).max(1))


def methods(x: np.ndarray) -> dict[str, dict[str, np.ndarray]]:
    simple = {f"{k}, n={n}": peak(x, n) > k for n in ROWS for k in LIMITS}
    out: dict[str, dict[str, np.ndarray]] = {SIMPLE: simple}
    raw = np.abs(inv.scaled(x, False)).max(1)
    out["limits, on for n rows"] = {f"{k}, n={n}": lasting(raw > k, n) for n in (3, 5, 10) for k in LIMITS}
    linear: dict[str, np.ndarray] = {}
    bent: dict[str, np.ndarray] = {}
    for ridge, n in itertools.product((0.1, 1.0), ROWS):
        a, b = peak(inv.differences(x, ridge, True), n), peak(curved(x, ridge), n)
        linear |= {f"ridge={ridge}, n={n}, limit={k}": a > k for k in LIMITS}
        bent |= {f"ridge={ridge}, n={n}, limit={k}": b > k for k in LIMITS}
    out["residual, mean of n rows"] = linear
    out["residual with bent relation, mean of n rows"] = bent
    for name, join in (("limits or residual", np.logical_or), ("limits and residual", np.logical_and)):
        out[f"{name}, mean of 15 rows"] = {
            f"limit={k}, residual limit={q}": join(
                simple[f"{k}, n=15"], linear[f"ridge=1.0, n=15, limit={q}"]
            )
            for k in LIMITS
            for q in LIMITS
        }
    return out


def main() -> int:
    data = inv.skab.load(Path(sys.argv[1]))
    names = sorted(data)
    fold = {n: i % 5 for i, n in enumerate(np.random.default_rng(0).permutation(names))}
    table: dict[str, dict[str, dict[str, Any]]] = {}
    for n in names:
        x, y = data[n]
        for m, settings in methods(x).items():
            for s, alarm in settings.items():
                table.setdefault(m, {}).setdefault(s, {})[n] = inv.count(alarm, y)
    chosen: dict[str, np.ndarray] = {}
    result: dict[str, Any] = {"files": len(names), "folds": 5, "source": inv.skab.SOURCE, "methods": {}}
    for m, options in table.items():
        rows = np.zeros((len(names), 6))
        for k in range(5):
            train = [n for n in names if fold[n] != k]
            best = max(options, key=lambda s: inv.f1(np.sum([options[s][n] for n in train], 0)))
            for i, n in enumerate(names):
                if fold[n] == k:
                    rows[i] = options[best][n]
        c, chosen[m] = rows.sum(0), rows
        result["methods"][m] = {
            "f1": round(inv.f1(c), 4),
            "precision": round(float(c[0] / (c[0] + c[1])), 4),
            "recall": round(float(c[0] / (c[0] + c[2])), 4),
            "false_alarm_rate": round(float(c[1] / (c[1] + c[3])), 4),
            "anomalies_found": int(c[4]),
            "files_with_alarm_before_anomaly": int(c[5]),
        }
    picks = np.random.default_rng(1).integers(0, len(names), (4000, len(names)))
    for m, rows in chosen.items():
        d = [inv.f1(rows[i].sum(0)) - inv.f1(chosen[SIMPLE][i].sum(0)) for i in picks]
        low, high = np.percentile(d, [2.5, 97.5])
        result["methods"][m]["f1_minus_averaged_limits_interval95"] = [
            round(float(low), 4),
            round(float(high), 4),
        ]
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result["methods"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
