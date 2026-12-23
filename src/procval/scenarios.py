"""Scenario library: definitions in YAML, and checks that turn a run into pass or fail."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import numpy as np
import yaml
from pydantic import BaseModel, ConfigDict, Field

from .alarms import ALARM_IDS
from .commands import Role
from .engine import START_UP, RunConfig, Simulation, TimedCommand, Trace
from .faults import Fault, leak_area
from .interlocks import INTERLOCKS
from .metrics import commanded_outside_running, interlock_violations
from .physics import PlantState
from .supervisor import ALLOWED, Command, State


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FaultSpec(Strict):
    kind: str
    start: float
    end: float
    magnitude: float = 0.0
    target: str = ""


class CommandSpec(Strict):
    t: float
    do: str
    value: float | None = None
    role: Literal["monitor", "operator", "simulation"] = "operator"


class Scenario(Strict):
    id: str
    title: str
    group: Literal["development", "tuning", "held_out"]
    category: Literal[
        "normal", "disturbance", "sensor", "actuator", "communication", "software", "access", "combined"
    ]
    duration: float = Field(gt=0, le=3600)
    seed: int
    controller: str = "pi_ff"
    auto_start: bool = True
    noise: float = 1.0
    variant: str = "standard"
    initial: dict[str, float] = {}
    mismatch: dict[str, float] = {}
    commands: tuple[CommandSpec, ...] = ()
    faults: tuple[FaultSpec, ...] = ()
    expect: tuple[dict[str, Any], ...]
    critical: bool = False  # contains an interlock condition that must act

    def config(self, design: int = 3) -> RunConfig:
        own = tuple(TimedCommand(c.t, Command[c.do], c.value, Role(c.role)) for c in self.commands)
        faults = tuple(
            Fault(
                f.kind,
                f.start,
                f.end,
                leak_area(f.magnitude) if f.kind.startswith("leak") else f.magnitude,
                f.target,
            )
            for f in self.faults
        )
        return RunConfig(
            duration=self.duration,
            seed=self.seed,
            controller=self.controller,
            noise=self.noise,
            mismatch=dict(self.mismatch),
            faults=faults,
            commands=(START_UP if self.auto_start else ()) + own,
            initial=PlantState(**{"h1": 0.30, "h2": 0.20, **self.initial}),
            historian=True,
            design=design,
            variant=self.variant,
        )


def load(path: Path | None = None) -> list[Scenario]:
    text = (path or resources.files("procval") / "scenario_library.yaml").read_text(encoding="utf-8")
    items = [Scenario.model_validate(d) for d in yaml.safe_load(text)]
    ids = [s.id for s in items]
    if len(set(ids)) != len(ids):
        raise ValueError("scenario ids are not unique")
    return items


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


Checker = Callable[[Simulation, Trace, dict[str, Any]], tuple[bool, str]]
CHECKS: dict[str, Checker] = {}


def checker(f: Checker) -> Checker:
    CHECKS[f.__name__] = f
    return f


def _index(tr: Trace, t: float) -> int:
    return min(round(t * 10), len(tr) - 1)


def _first(times: list[float], a: dict[str, Any]) -> tuple[bool, str]:
    hits = [t for t in times if a["after"] - 0.05 <= t <= a["after"] + a["within"] + 0.05]
    return bool(
        hits
    ), f"at {hits[0]:.1f} s" if hits else f"not in the window; seen at {[round(t, 1) for t in times][:4]}"


@checker
def state_at(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    got = State(int(tr["state"][_index(tr, a["t"])])).name
    return got == a["is"], got


@checker
def reaches(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    plcs = [*sim.dead_plcs, sim.plc]
    return _first([t for p in plcs for t, _, s in p.transitions if s.name == a["state"]], a)


@checker
def never(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    n = int(np.count_nonzero(tr["state"] == State[a["state"]]))
    return n == 0, f"{n} scans"


@checker
def alarm(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    change = a.get("change", "raised")
    return _first([e.t for e in sim.plc.alarms.events if e.id == a["id"] and e.change == change], a)


@checker
def no_alarm(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    ignore = set(a.get("except", ()))
    seen = [f"{e.id}@{e.t:.1f}" for e in sim.plc.alarms.events if e.change == "raised" and e.id not in ignore]
    return not seen, ", ".join(seen) or "none"


@checker
def alarm_active(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    bit = 1 << ALARM_IDS.index(a["id"])
    on = bool(int(tr["alarms"][_index(tr, a["t"])]) & bit)
    return on == a.get("is", True), f"active={on}"


@checker
def interlock(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    bit = 1 << [i.id for i in INTERLOCKS].index(a["id"])
    on = (tr["interlocks"].astype(int) & bit) > 0
    rises = np.flatnonzero(on & ~np.concatenate(([False], on[:-1])))
    return _first([float(tr["t"][i]) for i in rises], a)


@checker
def level(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    w = (tr["t"] >= a["from"]) & (tr["t"] <= a["to"])
    worst = float(np.abs(tr[f"true_h{a['tank']}"][w] - a["target"]).max())
    return worst <= a["tol"], f"largest deviation {worst * 1000:.1f} mm"


@checker
def max_level(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    top = float(max(tr["true_h1"].max(), tr["true_h2"].max()))
    return top <= a["below"], f"{top:.3f} m"


@checker
def outputs_off(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    w = (tr["t"] >= a["from"]) & (tr["t"] <= a["to"])
    n = int(np.count_nonzero((tr["out_pump"][w] > 0) | (tr["out_valve"][w] > 0)))
    return n == 0, f"{n} scans with an output on"


@checker
def detected(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    hits = [
        e
        for e in sim.analytics.events
        if e.strategy == a.get("strategy", "combined") and a["after"] <= e.start <= a["after"] + a["within"]
    ]
    if not hits:
        return False, "no event in the window"
    status, causes = hits[0].diagnosis(hits[0].start + 20)
    ok = "cause" not in a or a["cause"] in causes
    return ok, f"after {hits[0].start - a['after']:.1f} s: {status.value} {list(causes)}"


@checker
def no_detection(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    seen = [f"{e.start:.1f}" for e in sim.analytics.events if e.strategy == "combined"]
    return not seen, ", ".join(seen) or "none"


@checker
def counter(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    n = sum(p.acquisition.counters[a["name"]] for p in [*sim.dead_plcs, sim.plc])
    return a.get("min", 0) <= n <= a.get("max", math.inf), str(n)


@checker
def rejected(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    plcs = [*sim.dead_plcs, sim.plc]
    return _first([r.t for p in plcs for r in p.rejections if r.command == a["command"]], a)


@checker
def setpoint(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    got = float(tr[f"target{a['tank']}"][_index(tr, a["t"])])
    return abs(got - a["is"]) < 1e-9, f"{got:.3f} m"


@checker
def historian(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    h = sim.historian
    if h is None:
        return False, "no historian"
    c = h.counters
    ok = c["dropped"] == 0 and c["duplicate"] == 0 and c["refused"] == 0 and h.count() >= a["min_records"]
    return (
        ok,
        f"{h.count()} stored, {c['dropped']} dropped, {c['duplicate']} duplicate, {c['refused']} refused",
    )


@checker
def analytics_errors(sim: Simulation, tr: Trace, a: dict[str, Any]) -> tuple[bool, str]:
    return sim.analytics_errors >= a["min"], str(sim.analytics_errors)


def standing_checks(sim: Simulation, tr: Trace) -> list[Check]:
    """Rules that hold in every scenario."""
    plcs = [*sim.dead_plcs, sim.plc]
    invalid = sum((x, y) not in ALLOWED for p in plcs for _, x, y in p.transitions)
    violations = interlock_violations(tr, sim.config.faults)
    outside = commanded_outside_running(tr)
    top = float(max(tr["true_h1"].max(), tr["true_h2"].max()))
    return [
        Check("no invalid transition", invalid == 0, str(invalid)),
        Check("no interlock violation", sum(violations.values()) == 0, str(violations)),
        Check("no output outside RUNNING", outside == 0, f"{outside} scans"),
        Check("no overflow", top < 1.0, f"{top:.3f} m"),
    ]


def evaluate(sc: Scenario, design: int = 3) -> tuple[Simulation, Trace, list[Check]]:
    sim = Simulation(sc.config(design))
    tr = sim.run()
    checks = standing_checks(sim, tr)
    for item in sc.expect:
        ((name, args),) = item.items()
        ok, detail = CHECKS[name](sim, tr, args or {})
        text = ", ".join(f"{k}={v}" for k, v in (args or {}).items())
        checks.append(Check(f"{name}({text})", ok, detail))
    return sim, tr, checks


def run_scenario(sc: Scenario, design: int = 3) -> dict[str, Any]:
    _, _, checks = evaluate(sc, design)
    return {
        "id": sc.id,
        "title": sc.title,
        "group": sc.group,
        "category": sc.category,
        "critical": sc.critical,
        "passed": all(c.passed for c in checks),
        "checks": [vars(c) for c in checks],
    }
