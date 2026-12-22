"""Development and tuning scenarios, the library itself, determinism. Held-out scenarios are not run here."""

import numpy as np
import pytest
from pydantic import ValidationError

from procval.engine import COLUMNS, RunConfig, Simulation
from procval.faults import Fault
from procval.scenarios import CHECKS, Scenario, load, run_scenario

LIBRARY = load()


def test_library():
    assert len(LIBRARY) >= 40
    groups = {g: [s for s in LIBRARY if s.group == g] for g in ("development", "tuning", "held_out")}
    assert all(len(v) >= 9 for v in groups.values())
    assert not {s.seed for s in groups["held_out"]} & {s.seed for s in LIBRARY if s.group != "held_out"}
    assert sum(s.category == "combined" for s in groups["held_out"]) >= 1
    for s in LIBRARY:
        assert s.expect
        assert all(next(iter(e)) in CHECKS for e in s.expect)
        s.config()


def test_library_refuses_unknown_fields():
    d = LIBRARY[0].model_dump()
    with pytest.raises(ValidationError):
        Scenario.model_validate({**d, "unknown": 1})


@pytest.mark.parametrize("scenario", [s for s in LIBRARY if s.group != "held_out"], ids=lambda s: s.id)
def test_scenario(scenario):
    r = run_scenario(scenario)
    assert r["passed"], [c for c in r["checks"] if not c["passed"]]


CONFIG = RunConfig(
    duration=90,
    seed=11,
    faults=(
        Fault("comm_corrupt", 20, 60, 0.3),
        Fault("noise", 20, 60, 5, "FT101"),
        Fault("comm_reorder", 60, 80, 0.3),
    ),
)


def test_same_seed_same_run():
    a, b = Simulation(CONFIG).run(), Simulation(CONFIG).run()
    assert all(np.array_equal(a[c], b[c]) for c in COLUMNS)


def test_other_seed_other_run():
    a, b = Simulation(CONFIG).run(), Simulation(RunConfig(duration=90, seed=12)).run()
    assert not np.array_equal(a["LT101"], b["LT101"])


def test_detection_does_not_influence_control():
    """The same run with a failed analytics part has the same outputs."""
    a = Simulation(RunConfig(duration=300, seed=4, faults=(Fault("bias", 150, 250, 3e-5, "FT101"),))).run()
    b = Simulation(
        RunConfig(
            duration=300,
            seed=4,
            faults=(Fault("bias", 150, 250, 3e-5, "FT101"), Fault("analytics_crash", 0, 300)),
        )
    ).run()
    assert np.array_equal(a["out_pump"], b["out_pump"])
    assert np.array_equal(a["true_h1"], b["true_h1"])
