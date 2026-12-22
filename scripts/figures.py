"""Draws every figure in docs/figures from the stored results or from new deterministic runs."""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import matplotlib as mpl
import numpy as np

mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import NullFormatter, ScalarFormatter

from procval.control_study import SEQUENCE, T_DEMAND, T_END
from procval.engine import START_UP, RunConfig, Simulation, TimedCommand
from procval.evaluation import RESULT
from procval.faults import Fault
from procval.report import NAMES
from procval.scenarios import Scenario, load
from procval.supervisor import Command, State

OUT = Path(__file__).resolve().parents[1] / "docs" / "figures"
BLUE, ORANGE, AQUA, YELLOW, GREY = "#257de0", "#f47230", "#00b894", "#f2a600", "#8a9096"
mpl.rcParams.update(
    {
        "font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": "#8a9096", "axes.grid": True, "grid.color": "#e3e6e8", "axes.axisbelow": True,
        "axes.titlesize": 10, "axes.titlelocation": "left", "legend.frameon": False, "figure.dpi": 150,
        "lines.linewidth": 1.6, "savefig.facecolor": "white", "figure.constrained_layout.use": True,
    }
)  # fmt: skip
LPM = 60000
LIBRARY = {s.id: s for s in load()}


def save(fig: Any, name: str, note: str = "Simulation") -> None:
    room = 0.17 / fig.get_figheight()  # keeps the note clear of the axis labels
    fig.get_layout_engine().set(rect=(0, room, 1, 1 - room))
    fig.text(0.995, 0.002, note, ha="right", va="bottom", fontsize=7, color="#5c6166")
    fig.savefig(OUT / f"{name}.png", metadata={"Software": ""})
    plt.close(fig)


def simulate(config: RunConfig) -> dict[str, np.ndarray]:
    return Simulation(config).run().data


def scenario(name: str) -> tuple[Scenario, dict[str, np.ndarray], Simulation]:
    sim = Simulation(LIBRARY[name].config())
    return LIBRARY[name], sim.run().data, sim


def shade(ax: Any, start: float, end: float, text: str = "") -> None:
    ax.axvspan(start, end, color="#eceff1", zorder=0, lw=0)
    if text:
        ax.text(
            start + 2, 0.97, text, transform=ax.get_xaxis_transform(), va="top", fontsize=8, color="#5c6166"
        )


def level_responses() -> None:
    fig, axes = plt.subplots(2, 1, figsize=(8, 5.2), sharex=True)
    shown = {"on_off": YELLOW, "p": AQUA, "pi": ORANGE, "pi_ff": BLUE}
    for kind, colour in shown.items():
        d = simulate(RunConfig(duration=T_END, controller=kind, commands=SEQUENCE,
                               faults=(Fault("demand", T_DEMAND, T_END, 0.62),)))  # fmt: skip
        for i, ax in enumerate(axes, 1):
            ax.plot(
                d["t"], d[f"true_h{i}"], color=colour, label=NAMES[kind], zorder=3 if kind == "pi_ff" else 2
            )
        target = d
    for i, ax in enumerate(axes, 1):
        ax.plot(target["t"], target[f"target{i}"], color="#191919", ls="--", lw=1, label="Setpoint")
        ax.set_ylabel(f"Level tank {i} in m")
        ax.axvline(T_DEMAND, color=GREY, lw=1)
        ax.set_xlim(240, T_END)
    axes[0].set_ylim(0.52, 0.76)
    axes[1].set_ylim(0.33, 0.54)
    axes[0].set_title("Setpoint steps at 300 s and 450 s, higher demand from 600 s")
    axes[1].set_xlabel("Time in s")
    axes[0].legend(ncols=5, loc="lower right", fontsize=8)
    save(fig, "level_responses")


