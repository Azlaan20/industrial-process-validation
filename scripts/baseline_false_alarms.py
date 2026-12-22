"""After the scored run: when does the baseline raise its false alarms? Explains a number, changes no score."""

from __future__ import annotations

import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from procval.engine import Simulation
from procval.metrics import score_events
from procval.stochastic import DURATION, Case, build, cases

OUT = Path(__file__).resolve().parents[1] / "evaluation" / "results" / "baseline_false_alarms.json"
START_UP = 40.0  # s of the run. The process is started at about 10 s


def false_alarms(case: Case) -> list[tuple[str, str]]:
    config = build(case, None)
    sim = Simulation(config)
    sim.run()
    events = [e for e in sim.analytics.events if e.strategy == "threshold"]
    out = []
    for e in events:
        if score_events([e], config.faults, DURATION).false_alarms:
            out.append(("start" if e.start < START_UP else "later", e.evidence[0][1] if e.evidence else "?"))
    return out


def main() -> int:
    runs = cases(range(1000, 1024))  # the runs of the scored evaluation
    counts: Counter[tuple[str, str]] = Counter()
    with ProcessPoolExecutor(9) as pool:
        for found in pool.map(false_alarms, runs, chunksize=8):
            counts.update(found)
    result = {
        "runs": len(runs),
        "false_alarms": {f"{when}: {signal}": n for (when, signal), n in counts.items()},
    }
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
