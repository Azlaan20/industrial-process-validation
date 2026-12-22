"""Live session: the simulator in a background thread, with the controller connected over real Modbus TCP."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any

from .alarms import ALARMS
from .commands import Request, Role
from .engine import RunConfig, Simulation
from .faults import ALL_KINDS, COMM_KINDS, SENSOR_KINDS, Fault, leak_area
from .historian import Historian
from .interlocks import INTERLOCKS
from .modbus import DEFAULT_PORT, LastBlock, ModbusFieldServer, ModbusLink
from .scenarios import load
from .signals import SIGNALS, TAGS
from .supervisor import TRANSITIONS, Command
from .timers import SCAN_S

SPEEDS = (1, 2, 5, 10)
HISTORY = 900  # points, one per simulated second
# Largest size the HMI may inject, per kind. Everything else is refused.
FAULT_LIMITS: dict[str, tuple[float, float]] = {
    "bias": (-0.2, 0.2), "drift": (-0.005, 0.005), "stuck": (0, 0), "saturation": (0, 0), "noise": (1, 20),
    "dropout": (0, 1), "loss": (0, 0), "scale": (0.5, 1.5), "invalid": (0, 0), "pump_degradation": (0.5, 1),
    "pump_limit": (0, 1), "pump_trip": (0, 0), "valve_slow": (0.02, 1), "valve_stuck": (0, 0),
    "leak1": (0, 2e-4), "leak2": (0, 2e-4), "inflow2": (-2e-4, 2e-4), "valve_fouling": (0.2, 1),
    "demand": (0.1, 0.9), "comm_interrupt": (0, 0), "comm_drop": (0, 1), "comm_corrupt": (0, 1),
    "controller_restart": (0, 0), "historian_down": (0, 0), "analytics_crash": (0, 0), "estop": (0, 0),
}  # fmt: skip


def meta() -> dict[str, Any]:
    """Definitions for the HMI, so the page holds no copy of them."""
    return {
        "signals": [{"tag": s.tag, "text": s.text, "unit": s.unit} for s in SIGNALS],
        "alarms": [
            {"id": a.id, "text": a.text, "severity": a.severity, "latched": a.latched, "response": a.response}
            for a in ALARMS
        ],
        "interlocks": [{"id": i.id, "text": i.text, "condition": i.condition} for i in INTERLOCKS],
        "transitions": [
            {"from": t.source.name, "to": t.target.name, "command": t.command.name} for t in TRANSITIONS
        ],
        "scan_s": SCAN_S,
    }


def snapshot(sim: Simulation) -> dict[str, Any]:
    """Operational data only. The simulation truth is not part of it."""
    p, img = sim.plc, sim.plc.acquisition.image
    ev = sim.analytics.current()
    status, causes = ev.diagnosis() if ev else (None, ())
    return {
        "t": round(sim.t, 1),
        "state": p.state.name,
        "v": [round(img.values[t], 7) for t in TAGS],
        "q": [int(img.quality[t]) for t in TAGS],
        "sp": [round(x, 4) for x in p.setpoint],
        "target": list(p.target),
        "cmd": [round(p.pump, 4), round(p.valve, 4)],
        "alarms": p.alarms.active_bits,
        "unacked": p.alarms.unacked_bits,
        "interlocks": p.interlocks.bits,
        "age": round(min(img.age, 999.0), 2),
        "comm": img.comm_ok,
        "diag": {"status": status.value, "causes": list(causes)} if status else None,
        "res": [round(x, 2) for x in sim.analytics.residuals],
        "saturated": p.controller.saturated,
        "counters": dict(p.acquisition.counters),
        "historian": bool(sim.historian and sim.historian.available),
    }


class LiveSession:
    def __init__(self, port: int = DEFAULT_PORT) -> None:
        self.port = port
        self.lock = threading.RLock()
        self.speed = 1
        self.scenario = "free"
        self.error = ""
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._boot(
            RunConfig(seed=int(time.time()) % 2**31, commands=(), duration=1e9, historian=True), "free"
        )

    def _boot(self, config: RunConfig, name: str) -> None:
        self.link = ModbusLink(port=self.port, background=True)
        self.sim = Simulation(config, link=self.link, historian=Historian())
        self.scenario = name
        self.history: deque[dict[str, Any]] = deque(maxlen=HISTORY)
        self.server = ModbusFieldServer(
            LastBlock(self.sim.sim_link.read), self.sim.sim_link.write, self._status, port=self.port
        )
        self.server.start()

    def _status(self) -> list[int]:
        return self.sim.plc.status_words()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="simulation", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(5)
        self.link.close()
        self.server.stop()

    def _run(self) -> None:
        due = time.monotonic()
        while not self._stop.is_set():
            due += SCAN_S / self.speed
            delay = due - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            elif delay < -1:
                due = time.monotonic()  # the computer was busy: go on from here, do not catch up
            try:
                self.tick()
            except Exception as e:  # shown in the HMI
                self.error = f"{type(e).__name__}: {e}"
                self._stop.set()

    def tick(self) -> None:
        with self.lock:
            # An interruption is a real one: the Modbus server closes its port.
            if self.sim.injector.active(self.sim.t, "comm_interrupt"):
                self.server.stop()
            else:
                self.server.start()
            self.sim.step()
            self.sim._rows.clear()  # a live session has no evaluator and keeps no truth
            if self.sim.k % 10 == 0:
                self.history.append(snapshot(self.sim))

    # --- requests from the HMI ---

    def view(self) -> dict[str, Any]:
        with self.lock:
            lat = list(self.link.latency_ms)[-200:]
            return {
                **snapshot(self.sim),
                "mode": "live",
                "speed": self.speed,
                "scenario": self.scenario,
                "error": self.error,
                "modbus": {
                    "port": self.port,
                    "read_ms": round(sum(lat) / len(lat), 2) if lat else None,
                    **dict(self.link.counters),
                },
                "events": [
                    {"t": round(e.t, 1), "id": e.id, "change": e.change}
                    for e in self.sim.plc.alarms.events[-40:]
                ],
                "rejections": [vars(r) for r in list(self.sim.plc.rejections)[-5:]],
                "active_faults": [
                    {"label": f.label, "end": f.end} for f in self.sim.injector.faults if f.active(self.sim.t)
                ],
            }

    def command(self, role: Role, command: Command, value: float | None) -> None:
        with self.lock:
            self.sim.plc.request(Request(role, command, value))

    def inject(self, kind: str, target: str, magnitude: float, seconds: float) -> None:
        if kind not in FAULT_LIMITS or kind not in ALL_KINDS:
            raise ValueError("this fault cannot be injected here")
        lo, hi = FAULT_LIMITS[kind]
        if not lo <= magnitude <= hi:
            raise ValueError(f"size must be {lo} to {hi}")
        if not 1 <= seconds <= 600:
            raise ValueError("duration must be 1 to 600 s")
        if kind not in SENSOR_KINDS and target:
            raise ValueError("only sensor faults have a target")
        size = leak_area(magnitude) if kind.startswith("leak") else magnitude
        with self.lock:
            t = self.sim.t
            self._set_faults((*self.sim.injector.faults, Fault(kind, t, t + seconds, size, target)))

    def _set_faults(self, faults: tuple[Fault, ...]) -> None:
        inj = self.sim.injector
        inj.faults = tuple(f for f in faults if f.end > self.sim.t)
        inj._sensor = {
            t: tuple(f for f in inj.faults if f.target == t and f.kind in SENSOR_KINDS) for t in TAGS
        }

    def clear_faults(self) -> None:
        with self.lock:
            self._set_faults(())

    def restart(self, scenario: str) -> None:
        found = {s.id: s for s in load()}
        if scenario != "free" and scenario not in found:
            raise ValueError("unknown scenario")
        with self.lock:
            self.link.close()
            self.server.stop()
            if scenario == "free":
                config = RunConfig(seed=int(time.time()) % 2**31, commands=(), duration=1e9, historian=True)
            else:
                config = found[scenario].config()
            self._boot(config, scenario)


__all__ = ["COMM_KINDS", "FAULT_LIMITS", "SPEEDS", "LiveSession", "meta", "snapshot"]
