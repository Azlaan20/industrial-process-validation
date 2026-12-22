"""Supervisory state machine. It is a function of a few Boolean inputs, so it can be compared scan by scan with
the Structured Text version in plc/supervisor.st."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from .timers import scans


class State(IntEnum):
    OFF = 0
    INITIALISING = 1
    READY = 2
    RUNNING = 3
    HOLD = 4
    STOPPING = 5
    FAULT = 6
    RECOVERY = 7


class Command(IntEnum):
    NONE = 0
    POWER_ON = 1
    POWER_OFF = 2
    START = 3
    HOLD = 4
    STOP = 5
    RESET = 6
    # handled outside the state machine
    ACK = 7
    SET_SP1 = 8
    SET_SP2 = 9


INIT_STABLE_S = 2.0
INIT_LIMIT_S = 30.0
RECOVERY_STABLE_S = 5.0
STOP_LIMIT_S = 10.0


@dataclass(frozen=True)
class Transition:
    source: State
    target: State
    command: Command  # NONE: happens on its own
    condition: str


S, C = State, Command
TRANSITIONS: tuple[Transition, ...] = (
    Transition(S.OFF, S.INITIALISING, C.POWER_ON, "none"),
    Transition(S.INITIALISING, S.READY, C.NONE, "permissives true for 2 s"),
    Transition(S.INITIALISING, S.FAULT, C.NONE, "trip after the first 2 s, or not ready after 30 s"),
    Transition(S.INITIALISING, S.OFF, C.POWER_OFF, "none"),
    Transition(S.READY, S.RUNNING, C.START, "permissives true"),
    Transition(S.READY, S.OFF, C.POWER_OFF, "none"),
    Transition(S.READY, S.FAULT, C.NONE, "trip"),
    Transition(S.RUNNING, S.HOLD, C.HOLD, "none"),
    Transition(S.RUNNING, S.STOPPING, C.STOP, "none"),
    Transition(S.RUNNING, S.FAULT, C.NONE, "trip"),
    Transition(S.HOLD, S.RUNNING, C.START, "permissives true"),
    Transition(S.HOLD, S.STOPPING, C.STOP, "none"),
    Transition(S.HOLD, S.FAULT, C.NONE, "trip"),
    Transition(S.STOPPING, S.READY, C.NONE, "pump stands still"),
    Transition(S.STOPPING, S.FAULT, C.NONE, "trip, or pump still turning after 10 s"),
    Transition(S.FAULT, S.RECOVERY, C.RESET, "no trip left"),
    Transition(S.FAULT, S.OFF, C.POWER_OFF, "none"),
    Transition(S.RECOVERY, S.READY, C.NONE, "permissives true for 5 s"),
    Transition(S.RECOVERY, S.FAULT, C.NONE, "trip"),
    Transition(S.RECOVERY, S.OFF, C.POWER_OFF, "none"),
)
ALLOWED: frozenset[tuple[State, State]] = frozenset((t.source, t.target) for t in TRANSITIONS)
SUPERVISOR_COMMANDS = (C.POWER_ON, C.POWER_OFF, C.START, C.HOLD, C.STOP, C.RESET)


@dataclass
class Supervisor:
    state: State = State.OFF
    in_state: int = 0  # scans since entry
    stable: int = 0  # scans with permissives true
    rejected: bool = False  # the command of this scan was not permitted

    def update(self, command: Command, trip: bool, permissive: bool, pump_stopped: bool) -> State:
        s, new = self.state, self.state
        self.stable = self.stable + 1 if permissive else 0
        accepted = command == C.NONE
        # A trip wins over every command. OFF has no outputs to protect.
        starting = s == S.INITIALISING and self.in_state < scans(INIT_STABLE_S)
        if trip and s not in (S.OFF, S.FAULT) and not starting:
            new = S.FAULT
        elif command == C.POWER_OFF and s in (S.INITIALISING, S.READY, S.FAULT, S.RECOVERY):
            new, accepted = S.OFF, True
        elif s == S.OFF:
            if command == C.POWER_ON:
                new, accepted = S.INITIALISING, True
        elif s == S.INITIALISING:
            if self.stable >= scans(INIT_STABLE_S) and self.in_state >= scans(INIT_STABLE_S):
                new = S.READY
            elif self.in_state >= scans(INIT_LIMIT_S):
                new = S.FAULT
        elif s in (S.READY, S.HOLD) and command == C.START and permissive:
            new, accepted = S.RUNNING, True
        elif s == S.RUNNING and command == C.HOLD:
            new, accepted = S.HOLD, True
        elif s in (S.RUNNING, S.HOLD) and command == C.STOP:
            new, accepted = S.STOPPING, True
        elif s == S.STOPPING:
            if pump_stopped:
                new = S.READY
            elif self.in_state >= scans(STOP_LIMIT_S):
                new = S.FAULT
        elif s == S.FAULT:
            if command == C.RESET and not trip:
                new, accepted = S.RECOVERY, True
        elif (
            s == S.RECOVERY
            and self.stable >= scans(RECOVERY_STABLE_S)
            and self.in_state >= scans(RECOVERY_STABLE_S)
        ):
            new = S.READY
        self.rejected = not accepted
        if new != s:
            if (s, new) not in ALLOWED:  # cannot happen; kept as a check of the table
                raise RuntimeError(f"transition {s.name} -> {new.name} is not in the table")
            self.state, self.in_state = new, 0
        else:
            self.in_state += 1
        return self.state

    @property
    def outputs_enabled(self) -> bool:
        return self.state == S.RUNNING
