"""Detector logic and scoring rules."""

import math

import pytest

from procval.detect import Analytics, Cusum, Event, Status, isolate
from procval.engine import START_UP, RunConfig, Simulation, TimedCommand
from procval.faults import Fault, leak_area
from procval.metrics import score_events, summarise
from procval.stochastic import CATALOGUE, Case, build, cases
from procval.supervisor import Command


@pytest.mark.parametrize(
    ("evidence", "status", "cause"),
    [
        ({"LOST:LT101"}, Status.UNAVAILABLE, "loss:LT101"),
        ({"STUCK:FT102", "R4-"}, Status.ISOLATED, "stuck:FT102"),
        ({"R7-"}, Status.NOT_IDENTIFIABLE, "pump_trip"),
        ({"R7-", "R3+"}, Status.ISOLATED, "bias:ST101"),
        ({"R1-"}, Status.SUSPECTED, "leak1"),
        ({"R2-"}, Status.NOT_IDENTIFIABLE, "leak2"),
        ({"R1+", "R3-"}, Status.ISOLATED, "bias:FT101"),
        ({"R1+", "R2-", "R4-"}, Status.ISOLATED, "scale:FT102"),
        ({"R3-", "R5-"}, Status.ISOLATED, "pump_degradation"),
        ({"R3-"}, Status.NOT_IDENTIFIABLE, "bias:FT101"),
        ({"R2-", "R4-"}, Status.NOT_IDENTIFIABLE, "scale:FT102"),
        ({"R6s"}, Status.NOT_IDENTIFIABLE, "valve_slow"),
        ({"R4-"}, Status.SUSPECTED, "valve_fouling"),
        ({"R5+"}, Status.ISOLATED, "bias:PT101"),
        ({"F5+"}, Status.ISOLATED, "scale:PT101"),
        ({"F5-", "R3-"}, Status.NOT_IDENTIFIABLE, "bias:FT101"),
    ],
)
def test_isolation_table(evidence, status, cause):
    got, causes = isolate(evidence)
    assert got is status
    assert cause in causes


def test_first_version_named_one_cause_too_early():
    assert isolate({"R3-"}, design=1) == (Status.ISOLATED, ("pump_degradation",))
    assert "scale:FT102" not in isolate({"R2-", "R4-"}, design=1)[1]


def events(strategy, design=2, seed=3, **config):
    s = Simulation(RunConfig(seed=seed, design=design, **config))
    s.run()
    return [e for e in s.analytics.events if e.strategy == strategy]


def test_the_corrected_baseline_accepts_a_normal_start():
    """With seed 4 the valve lags behind its command during the start, as in 328 of 744 runs of the first evaluation."""
    assert len(events("threshold", design=1, seed=4, duration=40)) == 1
    assert events("threshold", seed=4, duration=40) == []


def test_slow_valve_and_small_pressure_error_are_found_by_the_new_checks():
    step = (*START_UP, TimedCommand(230, Command.SET_SP2, 0.47))
    slow = {"duration": 300, "faults": (Fault("valve_slow", 200, 300, 0.18),), "commands": step}
    found = events("combined", **slow)
    assert found
    assert "valve_slow" in found[0].diagnosis()[1]
    healthy = events("combined", duration=300, commands=step)
    assert healthy == []
    pressure = events("combined", duration=330, faults=(Fault("scale", 200, 330, 0.88, "PT101"),))
    assert "scale:PT101" in pressure[0].diagnosis()[1]


def test_two_lost_signals_are_not_blamed_on_one():
    assert isolate({"LOST:LT101", "LOST:FT101"}) == (Status.DETECTED, ())


def test_cusum_needs_a_lasting_deviation():
    c = Cusum()
    assert not any(c.update(0.9, 1, 5) for _ in range(10000))
    assert not any(c.update(3.0, 1, 5) for _ in range(20))
    assert any(c.update(3.0, 1, 5) for _ in range(10))
    c.reset()
    assert any(c.update(-3.0, 1, 5) for _ in range(30))


