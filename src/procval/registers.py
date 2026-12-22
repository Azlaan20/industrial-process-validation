"""Modbus register map and codec. Word order is big-endian (high word first), as is the byte order in a word.

Unit 1 is the field device: input registers hold measurements, holding registers take the actuator commands.
Unit 2 is the controller status, read-only.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass

from .signals import TAGS, InputFrame, OutputFrame, Switches

MAP_VERSION = 1
UNIT_FIELD = 1
UNIT_STATUS = 2


@dataclass(frozen=True)
class Reg:
    name: str
    address: int
    dtype: str  # u16, i16, u32, i32, f32
    scale: float  # engineering value in SI = raw * scale
    unit: str

    @property
    def words(self) -> int:
        return 1 if self.dtype.endswith("16") else 2


INPUT_MAP: tuple[Reg, ...] = (
    Reg("MAP_VERSION", 0, "u16", 1, "-"),
    Reg("SEQ", 1, "u32", 1, "-"),
    Reg("T_MS", 3, "u32", 1, "ms"),
    Reg("LT101", 5, "i16", 1e-4, "m"),
    Reg("LT102", 6, "i16", 1e-4, "m"),
    Reg("FT101", 7, "f32", 1 / 60000, "m3/s"),  # raw value in L/min
    Reg("FT102", 9, "f32", 1 / 60000, "m3/s"),
    Reg("FT103", 11, "f32", 1 / 60000, "m3/s"),
    Reg("PT101", 13, "i32", 1, "Pa"),
    Reg("ST101", 15, "i16", 1e-4, "1"),
    Reg("ZT101", 16, "i16", 1e-4, "1"),
    Reg("SENSOR_OK", 17, "u16", 1, "bits"),
    Reg("SWITCHES", 18, "u16", 1, "bits"),
    Reg("DEVICE", 19, "u16", 1, "bits"),
    Reg("SEQ_ECHO", 20, "u16", 1, "-"),
    Reg("CRC", 21, "u16", 1, "-"),
)
INPUT_WORDS = 22
OUTPUT_MAP: tuple[Reg, ...] = (
    Reg("OUT_SEQ", 0, "u16", 1, "-"),
    Reg("PUMP_CMD", 1, "u16", 1e-4, "1"),
    Reg("VALVE_CMD", 2, "u16", 1e-4, "1"),
    Reg("ENABLE", 3, "u16", 1, "-"),
)
OUTPUT_WORDS = 4
STATUS_MAP: tuple[Reg, ...] = (
    Reg("MAP_VERSION", 0, "u16", 1, "-"),
    Reg("STATE", 1, "u16", 1, "-"),
    Reg("ALARMS_ACTIVE", 2, "u32", 1, "bits"),
    Reg("ALARMS_UNACKED", 4, "u32", 1, "bits"),
    Reg("INTERLOCKS", 6, "u16", 1, "bits"),
    Reg("SP1", 7, "u16", 1e-4, "m"),
    Reg("SP2", 8, "u16", 1e-4, "m"),
    Reg("PUMP_CMD", 9, "u16", 1e-4, "1"),
    Reg("VALVE_CMD", 10, "u16", 1e-4, "1"),
    Reg("SCANS", 11, "u32", 1, "-"),
)
STATUS_WORDS = 13

_FORMAT = {"u16": ">H", "i16": ">h", "u32": ">I", "i32": ">i", "f32": ">f"}
_LIMITS = {"u16": (0, 0xFFFF), "i16": (-0x8000, 0x7FFF), "u32": (0, 0xFFFFFFFF), "i32": (-(2**31), 2**31 - 1)}
_IN = {r.name: r for r in INPUT_MAP}


def _crc_entry(byte: int) -> int:
    for _ in range(8):
        byte = byte >> 1 ^ 0xA001 if byte & 1 else byte >> 1
    return byte


_CRC_TABLE = tuple(_crc_entry(b) for b in range(256))


class FrameError(ValueError):
    """The registers do not form a valid frame."""


def pack(reg: Reg, value: float) -> list[int]:
    raw: float = value / reg.scale
    if reg.dtype == "f32":
        data = struct.pack(">f", raw)
    else:
        lo, hi = _LIMITS[reg.dtype]
        # A value that does not fit is sent as the end of the range, like a saturated converter.
        whole = lo if math.isnan(raw) else round(min(max(raw, lo), hi))
        data = struct.pack(_FORMAT[reg.dtype], whole)
    return list(struct.unpack(f">{len(data) // 2}H", data))


def unpack(reg: Reg, words: list[int]) -> float:
    part = words[reg.address : reg.address + reg.words]
    raw = struct.unpack(_FORMAT[reg.dtype], struct.pack(f">{reg.words}H", *part))[0]
    return float(raw) * reg.scale


def crc16(words: list[int]) -> int:
    """CRC-16 with the Modbus polynomial over the register contents. Finds torn or altered blocks."""
    crc = 0xFFFF
    for byte in struct.pack(f">{len(words)}H", *words):
        crc = crc >> 8 ^ _CRC_TABLE[(crc ^ byte) & 0xFF]
    return crc


def encode_input(f: InputFrame) -> list[int]:
    words = [0] * INPUT_WORDS

    def put(name: str, value: float) -> None:
        reg = _IN[name]
        words[reg.address : reg.address + reg.words] = pack(reg, value)

    put("MAP_VERSION", MAP_VERSION)
    put("SEQ", f.seq & 0xFFFFFFFF)
    put("T_MS", f.t_ms & 0xFFFFFFFF)
    for tag in TAGS:
        put(tag, f.values[tag])
    put("SENSOR_OK", sum(1 << i for i, tag in enumerate(TAGS) if f.ok[tag]))
    s = f.switches
    put("SWITCHES", s.lshh101 | s.lshh102 << 1 | s.lsll100 << 2 | s.estop << 3)
    put("DEVICE", int(f.watchdog_tripped))
    put("SEQ_ECHO", f.seq & 0xFFFF)
    words[21] = crc16(words[:21])
    return words


def decode_input(words: list[int]) -> InputFrame:
    if len(words) != INPUT_WORDS or any(not 0 <= w <= 0xFFFF for w in words):
        raise FrameError("wrong block length or word size")
    if crc16(words[:21]) != words[21]:
        raise FrameError("checksum mismatch")
    if words[0] != MAP_VERSION:
        raise FrameError(f"unknown register map version {words[0]}")
    seq = int(unpack(_IN["SEQ"], words))
    if seq & 0xFFFF != words[20]:
        raise FrameError("sequence echo mismatch")
    ok_bits, sw = words[17], words[18]
    values = {tag: unpack(_IN[tag], words) for tag in TAGS}
    return InputFrame(
        seq=seq,
        t_ms=int(unpack(_IN["T_MS"], words)),
        values=values,
        ok={tag: bool(ok_bits >> i & 1) for i, tag in enumerate(TAGS)},
        switches=Switches(bool(sw & 1), bool(sw & 2), bool(sw & 4), bool(sw & 8)),
        watchdog_tripped=bool(words[19] & 1),
    )


def encode_output(o: OutputFrame) -> list[int]:
    for name, v in (("pump", o.pump), ("valve", o.valve)):
        if not (math.isfinite(v) and 0.0 <= v <= 1.0):
            raise ValueError(f"{name} command outside 0..1: {v!r}")
    return [o.seq & 0xFFFF, round(o.pump * 1e4), round(o.valve * 1e4), int(o.enable)]


def decode_output(words: list[int]) -> OutputFrame:
    if len(words) != OUTPUT_WORDS or words[1] > 10000 or words[2] > 10000 or words[3] > 1:
        raise FrameError("output command outside the permitted range")
    return OutputFrame(words[0], words[1] * 1e-4, words[2] * 1e-4, bool(words[3]))


def encode_status(v: dict[str, float]) -> list[int]:
    words = [0] * STATUS_WORDS
    for reg in STATUS_MAP:
        value = MAP_VERSION if reg.name == "MAP_VERSION" else v[reg.name]
        words[reg.address : reg.address + reg.words] = pack(reg, value)
    return words


def decode_status(words: list[int]) -> dict[str, float]:
    if len(words) != STATUS_WORDS or words[0] != MAP_VERSION:
        raise FrameError("not a controller status block")
    return {reg.name: unpack(reg, words) for reg in STATUS_MAP}