def flows_and_actuators() -> None:
    d = simulate(
        RunConfig(duration=T_END, commands=SEQUENCE, faults=(Fault("demand", T_DEMAND, T_END, 0.62),))
    )
    fig, (a, b) = plt.subplots(2, 1, figsize=(8, 4.8), sharex=True)
    for tag, name, c in (
        ("true_q_in", "Pump", BLUE),
        ("true_q12", "Transfer", ORANGE),
        ("true_q_out", "Outlet", AQUA),
    ):
        a.plot(d["t"], d[tag] * LPM, color=c, label=name)
    a.set_ylabel("Flow in L/min")
    a.set_title("Flows and actuator commands, PI with feedforward")
    b.plot(d["t"], d["cmd_pump"] * 100, color=BLUE, label="Pump speed")
    b.plot(d["t"], d["cmd_valve"] * 100, color=ORANGE, label="Valve opening")
    b.set_ylabel("Command in %")
    b.set_xlabel("Time in s")
    for ax in (a, b):
        ax.legend(ncols=3, loc="upper right", fontsize=8)
        ax.set_xlim(0, T_END)
    save(fig, "flows_and_actuators")


def controller_comparison(raw: dict[str, Any]) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(8.4, 2.9), sharey=True)
    kinds = list(NAMES)
    for ax, (key, factor, title) in zip(
        axes,
        (("iae", 1, "IAE in m s"), ("disturbance_peak", 1000, "Demand step: deviation in mm"),
         ("effort", 1, "Actuator travel")),
        strict=True,
    ):  # fmt: skip
        for y, k in enumerate(kinds):
            v = np.array([r[key] for r in raw["control"] if r["controller"] == k]) * factor
            ax.plot([v.min(), v.max()], [y, y], color=BLUE, lw=2, alpha=0.45)
            ax.plot(np.median(v), y, "o", color=BLUE, ms=7)
            ax.annotate(
                f"{np.median(v):.3g}",
                (np.median(v), y),
                (0, 7),
                textcoords="offset points",
                ha="center",
                fontsize=8,
            )
        ax.set_xscale("log")
        ax.xaxis.set_minor_formatter(NullFormatter())
        ax.xaxis.set_major_formatter(ScalarFormatter())
        if title.startswith("Actuator"):
            ax.set_xticks([20, 30, 40])
        ax.set_title(title)
        ax.grid(axis="y", visible=False)
        ax.margins(x=0.15, y=0.15)
    axes[0].set_yticks(range(len(kinds)), [NAMES[k] for k in kinds])
    axes[0].invert_yaxis()
    save(fig, "controller_comparison", "Simulation, held-out: median and range of 60 runs, logarithmic axis")


def disturbance() -> None:
    fig, ax = plt.subplots(figsize=(8, 3))
    for kind, c in (("p", AQUA), ("pi", ORANGE), ("pi_ff", BLUE)):
        d = simulate(RunConfig(duration=T_END, controller=kind, commands=SEQUENCE,
                               faults=(Fault("demand", T_DEMAND, T_END, 0.62),)))  # fmt: skip
        w = d["t"] > 580
        ax.plot(d["t"][w] - T_DEMAND, (d["true_h2"][w] - 0.48) * 1000, color=c, label=NAMES[kind])
    ax.axhspan(-5, 5, color="#eceff1", zorder=0, lw=0)
    ax.text(178, 4.6, "band for the recovery time", ha="right", va="top", fontsize=8, color="#5c6166")
    ax.set(
        xlabel="Time after the demand step in s",
        ylabel="Tank 2: deviation in mm",
        title="Demand valve from 50 to 62 %",
    )
    ax.legend(loc="center right", fontsize=8)
    save(fig, "disturbance_recovery")


def windup() -> None:
    commands = (
        *START_UP,
        TimedCommand(5.0, Command.SET_SP1, 0.35),
        TimedCommand(250.0, Command.SET_SP1, 0.75),
    )
    fig, (a, b) = plt.subplots(2, 1, figsize=(8, 4.2), sharex=True)
    for on, c in ((True, BLUE), (False, ORANGE)):
        d = simulate(RunConfig(duration=520, anti_windup=on, commands=commands))
        name = "with anti-windup" if on else "without"
        a.plot(d["t"], d["true_h1"], color=c, label=name)
        b.plot(d["t"], d["cmd_pump"] * 100, color=c, label=name)
    a.plot(d["t"], d["target1"], color="#191919", ls="--", lw=1, label="Setpoint")
    a.set(ylabel="Level tank 1 in m", title="A large step drives the pump to its limit")
    b.set(ylabel="Pump command in %", xlabel="Time in s", xlim=(230, 520))
    a.legend(fontsize=8, loc="lower right")
    save(fig, "anti_windup")


