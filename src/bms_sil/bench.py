"""The bench: closes the loop between battery, sensors, ECU and vehicle controller.

Time is simulated, so a run gives the same result on any machine.
"""

import itertools
from collections.abc import Callable
from dataclasses import dataclass, field

import can

from . import frames
from .battery import Battery
from .ecu import Bms
from .frames import Limits, Request, Status
from .isotp import IsoTp
from .sensors import Sensors

STEP_MS = 10
_channels = itertools.count()


@dataclass
class Vcu:
    """Vehicle controller: sends the command frame, with injectable faults."""

    period_ms: int = 100
    request: Request = Request.OPEN
    online: bool = True
    corrupt_crc: bool = False
    freeze_counter: bool = False
    counter: int = 0

    def frame(self) -> bytes:
        if not self.freeze_counter:
            self.counter = (self.counter + 1) & 0xFF
        data = frames.encode_command(self.request, self.counter)
        return data[:7] + bytes([data[7] ^ 0xFF]) if self.corrupt_crc else data


@dataclass(frozen=True)
class Received:
    time: int
    arbitration_id: int
    data: bytes


@dataclass
class Trace:
    time: list[int] = field(default_factory=list)
    temperature: list[float] = field(default_factory=list)
    current: list[float] = field(default_factory=list)
    limit: list[int] = field(default_factory=list)
    contactors: list[bool] = field(default_factory=list)


class Bench:
    def __init__(self, battery: Battery | None = None, ecu_class: type[Bms] = Bms):
        channel = f"sil-{next(_channels)}"
        self._ecu_bus = can.Bus(interface="virtual", channel=channel)
        self._bus = can.Bus(interface="virtual", channel=channel)
        self.battery = battery or Battery()
        self.sensors = Sensors()
        self.ecu = ecu_class(self._ecu_bus)
        self.vcu = Vcu()
        self.demand = 0.0  # A the vehicle or charger wants; negative in charge
        self.obey_limits = True
        self.now = 0
        self.log: list[Received] = []
        self.trace = Trace()
        self.status: Status | None = None
        self.limits: Limits | None = None
        self._uds_responses: list[bytes] = []
        self._isotp = IsoTp(lambda data: self.send(frames.UDS_REQUEST_ID, data))

    def close(self) -> None:
        self._bus.shutdown()
        self._ecu_bus.shutdown()

    def __enter__(self) -> "Bench":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    # --- simulation --------------------------------------------------------

    @property
    def current(self) -> float:
        """Real pack current: nothing flows once the contactors are open."""
        if not self.ecu.contactors_closed:
            return 0.0
        if not self.obey_limits:
            return self.demand
        discharge, charge = self.ecu.current_limits()
        return max(-charge, min(discharge, self.demand))

    def step(self) -> None:
        if self.vcu.online and self.now % self.vcu.period_ms == 0:
            self.send(frames.COMMAND_ID, self.vcu.frame())
        current = self.current
        self.battery.step(current, STEP_MS / 1000)
        self.ecu.step(self.now, self.sensors.read(self.battery, current))
        self._drain()
        self.trace.time.append(self.now)
        self.trace.temperature.append(self.battery.temperature)
        self.trace.current.append(self.current)
        self.trace.limit.append(self.ecu.current_limits()[0])
        self.trace.contactors.append(self.ecu.contactors_closed)
        self.now += STEP_MS

    def run(self, ms: int) -> None:
        for _ in range(ms // STEP_MS):
            self.step()

    def time_until(self, condition: Callable[[], bool], timeout_ms: int) -> int:
        """Run until the condition holds and return the elapsed time in ms."""
        start = self.now
        while not condition():
            if self.now - start >= timeout_ms:
                raise TimeoutError(f"condition not met within {timeout_ms} ms")
            self.step()
        return self.now - start

    def start(self, request: Request, demand: float = 0.0) -> None:
        """Power on, close the contactors and apply a current demand."""
        self.run(300)
        self.vcu.request = request
        self.time_until(lambda: self.ecu.contactors_closed, 500)
        self.demand = demand
        self.run(200)

    # --- CAN and diagnostics --------------------------------------------------

    def send(self, arbitration_id: int, data: bytes) -> None:
        self._bus.send(can.Message(arbitration_id=arbitration_id, data=data, is_extended_id=False))

    def _drain(self) -> None:
        while (message := self._bus.recv(timeout=0)) is not None:
            data = bytes(message.data)
            self.log.append(Received(self.now, message.arbitration_id, data))
            if message.arbitration_id == frames.STATUS_ID:
                self.status = Status.decode(data)
            elif message.arbitration_id == frames.LIMITS_ID:
                self.limits = Limits.decode(data)
            elif message.arbitration_id == frames.UDS_RESPONSE_ID:
                response = self._isotp.on_frame(data)
                if response:
                    self._uds_responses.append(response)

    def uds(self, request: bytes, timeout_ms: int = 200) -> bytes:
        """Send a diagnostic request and return the ECU response."""
        self._uds_responses.clear()
        self._isotp.send(request)
        self.time_until(lambda: bool(self._uds_responses), timeout_ms)
        return self._uds_responses.pop(0)

    def read_dtcs(self) -> set[int]:
        response = self.uds(b"\x19\x02\x08")
        records = response[3:]
        return {int.from_bytes(records[i : i + 3], "big") for i in range(0, len(records), 4)}
