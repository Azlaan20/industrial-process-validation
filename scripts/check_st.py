"""Compare the compiled Structured Text function blocks with the Python controller, scan by scan.

Usage: python scripts/check_st.py <harness executable>
Without an argument only the test vectors are built, which checks their coverage.
"""

from __future__ import annotations

import random
import subprocess
import sys

from procval.acquisition import Image
from procval.interlocks import Interlocks
from procval.signals import Quality, Switches
from procval.supervisor import TRANSITIONS, Command, State, Supervisor

SCANS = 200_000


def vectors(n: int = SCANS, seed: int = 7) -> tuple[list[str], list[str], set[tuple[State, State]]]:
    """Random but slowly changing inputs, the outputs of the Python version, and the transitions that occurred."""
    rng = random.Random(seed)
    sup, ilk, img = Supervisor(), Interlocks(), Image()
    lines, expected = [], []
    seen: set[tuple[State, State]] = set()
    trip = stopped = False
    good = True
    conditions = [False] * 6
    armed = False
    helpful = 0
    levels = [0.4, 0.4]
    for _ in range(n):
        if rng.random() < 0.004:
            trip = not trip and rng.random() < 0.5
        if rng.random() < 0.01:
            good = rng.random() < 0.9
        if rng.random() < 0.02:
            stopped = not stopped
        for i in range(6):
            if rng.random() < 0.02:
                conditions[i] = rng.random() < 0.3
        if rng.random() < 0.02:
            armed = not armed
        helpful = (helpful + 1) % 4000
        command = Command.NONE
        if rng.random() < 0.05:
            command = rng.choice(list(Command)[:7])
            if helpful > 2000 and command == Command.POWER_OFF:
                command = Command.NONE
        reset = rng.random() < 0.05
        pump, valve = round(rng.random(), 3), round(rng.random(), 3)
        for i in range(2):  # above the limit in about one scan of 50, and never exactly on it
            if rng.random() < 0.05:
                levels[i] = (
                    round(rng.uniform(0.2, 0.89) if rng.random() < 0.95 else rng.uniform(0.89, 1.0), 3) + 4e-4
                )
        permissive = good and not trip
        lines.append(
            " ".join(map(str, (int(command), int(trip), int(permissive), int(stopped), *map(int, conditions),
                               int(armed), int(reset), pump, valve,
                               *(f"{x:.4f}" for x in levels))))
        )  # fmt: skip
        before = sup.state
        after = sup.update(command, trip, permissive, stopped)
        if before != after:
            seen.add((before, after))
        c = conditions
        img.switches = Switches(c[0], c[1], c[2], c[4])
        img.comm_ok = not c[3]
        img.quality["LT101"] = Quality.BAD if c[5] else Quality.GOOD
        img.quality["LT102"] = Quality.GOOD
        img.values["LT101"], img.values["LT102"] = levels if not c[5] else (levels[0], 0.0)
        ilk.update(img, armed, reset)
        p, v = ilk.apply(pump, valve)
        bits = "".join(str(int(x)) for x in ilk.tripped)
        expected.append(f"{int(after)} {int(sup.outputs_enabled)} {int(sup.rejected)} {bits} {p:.4f} {v:.4f}")
    return lines, expected, seen


def main() -> int:
    lines, expected, seen = vectors()
    table = {(t.source, t.target) for t in TRANSITIONS}
    print(f"{len(lines)} scans, {len(seen)} of {len(table)} transitions occur")
    if seen != table:
        print("missing:", [(a.name, b.name) for a, b in table - seen])
        return 1
    if len(sys.argv) < 2:
        return 0
    run = subprocess.run(
        [sys.argv[1]], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True
    )
    got = run.stdout.split("\n")[:-1]
    different = [i for i, (a, b) in enumerate(zip(got, expected, strict=True)) if a != b]
    print(f"{len(different)} of {len(expected)} scans differ")
    for i in different[:5]:
        print(f"  scan {i}: input {lines[i]} | Structured Text {got[i]} | Python {expected[i]}")
    return int(bool(different))


if __name__ == "__main__":
    raise SystemExit(main())