def fault_trajectories() -> None:
    fig, axes = plt.subplots(3, 1, figsize=(8, 6.6))
    for ax, name in zip(axes, ("S06", "S04", "D04"), strict=True):
        sc, d, sim = scenario(name)
        f = sc.faults[0]
        shade(ax, f.start, f.end, "fault active")
        ax.plot(d["t"], d["true_h1"], color=BLUE, label="True level")
        ax.plot(d["t"], d["LT101"], color=ORANGE, lw=1, label="Measured level")
        ax.plot(d["t"], d["target1"], color="#191919", ls="--", lw=1, label="Setpoint")
        first = next(e.start for e in sim.analytics.events if e.strategy == "combined" and e.start >= f.start)
        ax.axvline(first, color="#b3261e", lw=1.2)
        ax.text(
            first + 3, 0.06, f"detected after {first - f.start:.0f} s", transform=ax.get_xaxis_transform(), fontsize=8,
            color="#b3261e",
        )  # fmt: skip
        ax.set(title=sc.title, xlim=(200, sc.duration), ylabel="Tank 1 in m")
    axes[1].axhline(0.9, color=GREY, lw=1)
    axes[1].text(202, 0.905, "interlock switch", fontsize=8, color="#5c6166")
    axes[0].legend(ncols=3, fontsize=8, loc="center", bbox_to_anchor=(0.72, 0.42))
    axes[-1].set_xlabel("Time in s")
    save(fig, "fault_trajectories")


def residuals() -> None:
    sc, d, _ = scenario("D04")
    names = ["R1 volume balance tank 1", "R2 volume balance tank 2", "R3 pump curve", "R4 valve law"]
    fig, axes = plt.subplots(4, 1, figsize=(8, 5.6), sharex=True, sharey=True)
    for i, ax in enumerate(axes):
        shade(ax, sc.faults[0].start, sc.faults[0].end, "leak at tank 1" if i == 0 else "")
        ax.plot(d["t"], d[f"r{i + 1}"], color=BLUE, lw=1)
        for y in (-1, 1):
            ax.axhline(y, color=GREY, lw=1, ls="--")
        ax.set_title(names[i])
        ax.set_xlim(130, sc.duration)
    axes[-1].set_xlabel("Time in s")
    fig.supylabel("Residual in units of its scale", fontsize=9)
    save(fig, "residuals")


def detection_by_fault(s: dict[str, Any]) -> None:
    rows = sorted(s["detection_by_fault"].items(), key=lambda x: (x[1]["threshold"]["recall"], x[0]))
    fig, ax = plt.subplots(figsize=(7.4, 7))
    for y, (_, v) in enumerate(rows):
        a, b = v["threshold"]["recall"] * 100, v["combined"]["recall"] * 100
        ax.plot([a, b], [y, y], color="#cdd1d5", lw=2, zorder=1)
        ax.plot(a, y, "s", color=ORANGE, ms=7, label="Limits (baseline)" if y == 0 else None)
        ax.plot(b, y, "o", color=BLUE, ms=7, label="Combined" if y == 0 else None)
    ax.set_yticks(range(len(rows)), [k for k, _ in rows])
    ax.set(xlabel="Faults found in %, 24 runs per type", xlim=(-3, 103), title="Recall per fault type")
    ax.legend(loc="upper center", ncols=2, bbox_to_anchor=(0.5, -0.07))
    save(fig, "detection_by_fault", "Simulation, held-out")


