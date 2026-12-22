"""State machine, timers, interlocks, alarms and command checks."""

import itertools
import sys
from pathlib import Path

import pytest

from procval.acquisition import Image
from procval.alarms import ALARM_IDS, ALARMS, AlarmManager, AlarmState
from procval.commands import PERMISSIONS, CommandRejected, Request, Role, check
from procval.control import LevelController
from procval.interlocks import INTERLOCKS, Interlocks
from procval.plc import Plc
from procval.registers import decode_output
from procval.signals import Quality
from procval.supervisor import ALLOWED, Command, State, Supervisor
from procval.timers import TON, Hysteresis

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))


def test_ton_counts_scans():
    t = TON(0.3)
    assert [t.update(True) for _ in range(5)] == [False, False, False, True, True]
    assert not t.update(False)
    assert not t.update(True)


def test_hysteresis_both_directions():
    h = Hysteresis(0.8, 0.78)
    assert [h.update(x) for x in (0.79, 0.80, 0.79, 0.779, 0.79)] == [False, True, True, False, False]
    low = Hysteresis(0.1, 0.12)
    assert [low.update(x) for x in (0.11, 0.10, 0.11, 0.121)] == [False, True, True, False]


def test_every_state_and_input_gives_an_allowed_transition():
    """All 8 states x 7 commands x 8 input combinations x fresh and expired timers."""
    for s, c, trip, perm, stopped, age in itertools.product(
        State, list(Command)[:7], (0, 1), (0, 1), (0, 1), (0, 1000)
    ):
        sup = Supervisor(s, in_state=age, stable=age)
        after = sup.update(c, bool(trip), bool(perm), bool(stopped))
        assert after == s or (s, after) in ALLOWED
        if trip and s not in (State.OFF, State.FAULT) and not (s == State.INITIALISING and age == 0):
            assert after == State.FAULT
        if after == State.RUNNING and s != State.RUNNING:
            assert c == Command.START
            assert perm
        if s == State.FAULT and after != State.FAULT:
            assert c in (Command.RESET, Command.POWER_OFF)
        assert sup.outputs_enabled == (after == State.RUNNING)


def test_no_way_from_fault_to_running_without_reset_and_start():
    direct = {b for a, b in ALLOWED if a == State.FAULT}
    assert direct == {State.RECOVERY, State.OFF}
    assert State.RUNNING not in {
        b for a, b in ALLOWED if a in (State.RECOVERY, State.OFF, State.INITIALISING)
    }


def test_random_walk_covers_every_transition():
    from check_st import vectors

    _, _, seen = vectors()
    assert seen == ALLOWED


def image(**switch) -> Image:
    img = Image(comm_ok=True, quality=dict.fromkeys(("LT101", "LT102"), Quality.GOOD))
    for k, v in switch.items():
        setattr(img.switches, k, v)
    return img


@pytest.mark.parametrize(
    ("change", "index"),
    [("lshh101", 0), ("lshh102", 1), ("lsll100", 2), ("comm", 3), ("estop", 4), ("LT101", 5), ("LT102", 5)],
)
def test_each_interlock_acts_latches_and_resets(change, index):
    bad = image()
    if change == "comm":
        bad.comm_ok = False
    elif change.startswith("LT"):
        bad.quality[change] = Quality.BAD
    else:
        setattr(bad.switches, change, True)
    k, d = Interlocks(), INTERLOCKS[index]
    k.update(bad, armed=True, reset=False)
    assert k.bits == 1 << index
    assert k.apply(0.7, 0.6) == (0.0 if d.stops_pump else 0.7, 0.0 if d.closes_valve else 0.6)
    k.update(bad, armed=True, reset=True)
    assert k.any, "a reset must not clear an interlock whose condition is still there"
    k.update(image(), armed=True, reset=False)
    assert k.any, "it stays latched when the condition goes"
    k.update(image(), armed=True, reset=True)
    assert not k.any


@pytest.mark.parametrize(("tag", "bit"), [("LT101", 1), ("LT102", 2)])
def test_a_dead_level_switch_is_covered_by_the_transmitter(tag, bit):
    img = image()
    img.values[tag] = 0.91
    k, old = Interlocks(), Interlocks(vote=False)
    k.update(img, armed=True, reset=False)
    old.update(img, armed=True, reset=False)
    assert k.bits == bit
    assert not old.any
    img.quality[tag] = Quality.HELD
    k.update(img, armed=True, reset=False)
    assert k.any, "latched"


