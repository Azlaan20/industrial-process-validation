"""End-to-end check of the running container: operate the process over HTTP. Standard library only."""

from __future__ import annotations

import json
import re
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

BASE = "http://127.0.0.1:8080"


def call(path: str, body: dict[str, Any] | None = None, token: str = "") -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    headers = {"content-type": "application/json", "x-role-token": token}
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data, headers), timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, None


def wait(ready: Callable[[dict[str, Any]], bool], seconds: float = 30) -> dict[str, Any]:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        view: dict[str, Any] = call("/api/view")[1]
        if ready(view):
            return view
        time.sleep(0.2)
    raise SystemExit(f"not reached, last state {view['state']}")


def main() -> int:
    log = subprocess.run(
        ["docker", "compose", "logs", "hmi"], capture_output=True, text=True, check=True
    ).stdout
    found = re.search(r"#operator=([\w-]+)&simulation=([\w-]+)", log)
    if not found:
        raise SystemExit("no tokens in the log")
    operator, simulation = found.groups()
    if call("/api/command", {"command": "POWER_ON"})[0] != 403:
        raise SystemExit("a command without a token was accepted")
    call("/api/simulation/speed", {"speed": 10}, simulation)
    call("/api/command", {"command": "POWER_ON"}, operator)
    wait(lambda v: v["state"] == "READY")
    call("/api/command", {"command": "START"}, operator)
    wait(lambda v: v["state"] == "RUNNING" and abs(v["v"][0] - 0.6) < 0.01, 60)
    call("/api/simulation/fault", {"kind": "comm_interrupt", "seconds": 20}, simulation)
    view = wait(lambda v: v["state"] == "FAULT")
    if view["cmd"] != [0, 0]:
        raise SystemExit("outputs are still on after the communication loss")
    wait(lambda v: v["comm"])
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex(("127.0.0.1", 15020)) == 0:
            raise SystemExit("the Modbus port is reachable from outside the container")
    print("start, control, communication loss and recovery work; the Modbus port is not published")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
