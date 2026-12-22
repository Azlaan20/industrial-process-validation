"""Truth model: conservation, limits, convergence, comparison with an independent integrator."""

import math
from dataclasses import replace

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from procval.design_model import DesignModel
from procval.physics import (
    Q_REF,
    VARIANTS,
    PlantInputs,
    PlantParams,
    PlantState,
    _derivative,
    flows,
    pump_flow,
    step,
    total_volume,
)

P = PlantParams()
START = PlantState(h1=0.3, h2=0.2)


def run(p, s, u, seconds, dt=0.1):
    for _ in range(round(seconds / dt)):
        s = step(p, s, u, dt)
    return s


def test_volume_is_conserved_with_leaks_overflow_and_inflow():
    u = PlantInputs(pump_cmd=1, valve_cmd=0.9, demand=0.2, leak1=2e-5, leak2=1e-5, inflow2=5e-5)
    s, first = START, total_volume(P, START)
    for _ in range(6000):
        s = step(P, s, u, 0.1)
        assert total_volume(P, s) == pytest.approx(first, abs=1e-12)
    assert s.lost > 1e-3
    assert s.added == pytest.approx(5e-5 * 600)


@pytest.mark.parametrize("name", [n for n in VARIANTS if n != "standard"])
def test_other_plant_structures(name):
    """Volume is conserved, the changed laws hold, and the difference from the standard plant is visible."""
    p = PlantParams(**VARIANTS[name])
    u = PlantInputs(pump_cmd=0.65, valve_cmd=0.6, leak1=1e-5)
    s, first = START, total_volume(p, START)
    for _ in range(3000):
        s = step(p, s, u, 0.1)
        assert total_volume(p, s) == pytest.approx(first, abs=1e-6)
    assert abs(s.h1 - run(P, START, u, 300).h1) > 0.01
    for speed in (0.45, 0.6, 1.0):
        q = pump_flow(p, speed)
        loss = p.pipe_k * Q_REF ** (2 - p.pipe_exp) * q**p.pipe_exp
        head = p.pump_head * speed**2 - p.droop * speed * q - p.pump_k * q * q
        assert head == pytest.approx(p.static_head + loss, abs=1e-6)


def test_dead_band_of_the_valve():
    p, near = PlantParams(dead_band=0.01), replace(START, valve=0.5)
    assert run(p, near, PlantInputs(valve_cmd=0.505), 5).valve == 0.5
    assert run(p, near, PlantInputs(valve_cmd=0.55), 20).valve == pytest.approx(0.54, abs=0.011)


def test_step_size_is_small_enough():
    u = PlantInputs(pump_cmd=0.7, valve_cmd=0.6)
    a, b = run(P, START, u, 300, 0.1), run(P, START, u, 300, 0.01)
    assert a.h1 == pytest.approx(b.h1, abs=1e-6)
    assert a.h2 == pytest.approx(b.h2, abs=1e-6)


def test_agrees_with_an_independent_integrator():
    u = PlantInputs(pump_cmd=0.7, valve_cmd=0.6)
    x0 = [0.3, 0.2, 0, 0, 0.13, 0, 0]
    r = solve_ivp(
        lambda t, x: _derivative(P, PlantState(*x), u), (0, 300), x0, rtol=1e-9, atol=1e-11, max_step=0.5
    )
    s = run(P, START, u, 300)
    assert (s.h1, s.h2) == pytest.approx(r.y[:2, -1], abs=1e-5)


def test_torricelli_drain_time():
    """Tank 2 alone drains through the outlet as the closed solution of dh/dt = -c sqrt(h) says."""
    u = PlantInputs(demand=1.0)
    c = P.cd * P.outlet_area * math.sqrt(2 * 9.81) / P.area2
    s = run(P, PlantState(h1=0.0, h2=0.5), u, 40)
    assert s.h2 == pytest.approx((math.sqrt(0.5) - c * 40 / 2) ** 2, abs=1e-5)


def test_steady_state_balances_flows():
    s = run(P, START, PlantInputs(pump_cmd=0.62, valve_cmd=0.6), 3000)
    f = flows(P, s, PlantInputs(pump_cmd=0.62, valve_cmd=0.6))
    assert f.q_in == pytest.approx(f.q12, abs=1e-7)
    assert f.q12 == pytest.approx(f.q_out, abs=1e-7)


def test_pump_needs_speed_to_lift_the_water():
    edge = math.sqrt(P.static_head / P.pump_head)
    assert pump_flow(P, edge * 0.99) == 0
    assert pump_flow(P, edge * 1.05) > 0
    assert 5.5e-4 < pump_flow(P, 1.0) < 6.5e-4


def test_levels_stay_physical():
    full = run(P, START, PlantInputs(pump_cmd=1, valve_cmd=0, demand=0), 1200)
    assert 1.0 < full.h1 < 1.02  # overflow holds the level near the rim
    empty = run(P, PlantState(h1=0.05, h2=0.05), PlantInputs(demand=1, leak1=1e-4, leak2=1e-4), 600)
    assert abs(empty.h1) < 1e-3
    assert abs(empty.h2) < 1e-3


def test_actuators():
    s = run(P, START, PlantInputs(pump_cmd=1, valve_cmd=1), 1.0)
    assert s.valve <= P.valve_rate * 1.0 + 1e-9
    assert run(P, START, PlantInputs(pump_cmd=1, pump_tripped=True), 5).speed == 0
    stuck = replace(START, valve=0.4)
    assert run(P, stuck, PlantInputs(valve_cmd=1, valve_stuck=True), 5).valve == 0.4


@pytest.mark.parametrize("bad", [0, -1, math.nan, math.inf])
def test_parameters_are_checked(bad):
    with pytest.raises(ValueError, match="positive"):
        PlantParams(area1=bad)


def test_unknown_mismatch_is_refused():
    with pytest.raises(ValueError, match="unknown"):
        P.scaled({"are1": 1.1})


def test_inverse_curves_of_the_design_model():
    m = DesignModel()
    for q in np.linspace(5e-5, 5.5e-4, 9):
        assert m.pump_flow(m.pump_speed(q)) == pytest.approx(q, rel=1e-9)
        assert m.valve_flow(m.valve_opening(q * 0.8, 0.3), 0.3) == pytest.approx(q * 0.8, rel=1e-9)
    assert m.pump_speed(0) == 0
    assert m.valve_opening(1e-4, -0.1) == 0


def test_design_model_does_not_import_the_truth():
    """Control and detection must not reach the truth model."""
    import procval

    folder = next(iter(procval.__path__))
    for name in (
        "design_model",
        "control",
        "plc",
        "detect",
        "acquisition",
        "interlocks",
        "supervisor",
        "alarms",
    ):
        with open(f"{folder}/{name}.py", encoding="utf-8") as f:
            text = f.read()
        assert "physics" not in text, name
        assert "from .faults" not in text, name
        assert "from .engine" not in text, name