def test_alarm_life_cycle_of_a_latched_alarm():
    a, i = AlarmManager(), ALARM_IDS.index("ESTOP")
    off, on = dict.fromkeys(ALARM_IDS, False), {**dict.fromkeys(ALARM_IDS, False), "ESTOP": True}
    a.update(0, on)
    assert a.state(i) is AlarmState.UNACK
    a.reset(0.1)
    assert a.trip
    a.acknowledge(0.2)
    assert a.state(i) is AlarmState.ACKED
    a.reset(0.3)
    assert a.trip, "an acknowledged alarm whose condition is there cannot be reset"
    a.update(0.4, off)
    assert a.state(i) is AlarmState.LATCHED
    assert a.trip
    a.reset(0.5)
    assert a.state(i) is AlarmState.NORMAL
    assert [e.change for e in a.events] == ["raised", "acknowledged", "reset"]


def test_reset_needs_an_acknowledged_alarm():
    a = AlarmManager()
    a.update(0, {**dict.fromkeys(ALARM_IDS, False), "ESTOP": True})
    a.update(0.1, dict.fromkeys(ALARM_IDS, False))
    a.reset(0.2)
    assert a.trip


def test_alarms_of_the_start_phase_do_not_latch():
    a = AlarmManager()
    off = dict.fromkeys(ALARM_IDS, False)
    a.update(0, {**off, "COMM_LOST": True}, armed=False)
    assert a.trip
    a.update(0.1, off, armed=False)
    assert not a.trip
    assert a.state(ALARM_IDS.index("COMM_LOST")) is AlarmState.RTN_UNACK


def test_unlatched_alarm_keeps_its_unacknowledged_mark():
    a, i = AlarmManager(), ALARM_IDS.index("LAH101")
    off = dict.fromkeys(ALARM_IDS, False)
    for k in range(12):
        a.update(k / 10, {**off, "LAH101": True})
        assert a.active[i] == (k >= 10), "one second of debounce"
    a.update(1.2, off)
    assert a.state(i) is AlarmState.RTN_UNACK


def test_alarm_definitions_are_complete():
    assert len(set(ALARM_IDS)) == len(ALARMS) <= 32
    assert all(a.severity in (1, 2, 3) and a.response and a.trigger for a in ALARMS)
    assert all(a.latched and a.severity == 1 for a in ALARMS if a.trips)


@pytest.mark.parametrize("role", [Role.MONITOR, Role.SIMULATION])
def test_other_roles_cannot_operate(role):
    assert not PERMISSIONS[role]
    for c in Command:
        with pytest.raises(CommandRejected):
            check(Request(role, c))


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), 0.149, 0.751, -1])
def test_bad_setpoints_are_refused(value):
    with pytest.raises(CommandRejected):
        check(Request(Role.OPERATOR, Command.SET_SP1, value))


def test_command_with_a_stray_value_is_refused():
    with pytest.raises(CommandRejected):
        check(Request(Role.OPERATOR, Command.START, 1.0))


class DeadLink:
    def __init__(self):
        self.written = []

    def read(self):
        return []

    def write(self, words):
        self.written.append(words)
        return True


class Broken(LevelController):
    def update(self, *a):
        raise RuntimeError("bug")


def test_an_error_in_the_logic_gives_safe_outputs():
    link = DeadLink()
    plc = Plc(link, Broken())
    plc.supervisor.state = State.RUNNING
    plc._logic = lambda img, now: None
    plc.scan(0.0)
    assert "bug" in plc.scan_error
    out = decode_output(link.written[-1])
    assert (out.pump, out.valve, out.enable) == (0.0, 0.0, False)


def test_command_queue_is_bounded():
    plc = Plc(DeadLink())
    for _ in range(32):
        plc.request(Request(Role.OPERATOR, Command.ACK))
    with pytest.raises(CommandRejected, match="too many"):
        plc.request(Request(Role.OPERATOR, Command.ACK))