def detection_delay(raw: dict[str, Any]) -> None:
    by: dict[str, list[float]] = {}
    for r in raw["detection"]:
        if r["fault"] != "none" and r["strategies"]["combined"]["delay"] is not None:
            by.setdefault(r["fault"], []).append(r["strategies"]["combined"]["delay"])
    rows = sorted(by.items(), key=lambda x: np.median(x[1]))
    fig, ax = plt.subplots(figsize=(7.4, 7))
    for y, (_, v) in enumerate(rows):
        ax.plot(v, [y] * len(v), "o", color=BLUE, alpha=0.3, ms=4, mew=0)
        ax.plot(np.median(v), y, "|", color="#191919", ms=12, mew=2, label="Median" if y == 0 else None)
    ax.set_yticks(range(len(rows)), [k for k, _ in rows])
    ax.set(xlabel="Delay in s", title="Time from the start of a fault to its detection")
    ax.legend(loc="lower right")
    save(fig, "detection_delay", "Simulation, held-out; each dot is one run, missed faults are not shown")


def strength(s: dict[str, Any]) -> None:
    table: dict[str, list[tuple[float, float, float]]] = {}
    for k, v in s["strength"].items():
        fault, x = k.split("|")
        table.setdefault(fault, []).append((float(x), v["threshold"]["recall"], v["combined"]["recall"]))
    fig, axes = plt.subplots(2, 4, figsize=(8.6, 3.9), sharex=True, sharey=True)
    for ax, (fault, rows) in zip(axes.flat, table.items(), strict=True):
        x, a, b = np.array(sorted(rows)).T
        ax.plot(x, a * 100, "s-", color=ORANGE, ms=4, label="Limits (baseline)")
        ax.plot(x, b * 100, "o-", color=BLUE, ms=4, label="Combined")
        ax.set_title(fault, fontsize=9)
    fig.supxlabel("Size of the fault, 1 = as in the main experiment", fontsize=9)
    fig.supylabel("Found in %", fontsize=9)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), ncols=2, fontsize=8, loc="outside upper right")
    save(fig, "fault_strength", "Simulation, 10 runs per point")


def mismatch(s: dict[str, Any]) -> None:
    d, c = s["detection_by_regime"], s["control_by_regime"]
    x = ["2 %", "5 %", "10 %"]
    order = ["small", "medium", "large"]
    fig, axes = plt.subplots(1, 3, figsize=(8.4, 2.8))
    for key, colour, name in (("recall", BLUE, "Recall"), ("precision", AQUA, "Precision")):
        axes[0].plot(x, [100 * d[k]["combined"][key] for k in order], "o-", color=colour, label=name)
    axes[0].set(title="Combined detection in %", ylim=(80, 101))
    axes[0].legend(fontsize=8, loc="lower left")
    axes[1].plot(x, [d[k]["combined"]["false_alarms_per_hour"] for k in order], "o-", color=BLUE)
    axes[1].set(title="False alarms per hour")
    axes[1].set_ylim(bottom=0)
    axes[2].plot(x, [c[k]["iae"]["median"] for k in order], "o-", color=BLUE)
    axes[2].set(title="IAE in m s, PI with feedforward")
    axes[2].set_ylim(0, 6)
    fig.supxlabel("Largest parameter error of the design model", fontsize=9)
    save(fig, "model_mismatch", "Simulation, held-out")


def noise_and_polling(s: dict[str, Any]) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(8.6, 2.9))
    for kind, c in (("pi", ORANGE), ("pi_ff", BLUE)):
        v = sorted((float(k.split("|")[1]), x) for k, x in s["noise"].items() if k.split("|")[0] == kind)
        axes[0].plot([a for a, _ in v], [x["iae"]["median"] for _, x in v], "o-", color=c, label=NAMES[kind])
        axes[1].plot(
            [a for a, _ in v], [x["effort"]["median"] for _, x in v], "o-", color=c, label=NAMES[kind]
        )
    axes[0].set(title="IAE in m s", xlabel="Sensor noise, 1 = nominal")
    axes[1].set(title="Actuator travel", xlabel="Sensor noise, 1 = nominal")
    axes[1].legend(fontsize=8)
    p = sorted((int(k), x) for k, x in s["poll"].items())
    axes[2].plot([k * 0.1 for k, _ in p], [x["iae"]["median"] for _, x in p], "o-", color=BLUE)
    axes[2].set(title="IAE in m s, PI with feedforward", xlabel="Interval between two samples in s")
    for ax in (axes[0], axes[1], axes[2]):
        ax.set_ylim(0, ax.get_ylim()[1] * 1.08)
    save(fig, "noise_and_sampling", "Simulation, median of 10 runs per point")


