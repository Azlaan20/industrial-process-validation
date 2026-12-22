"""Real Modbus TCP on localhost."""

import socket
import time

import numpy as np
import pytest
from pymodbus.client import ModbusTcpClient

from procval.engine import COLUMNS, RunConfig, Simulation
from procval.faults import Fault
from procval.modbus import LastBlock, ModbusFieldServer, ModbusLink, check_host
from procval.registers import INPUT_WORDS, STATUS_WORDS, decode_input, decode_status

pytestmark = pytest.mark.network


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def connect(config: RunConfig):
    sim = Simulation(config)
    port = free_port()

    server = ModbusFieldServer(
        LastBlock(sim.sim_link.read), sim.sim_link.write, lambda: sim.plc.status_words(), port=port
    )
    server.start()
    link = ModbusLink(port=port, retry=0.0)
    sim.link = sim.plc.link = link
    return sim, server, link


@pytest.fixture
def plant():
    sim, server, link = connect(RunConfig(duration=20, seed=2))
    client = ModbusTcpClient("127.0.0.1", port=server.port, timeout=2)
    client.connect()
    yield sim, server, link, client
    client.close()
    link.close()
    server.stop()


def test_tcp_and_memory_give_the_same_run():
    config = RunConfig(duration=120, seed=9, faults=(Fault("bias", 60, 100, 0.05, "LT102"),))
    a = Simulation(config).run()
    sim, server, link = connect(config)
    try:
        b = sim.run()
    finally:
        link.close()
        server.stop()
    assert all(np.array_equal(a[c], b[c]) for c in COLUMNS)
    assert server.counters["read"] == server.counters["write"] == 1200


def test_controller_stops_and_reconnects(plant):
    sim, server, link, _ = plant
    for _ in range(80):
        sim.step()
    assert sim.plc.state.name == "RUNNING"
    server.stop()
    for _ in range(15):
        sim.step()
    assert sim.plc.state.name == "FAULT"
    assert (sim.plc.pump, sim.plc.valve) == (0.0, 0.0)
    server.start()
    for _ in range(5):
        sim.step()
    assert sim.plc.acquisition.image.comm_ok
    assert sim.plc.state.name == "FAULT", "a new connection does not restart the process"
    assert link.counters["connect"] == 2


def test_a_second_client_takes_nothing_from_the_controller(plant):
    sim, _, _, client = plant
    sim.step()
    r = client.read_input_registers(0, count=INPUT_WORDS, device_id=1)
    assert decode_input(r.registers).seq == 1
    s = client.read_input_registers(0, count=STATUS_WORDS, device_id=2)
    assert decode_status(s.registers)["STATE"] == 0
    for _ in range(20):
        client.read_input_registers(0, count=INPUT_WORDS, device_id=1)
        sim.step()
    c = sim.plc.acquisition.counters
    assert (c["accepted"], c["missing"]) == (21, 0)


@pytest.mark.parametrize(
    "request_",
    [
        lambda c: c.read_input_registers(3, count=4, device_id=1),
        lambda c: c.read_input_registers(0, count=INPUT_WORDS + 5, device_id=1),
        lambda c: c.write_register(1, 5000, device_id=1),
        lambda c: c.write_registers(0, [1, 20000, 0, 1], device_id=1),
        lambda c: c.write_registers(0, [1, 0, 0, 7], device_id=1),
        lambda c: c.write_registers(1, [0, 0, 1], device_id=1),
        lambda c: c.write_registers(0, [1], device_id=2),
        lambda c: c.write_register(0, 1, device_id=2),
        lambda c: c.write_coil(0, True, device_id=1),
        lambda c: c.write_coil(0, True, device_id=2),
        lambda c: c.read_input_registers(0, count=2, device_id=9),
    ],
)
def test_requests_that_must_be_refused(plant, request_):
    sim, _, _, client = plant
    sim.step()
    before = sim.device.output
    assert request_(client).isError()
    assert sim.device.output == before


def test_garbage_on_the_socket_does_not_stop_the_server(plant):
    sim, server, _, client = plant
    for data in (b"\x00" * 300, b"GET / HTTP/1.1\r\n\r\n", bytes(range(256))):
        with socket.create_connection(("127.0.0.1", server.port), timeout=2) as s:
            s.sendall(data)
    sim.step()
    assert not client.read_input_registers(0, count=INPUT_WORDS, device_id=1).isError()


def test_link_without_a_server():
    link = ModbusLink(port=free_port(), retry=0)
    assert link.read() == []
    assert not link.write([1, 0, 0, 0])
    assert link.counters["connect_failed"] == 2


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.0.10", "example.com", ""])  # noqa: S104
def test_only_loopback_is_allowed(host, monkeypatch):
    monkeypatch.delenv("PROCVAL_CONTAINER", raising=False)
    for bind in (True, False):
        with pytest.raises(ValueError, match="not allowed"):
            check_host(host, bind=bind)


def test_container_may_bind_but_not_reach_out(monkeypatch):
    monkeypatch.setenv("PROCVAL_CONTAINER", "1")
    assert check_host("0.0.0.0", bind=True)  # noqa: S104
    with pytest.raises(ValueError, match="not allowed"):
        check_host("192.168.0.10")


def test_port_in_use_is_reported(plant):
    _, server, _, _ = plant
    second = ModbusFieldServer(lambda: None, lambda w: True, port=server.port)
    with pytest.raises(RuntimeError, match="did not start"):
        second.start()


def test_a_lost_device_does_not_hold_up_the_scan():
    link = ModbusLink(port=free_port(), retry=0, background=True)
    start = time.perf_counter()
    for _ in range(50):
        assert link.read() == []
    assert time.perf_counter() - start < 0.25
    link.close()
