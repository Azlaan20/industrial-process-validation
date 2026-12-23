"""Turns the stored results and the definitions in the code into tables for the documentation and the HMI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .acquisition import COMM_TIMEOUT_S, HOLD_S
from .alarms import ALARMS
from .commands import PERMISSIONS
from .evaluation import FOLDER, RESULT, ROOT, changed_since_freeze
from .field import WATCHDOG_S
from .interlocks import INTERLOCKS
from .registers import INPUT_MAP, OUTPUT_MAP, STATUS_MAP, Reg
from .scenarios import load
from .signals import SIGNALS
from .supervisor import TRANSITIONS
from .timers import SCAN_S

NAMES = {
    "open_loop": "Open loop",
    "on_off": "On-off",
    "p": "P",
    "pi": "PI",
    "pi_ff": "PI with feedforward",
}
STRATEGY = {"threshold": "Limits (baseline)", "residual": "Residuals", "combined": "Combined"}
Table = dict[str, Any]


def pct(x: float | None) -> str:
    return "none" if x is None else f"{100 * x:.1f} %"


def num(x: float | None, digits: int = 1) -> str:
    return "none" if x is None else f"{x:.{digits}f}"


def _read(name: str) -> dict[str, Any] | None:
    p = FOLDER / "results" / name
    if not p.exists():
        return None
    data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
    return data


def _section(title: str, text: str, head: list[str], rows: list[list[str]]) -> dict[str, Any]:
    return {"title": title, "text": text, "table": {"head": head, "rows": rows}}


def _gate_rows(gates: list[dict[str, Any]]) -> list[list[str]]:
    sign = {">=": "at least", "<=": "at most"}
    return [
        [
            g["gate"],
            f"{g['value']:g}",
            f"{sign[g['relation']]} {g['limit']:g}",
            "met" if g["met"] else "missed",
        ]
        for g in gates
    ]


def _skab_section(r: dict[str, Any]) -> dict[str, Any]:
    names = {
        "limits": "Limits on every row, as scored",
        "limits, mean of n rows": "**Limits on averaged rows**",
        "residual as scored": "Residuals, as scored",
        "residual, spread from unseen rows": "Residuals, scale from rows the fit has not seen",
        "squared residual of all signals, mean of n rows": "Squared residual of all signals",
    }
    return _section(
        "Measured data, second look",
        f"All {r['files']} files of SKAB, {r['folds']} folds, settings always chosen on the other folds. **All files had "
        "been scored before, so this is an analysis and no fresh test.**",
        ["Method", "F1", "Better than limits by, 95 % interval", "False alarm rate", "Files with an early alarm"],
        [
            [names[k], f"{v['f1']:.3f}",
             "" if k == "limits" else "{:+.3f} to {:+.3f}".format(*v["f1_minus_limits_interval95"]),
             pct(v["false_alarm_rate"]), str(v["files_with_alarm_before_anomaly"])]
            for k, v in r["methods"].items()
        ],
    )  # fmt: skip


def third_sections() -> list[dict[str, Any]]:
    """Result of the third protocol: naming the cause, and fault types that were never used before."""
    r, skab = _read("held_out_v3.json"), _read("skab_investigation.json")
    if r is None:
        return []
    s, met = r["summary"], sum(g["met"] for g in r["gates"])
    limits, both = _gate_rows(r["gates"]), ("isolation_before", "isolation")

    def total(k: str, x: str) -> str:
        return str(sum(v[x] for v in s[k].values()))

    def label(k: str) -> str:
        return k.replace("_", " ").replace(":", ", ")

    parts = [
        _section(
            "Third evaluation: limits",
            f"New seeds, scored once with commit {r['commit'][:7]}: {met} of {len(limits)} limits met. The first 24 are "
            "those of the second evaluation. Simulation.",
            ["Limit", "Result", "Required", ""],
            limits,
        ),
        _section(
            "Third evaluation: is the cause named correctly?",
            "The same 672 faults for both versions of the detector. *Right:* the true cause is among the named ones. "
            "Listed are the fault types with a wrong cause, and all together.",
            ["Fault", "Found", "Right, before", "Right, now", "Wrong, before", "Wrong, now"],
            [
                *(
                    [label(k), str(v["found"]), *(str(s[b][k][x]) for x in ("cause_named", "wrong_cause") for b in both)]
                    for k, v in s["isolation"].items()
                    if any(s[b][k]["wrong_cause"] for b in both)
                ),
                ["**all 28 types**", total("isolation", "found"),
                 *(total(b, x) for x in ("cause_named", "wrong_cause") for b in both)],
                ["only the true cause named", total("isolation", "found"),
                 *(total(b, "only_the_true_cause") for b in both), "", ""],
            ],
        ),
        _section(
            "Third evaluation: fault types that were never used before",
            "Ten types, 8 runs each, no limit. The detector was not changed for them.",
            ["Fault", "Found", "Cause among the named ones", "Wrong cause"],
            [
                [label(k), f"{v['found']} of {v['runs']}", str(v["cause_named"]), str(v["wrong_cause"])]
                for k, v in s["unseen_isolation"].items()
            ],
        ),
        _section(
            "Third evaluation: was a trip needed, and did it come?",
            "Tank 2 fills from outside, 20 runs per row. A trip is needed when the level passes the limit of 0.90 m.",
            ["Level switch and transmitter", "Needed", "Missed", "Without need", "Highest level without a trip, m"],
            [
                [label(k).replace("double", "dead, and transmitter 30 % too low"),
                 *(str(v[x]) for x in ("needed", "missed", "without_need")),
                 num(v["highest_level_without_a_trip"], 3)]
                for k, v in s["demand_for_a_trip"].items()
            ],
        ),
    ]  # fmt: skip
    return parts + ([_skab_section(skab)] if skab else [])


def second_sections() -> list[dict[str, Any]]:
    """Result of the second protocol. The first result below stays as it was scored."""
    r = _read("held_out_v2.json")
    if r is None:
        return []
    s, met = r["summary"], sum(g["met"] for g in r["gates"])
    d, first = s["detection"], json.loads(RESULT.read_text(encoding="utf-8"))["summary"]["detection"]
    both = ("threshold", "combined")
    group = {
        "far": "Parameters off by 10 to 15 %",
        "piping": "Other pipe law and valve curve, dead band",
        "vessels": "Tapered vessels, other pump curve",
    }
    rows = [("Same equations, up to 10 %", d), *((group[k], v) for k, v in s["extended"].items())]
    rows.append(("Two faults at once", s["pairs"]))
    names = {"pi": "PI", "pi_ff_v1": "First version", "pi_ff_v2": "Second version"}
    limits = _gate_rows(r["gates"])
    return [
        _section(
            "Second evaluation: limits",
            f"New seeds, scored once with commit {r['commit'][:7]}: {met} of {len(limits)} limits met. The first 15 are "
            "those of the first evaluation. Simulation.",
            ["Limit", "Result", "Required", ""],
            limits,
        ),
        _section(
            "Second evaluation: fault detection",
            "672 faults and 72 runs without a fault in each evaluation. The seeds differ, so small differences between "
            "the evaluations mean nothing.",
            ["", *(f"{STRATEGY[k]}, {t}" for k in both for t in ("first", "second"))],
            [
                [title, *(f(x[k][key]) for k in both for x in (first, d))]
                for title, key, f in (
                    ("Recall", "recall", pct),
                    ("Precision", "precision", pct),
                    ("False alarms", "false_positives", lambda x: f"{x:.0f}"),
                    ("False alarms per hour", "false_alarms_per_hour", lambda x: num(x, 2)),
                    ("Median delay, s", "delay_median", num),
                    ("True cause among the named causes", "cause_correct", pct),
                    ("Wrong component named as certain", "wrong_isolation", pct),
                )
            ],
        ),
        _section(
            "Second evaluation: other plants and combined faults",
            "The detector knows only the design model. For two faults at once, one reported fault counts as found.",
            ["Plant", "Limits: recall", "Combined: recall", "Limits: false alarms per hour",
             "Combined: false alarms per hour", "Combined: cause named"],
            [
                [t, *(pct(v[k]["recall"]) for k in both), *(num(v[k]["false_alarms_per_hour"], 2) for k in both),
                 pct(v["combined"]["cause_correct"])]
                for t, v in rows
            ],
        ),
        _section(
            "Second evaluation: fouled valve that becomes free",
            "40 runs per version, 25 to 50 % of the valve area lost. Deviation of tank 2 in mm.",
            ["", "Median", "95 %", "Largest"],
            [
                [f"{name}, {text}", *(num(1000 * v[k][q]) for q in ("median", "p95", "max"))]
                for name, v in s["restore"].items()
                for k, text in (("fouled", "while fouled"), ("restored", "after it becomes free"))
            ],
        ),
        _section(
            "Second evaluation: controllers",
            "Median of 60 runs, same sequence as in the first evaluation.",
            ["", *(names[k] for k in s["control"])],
            [
                [t, *(num(v[k]["median"] * f, n) for v in s["control"].values())]
                for t, k, f, n in (
                    ("Settling time tank 1, s", "tank1_settling_time", 1, 1),
                    ("Settling time tank 2, s", "tank2_settling_time", 1, 1),
                    ("Deviation after the demand step, mm", "disturbance_peak", 1000, 1),
                    ("IAE, m s", "iae", 1, 2),
                    ("Actuator travel", "effort", 1, 1),
                )
            ],
        ),
        _section(
            "Second evaluation: failed level switch",
            "Tank 2 fills from outside. 20 runs per row. In the last case both channels are wrong.",
            ["Version and switch", "Tripped", "Overflow", "Valve open above the limit"],
            [
                [k.replace("_", " ").replace("double", "dead, and transmitter 30 % too low"),
                 *(f"{v[x]} of {v['runs']}" for x in ("tripped", "overflows", "valve_open_above_limit"))]
                for k, v in s["switches"].items()
            ],
        ),
    ]  # fmt: skip


def sections() -> list[dict[str, Any]]:
    r = json.loads(RESULT.read_text(encoding="utf-8"))
    s = r["summary"]
    out = [
        *third_sections(),
        *second_sections(),
        _section(
            "Limits set before the held-out run",
            f"First scored run of the frozen version, commit {r['commit'][:7]}. Simulation.",
            ["Limit", "Result", "Required", ""],
            _gate_rows(r["gates"]),
        ),
    ]
    perf = _read("performance.json")
    if perf:
        e = perf["environment"]
        out.append(
            _section(
                "Software timing",
                f"Measured on one computer: Python {e['python']}, {e['system']}, {e['logical_cpus']} logical "
                "processors. These are not real-time guarantees.",
                ["Limit", "Result", "Required", ""],
                _gate_rows(perf["gates"]),
            )
        )
    d = s["detection"]
    out.append(
        _section(
            "Fault detection",
            f"{d['combined']['faults']:.0f} simulated faults of 28 types with 24 seeds each, and 72 runs without a "
            "fault. Brackets: 95 % interval.",
            ["", *(STRATEGY[k] for k in d)],
            [
                ["Found", *(f"{v['true_positives']:.0f}" for v in d.values())],
                ["Missed", *(f"{v['false_negatives']:.0f}" for v in d.values())],
                ["False alarms", *(f"{v['false_positives']:.0f}" for v in d.values())],
                [
                    "Recall",
                    *(
                        f"{pct(v['recall'])} ({pct(v['recall_lo'])} to {pct(v['recall_hi'])})"
                        for v in d.values()
                    ),
                ],
                [
                    "Precision",
                    *(
                        f"{pct(v['precision'])} ({pct(v['precision_lo'])} to {pct(v['precision_hi'])})"
                        for v in d.values()
                    ),
                ],
                ["F1", *(num(v["f1"], 3) for v in d.values())],
                ["False alarms per hour", *(num(v["false_alarms_per_hour"], 2) for v in d.values())],
                ["Median delay, s", *(num(v["delay_median"]) for v in d.values())],
                ["95 % of delays below, s", *(num(v["delay_p95"]) for v in d.values())],
                ["True cause among the named causes", *(pct(v["cause_correct"]) for v in d.values())],
                ["Wrong component named as certain", *(pct(v["wrong_isolation"]) for v in d.values())],
            ],
        )  # fmt: skip
    )
    out.append(
        _section(
            "Detection per fault type",
            "Share of faults found, median delay and share with the true cause among the named causes.",
            ["Fault", "Limits: found", "Combined: found", "Median delay, s", "Cause named"],
            [
                [
                    k,
                    pct(v["threshold"]["recall"]),
                    pct(v["combined"]["recall"]),
                    num(v["combined"]["delay_median"]),
                    pct(v["combined"]["cause_correct"]),
                ]
                for k, v in s["detection_by_fault"].items()
            ],
        )  # fmt: skip
    )
    out.append(
        _section(
            "Detection and model mismatch",
            "Plant parameters differ from the design model by up to 2, 5 or 10 %.",
            ["Mismatch", "Recall", "Precision", "False alarms per hour"],
            [
                [
                    k,
                    pct(v["combined"]["recall"]),
                    pct(v["combined"]["precision"]),
                    num(v["combined"]["false_alarms_per_hour"], 2),
                ]
                for k, v in sorted(s["detection_by_regime"].items(), key=lambda x: "sml".index(x[0][0]))
            ],
        )  # fmt: skip
    )
    c = s["control"]
    rows = [
        ("Settling time tank 1, s", "tank1_settling_time", 1, 1),
        ("Settling time tank 2, s", "tank2_settling_time", 1, 1),
        ("Overshoot tank 1, %", "tank1_overshoot", 1, 1),
        ("Steady error tank 1, mm", "tank1_steady_error", 1000, 2),
        ("Steady error tank 2, mm", "tank2_steady_error", 1000, 2),
        ("Deviation after the demand step, mm", "disturbance_peak", 1000, 1),
        ("IAE, m s", "iae", 1, 2),
        ("ISE, m2 s", "ise", 1, 3),
        ("Actuator travel", "effort", 1, 1),
        ("Time at a limit, s", "saturated_s", 1, 1),
    ]

    def cell(v: dict[str, Any], runs: int, scale: float, digits: int) -> str:
        if v["median"] is None or v["reached"] < runs / 2:
            return f"not reached in {runs - v['reached']} of {runs}"
        return num(v["median"] * scale, digits)

    out.append(
        _section(
            "Controllers",
            "Median of 60 runs per controller: 20 seeds in three mismatch regimes, same sequence of setpoint steps "
            "and a demand step.",
            ["", *(NAMES[k] for k in c)],
            [[t, *(cell(v[k], v["runs"], f, n) for v in c.values())] for t, k, f, n in rows],
        )
    )
    w = s["windup"]
    out.append(
        _section(
            "Anti-windup",
            "Setpoint step of 0.40 m that keeps the pump at its limit. Median of 20 seeds.",
            ["", "With anti-windup", "Without"],
            [
                ["Overshoot, %", num(w["with"]["overshoot"]), num(w["without"]["overshoot"])],
                ["Highest level, m", num(w["with"]["max_h1"], 3), num(w["without"]["max_h1"], 3)],
            ],
        )
    )
    skab = _read("skab.json")
    if skab:
        h = skab["held_out"]
        out.append(
            _section(
                "Measured data: SKAB water circulation rig",
                f"{h['threshold']['files']} held-out recordings of a real test rig from a public data set. The method is "
                "tested here, not the tank model. An alarm that is always on is shown for comparison.",
                ["", "Limits", "Residuals", "Either", "Always on"],
                [
                    [t, *(f(h[k][m]) for k in ("threshold", "residual", "either", "always_alarm"))]
                    for t, m, f in (
                        ("F1 per row", "f1", lambda x: num(x, 3)),
                        ("Precision", "precision", pct),
                        ("Recall", "recall", pct),
                        ("False alarm rate", "false_alarm_rate", pct),
                        ("Anomalies found", "anomalies_found", str),
                        ("Files with an alarm before the anomaly", "files_with_alarm_before_anomaly", str),
                    )
                ],
            )
        )
    return out


def markdown(head: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return (
        "\n".join([*lines, *("| " + " | ".join(c.replace("|", "\\|") for c in r) + " |" for r in rows)])
        + "\n"
    )


def results_page() -> str:
    parts = ["# Results", "", "Generated from `evaluation/results/` by `procval report`. Interpretation: "
             "[EVALUATION.md](EVALUATION.md).", ""]  # fmt: skip
    for s in sections():
        parts += [f"## {s['title']}", "", s["text"], "", markdown(s["table"]["head"], s["table"]["rows"])]
    return "\n".join(parts).rstrip() + "\n"


def _registers(table: tuple[Reg, ...]) -> str:
    def scale(r: Reg) -> str:
        return "1 (raw value in L/min)" if r.dtype == "f32" else f"{r.scale:g}"

    return markdown(
        ["Address", "Name", "Type", "Words", "Scale", "Unit"],
        [[str(r.address), r.name, r.dtype, str(r.words), scale(r), "L/min" if r.dtype == "f32" else r.unit]
         for r in table],
    )  # fmt: skip


def reference_page() -> str:
    library = load()
    parts = [
        "# Reference",
        "",
        "Generated from the code by `procval report`, so it cannot differ from what runs. A test checks this.",
        "",
        "## Signals",
        "",
        markdown(
            ["Tag", "Meaning", "Unit", "Valid range", "Noise (1 sigma)", "Lag, s", "Delay, s", "Loss stops the process"],
            [[s.tag, s.text, s.unit, f"{s.lo:g} to {s.hi:g}", f"{s.noise:g}", f"{s.tau:g}", f"{s.delay * SCAN_S:g}",
              "yes" if s.critical else "no"] for s in SIGNALS],
        ),
        f"A value is GOOD when it arrived in this scan, HELD for up to {HOLD_S} s, then BAD.",
        "",
        "## Modbus registers",
        "",
        "High word first, high byte first. Addresses count from 0.",
        "",
        "### Unit 1, input registers (function 4), field device",
        "",
        "The block is read as a whole. Bits: `SENSOR_OK` in the order of the signals above; `SWITCHES` 0 LSHH101, "
        "1 LSHH102, 2 LSLL100, 3 emergency stop; `DEVICE` 0 watchdog tripped.",
        "",
        _registers(INPUT_MAP),
        "### Unit 1, holding registers (function 16), actuator commands",
        "",
        f"Written as a whole. Commands above 1.0 are refused with exception 3. The device switches the outputs off "
        f"when no new `OUT_SEQ` arrives for {WATCHDOG_S} s.",
        "",
        _registers(OUTPUT_MAP),
        "### Unit 2, input registers (function 4), controller status, read-only",
        "",
        "Alarm and interlock bits follow the order of the tables below.",
        "",
        _registers(STATUS_MAP),
        "## State transitions",
        "",
        markdown(
            ["From", "To", "Command", "Condition"],
            [[t.source.name, t.target.name, "" if t.command == 0 else t.command.name, t.condition] for t in TRANSITIONS],
        ),
        "Outputs are enabled in RUNNING only.",
        "",
        "## Alarms",
        "",
        markdown(
            ["Bit", "Id", "Meaning", "Severity", "Condition", "Hysteresis", "Delay, s", "Latched", "Response"],
            [[str(i), a.id, a.text, ("", "high", "medium", "low")[a.severity], a.trigger, a.hysteresis, f"{a.delay:g}",
              "yes" if a.latched else "no", a.response] for i, a in enumerate(ALARMS)],
        ),
        "## Interlocks",
        "",
        markdown(
            ["Bit", "Id", "Meaning", "Condition", "Pump", "Valve"],
            [[str(i), k.id, k.text, k.condition, "off" if k.stops_pump else "", "closed" if k.closes_valve else ""]
             for i, k in enumerate(INTERLOCKS)],
        ),
        f"Communication timeout: {COMM_TIMEOUT_S} s.",
        "",
        "## Roles",
        "",
        markdown(
            ["Role", "Commands"],
            [[r.value, ", ".join(sorted(c.name for c in cs)) or "none"] for r, cs in PERMISSIONS.items()],
        ),
        "The simulation role may inject faults, change the speed and load scenarios. It cannot operate the controller.",
        "",
        "## Scenarios",
        "",
        "The scenarios of the second evaluation (K01 to K12) are in `src/procval/scenarios_v2.yaml`.",
        "",
        f"{len(library)} scenarios. The checks of each one are in `src/procval/scenario_library.yaml`.",
        "",
        markdown(
            ["Id", "Title", "Group", "Category", "Critical", "Checks"],
            [[s.id, s.title, s.group.replace("_", "-"), s.category, "yes" if s.critical else "", str(len(s.expect) + 4)]
             for s in library],
        ),
    ]  # fmt: skip
    return "\n".join(parts).rstrip() + "\n"


def write(check: bool = False) -> list[str]:
    """Write all generated files. With ``check`` only report which of them are out of date."""
    files = {ROOT / "docs" / "REFERENCE.md": reference_page()}
    if RESULT.exists():
        files[ROOT / "docs" / "RESULTS.md"] = results_page()
        data = json.dumps({"sections": sections()}, separators=(",", ":")) + "\n"
        files[ROOT / "src" / "procval" / "web" / "data" / "results.json"] = data
    old = []
    for path, text in files.items():
        if path.exists() and path.read_text(encoding="utf-8") == text:
            continue
        old.append(Path(path).relative_to(ROOT).as_posix())
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
    return old


__all__ = ["changed_since_freeze", "reference_page", "results_page", "sections", "write"]
