"""The controller. One call of ``scan`` is one PLC cycle with five separate steps."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .acquisition import Acquisition, Image
from .alarms import AlarmManager
from .commands import CommandRejected, Request, check
from .control import LevelController
from .design_model import DesignModel
from .interlocks import Interlocks
from .link import Link
from .registers import encode_output, encode_status
from .signals import SETPOINT_MAX, SETPOINT_MIN, TAGS, OutputFrame
from .supervisor import SUPERVISOR_COMMANDS, Command, State, Supervisor
from .timers import SCAN_S, Hysteresis

SETPOINT_RATE = 0.02  # m/s, setpoints move no faster than this
MAX_REQUESTS = 32


@dataclass
class Rejection:
    t: float
    command: str
    reason: str


class Plc:
    def __init__(
        self, link: Link, controller: LevelController | None = None, interlocks: Interlocks | None = None
    ) -> None:
        self.link = link
        self.acquisition = Acquisition()
        self.controller = controller or LevelController()
        self.supervisor = Supervisor()
        self.interlocks = interlocks or Interlocks()
        self.alarms = AlarmManager()
        self.model = DesignModel()
        self.target = [0.60, 0.40]  # m, setpoints from the operator
        self.setpoint = [0.0, 0.0]  # m, after the rate limit
        self.pump = self.valve = 0.0  # commands of the last scan
        self.scans = 0
        self.running_s = 0.0
        self.diagnosis_active = False  # written by the analytics between scans
        self.rejections: deque[Rejection] = deque(maxlen=200)
        self.transitions: list[tuple[float, State, State]] = []
        self.scan_error = ""
        self._pump_ref = self._valve_ref = 0.0  # where the drives should be by now
        self._requests: deque[Request] = deque(maxlen=MAX_REQUESTS)
        self._high = [Hysteresis(0.80, 0.78), Hysteresis(0.80, 0.78)]
        self._low = [Hysteresis(0.10, 0.12), Hysteresis(0.10, 0.12)]
        self._flow = Hysteresis(0.40, 0.50)
        self._deviation = [Hysteresis(0.08, 0.05), Hysteresis(0.08, 0.05)]

    @property
    def state(self) -> State:
        return self.supervisor.state

    def request(self, r: Request) -> None:
        """Accept a command for the next scan. Raises CommandRejected if it is not permitted."""
        try:
            check(r)
            if len(self._requests) == MAX_REQUESTS:
                raise CommandRejected("too many commands")
        except CommandRejected as e:
            self.rejections.append(Rejection(self.acquisition.image.t + SCAN_S, r.command.name, str(e)))
            raise
        self._requests.append(r)

    def scan(self, now: float) -> None:
        self.scans += 1
        # 1. input acquisition
        img = self.acquisition.scan(self.link.read(), now)
        try:
            # 2. logic evaluation
            self._logic(img, now)
            # 3. output calculation
            pump, valve = self._outputs(img)
            self.scan_error = ""
        except Exception as e:  # any error in the logic must end in safe outputs
            self.scan_error = f"{type(e).__name__}: {e}"
            pump = valve = 0.0
        # The interlocks see the image only, so they work even after an error above.
        self.pump, self.valve = self.interlocks.apply(pump, valve)
        # 4. output update
        self.link.write(
            encode_output(OutputFrame(self.scans, self.pump, self.valve, self.pump + self.valve > 0))
        )
        # 5. diagnostic recording: events and counters are kept in the objects above

    def _logic(self, img: Image, now: float) -> None:
        command = Command.NONE
        reset = False
        while self._requests and command == Command.NONE:  # one state command per scan
            r = self._requests.popleft()
            if r.command == Command.ACK:
                self.alarms.acknowledge(now)
            elif r.command in (Command.SET_SP1, Command.SET_SP2) and r.value is not None:
                self.target[r.command - Command.SET_SP1] = min(max(r.value, SETPOINT_MIN), SETPOINT_MAX)
            elif r.command in SUPERVISOR_COMMANDS:
                command = r.command
                reset = command == Command.RESET
        armed = self.state not in (State.OFF, State.INITIALISING)
        self.interlocks.update(img, armed, reset)
        self.alarms.update(now, self._conditions(img), armed)
        if reset:
            self.alarms.reset(now)
        before = self.state
        trip = self.interlocks.any or (armed and self.alarms.trip)
        after = self.supervisor.update(
            command,
            trip=trip,
            permissive=not trip and img.comm_ok and not img.watchdog_tripped,
            pump_stopped=img.quality["ST101"] == 0 and img.values["ST101"] < 0.02,
        )
        if self.supervisor.rejected:
            self.rejections.append(Rejection(now, command.name, f"not permitted in {before.name}"))
        if after != before:
            self.transitions.append((now, before, after))
            if after == State.RUNNING:  # start from the measured levels, without a bump
                self.controller.reset()
                self.setpoint = [img.values["LT101"], img.values["LT102"]]
                self.running_s = 0.0
        if after == State.RUNNING:
            self.running_s += SCAN_S

    def _outputs(self, img: Image) -> tuple[float, float]:
        if not self.supervisor.outputs_enabled:
            return 0.0, 0.0
        for i in (0, 1):
            step = SETPOINT_RATE * SCAN_S
            self.setpoint[i] += min(max(self.target[i] - self.setpoint[i], -step), step)
        return self.controller.update(img, self.setpoint[0], self.setpoint[1], SCAN_S)

    def _conditions(self, img: Image) -> dict[str, bool]:
        v, q, s = img.values, img.quality, img.switches
        running = self.state == State.RUNNING
        levels = (v["LT101"], v["LT102"])
        usable = img.good("LT101", "LT102")
        if usable:
            for i in (0, 1):
                self._high[i].update(levels[i])
                self._low[i].update(levels[i])
                self._deviation[i].update(abs(self.setpoint[i] - levels[i]))
        settled = running and self.running_s > 120
        flow_low = False
        if img.good("ST101", "FT101") and v["ST101"] > 0.5:
            flow_low = self._flow.update(v["FT101"] / self.model.pump_flow(v["ST101"]))
        connected = img.comm_ok
        # Compare the feedback with the expected travel, not with the raw command. A drive that is still on its
        # way is healthy.
        self._pump_ref += (self.pump - self._pump_ref) * SCAN_S / self.model.tau_pump
        speed = (self.valve - self._valve_ref) / self.model.tau_valve
        self._valve_ref += min(max(speed, -self.model.valve_rate), self.model.valve_rate) * SCAN_S
        return {
            "LAHH101": self.interlocks.condition[0],
            "LAHH102": self.interlocks.condition[1],
            "LAH101": self._high[0].state,
            "LAH102": self._high[1].state,
            "LAL101": settled and self._low[0].state,
            "LAL102": settled and self._low[1].state,
            "LALL100": s.lsll100,
            "SENSOR_LEVEL": connected and not usable,
            "SENSOR_AUX": connected and any(q[t] == 2 for t in TAGS[2:]),
            "COMM_LOST": not connected,
            "PUMP_FAIL": img.good("ST101") and self._pump_ref - v["ST101"] > 0.15,
            "VALVE_FAIL": img.good("ZT101") and abs(self._valve_ref - v["ZT101"]) > 0.10,
            "FLOW_ABNORMAL": flow_low,
            "DEVIATION": settled and usable and any(d.state for d in self._deviation),
            "CONTROLLER": bool(self.scan_error) or (running and img.watchdog_tripped),
            "ESTOP": s.estop,
            "DIAGNOSIS": self.diagnosis_active,
        }

    def status_words(self) -> list[int]:
        return encode_status(
            {
                "STATE": self.state,
                "ALARMS_ACTIVE": self.alarms.active_bits,
                "ALARMS_UNACKED": self.alarms.unacked_bits,
                "INTERLOCKS": self.interlocks.bits,
                "SP1": self.target[0],
                "SP2": self.target[1],
                "PUMP_CMD": self.pump,
                "VALVE_CMD": self.valve,
                "SCANS": self.scans & 0xFFFFFFFF,
            }
        )
