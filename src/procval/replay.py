"""Export of recorded scenario runs for the static replay of the operator screen."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .engine import Simulation
from .live import meta, snapshot
from .scenarios import Scenario, load
from .signals import TAGS
from .supervisor import State

# id -> what to watch
CHOSEN = {
    "D04": "Tank 1 loses water at 250 s. Control holds the level, detection names the leak.",
    "N02": "Both setpoints change. The feedforward keeps the other tank steady.",
    "S01": "The level signal of tank 1 is lost at 250 s. Interlock I6 stops pump and valve.",
    "S04": "The level signal freezes and the controller keeps filling. The independent switch ends it at 0.90 m.",
    "S06": "The level signal drifts slowly. No limit alarm sees it, the volume balance does.",
    "A01": "The pump stops at 250 s. The feedback alarm trips the controller.",
    "C01": "The Modbus link is cut for 30 s. Outputs go off and stay off until the operator resets and starts.",
    "C04": "Every fifth register block is corrupted. The checksum refuses it and control goes on.",
    "R04": "Emergency stop. Acknowledge, reset and start are tried too early and refused.",
}


def record(sc: Scenario) -> dict[str, Any]:
    sim = Simulation(sc.config())
    frames = []
    for k in range(round(sc.duration * 10)):
        sim.step()
        if k % 10 == 0:
            frames.append(snapshot(sim))
    diagnoses: list[dict[str, Any]] = []
    states = [s.name for s in State]
    columns: dict[str, list[Any]] = {}

    def put(name: str, value: Any) -> None:
        columns.setdefault(name, []).append(value)

    for f in frames:
        put("t", round(f["t"], 1))
        put("state", states.index(f["state"]))
        for i, tag in enumerate(TAGS):
            put(tag, f["v"][i])
            put(f"q_{tag}", f["q"][i])
        for i in (0, 1):
            put(f"sp{i + 1}", f["sp"][i])
            put(f"target{i + 1}", f["target"][i])
        put("pump", f["cmd"][0])
        put("valve", f["cmd"][1])
        for name in ("alarms", "unacked", "interlocks", "age"):
            put(name, f[name])
        put("saturated", int(f["saturated"]))
        put("historian", int(f["historian"]))
        for i, r in enumerate(f["res"]):
            put(f"r{i + 1}", r)
        if f["diag"] and f["diag"] not in diagnoses:
            diagnoses.append(f["diag"])
        put("diag", diagnoses.index(f["diag"]) if f["diag"] else -1)
    faults = [{"label": f.label, "start": f.start, "end": f.end} for f in sim.config.faults]
    first = min((f.start for f in sim.config.faults), default=sc.duration - 1)
    return {
        "id": sc.id,
        "title": sc.title,
        "text": CHOSEN[sc.id],
        "states": states,
        "tags": list(TAGS),
        "diagnoses": diagnoses,
        "faults": faults,
        "start_at": int(min(first + 60, sc.duration - 1)),
        "columns": columns,
        "counters": [f["counters"] for f in frames],
    }


def export(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    library = {s.id: s for s in load()}
    for name in CHOSEN:
        data = json.dumps(record(library[name]), separators=(",", ":"))
        (folder / f"{name}.json").write_text(data + "\n", encoding="utf-8", newline="\n")
    index = {"meta": meta(), "scenarios": [{"id": n, "title": library[n].title} for n in CHOSEN]}
    (folder / "index.json").write_text(
        json.dumps(index, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
    )
