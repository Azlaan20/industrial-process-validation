"""Registers, input checks and historian."""

import math
import random

import pytest

from procval.acquisition import Acquisition
from procval.historian import Historian, records
from procval.registers import (
    INPUT_MAP,
    INPUT_WORDS,
    OUTPUT_MAP,
    OUTPUT_WORDS,
    STATUS_MAP,
    STATUS_WORDS,
    FrameError,
    Reg,
    crc16,
    decode_input,
    decode_output,
    decode_status,
    encode_input,
    encode_output,
    encode_status,
    pack,
    unpack,
)
from procval.signals import SIGNALS, TAGS, InputFrame, OutputFrame, Quality, Switches


def frame(seq=1, t_ms=100, **values) -> InputFrame:
    v = {
        "LT101": 0.6,
        "LT102": 0.4,
        "FT101": 3e-4,
        "FT102": 3e-4,
        "FT103": 3e-4,
        "PT101": 3e4,
        "ST101": 0.6,
        "ZT101": 0.6,
    }
    return InputFrame(seq, t_ms, {**v, **values}, dict.fromkeys(TAGS, True))


@pytest.mark.parametrize(
    ("table", "size"), [(INPUT_MAP, INPUT_WORDS), (OUTPUT_MAP, OUTPUT_WORDS), (STATUS_MAP, STATUS_WORDS)]
)
def test_maps_have_no_gap_and_no_overlap(table, size):
    used = [a for r in table for a in range(r.address, r.address + r.words)]
    assert used == list(range(size))


def test_crc_reference_value():
    """Known Modbus RTU example: 01 03 00 00 00 0A has the CRC C5 CD, low byte first."""
    assert crc16([0x0103, 0x0000, 0x000A]) == 0xCDC5


def test_word_and_byte_order():
    assert pack(Reg("X", 0, "u32", 1, "-"), 0x12345678) == [0x1234, 0x5678]
    assert pack(Reg("X", 0, "f32", 1, "-"), 1.0) == [0x3F80, 0x0000]
    assert pack(Reg("X", 0, "i16", 1e-4, "m"), -0.02) == [0xFF38]


def test_values_outside_the_type_saturate():
    r = Reg("X", 0, "i16", 1e-4, "m")
    assert unpack(r, pack(r, 99)) == pytest.approx(3.2767)
    assert unpack(r, pack(r, -99)) == pytest.approx(-3.2768)


def test_input_round_trip():
    f = frame(seq=70000, t_ms=123456)
    f.switches, f.watchdog_tripped = Switches(True, False, True, False), True
    f.ok["PT101"] = False
    g = decode_input(encode_input(f))
    assert (g.seq, g.t_ms, g.ok, g.switches, g.watchdog_tripped) == (f.seq, f.t_ms, f.ok, f.switches, True)
    for tag in TAGS:
        assert g.values[tag] == pytest.approx(f.values[tag], rel=1e-3, abs=1e-4)


def test_any_single_changed_register_is_found():
    good = encode_input(frame())
    rng = random.Random(1)
    for _ in range(2000):
        bad = list(good)
        bad[rng.randrange(INPUT_WORDS)] ^= rng.randrange(1, 0x10000)
        with pytest.raises(FrameError):
            decode_input(bad)


@pytest.mark.parametrize("bad", [[], [0] * 21, [0] * 23, [70000] * 22, [-1] * 22])
def test_wrong_blocks(bad):
    with pytest.raises(FrameError):
        decode_input(bad)


def test_unknown_map_version():
    w = encode_input(frame())
    w[0] = 2
    w[21] = crc16(w[:21])
    with pytest.raises(FrameError, match="version"):
        decode_input(w)


@pytest.mark.parametrize("words", [[1, 10001, 0, 1], [1, 0, 65535, 1], [1, 0, 0, 2], [1, 0, 0], []])
def test_output_commands_outside_the_range(words):
    with pytest.raises(FrameError):
        decode_output(words)


