"""Test of the detection method on measured data: SKAB, the Skoltech Anomaly Benchmark.

The recordings come from a real water circulation rig with a pump and valves, not from the tanks of this project.
The signals differ, so the tank model cannot be used. What is tested is the method: a relation between signals is
learned from the healthy start of a recording, and a CUSUM watches the difference. The baseline is a limit on each
signal, as in the simulation.

The data are not part of this repository (GPL-3.0). See docs/EVALUATION.md for the download.

python -I scripts/skab_benchmark.py skab.tar.gz develop   choose the settings on the development files
python -I scripts/skab_benchmark.py skab.tar.gz score     score the held-out files once with fixed settings
"""

from __future__ import annotations

import csv
import hashlib
import io
import itertools
import json
import sys
import tarfile
from pathlib import Path
from typing import Any

import numpy as np

SHA256 = "94697857befc4481ddb328ad097acc8f7db688fae20870946e6eda37a2cd52b1"
SOURCE = "https://github.com/waico/SKAB, commit b2c0d46c2971dcbfe71e26087b6d231998bb91c2"
OUT = Path(__file__).resolve().parents[1] / "evaluation" / "results" / "skab.json"
HEALTHY = 400  # rows at the start of each file that are free of anomalies, as in the SKAB paper
# Best F1 on the development files, found with "develop".
SETTINGS: dict[str, Any] = {"threshold": [3.0], "residual": [1.0, 1.5, 80.0]}


def is_development(name: str) -> bool:
    """valve2 and the odd files of 'other'. Held out: valve1 and the even files of 'other'."""
    folder, file = name.split("/")
    return folder == "valve2" or (folder == "other" and int(file) % 2 == 1)


def load(archive: Path) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("this is not the expected archive")
    out = {}
    with tarfile.open(archive) as tar:  # read in memory, nothing is extracted
        for m in tar.getmembers():
            parts = m.name.split("/")
            if len(parts) != 4 or parts[2] not in ("valve1", "valve2", "other") or not m.isfile():
                continue
            f = tar.extractfile(m)
            if f is None:
                continue
            rows = list(csv.reader(io.TextIOWrapper(f, "utf-8"), delimiter=";"))
            x = np.array([r[1:9] for r in rows[1:]], dtype=float)
            y = np.array([float(r[9]) for r in rows[1:]]) > 0.5
            out[f"{parts[2]}/{parts[3].removesuffix('.csv')}"] = (x, y)
    return out


def threshold(x: np.ndarray, limit: float) -> np.ndarray:
    base = x[:HEALTHY]
    return np.asarray((np.abs(x - base.mean(0)) / (base.std(0) + 1e-9)).max(1) > limit)


def residual(x: np.ndarray, ridge: float, k: float, h: float) -> np.ndarray:
    """Predict every signal from the others, then run a two-sided CUSUM on each scaled difference."""
    base = x[:HEALTHY]
    z = (x - base.mean(0)) / (base.std(0) + 1e-9)
    r = np.empty_like(z)
    for i in range(z.shape[1]):
        a = np.delete(z, i, 1)
        t = a[:HEALTHY]
        w = np.linalg.solve(t.T @ t + ridge * HEALTHY * np.eye(t.shape[1]), t.T @ z[:HEALTHY, i])
        d = z[:, i] - a @ w
        r[:, i] = d / (d[:HEALTHY].std() + 1e-9)
    hi = lo = np.zeros(r.shape[1])
    out = np.zeros(len(r), dtype=bool)
    for n, d in enumerate(r):
        hi = np.clip(hi + d - k, 0, 2 * h)
        lo = np.clip(lo - d - k, 0, 2 * h)
        out[n] = max(hi.max(), lo.max()) > h
    return out


def score(files: dict[str, tuple[np.ndarray, np.ndarray]], alarms: dict[str, np.ndarray]) -> dict[str, float]:
    """Row by row after the healthy start, plus: was the anomaly of the file found at all."""
    tp = fp = fn = tn = found = early = 0
    delays = []
    for name, (_, y) in files.items():
        a, b = alarms[name][HEALTHY:], y[HEALTHY:]
        tp, fp = tp + int((a & b).sum()), fp + int((a & ~b).sum())
        fn, tn = fn + int((~a & b).sum()), tn + int((~a & ~b).sum())
        start = int(np.argmax(b))
        early += bool(a[:start].any())
        hit = np.flatnonzero(a & b)
        if len(hit):
            found += 1
            delays.append(int(hit[0]) - start)
    return {
        "files": len(files),
        "f1": round(2 * tp / max(2 * tp + fp + fn, 1), 4),
        "precision": round(tp / max(tp + fp, 1), 4),
        "recall": round(tp / max(tp + fn, 1), 4),
        "false_alarm_rate": round(fp / max(fp + tn, 1), 4),
        "missed_rate": round(fn / max(fn + tp, 1), 4),
        "anomalies_found": found,
        "files_with_alarm_before_anomaly": early,
        "median_delay_rows": float(np.median(delays)) if delays else -1.0,
    }


def develop(files: dict[str, tuple[np.ndarray, np.ndarray]]) -> None:
    def best(name: str, grid: list[tuple[float, ...]], f: Any) -> None:
        rows = [(score(files, {n: f(x, *g) for n, (x, _) in files.items()}), g) for g in grid]
        rows.sort(key=lambda r: -r[0]["f1"])
        for s, g in rows[:3]:
            print(name, g, s)

    best("threshold", [(k,) for k in (3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 15.0)], threshold)
    grid = itertools.product((0.01, 0.1, 1.0), (0.5, 1.0, 1.5, 2.0, 3.0), (5.0, 10.0, 20.0, 40.0, 80.0))
    best("residual", list(grid), residual)


def main() -> int:
    archive, action = Path(sys.argv[1]), sys.argv[2]
    data = load(archive)
    dev = {k: v for k, v in data.items() if is_development(k)}
    held = {k: v for k, v in data.items() if not is_development(k)}
    print(f"{len(dev)} development files, {len(held)} held-out files")
    if action == "develop":
        develop(dev)
        return 0
    if OUT.exists():
        raise SystemExit("already scored")
    result: dict[str, Any] = {"source": SOURCE, "archive_sha256": SHA256, "settings": SETTINGS}
    for part, files in (("development", dev), ("held_out", held)):
        a = {n: threshold(x, *SETTINGS["threshold"]) for n, (x, _) in files.items()}
        b = {n: residual(x, *SETTINGS["residual"]) for n, (x, _) in files.items()}
        both = {n: a[n] | b[n] for n in files}
        always = {n: np.ones(len(v), dtype=bool) for n, v in a.items()}
        result[part] = {
            "names": sorted(files),
            "threshold": score(files, a),
            "residual": score(files, b),
            "either": score(files, both),
            "always_alarm": score(files, always),
        }
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result["held_out"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