def run(kind, magnitude=0.0, target="", duration=360):
    s = Simulation(RunConfig(duration=duration, seed=3, faults=(Fault(kind, 200, 340, magnitude, target),)))
    s.run()
    return s


def test_leak_is_detected_by_the_balance_and_not_by_the_limits():
    s = run("leak1", leak_area(7e-5))
    names = {e.strategy for e in s.analytics.events}
    assert "combined" in names
    assert "threshold" not in names


def test_diagnosis_uses_only_evidence_up_to_that_time():
    e = Event("combined", 10, evidence=[(10, "R1-"), (40, "R3-")])
    assert "leak1" in e.diagnosis(30)[1]
    assert "bias:FT101" in e.diagnosis()[1]


def test_analytics_have_no_access_to_the_truth():
    a = Analytics()
    assert not any("sim" in k or "truth" in k or "fault" in k for k in vars(a))


F = Fault("bias", 100, 200, 0.05, "LT101")


def test_scoring_counts_each_fault_once():
    s = score_events([Event("c", 110), Event("c", 150), Event("c", 230)], [F], 400)
    assert s.matches[0].detected
    assert s.matches[0].delay == 10
    assert s.false_alarms == 0


def test_scoring_false_and_missed():
    s = score_events([Event("c", 90), Event("c", 270)], [F], 400)
    assert not s.matches[0].detected
    assert math.isnan(s.matches[0].delay)
    assert s.false_alarms == 2
    assert s.clean_hours == pytest.approx(240 / 3600)


def test_a_demand_change_is_not_a_fault():
    s = score_events([Event("c", 150)], [Fault("demand", 100, 200, 0.6)], 400)
    assert s.matches == ()
    assert s.false_alarms == 1


def test_summary():
    x = [
        score_events([Event("c", 110)], [F], 400),
        score_events([], [F], 400),
        score_events([Event("c", 50)], [], 3600),
    ]
    r = summarise(x)
    assert (r["true_positives"], r["false_negatives"], r["false_positives"]) == (1, 1, 1)
    assert r["precision"] == r["recall"] == r["f1"] == 0.5


def test_study_plan():
    c = cases(range(5, 11))
    assert len(c) == len(CATALOGUE) * 6 + 18
    for i in range(len(CATALOGUE)):
        assert {x.regime for x in c if x.entry == i} == {"small", "medium", "large"}
    a, b = build(c[0]), build(Case(5, c[0].regime, c[0].entry))
    assert a == b


@pytest.mark.parametrize("bad", [("nonsense", 0, 1), ("bias", 0, 1), ("leak1", 5, 5), ("leak1", 0, math.inf)])
def test_fault_definitions_are_checked(bad):
    with pytest.raises(ValueError):  # noqa: PT011
        Fault(*bad)


@pytest.mark.parametrize(
    ("fault", "cause"),
    [
        (Fault("pump_degradation", 220, 380, 0.88), "pump_degradation"),
        (Fault("scale", 220, 380, 0.82, "PT101"), "scale:PT101"),
    ],
)
def test_worn_pump_and_wrong_pressure_are_told_apart(fault, cause):
    (event,) = [e for e in events("combined", design=3, faults=(fault,), duration=380) if e.start > 220]
    status, causes = event.diagnosis()
    assert status is Status.ISOLATED
    assert cause in causes
    early = event.diagnosis(until=event.start + 1)
    assert early[0] is Status.NOT_IDENTIFIABLE  # both are named until the flow has decided
    assert {"pump_degradation", "scale:PT101"} <= set(early[1])


def test_low_pressure_alone_names_both_causes():
    status, causes = isolate({"F5-"})
    assert status is Status.NOT_IDENTIFIABLE
    assert "pump_degradation" in causes
    assert isolate({"F5+"})[1] == isolate({"F5-"}, design=2)[1]  # a worn pump never raises the pressure