@pytest.mark.parametrize("v", [-0.01, 1.01, math.nan])
def test_controller_cannot_encode_a_bad_output(v):
    with pytest.raises(ValueError, match=r"0\.\.1"):
        encode_output(OutputFrame(1, v, 0.0, True))


def test_status_round_trip():
    v = {"STATE": 3, "ALARMS_ACTIVE": 65537, "ALARMS_UNACKED": 1, "INTERLOCKS": 5, "SP1": 0.6, "SP2": 0.4,
         "PUMP_CMD": 0.5, "VALVE_CMD": 0.25, "SCANS": 100000}  # fmt: skip
    assert decode_status(encode_status(v)) == pytest.approx({"MAP_VERSION": 1, **v})


def feed(a: Acquisition, now: float, *frames: InputFrame):
    return a.scan([encode_input(f) for f in frames], now)


def test_quality_goes_from_good_to_held_to_bad():
    a = Acquisition()
    for k in range(10):
        f = frame(k + 1, k * 100)
        f.ok["FT101"] = k < 2
        img = feed(a, k / 10, f)
        expected = Quality.GOOD if k < 2 else Quality.HELD if k <= 6 else Quality.BAD
        assert img.quality["FT101"] is expected, k
        assert img.quality["LT101"] is Quality.GOOD
    assert img.values["FT101"] == pytest.approx(3e-4)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, 1.0])
def test_impossible_flow_values_are_not_used(value):
    a = Acquisition()
    feed(a, 0.0, frame(1, 0))
    img = feed(a, 0.1, frame(2, 100, FT101=value))
    assert img.values["FT101"] == pytest.approx(3e-4)
    assert a.counters["out_of_range"] == 1


def test_sequence_and_time_checks():
    a = Acquisition()
    feed(a, 0.0, frame(1, 0))
    feed(a, 0.1, frame(2, 100), frame(2, 100))
    assert a.counters["duplicate"] == 1
    feed(a, 0.2, frame(1, 0))
    assert a.counters["out_of_order"] == 1
    feed(a, 0.5, frame(6, 500))
    assert a.counters["missing"] == 3
    feed(a, 0.6, frame(7, 5000))
    assert a.counters["future_timestamp"] == 1


def test_stale_data_time_out_and_resynchronise():
    a = Acquisition()
    assert feed(a, 0.0, frame(10, 0)).comm_ok
    assert a.scan([], 1.0).comm_ok
    assert not a.scan([], 1.1).comm_ok
    assert not feed(a, 5.0, frame(11, 3000)).comm_ok
    assert a.counters["stale_frame"] == 1
    # a device that restarted counts from one again
    img = feed(a, 5.1, frame(1, 5100))
    assert img.comm_ok
    assert img.fresh


def image():
    a = Acquisition()
    return a, feed(a, 0.0, frame(1, 0))


def test_historian_stores_once_and_survives_an_outage():
    a, img = image()
    h = Historian(buffer=40)
    h.add(records(img, "READY", 0))
    h.add(records(img, "READY", 0))
    assert (h.count(), h.counters["duplicate"]) == (8, 8)
    h.available = False
    for k in range(1, 4):
        h.add(records(feed(a, k / 10, frame(k + 1, k * 100)), "READY", 0))
    assert h.count() == 8
    h.available = True
    h.flush()
    assert (h.count(), h.counters["dropped"]) == (32, 0)


def test_historian_buffer_is_bounded_and_counts_losses():
    a, _ = image()
    h = Historian(buffer=16)
    h.available = False
    for k in range(1, 5):
        h.add(records(feed(a, k / 10, frame(k + 1, k * 100)), "READY", 0))
    assert len(h.buffer) == 16
    assert h.counters["dropped"] == 16


def test_signal_list():
    assert len(TAGS) == 8
    assert all(s.lo < s.hi and s.noise > 0 for s in SIGNALS)
