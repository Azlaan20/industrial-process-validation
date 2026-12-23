"""Simulation engine. It joins plant, field device, link, controller, analytics and historian.

Time is a scan counter, so a run depends on its configuration and seed only. The truth goes into ``Trace`` for
the evaluator. No object that takes part in control or detection holds a reference to it.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field

import numpy as np

from .commands import CommandRejected, Request, Role
from .control import LevelController, Tuning
from .detect import Analytics, DetectorTuning
from .faults import Fault, Injector
from .field import FieldDevice, Sensors
from .historian import Historian, records
from .interlocks import Interlocks
from .link import Link, SimLink
from .physics import VARIANTS, PlantInputs, PlantParams, PlantState, flows, step
from .plc import Plc
from .signals import TAGS
from .supervisor import Command
from .timers import SCAN_S

HISTORIAN_EVERY = 10  # scans between two stored samples


@dataclass(frozen=True)
class TimedCommand:
    t: float
    command: Command
    value: float | None = None
    role: Role = Role.OPERATOR


START_UP = (TimedCommand(0.5, Command.POWER_ON), TimedCommand(5.0, Command.START))


@dataclass(frozen=True)
class RunConfig:
    duration: float = 600.0
    seed: int = 1
    controller: str = "pi_ff"
    anti_windup: bool = True
    noise: float = 1.0
    demand: float = 0.5
    mismatch: dict[str, float] = field(default_factory=dict)
    faults: tuple[Fault, ...] = ()
    commands: tuple[TimedCommand, ...] = START_UP
    initial: PlantState = field(default_factory=lambda: PlantState(h1=0.30, h2=0.20))
    tuning: Tuning | None = None
    detector: DetectorTuning | None = None
    historian: bool = False
    poll_every: int = 1  # scans between two polls of the field device
    variant: str = "standard"  # structure of the simulated plant, see physics.VARIANTS
    design: int = 3  # 1: as in the first scored evaluation, 2: as in the second. 3 changes the detector only


TRUTH = ("h1", "h2", "q_in", "q12", "q_out", "pressure", "speed", "valve", "reservoir")
COLUMNS = (
    "t", *(f"true_{n}" for n in TRUTH), *TAGS, *(f"q_{t}" for t in TAGS),
    "sp1", "sp2", "target1", "target2", "cmd_pump", "cmd_valve", "out_pump", "out_valve",
    "state", "alarms", "unacked", "interlocks", "saturated", "age", "fresh",
    *(f"r{i}" for i in range(1, 8)), "det_threshold", "det_residual", "det_combined",
)  # fmt: skip


@dataclass
class Trace:
    data: dict[str, np.ndarray]

    def __getitem__(self, name: str) -> np.ndarray:
        return self.data[name]

    def __len__(self) -> int:
        return len(self.data["t"])


class Simulation:
    def __init__(
        self, config: RunConfig, link: Link | None = None, historian: Historian | None = None
    ) -> None:
        self.config = config
        seeds = np.random.SeedSequence(config.seed).spawn(3)
        self.injector = Injector(config.faults, np.random.default_rng(seeds[0]))
        self.params = PlantParams(**VARIANTS[config.variant]).scaled(config.mismatch)
        self.effective = self.params  # with the active process faults
        self.state = config.initial
        self.device = FieldDevice(Sensors(self.injector, np.random.default_rng(seeds[1]), config.noise))
        self.sim_link = SimLink(self.injector, np.random.default_rng(seeds[2]), self.device.write)
        self.link: Link = link or self.sim_link
        self.plc = self._new_plc()
        self.analytics = Analytics(config.detector or DetectorTuning(design=config.design))
        self.historian = historian or (Historian() if config.historian else None)
        self.k = 0
        self.inputs = PlantInputs(demand=config.demand)
        self.restarts = 0
        self.analytics_errors = 0
        self.dead_plcs: list[Plc] = []
        self._down = False
        self._commands = sorted(config.commands, key=lambda c: c.t)
        self._next = 0
        self._rows: list[tuple[float, ...]] = []

    def _new_plc(self) -> Plc:
        c = self.config
        second = c.design >= 2
        controller = LevelController(c.controller, c.tuning, anti_windup=c.anti_windup, adapt=second)
        return Plc(self.link, controller, Interlocks(vote=second))

    @property
    def t(self) -> float:
        return self.k * SCAN_S

    def step(self) -> None:
        t = self.t
        inj = self.injector
        # field side: sample and send
        block = self.device.sample(
            t, SCAN_S, self.effective, self.state, self.inputs, inj.active(t, "estop") is not None
        )
        if self.k % self.config.poll_every == 0:
            self.sim_link.publish(block, t)
        # operator
        while self._next < len(self._commands) and self._commands[self._next].t <= t + 1e-9:
            c = self._commands[self._next]
            self._next += 1
            with contextlib.suppress(CommandRejected):  # recorded by the controller
                self.plc.request(Request(c.role, c.command, c.value))
        # controller
        down = inj.active(t, "controller_restart") is not None
        if down and not self._down:  # memory is lost: a new controller starts in OFF
            self.dead_plcs.append(self.plc)
            self.plc = self._new_plc()
            self.restarts += 1
        self._down = down
        if down:
            self.link.read()
        else:
            self.plc.scan(t)
            self._analyse(t)
        # plant
        pump, valve = self.device.commands(t)
        nominal = PlantInputs(pump_cmd=pump, valve_cmd=valve, demand=self.config.demand)
        self.effective, self.inputs = inj.plant(t, self.params, nominal)
        self._record(t, pump, valve)
        self.state = step(self.effective, self.state, self.inputs, SCAN_S)
        self._store(t)
        self.k += 1

    def _analyse(self, t: float) -> None:
        """Advice only. An error here must not reach the controller."""
        plc = self.plc
        try:
            if self.injector.active(t, "analytics_crash"):
                raise RuntimeError("injected analytics error")
            self.analytics.update(plc.acquisition.image, plc.pump, plc.valve, plc.setpoint, plc.state)
            plc.diagnosis_active = self.analytics.active()
        except Exception:
            self.analytics_errors += 1
            plc.diagnosis_active = False

    def _store(self, t: float) -> None:
        h = self.historian
        if h is None:
            return
        h.available = self.injector.active(t, "historian_down") is None
        img = self.plc.acquisition.image
        if self.k % HISTORIAN_EVERY == 0 and img.fresh:
            h.add(records(img, self.plc.state.name, self.plc.alarms.active_bits))

    def _record(self, t: float, out_pump: float, out_valve: float) -> None:
        s, p, a = self.state, self.plc, self.analytics
        img = p.acquisition.image
        f = flows(self.effective, s, self.inputs)
        self._rows.append(
            (
                t, s.h1, s.h2, f.q_in, f.q12, f.q_out, f.pressure, s.speed, s.valve, s.reservoir,
                *(img.values[x] for x in TAGS), *(img.quality[x] for x in TAGS),
                p.setpoint[0], p.setpoint[1], p.target[0], p.target[1], p.pump, p.valve, out_pump, out_valve,
                p.state, p.alarms.active_bits, p.alarms.unacked_bits, p.interlocks.bits,
                p.controller.saturated, min(img.age, 1e6), img.fresh, *a.residuals,
                a.active("threshold"), a.active("residual"), a.active("combined"),
            )
        )  # fmt: skip

    def run(self) -> Trace:
        for _ in range(round(self.config.duration / SCAN_S) - self.k):
            self.step()
        if self.historian is not None:
            self.historian.available = True
            self.historian.flush()
        return self.trace()

    def trace(self) -> Trace:
        columns = np.array(self._rows, dtype=float).reshape(-1, len(COLUMNS)).T
        return Trace(dict(zip(COLUMNS, columns, strict=True)))
