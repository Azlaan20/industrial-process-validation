"""HTTP interface: roles, input checks, headers, live session."""

import socket
import time

import pytest
from fastapi.testclient import TestClient

from procval.api import create_app
from procval.commands import Role
from procval.live import LiveSession

pytestmark = pytest.mark.network
OPERATOR = {"x-role-token": "test-operator"}
SIMULATION = {"x-role-token": "test-simulation"}


@pytest.fixture(scope="module")
def client():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(LiveSession(port), {Role.OPERATOR: "test-operator", Role.SIMULATION: "test-simulation"})
    with TestClient(app) as c:
        yield c


def wait(client, ready, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = client.get("/api/view").json()
        if ready(v):
            return v
        time.sleep(0.05)
    raise AssertionError(v)


def test_operating_the_process(client):
    # The communication timeout is 1 s of process time. At tenfold speed a busy computer has only 0.1 s,
    # and the controller then trips as it should. Real time leaves the full second.
    for speed in (10, 1):
        r = client.post("/api/simulation/speed", json={"speed": speed}, headers=SIMULATION)
        assert r.status_code == 200
    client.post("/api/command", json={"command": "POWER_ON"}, headers=OPERATOR)
    wait(client, lambda v: v["state"] == "READY")
    client.post("/api/command", json={"command": "START"}, headers=OPERATOR)
    client.post("/api/command", json={"command": "SET_SP1", "value": 0.55}, headers=OPERATOR)
    v = wait(client, lambda v: v["state"] == "RUNNING" and v["cmd"][0] > 0 and v["target"][0] == 0.55)
    assert v["mode"] == "live"
    assert v["modbus"]["connect"] == 1
    fault = {"kind": "loss", "target": "LT101", "seconds": 5}
    assert client.post("/api/simulation/fault", json=fault, headers=SIMULATION).status_code == 200
    v = wait(client, lambda v: v["state"] == "FAULT")
    assert v["cmd"] == [0, 0]
    assert v["interlocks"] & 32
    assert client.get("/api/history").json()


def test_interruption_closes_the_modbus_port(client):
    client.post("/api/simulation/scenario", json={"scenario": "free"}, headers=SIMULATION)
    wait(client, lambda v: v["comm"])
    client.post("/api/simulation/fault", json={"kind": "comm_interrupt", "seconds": 10}, headers=SIMULATION)
    wait(client, lambda v: not v["comm"])
    v = wait(client, lambda v: v["comm"])
    assert v["modbus"]["connect"] >= 2


def test_scenarios_can_be_loaded(client):
    assert (
        client.post("/api/simulation/scenario", json={"scenario": "C01"}, headers=SIMULATION).status_code
        == 200
    )
    assert wait(client, lambda v: v["scenario"] == "C01")
    assert (
        client.post("/api/simulation/scenario", json={"scenario": "X9"}, headers=SIMULATION).status_code
        == 422
    )
    client.post("/api/simulation/scenario", json={"scenario": "free"}, headers=SIMULATION)


@pytest.mark.parametrize(
    ("path", "body", "right", "wrong"),
    [
        ("/api/command", {"command": "ACK"}, OPERATOR, SIMULATION),
        ("/api/simulation/clear", None, SIMULATION, OPERATOR),
        ("/api/simulation/speed", {"speed": 10}, SIMULATION, OPERATOR),
        ("/api/simulation/fault", {"kind": "leak1", "magnitude": 1e-5}, SIMULATION, OPERATOR),
        ("/api/simulation/scenario", {"scenario": "free"}, SIMULATION, OPERATOR),
    ],
)
def test_every_change_needs_the_right_role(client, path, body, right, wrong):
    for headers in ({}, wrong, {"x-role-token": ""}, {"x-role-token": "nonsense"}):
        assert client.post(path, json=body, headers=headers).status_code == 403
    assert client.post(path, json=body, headers=right).status_code == 200


@pytest.mark.parametrize(
    ("path", "body", "headers"),
    [
        ("/api/command", {"command": "NONE"}, OPERATOR),
        ("/api/command", {"command": "FORMAT_DISK"}, OPERATOR),
        ("/api/command", {"command": "ACK", "role": "operator"}, OPERATOR),
        ("/api/command", {"command": "SET_SP1", "value": "high"}, OPERATOR),
        ("/api/simulation/speed", {"speed": 1000}, SIMULATION),
        ("/api/simulation/fault", {"kind": "leak1", "magnitude": 1}, SIMULATION),
        ("/api/simulation/fault", {"kind": "leak1", "seconds": 1e9}, SIMULATION),
        ("/api/simulation/fault", {"kind": "bias", "target": "XX", "magnitude": 0.1}, SIMULATION),
        ("/api/simulation/fault", {"kind": "leak1", "target": "LT101"}, SIMULATION),
        ("/api/simulation/fault", {"kind": "comm_reorder"}, SIMULATION),
    ],
)
def test_bad_requests(client, path, body, headers):
    assert client.post(path, json=body, headers=headers).status_code == 422


def test_not_a_number_is_refused(client):
    r = client.post("/api/command", content='{"command":"SET_SP1","value":NaN}', headers=OPERATOR)
    assert r.status_code == 422


def test_setpoint_outside_the_limits_conflicts(client):
    r = client.post("/api/command", json={"command": "SET_SP2", "value": 0.95}, headers=OPERATOR)
    assert r.status_code == 409
    assert "0.75" in r.json()["detail"]


def test_security_headers_and_host_check(client):
    for path in ("/", "/api/view", "/api/none"):
        h = client.get(path).headers
        assert "script-src 'self'" in h["content-security-policy"]
        assert "unsafe" not in h["content-security-policy"]
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
    assert client.get("/api/view", headers={"host": "evil.example"}).status_code == 400
    assert client.post("/api/command", content="x" * 5000, headers=OPERATOR).status_code == 413
    assert client.get("/openapi.json").status_code == 404


def test_view_does_not_leak_truth_or_tokens(client):
    text = client.get("/api/view").text + client.get("/api/meta").text
    assert "true_" not in text
    assert "test-operator" not in text
    assert "test-simulation" not in text
