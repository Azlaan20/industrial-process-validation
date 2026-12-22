"""Controllers in closed loop with the nominal plant."""

import math

import numpy as np
import pytest

from procval.control import CONTROLLERS, PI, LevelController, Tuning
from procval.control_study import run_control, run_windup
from procval.metrics import recovery_time, step_response, wilson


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