def communication() -> None:
    sc, d, _ = scenario("C01")
    fig, axes = plt.subplots(3, 1, figsize=(8, 5.4), sharex=True)
    for ax in axes:
        shade(ax, 250, 280, "link cut" if ax is axes[0] else "")
        ax.set_xlim(240, 400)
    axes[0].plot(d["t"], np.minimum(d["age"], 40), color=BLUE)
    axes[0].set(ylabel="Data age in s", title=sc.title)
    axes[1].plot(d["t"], d["out_pump"] * 100, color=BLUE, label="Pump")
    axes[1].plot(d["t"], d["out_valve"] * 100, color=ORANGE, label="Valve")
    axes[1].set(ylabel="Output in %")
    axes[1].legend(fontsize=8, loc="lower right")
    axes[2].plot(d["t"], d["true_h1"], color=BLUE, label="Tank 1")
    axes[2].plot(d["t"], d["true_h2"], color=ORANGE, label="Tank 2")
    axes[2].set(ylabel="Level in m", xlabel="Time in s")
    axes[2].legend(fontsize=8, loc="lower right")
    for x, text in ((301, "reset"), (315, "start")):
        axes[1].axvline(x, color="#191919", lw=1, ls=":")
        axes[1].annotate(
            text,
            (x, 0.88),
            (3, 0),
            xycoords=("data", "axes fraction"),
            textcoords="offset points",
            fontsize=8,
        )
    save(fig, "communication_recovery")


def alarm_timeline() -> None:
    sc, d, sim = scenario("R04")
    fig, (a, b) = plt.subplots(2, 1, figsize=(8, 4), sharex=True, height_ratios=(2, 1.3))
    a.step(d["t"], d["state"], color=BLUE, where="post")
    a.set_yticks(range(8), [s.name for s in State], fontsize=8)
    a.set_title(sc.title)
    shade(a, 250, 330, "emergency stop pressed")
    shade(b, 250, 330)
    ids = list(dict.fromkeys(e.id for e in sim.plc.alarms.events))
    for y, name in enumerate(ids):
        events = [e for e in sim.plc.alarms.events if e.id == name]
        start = events[0].t
        end = next((e.t for e in events if e.change in ("cleared", "reset")), sc.duration)
        ack = next((e.t for e in events if e.change == "acknowledged"), end)
        b.plot(
            [start, ack],
            [y, y],
            color="#b3261e",
            lw=8,
            solid_capstyle="butt",
            label="not acknowledged" if y == 0 else None,
        )
        b.plot(
            [ack, end],
            [y, y],
            color=YELLOW,
            lw=8,
            solid_capstyle="butt",
            label="acknowledged, active" if y == 0 else None,
        )
    b.set_yticks(range(len(ids)), ids, fontsize=8)
    b.set(xlabel="Time in s", xlim=(240, 365), ylim=(-0.7, len(ids) - 0.3))
    b.legend(fontsize=8, loc="upper right")
    for c in sc.commands:
        a.annotate(
            c.do, (c.t, 0.03), xycoords=("data", "axes fraction"), rotation=90, fontsize=7, ha="center"
        )
    save(fig, "alarm_timeline")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    stored = json.loads(RESULT.read_text(encoding="utf-8"))
    raw, s = stored["raw"], stored["summary"]
    controller_comparison(raw)
    detection_by_fault(s)
    detection_delay(raw)
    strength(s)
    mismatch(s)
    noise_and_polling(s)
    runs: list[Callable[[], None]] = [
        level_responses, flows_and_actuators, disturbance, windup, fault_trajectories, residuals, communication,
        alarm_timeline,
    ]  # fmt: skip
    with ProcessPoolExecutor(4) as pool:
        for job in [pool.submit(f) for f in runs]:
            job.result()


if __name__ == "__main__":
    main()
