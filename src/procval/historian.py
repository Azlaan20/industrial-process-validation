"""Telemetry records and storage. The historian sees operational data only, never the simulation truth."""

from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter, deque
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .acquisition import Image
from .signals import BY_TAG, SIGNALS, Quality

BUFFER = 5000  # records


@dataclass(frozen=True)
class Record:
    t_ms: int
    seq: int
    tag: str
    value: float
    unit: str
    quality: int
    age_ms: int  # age of the frame when it was recorded
    state: str
    alarms: int  # bits, see alarms.ALARM_IDS

    def problem(self) -> str | None:
        """Reason to refuse the record, or None."""
        d = BY_TAG.get(self.tag)
        if d is None:
            return "unknown tag"
        if self.unit != d.unit:
            return "wrong unit"
        if self.t_ms < 0 or self.seq < 0 or self.age_ms < 0:
            return "negative time or sequence"
        if self.quality not in tuple(Quality):
            return "unknown quality"
        if not math.isfinite(self.value):
            return "not a number"
        if self.quality == Quality.GOOD and not d.lo <= self.value <= d.hi:
            return "good quality outside the range"
        return None


def records(img: Image, state: str, alarms: int) -> Iterator[Record]:
    age = round(img.age * 1000)
    for s in SIGNALS:
        yield Record(
            round(img.t * 1000),
            img.seq,
            s.tag,
            img.values[s.tag],
            s.unit,
            int(img.quality[s.tag]),
            age,
            state,
            alarms,
        )


class Historian:
    """SQLite store behind a bounded buffer. While the store is down, records wait; the oldest go first."""

    def __init__(self, path: Path | str = ":memory:", buffer: int = BUFFER) -> None:
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS samples(
              seq INTEGER NOT NULL, tag TEXT NOT NULL, t_ms INTEGER NOT NULL, value REAL NOT NULL,
              unit TEXT NOT NULL, quality INTEGER NOT NULL, age_ms INTEGER NOT NULL, state TEXT NOT NULL,
              alarms INTEGER NOT NULL, PRIMARY KEY(seq, tag)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS events(
              id INTEGER PRIMARY KEY, t_ms INTEGER NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL);
            """
        )
        self.buffer: deque[Record] = deque()
        self.limit = buffer
        self.available = True
        self.counters: Counter[str] = Counter()

    def add(self, items: Iterator[Record]) -> None:
        for r in items:
            if r.problem():
                self.counters["refused"] += 1
                continue
            if len(self.buffer) >= self.limit:
                self.buffer.popleft()
                self.counters["dropped"] += 1
            self.buffer.append(r)
        self.flush()

    def flush(self) -> None:
        if not self.available or not self.buffer:
            return
        rows = [
            (r.seq, r.tag, r.t_ms, r.value, r.unit, r.quality, r.age_ms, r.state, r.alarms)
            for r in self.buffer
        ]
        before = self.db.total_changes
        with self.db:  # one transaction: all or nothing
            self.db.executemany("INSERT OR IGNORE INTO samples VALUES (?,?,?,?,?,?,?,?,?)", rows)
        written = self.db.total_changes - before
        self.counters["written"] += written
        self.counters["duplicate"] += len(rows) - written
        self.buffer.clear()

    def event(self, t: float, kind: str, **detail: object) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO events(t_ms, kind, detail) VALUES (?,?,?)",
                (round(t * 1000), kind, json.dumps(detail)),
            )

    def count(self) -> int:
        return int(self.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0])

    def close(self) -> None:
        self.flush()
        self.db.close()
