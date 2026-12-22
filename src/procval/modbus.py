"""Modbus TCP: a server for the simulated field device and a client for the controller.

Only loopback addresses are accepted. Inside the project's own container network the service name ``field`` is
allowed as well. Modbus TCP has no authentication, so the port must never be reachable from another network.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import threading
import time
from collections import Counter, deque
from collections.abc import Callable

from pymodbus import ModbusException
from pymodbus.client import ModbusTcpClient
from pymodbus.constants import ExcCodes
from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

from .registers import INPUT_WORDS, OUTPUT_WORDS, STATUS_WORDS, UNIT_FIELD, UNIT_STATUS

DEFAULT_PORT = 15020
LOOPBACK = ("127.0.0.1", "localhost", "::1")
logging.getLogger("pymodbus").setLevel(logging.CRITICAL)


def in_container() -> bool:
    return os.environ.get("PROCVAL_CONTAINER") == "1"


def check_host(host: str, *, bind: bool = False) -> str:
    """Refuse every address that could be a real device or could expose the server."""
    allowed = LOOPBACK + ((("0.0.0.0",) if bind else ("field",)) if in_container() else ())  # noqa: S104
    if host not in allowed:
        raise ValueError(f"host {host!r} is not allowed, only {', '.join(allowed)}")
    return host


class LastBlock:
    """The newest block of the device. Reading does not remove it, so a second client takes nothing away."""

    def __init__(self, source: Callable[[], list[list[int]]]) -> None:
        self._source = source
        self._block: list[int] | None = None

    def __call__(self) -> list[int] | None:
        blocks = self._source()
        if blocks:
            self._block = blocks[-1]
        return self._block


class ModbusFieldServer:
    """Serves unit 1 (field device) and unit 2 (controller status) from a background thread."""

    def __init__(
        self,
        latest: Callable[[], list[int] | None],
        write: Callable[[list[int]], bool],
        status: Callable[[], list[int]] | None = None,
        host: str = "127.0.0.1",
        port: int = DEFAULT_PORT,
    ) -> None:
        self.host, self.port = check_host(host, bind=True), port
        self._latest, self._write, self._status = latest, write, status
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server: ModbusTcpServer | None = None
        self.counters: Counter[str] = Counter()
        self._checked = False

    async def _field(
        self,
        fc: int,
        start: int,
        address: int,
        count: int,
        regs: list[int],
        values: list[int] | list[bool] | None,
    ) -> ExcCodes | None:
        if values is None:
            if fc == 4:
                if address != 0 or count != INPUT_WORDS:  # a partial read could mix two samples
                    self.counters["partial_read"] += 1
                    return ExcCodes.ILLEGAL_ADDRESS
                block = self._latest()
                if block is None:
                    return ExcCodes.DEVICE_BUSY
                regs[:] = block
                self.counters["read"] += 1
            return None
        if fc != 16 or address != 0 or count != OUTPUT_WORDS:
            self.counters["refused_write"] += 1
            return ExcCodes.ILLEGAL_FUNCTION if fc != 16 else ExcCodes.ILLEGAL_ADDRESS
        if not self._write([int(v) for v in values]):
            self.counters["refused_write"] += 1
            return ExcCodes.ILLEGAL_VALUE
        self.counters["write"] += 1
        return None

    async def _state(
        self,
        fc: int,
        start: int,
        address: int,
        count: int,
        regs: list[int],
        values: list[int] | list[bool] | None,
    ) -> ExcCodes | None:
        if values is not None:  # commands are not accepted over Modbus at all
            self.counters["refused_write"] += 1
            return ExcCodes.ILLEGAL_FUNCTION
        if fc == 4 and self._status is not None:
            regs[:] = self._status()
        return None

    def _devices(self) -> list[SimDevice]:
        def device(unit: int, inputs: int, holding: int, action: object) -> SimDevice:
            bits = [SimData(0, values=[0], datatype=DataType.BITS)]
            return SimDevice(
                id=unit,
                simdata=(
                    bits,
                    [SimData(0, values=[0], datatype=DataType.BITS)],
                    [SimData(0, count=holding, values=0, datatype=DataType.REGISTERS)],
                    [SimData(0, count=inputs, values=0, datatype=DataType.REGISTERS)],
                ),
                action=action,  # type: ignore[arg-type]
            )

        return [
            device(UNIT_FIELD, INPUT_WORDS, OUTPUT_WORDS, self._field),
            device(UNIT_STATUS, STATUS_WORDS, 1, self._state),
        ]

    def start(self) -> None:
        if self._thread is not None:
            return
        if not self._checked:  # Windows would let two servers share one port
            with socket.socket() as probe:
                probe.settimeout(0.3)
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    raise RuntimeError(f"Modbus server did not start: port {self.port} is in use")
            self._checked = True
        ready = threading.Event()
        error: list[BaseException] = []

        async def serve() -> None:
            try:
                self._server = ModbusTcpServer(self._devices(), address=(self.host, self.port))
                await self._server.serve_forever(background=True)
            except BaseException as e:
                error.append(e)
            finally:
                ready.set()

        def run() -> None:
            self._loop = asyncio.new_event_loop()
            self._loop.run_until_complete(serve())
            if not error:
                self._loop.run_forever()
            self._loop.close()

        self._thread = threading.Thread(target=run, name="modbus-server", daemon=True)
        self._thread.start()
        ready.wait(5)
        if error:
            self._thread.join(2)
            self._thread = None
            raise RuntimeError(f"Modbus server did not start: {error[0]}") from error[0]

    def stop(self) -> None:
        if self._thread is None or self._loop is None or self._server is None:
            return
        asyncio.run_coroutine_threadsafe(self._server.shutdown(), self._loop).result(5)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)
        self._thread = self._server = None


class ModbusLink:
    """Controller side. Every scan reads the input block and writes the outputs. Errors give no data, never
    an exception, and a later scan tries again. With ``background`` a new connection is made in a thread, so an
    unreachable device does not hold up the scan."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = DEFAULT_PORT,
        timeout: float = 0.3,
        retry: float = 0.2,
        background: bool = False,
    ) -> None:
        self._client = ModbusTcpClient(check_host(host), port=port, timeout=timeout, retries=0)
        self._retry = retry
        self._next_try = 0.0
        self._background = background
        self._thread: threading.Thread | None = None
        self.counters: Counter[str] = Counter()
        self.latency_ms: deque[float] = deque(maxlen=100_000)

    def _ready(self) -> bool:
        if self._thread is not None and self._thread.is_alive():
            return False
        if self._client.connected:
            return True
        now = time.monotonic()
        if now < self._next_try:
            return False
        self._next_try = now + self._retry
        if self._background:
            self._thread = threading.Thread(target=self._connect, name="modbus-connect", daemon=True)
            self._thread.start()
            return False
        return self._connect()

    def _connect(self) -> bool:
        ok = bool(self._client.connect())
        self.counters["connect" if ok else "connect_failed"] += 1
        return ok

    def read(self) -> list[list[int]]:
        if not self._ready():
            return []
        start = time.perf_counter()
        try:
            r = self._client.read_input_registers(0, count=INPUT_WORDS, device_id=UNIT_FIELD)
        except (ModbusException, OSError):
            self.counters["timeout"] += 1
            self._client.close()
            return []
        if r.isError() or len(r.registers) != INPUT_WORDS:
            self.counters["exception_reply"] += 1
            return []
        self.latency_ms.append((time.perf_counter() - start) * 1000)
        return [list(r.registers)]

    def write(self, words: list[int]) -> bool:
        if not self._ready():
            return False
        try:
            r = self._client.write_registers(0, words, device_id=UNIT_FIELD)
        except (ModbusException, OSError):
            self.counters["timeout"] += 1
            self._client.close()
            return False
        if r.isError():
            self.counters["exception_reply"] += 1
            return False
        return True

    def close(self) -> None:
        if self._thread is not None:
            self._thread.join(2)
        self._client.close()
