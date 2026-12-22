"""Measured software timing: scan, Modbus round trip, reconnection, memory. These are properties of the computer."""

from __future__ import annotations

import subprocess
import sys
import time
import tracemalloc
from typing import Any

import numpy as np

from .engine import RunConfig, Simulation
from .evaluation import environment, protocol
from .modbus import LastBlock, ModbusFieldServer, ModbusLink


def quantiles(x: list[float]) -> dict[str, float]:
    a = np.array(x)
    q = {"median": np.median(a), "p95": np.quantile(a, 0.95), "p99": np.quantile(a, 0.99), "max": a.max()}
    return {"samples": len(a), **{k: round(float(v), 4) for k, v in q.items()}}


def scan_times(seconds: float = 600) -> dict[str, Any]:
    """Time of one controller scan with detection, without the simulated plant."""
    sim = Simulation(RunConfig(duration=seconds, seed=1))
    plain, full = [], []
    scan, analyse = sim.plc.scan, sim._analyse
    marks = [0.0]

    def timed_scan(now: float) -> None:
        a = time.perf_counter()
        scan(now)
        marks[0] = (time.perf_counter() - a) * 1000
        plain.append(marks[0])

    def timed_analysis(t: float) -> None:
        a = time.perf_counter()
        analyse(t)
        full.append(marks[0] + (time.perf_counter() - a) * 1000)

    sim.plc.scan, sim._analyse = timed_scan, timed_analysis  # type: ignore[method-assign]
    start = time.perf_counter()
    sim.run()
    wall = time.perf_counter() - start
    return {
        "controller_scan_ms": quantiles(plain),
        "controller_and_detection_ms": quantiles(full),
        "simulated_s_per_wall_s": round(seconds / wall, 1),
        "scans_per_wall_s": round(seconds * 10 / wall),
    }


def modbus_times(port: int, scans: int = 3000) -> dict[str, Any]:
    """Closed loop over real sockets on localhost, then an interruption of the server."""
    sim = Simulation(RunConfig(duration=1e6, seed=1))

    server = ModbusFieldServer(
        LastBlock(sim.sim_link.read), sim.sim_link.write, sim.plc.status_words, port=port
    )
    server.start()
    link = ModbusLink(port=port)
    sim.link = sim.plc.link = link
    try:
        cycle = []
        for _ in range(scans):
            a = time.perf_counter()
            sim.step()
            cycle.append((time.perf_counter() - a) * 1000)
        reads = quantiles(list(link.latency_ms))
        recovery = []
        for _ in range(5):
            server.stop()
            for _ in range(12):  # 1.2 s, longer than the timeout
                sim.step()
                time.sleep(0.02)
            server.start()
            back = time.perf_counter()
            while not sim.plc.acquisition.image.comm_ok:
                sim.step()
                time.sleep(0.01)
                if time.perf_counter() - back > 10:
                    raise RuntimeError("no recovery")
            recovery.append(time.perf_counter() - back)
        return {
            "read_round_trip_ms": reads,
            "whole_cycle_with_simulation_ms": quantiles(cycle),
            "recovery_after_interruption_s": quantiles(recovery),
            "refused": server.counters["refused_write"],
        }
    finally:
        link.close()
        server.stop()


def peak_memory_mb() -> float:
    """Peak memory of a new process that runs a 600 s simulation with historian."""
    code = (
        "from procval.engine import *\n"
        "Simulation(RunConfig(duration=600, historian=True)).run()\n"
        "from procval.performance import own_peak_mb\nprint(own_peak_mb())"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)  # noqa: S603
    return float(out.stdout)


def own_peak_mb() -> float:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = (
                ("cb", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                *((f"x{i}", ctypes.c_size_t) for i in range(8)),
            )

        c = Counters()
        c.cb = ctypes.sizeof(c)
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        f = kernel.K32GetProcessMemoryInfo
        f.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
        if not f(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb):
            raise OSError("memory information is not available")
        return round(float(c.x0) / 1e6, 1)
    import resource

    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1000, 1)


def growth_kb() -> float:
    """Growth of the controller side over 20 simulated minutes without a trace."""
    sim = Simulation(RunConfig(duration=1e6, seed=1))

    def run(n: int) -> None:
        for _ in range(n):
            sim.step()
            sim._rows.clear()

    run(3000)
    tracemalloc.start()
    run(1000)
    a = tracemalloc.get_traced_memory()[0]
    run(12000)
    b = tracemalloc.get_traced_memory()[0]
    tracemalloc.stop()
    return round((b - a) / 1024, 1)


def measure(port: int = 15031) -> dict[str, Any]:
    a = protocol()["acceptance"]
    out: dict[str, Any] = {
        "environment": environment(),
        "scan": scan_times(),
        "modbus": modbus_times(port),
        "peak_memory_mb": peak_memory_mb(),
        "memory_growth_20min_kb": growth_kb(),
    }
    rows = [
        (
            "Scan with detection, 95 %, ms",
            out["scan"]["controller_and_detection_ms"]["p95"],
            a["scan_p95_ms"],
        ),
        ("Modbus read, median, ms", out["modbus"]["read_round_trip_ms"]["median"], a["modbus_median_ms"]),
        (
            "Recovery of the link, longest, s",
            out["modbus"]["recovery_after_interruption_s"]["max"],
            a["comm_recovery_s"],
        ),
        ("Peak memory, MB", out["peak_memory_mb"], a["peak_memory_mb"]),
    ]
    out["gates"] = [{"gate": g, "value": v, "relation": "<=", "limit": x, "met": v <= x} for g, v, x in rows]
    return out
