"""Controllers in closed loop with the nominal plant."""

import math

import numpy as np
import pytest

from procval.acquisition import Image
from procval.control import CONTROLLERS, PI, LevelController, Tuning
from procval.control_study import run_control, run_windup
from procval.engine import START_UP, RunConfig, Simulation, TimedCommand
from procval.faults import Fault
from procval.metrics import recovery_time, step_response, wilson
from procval.signals import Quality
from procval.supervisor import Command


@pytest.fixture(scope="module")
def study():
    return {k: run_control(k) for k in CONTROLLERS}


def test_every_controller_stays_running(study):
    assert all(r["final_state"] == 3 for r in study.values())


def test_better_controllers_have_less_error(study):
    iae = [study[k]["iae"] for k in ("pi_ff", "pi", "p", "on_off", "open_loop")]
    assert iae == sorted(iae)


def test_integral_action_removes_the_steady_error(study):
    assert abs(study["pi"]["tank1_steady_error"]) < abs(study["p"]["tank1_steady_error"]) / 2
    assert abs(study["pi_ff"]["tank1_steady_error"]) < 0.001


def test_feedforward_decouples_the_tanks(study):
    assert study["pi_ff"]["interaction_on_2"] < study["pi"]["interaction_on_2"] / 2
    assert study["pi_ff"]["disturbance_peak"] < study["pi"]["disturbance_peak"] / 2


def test_anti_windup():
    a, b = run_windup(True), run_windup(False)
    assert a["overshoot"] < 5 < b["overshoot"]


def fouled(design):
    """Largest deviation of tank 2 after a restriction of the valve disappears."""
    fault = Fault("valve_fouling", 220, 380, 0.6)
    tr = Simulation(RunConfig(duration=450, seed=1, faults=(fault,), design=design)).run()
    return float(np.abs(tr["true_h2"] - tr["target2"])[tr["t"] >= 380].max()), tr


def test_restart_after_a_pause_has_no_bump():
    pause = (TimedCommand(300, Command.HOLD), TimedCommand(330, Command.START))
    d = Simulation(RunConfig(duration=600, commands=(*START_UP, *pause))).run().data
    t, after = d["t"], d["t"] >= 330
    assert d["out_pump"][(t > 310) & (t < 330)].max() == 0
    assert d["true_h2"][after][0] < d["target2"][after][0] - 0.1  # tank 2 has drained during the pause
    for level, target in (("true_h1", "target1"), ("true_h2", "target2")):
        assert (d[level] - d[target])[after].max() < 0.01  # nothing wound up: at most 10 mm too high
        assert abs(d[level] - d[target])[t > 400].max() < 0.005


def test_measured_valve_capacity_leaves_nothing_in_the_integral():
    """The reason for the missed limit in H11: the integral had learned the restriction and kept it."""
    (old, _), (new, tr) = fouled(1), fouled(2)
    assert old > 0.025
    assert new < 0.012
    assert tr["state"][-1] == 3


def test_capacity_is_limited_held_and_reset():
    c, img = LevelController(), Image()
    img.values.update(LT101=0.6, LT102=0.4, ZT101=0.6, FT102=0.0, FT103=3e-4)
    for tag in img.quality:
        img.quality[tag] = Quality.GOOD
    for _ in range(600):
        c.update(img, 0.6, 0.4, 0.1)
    assert c.capacity == pytest.approx(0.3, abs=1e-3)  # no flow at all is a broken meter, not a tiny valve
    img.quality["FT102"] = Quality.BAD
    c.update(img, 0.6, 0.4, 0.1)
    assert c.capacity == pytest.approx(0.3, abs=1e-3)
    c.reset()
    assert c.capacity == 1.0
    assert LevelController("pi").adapt is False


def test_tuning_rule():
    """SIMC for K = 1/A: Kc = A / (tc + theta), Ti = 4 (tc + theta)."""
    c = LevelController("pi_ff", Tuning(tc1=12, theta=2))
    assert c.pi1.kc == pytest.approx(0.060 / 14)
    assert c.pi1.ti == pytest.approx(56)


def test_pi_output_is_limited_and_integral_recovers():
    p = PI(1.0, 10.0, 0.0, 1.0)
    for _ in range(1000):
        assert p.update(5.0, 0.0, 0.1) == 1.0
    assert p.saturated
    n = next(i for i in range(1000) if p.update(-0.5, 0.0, 0.1) < 1.0)
    assert n < 5


def test_unknown_controller():
    with pytest.raises(ValueError, match="unknown"):
        LevelController("fuzzy")


def test_step_metrics_of_a_known_curve():
    t = np.arange(0, 100, 0.1)
    y = np.where(t < 10, 0.0, 1 - np.exp(-(t - 10) / 5))
    r = step_response(t, y, 10, 100, 1.0)
    assert r.rise_time == pytest.approx(5 * math.log(9), abs=0.2)
    assert r.settling_time == pytest.approx(5 * math.log(200), abs=0.2)
    assert r.overshoot == pytest.approx(0, abs=1e-6)
    assert math.isnan(step_response(t, y, 10, 20, 1.0).settling_time)
    assert recovery_time(t, y, 10, 100, 1.0) == pytest.approx(5 * math.log(200), abs=0.2)


def test_wilson_interval():
    lo, hi = wilson(90, 100)
    assert (lo, hi) == pytest.approx((0.8256, 0.9448), abs=1e-3)
    assert math.isnan(wilson(0, 0)[0])


@pytest.mark.parametrize(("tc", "area", "phase", "gain"), [(12, 0.060, 68, 10.8), (8, 0.050, 65, 7.7)])
def test_stability_margins(tc, area, phase, gain):
    """Margins of the linear loop Kc (1 + 1/(Ti s)) exp(-theta s) / (A s), as stated in CONTROL_DESIGN.md."""
    theta = 2.0
    kc, ti = area / (tc + theta), 4 * (tc + theta)
    w = np.logspace(-3, 1, 400_000)
    s = 1j * w
    loop = kc * (1 + 1 / (ti * s)) / (area * s)
    angle = np.degrees(np.angle(loop)) - np.degrees(theta * w)
    angle = np.where(np.angle(loop) > 0, angle - 360, angle)
    assert 180 + angle[np.argmin(np.abs(np.abs(loop) - 1))] == pytest.approx(phase, abs=0.6)
    cross = np.flatnonzero((angle[:-1] > -180) & (angle[1:] <= -180))[-1]
    assert 1 / abs(loop[cross]) == pytest.approx(gain, abs=0.1)
