"""Input acquisition: checks every frame and every value before the control logic may use it."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from .registers import FrameError, decode_input
from .signals import SIGNALS, TAGS, InputFrame, Quality, Switches

HOLD_S = 0.5  # a value that is missing for longer is BAD
COMM_TIMEOUT_S = 1.0  # no fresh frame for longer trips the communication interlock
FUTURE_TOLERANCE_S = 0.2


@dataclass
class Image:
    """Process image of one scan. Everything downstream reads this and nothing else."""

    t: float = 0.0
    seq: int = 0
    fresh: bool = False  # a new valid frame arrived in this scan
    age: float = math.inf  # s, age of the newest valid frame
    comm_ok: bool = False
    values: dict[str, float] = field(default_factory=lambda: dict.fromkeys(TAGS, 0.0))
    quality: dict[str, Quality] = field(default_factory=lambda: dict.fromkeys(TAGS, Quality.BAD))
    switches: Switches = field(default_factory=Switches)
    watchdog_tripped: bool = False

    def good(self, *tags: str) -> bool:
        return all(self.quality[t] is not Quality.BAD for t in tags)


class Acquisition:
    def __init__(self) -> None:
        self.image = Image()
        self.counters: Counter[str] = Counter()
        self._seq: int | None = None
        self._frame_t = -math.inf
        self._good_t = dict.fromkeys(TAGS, -math.inf)

    def _accept(self, words: list[int], now: float) -> InputFrame | None:
        try:
            f = decode_input(words)
        except FrameError:
            self.counters["malformed"] += 1
            return None
        t = f.t_ms / 1000
        if t > now + FUTURE_TOLERANCE_S:
            self.counters["future_timestamp"] += 1
            return None
        resync = now - self._frame_t > COMM_TIMEOUT_S  # after an outage any sequence number is accepted
        if self._seq is not None and not resync:
            if f.seq == self._seq:
                self.counters["duplicate"] += 1
                return None
            if f.seq < self._seq or t <= self._frame_t:
                self.counters["out_of_order"] += 1
                return None
        if self._seq is not None and f.seq > self._seq + 1:
            self.counters["missing"] += f.seq - self._seq - 1
        if now - t > COMM_TIMEOUT_S:
            self.counters["stale_frame"] += 1
            return None
        self._seq, self._frame_t = f.seq, t
        self.counters["accepted"] += 1
        return f

    def scan(self, blocks: list[list[int]], now: float) -> Image:
        img = self.image
        img.t, img.fresh = now, False
        for words in blocks:
            f = self._accept(words, now)
            if f is None:
                continue
            img.fresh, img.seq = True, f.seq
            img.switches, img.watchdog_tripped = f.switches, f.watchdog_tripped
            for s in SIGNALS:
                v = f.values[s.tag]
                if f.ok[s.tag] and s.lo <= v <= s.hi:  # false for NaN and infinity
                    img.values[s.tag] = v
                    self._good_t[s.tag] = self._frame_t
                elif f.ok[s.tag]:
                    self.counters["out_of_range"] += 1
                else:
                    self.counters["sensor_bad"] += 1
        img.age = now - self._frame_t
        img.comm_ok = img.age <= COMM_TIMEOUT_S
        for tag in TAGS:
            age = now - self._good_t[tag]
            if age <= 1e-9:
                img.quality[tag] = Quality.GOOD
            else:
                img.quality[tag] = Quality.HELD if age <= HOLD_S + 1e-9 else Quality.BAD
        return img
