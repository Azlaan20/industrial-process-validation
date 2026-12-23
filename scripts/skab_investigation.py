"""Why has the residual detector no advantage on the measured data, and does a better one have one?

    python -I scripts/skab_investigation.py skab.tar.gz

Every file was scored before, so nothing here is a fresh test. To keep the comparison fair, the settings for each file
are chosen on the files of the other folds only (nested, five folds, the same for all methods). The difference to the
limits comes with an interval over files.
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
spec = importlib.util.spec_from_file_location("skab_benchmark", HERE / "skab_benchmark.py")
if spec is None or spec.loader is None:
    raise ImportError("scripts/skab_benchmark.py is missing")
skab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skab)

HEALTHY = skab.HEALTHY
FIT = 250  # rows used for the relation. The scale of the difference then comes from rows that the fit has not seen
OUT = HERE.parent / "evaluation" / "results" / "skab_investigation.json"
Counts = tuple[int, int, int, int, int, int]  # tp, fp, fn, tn, found, alarm before the anomaly


def smooth(x: np.ndarray, n: int) -> np.ndarray:
    """Mean of the last n rows."""
    c = np.cumsum(np.vstack([np.zeros((1, x.shape[1])), x]), 0)
    i = np.arange(1, len(x) + 1)
    j = np.maximum(i - n, 0)
    return np.asarray((c[i] - c[j]) / (i - j)[:, None])


def scaled(x: np.ndarray, honest: bool) -> np.ndarray:
    """Zero mean and unit spread, both from the healthy start or, if ``honest``, the spread from its unseen part."""
    part = x[FIT:HEALTHY] if honest else x[:HEALTHY]
    return np.asarray(
        (x - x[:HEALTHY].mean(0)) / (np.sqrt(((part - x[:HEALTHY].mean(0)) ** 2).mean(0)) + 1e-9)
    )


def differences(x: np.ndarray, ridge: float, honest: bool) -> np.ndarray:
    """Every signal minus its prediction from the others."""
    n = FIT if honest else HEALTHY
    z = (x - x[:n].mean(0)) / (x[:n].std(0) + 1e-9)
    r = np.empty_like(z)
    for i in range(z.shape[1]):
        a = np.delete(z, i, 1)
        w = np.linalg.solve(a[:n].T @ a[:n] + ridge * n * np.eye(a.shape[1]), a[:n].T @ z[:n, i])
        r[:, i] = z[:, i] - a @ w
    return scaled(r, honest)


def cusum(r: np.ndarray, settings: list[tuple[float, float]]) -> np.ndarray:
    """Alarm for every row and every pair of allowance and limit."""
    k, h = (np.array([s[i] for s in settings])[:, None] for i in (0, 1))
    hi = lo = np.zeros((len(settings), r.shape[1]))
    out = np.zeros((len(r), len(settings)), dtype=bool)
    for n, d in enumerate(r):
        hi, lo = np.clip(hi + d - k, 0, 2 * h), np.clip(lo - d - k, 0, 2 * h)
        out[n] = (np.maximum(hi, lo) > h).any(1)
    return out


def methods(x: np.ndarray) -> dict[str, dict[str, np.ndarray]]:
    """Alarms of every method with every setting."""
    out: dict[str, dict[str, np.ndarray]] = {}
    limits = (2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0)
    z = np.abs(scaled(x, False)).max(1)
    out["limits"] = {f"{k}": z > k for k in limits}
    out["limits, mean of n rows"] = {
        f"{k}, n={n}": np.abs(scaled(smooth(x, n), False)).max(1) > k for n in (5, 15, 30) for k in limits
    }
    pairs = list(itertools.product((0.5, 1.0, 1.5, 2.0, 3.0), (5.0, 10.0, 20.0, 40.0, 80.0)))
    for name, honest in (("residual as scored", False), ("residual, spread from unseen rows", True)):
        out[name] = {}
        for ridge in (0.01, 0.1, 1.0):
            alarm = cusum(differences(x, ridge, honest), pairs)
            out[name] |= {f"ridge={ridge}, k={k}, h={h}": alarm[:, i] for i, (k, h) in enumerate(pairs)}
    out["squared residual of all signals, mean of n rows"] = {}
    for ridge, n in itertools.product((0.1, 1.0), (5, 15, 30)):
        q = smooth((differences(x, ridge, True) ** 2).mean(1, keepdims=True), n)[:, 0]
        out["squared residual of all signals, mean of n rows"] |= {
            f"ridge={ridge}, n={n}, limit={c}": q > c for c in (1.5, 2.0, 3.0, 5.0, 8.0, 12.0)
        }
    return out


def count(alarm: np.ndarray, truth: np.ndarray) -> Counts:
    a, b = alarm[HEALTHY:], truth[HEALTHY:]
    start = int(np.argmax(b))
    return (int((a & b).sum()), int((a & ~b).sum()), int((~a & b).sum()), int((~a & ~b).sum()),
            int((a & b).any()), int(a[:start].any()))  # fmt: skip


def f1(c: np.ndarray) -> float:
    return float(2 * c[0] / max(2 * c[0] + c[1] + c[2], 1))


def main() -> int:
    data = skab.load(Path(sys.argv[1]))
    names = sorted(data)
    fold = {n: i % 5 for i, n in enumerate(np.random.default_rng(0).permutation(names))}
    table: dict[str, dict[str, dict[str, Counts]]] = {}
    for n in names:
        x, y = data[n]
        for m, settings in methods(x).items():
            for s, alarm in settings.items():
                table.setdefault(m, {}).setdefault(s, {})[n] = count(alarm, y)
    chosen: dict[str, dict[str, np.ndarray]] = {}
    found: dict[str, np.ndarray]
    result: dict[str, Any] = {"files": len(names), "folds": 5, "source": skab.SOURCE, "methods": {}}
    for m, options in table.items():
        used: list[str] = []
        found = {}
        for k in range(5):
            train = [n for n in names if fold[n] != k]
            best = max(options, key=lambda s: f1(np.sum([options[s][n] for n in train], 0)))
            used.append(best)
            found |= {n: np.array(settings[best][n]) for n in names if fold[n] == k}
        c = np.sum(list(found.values()), 0)
        chosen[m] = found
        result["methods"][m] = {
            "f1": round(f1(c), 4),
            "precision": round(float(c[0] / (c[0] + c[1])), 4),
            "recall": round(float(c[0] / (c[0] + c[2])), 4),
            "false_alarm_rate": round(float(c[1] / (c[1] + c[3])), 4),
            "anomalies_found": int(c[4]),
            "files_with_alarm_before_anomaly": int(c[5]),
            "settings_per_fold": used,
        }
    rng = np.random.default_rng(1)
    picks = rng.integers(0, len(names), (4000, len(names)))
    base = np.array([chosen["limits"][n] for n in names])
    for m, rows in chosen.items():
        mine = np.array([rows[n] for n in names])
        d = [f1(mine[i].sum(0)) - f1(base[i].sum(0)) for i in picks]
        result["methods"][m]["f1_minus_limits_interval95"] = [
            round(float(q), 4) for q in np.percentile(d, [2.5, 97.5])
        ]
    drift = []
    for n in names:
        x, y = data[n]
        z = (x - x[:HEALTHY].mean(0)) / (x[:HEALTHY].std(0) + 1e-9)
        start = HEALTHY + int(np.argmax(y[HEALTHY:]))
        drift.append(float(np.abs(z[HEALTHY:start].mean(0)).max()) if start > HEALTHY else 0.0)
    result["healthy_drift"] = {
        "meaning": "largest mean shift of a signal between the first 400 rows and the healthy rows after them, "
        "in standard deviations",
        "median": round(float(np.median(drift)), 2),
        "files_above_1": int(sum(v > 1 for v in drift)),
    }
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
