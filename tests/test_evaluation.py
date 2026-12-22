"""Freeze, gates, comparison and the stored result."""

import json
import math

import pytest

from procval import evaluation as ev
from procval.cli import main
from procval.performance import own_peak_mb, quantiles
from procval.replay import CHOSEN, record
from procval.scenarios import load


def test_seeds_are_separate():
    p = ev.protocol()
    main_set = set(
        range(p["detection"]["first_seed"], p["detection"]["first_seed"] + p["detection"]["seeds"])
    )
    sens = set(
        range(p["sensitivity"]["first_seed"], p["sensitivity"]["first_seed"] + p["sensitivity"]["seeds"])
    )
    assert len(main_set) >= 20
    assert min(main_set) > 99
    assert not main_set & sens


def test_workload_size():
    w = ev.workload(ev.protocol())
    assert len(w["detection"][1]) == 28 * 24 + 3 * 24
    assert len(w["control"][1]) == 5 * 3 * 20
    assert len(w["scenarios"][1]) == 16


def test_compare():
    a = {"x": [{"a": 1.0, "ok": True, "n": 3, "detail": "p"}]}
    assert ev.compare(a, {"x": [{"a": 1.0005, "ok": True, "n": 3, "detail": "q"}]}, 1e-3) == []
    assert ev.compare(a, {"x": [{"a": 1.1, "ok": False, "n": 4, "detail": "p"}]}, 1e-3) != []
    assert ev.compare(a, {"x": []}, 1e-3) != []


def test_a_run_that_never_settles_misses_the_gate():
    assert ev._reach({"runs": 3, "k": {"reached": 2, "p95": 1.0}}, "k") == math.inf


def test_second_run_is_refused(tmp_path, monkeypatch):
    done = tmp_path / "held_out.json"
    done.write_text("{}")
    monkeypatch.setattr(ev, "RESULT", done)
    with pytest.raises(SystemExit, match="exists"):
        ev.run(1)


def test_changed_code_is_refused(tmp_path, monkeypatch):
    lock = tmp_path / "freeze.json"
    monkeypatch.setattr(ev, "LOCK", lock)
    monkeypatch.setattr(ev, "RESULT", tmp_path / "none.json")
    ev.freeze()
    data = json.loads(lock.read_text())
    assert "src/procval/detect.py" in data["files"]
    data["files"]["src/procval/detect.py"] = "0"
    lock.write_text(json.dumps(data))
    with pytest.raises(SystemExit, match=r"detect\.py"):
        ev.run(1)
    with pytest.raises(SystemExit, match="already"):
        ev.freeze()


@pytest.mark.skipif(not ev.RESULT.exists(), reason="not scored yet")
def test_stored_summary_follows_from_the_stored_runs():
    r = json.loads(ev.RESULT.read_text(encoding="utf-8"))
    again = json.loads(json.dumps(ev.summary(r["raw"])))
    assert again == r["summary"]
    assert ev.gates(r["summary"], ev.protocol()["acceptance"]) == r["gates"]
    assert ev.changed_since_freeze() == []


def test_complete_path_on_development_seeds(tmp_path, monkeypatch):
    """From runs to stored result, gates and tables, with a few development seeds instead of the held-out set."""
    from procval import report
    from procval.stochastic import CATALOGUE, REGIMES, Case, run_case

    leak = next(i for i, e in enumerate(CATALOGUE) if e.kind == "leak1")
    found, clean = run_case(Case(3, "small", leak)), run_case(Case(3, "small", -1))
    control = ev._control(("pi_ff", 3, "small", 1.0, 1))
    raw = {
        "scenarios": [ev.run_scenario(next(s for s in load() if s.id == "R05"))],
        "detection": [{**r, "regime": g} for r in (found, clean) for g in REGIMES],
        "strength": [found],
        "control": [{**control, "controller": k, "regime": g} for k in report.NAMES for g in REGIMES],
        "noise": [control],
        "poll": [control],
        "windup": [ev._windup((a, 3)) for a in (True, False)],
    }
    monkeypatch.setattr(ev, "execute", lambda jobs, workers: raw)
    monkeypatch.setattr(ev, "git", lambda *a: "" if a[0] == "status" else "0" * 40)
    monkeypatch.setattr(ev, "changed_since_freeze", list)
    monkeypatch.setattr(ev, "RESULT", tmp_path / "sub" / "held_out.json")
    monkeypatch.setattr(report, "RESULT", tmp_path / "sub" / "held_out.json")
    ev.run(1)
    r = json.loads(ev.RESULT.read_text(encoding="utf-8"))
    assert len(r["gates"]) == 15
    assert r["summary"]["detection"]["combined"]["true_positives"] == 3
    assert ev.compare(r["raw"], json.loads(json.dumps(raw)), 1e-9) == []
    assert "Fault detection" in report.results_page()


def test_replay_record():
    short = next(s for s in load() if s.id == "R05").model_copy(update={"id": "D04", "duration": 20})
    d = record(short)
    assert len(d["columns"]["t"]) == 20 == len(d["counters"])
    assert d["columns"]["state"] == [0] * 20
    assert set(CHOSEN) <= {s.id for s in load() if s.group != "held_out"}


def test_command_line(capsys):
    assert main(["scenarios", "R05", "-v"]) == 0
    assert "1 of 1 passed" in capsys.readouterr().out
    assert main(["scenarios", "NONE"]) == 2


def test_measurement_helpers():
    assert quantiles([1, 2, 3])["median"] == 2
    assert 10 < own_peak_mb() < 5000
