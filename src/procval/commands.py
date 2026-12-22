"""Command gateway: who may send which command, with which values."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from .signals import SETPOINT_MAX, SETPOINT_MIN
from .supervisor import Command


class Role(Enum):
    MONITOR = "monitor"  # may look only
    OPERATOR = "operator"
    SIMULATION = "simulation"  # may inject faults, may not operate the controller


PERMISSIONS: dict[Role, frozenset[Command]] = {
    Role.MONITOR: frozenset(),
    Role.OPERATOR: frozenset(c for c in Command if c != Command.NONE),
    Role.SIMULATION: frozenset(),
}


@dataclass(frozen=True)
class Request:
    role: Role
    command: Command
    value: float | None = None


class CommandRejected(ValueError):
    pass


def check(r: Request) -> None:
    """Raises CommandRejected unless the role, the command and the value are all allowed."""
    if r.command not in PERMISSIONS[r.role]:
        raise CommandRejected(f"{r.role.value} may not send {r.command.name}")
    if r.command in (Command.SET_SP1, Command.SET_SP2):
        if r.value is None or not math.isfinite(r.value) or not SETPOINT_MIN <= r.value <= SETPOINT_MAX:
            raise CommandRejected(f"setpoint must be {SETPOINT_MIN} to {SETPOINT_MAX} m")
    elif r.value is not None:
        raise CommandRejected(f"{r.command.name} takes no value")
