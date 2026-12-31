"""Virtual BMS controller: the software under test.

It only sees sensor measurements and CAN frames, like the real ECU would.
"""

from dataclasses import dataclass
from enum import IntEnum

import can

from . import frames
from .battery import soc_from_ocv
from .frames import Limits, Request, State, Status
from .isotp import IsoTp
from .sensors import Measurement


class Dtc(IntEnum):
    """Trouble codes. The numbers are illustrative, not taken from a carmaker."""

    OVER_TEMPERATURE = 0x0A7E01
    TEMPERATURE_SENSOR = 0x0A9C02
    CELL_OVER_VOLTAGE = 0x0B3B03
    CELL_UNDER_VOLTAGE = 0x0B3C04
    OVER_CURRENT = 0x0B3D05
    COMMAND_LOST = 0xC10006


@dataclass(frozen=True)
class Config:
    init_ms: int = 100
    over_temperature: float = 60.0
    over_temperature_ms: int = 300
    derating_start: float = 50.0
    sensor_min: float = -40.0  # values at or beyond these mean a wiring fault
    sensor_max: float = 125.0
    sensor_ms: int = 200
    over_voltage: float = 4.25
    over_voltage_ms: int = 100
    full_voltage: float = 4.20
    under_voltage: float = 2.80
    under_voltage_ms: int = 300
    over_current: float = 300.0
    over_current_ms: int = 50
    command_timeout_ms: int = 500
    max_discharge: float = 250.0
    max_charge: float = 100.0
    min_charge_temperature: float = 0.0
    cold_ms: int = 200
    capacity_ah: float = 50.0
    status_period_ms: int = 100


class Debounce:
    """True once a condition has held without interruption for a given time."""

    def __init__(self, hold_ms: int):
        self.hold_ms = hold_ms
        self._since: int | None = None

    def update(self, condition: bool, now: int) -> bool:
        if not condition:
            self._since = None
            return False
        if self._since is None:
            self._since = now
        return now - self._since >= self.hold_ms


class Bms:
    SOFTWARE_VERSION = b"BMS-SIL-1.0.0"
    SHUTDOWN_DTCS = frozenset(Dtc) - {Dtc.COMMAND_LOST}

    def __init__(self, bus: can.BusABC, config: Config | None = None):
        self.bus = bus
        self.cfg = cfg = config or Config()
        self.state = State.INIT
        self.contactors_closed = False
        self.dtcs: set[Dtc] = set()
        self.soc: float | None = None
        self._monitors = {
            Dtc.OVER_TEMPERATURE: Debounce(cfg.over_temperature_ms),
            Dtc.TEMPERATURE_SENSOR: Debounce(cfg.sensor_ms),
            Dtc.CELL_OVER_VOLTAGE: Debounce(cfg.over_voltage_ms),
            Dtc.CELL_UNDER_VOLTAGE: Debounce(cfg.under_voltage_ms),
            Dtc.OVER_CURRENT: Debounce(cfg.over_current_ms),
        }
        self._cold = Debounce(cfg.cold_ms)
        self._cold_confirmed = False
        self._present: set[Dtc] = set()  # raw conditions seen in this cycle
        self._request = Request.OPEN
        self._rearm_needed = False
        self._last_command: int | None = None
        self._last_counter: int | None = None
        self._tx_counter = 0
        self._started: int | None = None
        self._last_step: int | None = None
        self._measurement: Measurement | None = None
        self._isotp = IsoTp(lambda data: self._transmit(frames.UDS_RESPONSE_ID, data))

    # --- main cycle -------------------------------------------------------

    def step(self, now: int, measurement: Measurement) -> None:
        """Run one control cycle. `now` is the simulated time in milliseconds."""
        self._measurement = measurement
        if self._started is None:
            self._started = now
        self._receive(now)
        self._update_soc(now, measurement)
        self._diagnose(now, measurement)
        self._supervise_command(now)
        self._update_state(now)
        if (now - self._started) % self.cfg.status_period_ms == 0:
            self._publish(measurement)
        self._last_step = now

    # --- inputs -----------------------------------------------------------

    def _receive(self, now: int) -> None:
        while (message := self.bus.recv(timeout=0)) is not None:
            data = bytes(message.data)
            if message.arbitration_id == frames.COMMAND_ID:
                self._on_command(now, data)
            elif message.arbitration_id == frames.UDS_REQUEST_ID:
                request = self._isotp.on_frame(data)
                if request:
                    self._isotp.send(self._uds(request))

    def _command_accepted(self, data: bytes) -> bool:
        return (
            frames.is_valid(data)
            and data[6] != self._last_counter
            and data[0] in Request.__members__.values()
        )

    def _on_command(self, now: int, data: bytes) -> None:
        if not self._command_accepted(data):
            return
        self._last_counter = data[6]
        self._last_command = now
        self._request = Request(data[0])
        if self._request == Request.OPEN:
            self._rearm_needed = False

    def _supervise_command(self, now: int) -> None:
        if not self.contactors_closed or self._last_command is None:
            return
        if now - self._last_command >= self.cfg.command_timeout_ms:
            self.dtcs.add(Dtc.COMMAND_LOST)
            self._request = Request.OPEN
            self._rearm_needed = True

    # --- estimation and protections ----------------------------------------

    def _update_soc(self, now: int, m: Measurement) -> None:
        if self.soc is None:  # the pack is at rest at power-on
            self.soc = soc_from_ocv(sum(m.cell_voltages) / len(m.cell_voltages))
            return
        hours = (now - self._last_step) / 3_600_000
        self.soc = min(1.0, max(0.0, self.soc - m.current * hours / self.cfg.capacity_ah))

    def _sensor_plausible(self, temperature: float) -> bool:
        return self.cfg.sensor_min < temperature < self.cfg.sensor_max

    def _diagnose(self, now: int, m: Measurement) -> None:
        plausible = self._sensor_plausible(m.temperature)
        conditions = {
            Dtc.OVER_TEMPERATURE: plausible and m.temperature > self.cfg.over_temperature,
            Dtc.TEMPERATURE_SENSOR: not plausible,
            Dtc.CELL_OVER_VOLTAGE: max(m.cell_voltages) > self.cfg.over_voltage,
            Dtc.CELL_UNDER_VOLTAGE: min(m.cell_voltages) < self.cfg.under_voltage,
            Dtc.OVER_CURRENT: abs(m.current) > self.cfg.over_current,
        }
        too_cold = m.temperature < self.cfg.min_charge_temperature
        self._cold_confirmed = self._cold.update(too_cold, now)
        self._present = {dtc for dtc, present in conditions.items() if present}
        for dtc, present in conditions.items():
            if self._monitors[dtc].update(present, now):
                self.dtcs.add(dtc)

    def current_limits(self) -> tuple[int, int]:
        """Allowed discharge and charge currents, in A."""
        m, cfg = self._measurement, self.cfg
        if self.state in (State.INIT, State.FAULT) or not self._sensor_plausible(m.temperature):
            return 0, 0
        span = cfg.over_temperature - cfg.derating_start
        factor = min(1.0, max(0.0, (cfg.over_temperature - m.temperature) / span))
        charge = cfg.max_charge * factor
        full = max(m.cell_voltages) >= cfg.full_voltage or self.soc >= 1.0
        if full or m.temperature < cfg.min_charge_temperature:
            charge = 0
        return int(cfg.max_discharge * factor), int(charge)

    # --- state machine ------------------------------------------------------

    def _update_state(self, now: int) -> None:
        if self.dtcs & self.SHUTDOWN_DTCS:
            self.state = State.FAULT
        elif self.state == State.INIT:
            if now - self._started >= self.cfg.init_ms:
                self.state = State.STANDBY
        elif self.state == State.FAULT:  # the codes were cleared by diagnostics
            self.state = State.STANDBY
            self._rearm_needed = True
        elif self.state == State.STANDBY:
            self.state = self._requested_state()
        elif self._requested_state() != self.state:
            self.state = State.STANDBY
        self.contactors_closed = self.state in (State.DRIVE, State.CHARGE)

    def _requested_state(self) -> State:
        if self._rearm_needed:
            return State.STANDBY
        if self._request == Request.DRIVE:
            return State.DRIVE
        if self._request == Request.CHARGE and not self._too_cold_to_charge():
            return State.CHARGE
        return State.STANDBY

    def _too_cold_to_charge(self) -> bool:
        """One cold sample forbids starting; stopping needs a confirmed low temperature."""
        if self.state == State.CHARGE:
            return self._cold_confirmed
        return self._measurement.temperature < self.cfg.min_charge_temperature

    # --- outputs --------------------------------------------------------------

    def _transmit(self, arbitration_id: int, data: bytes) -> None:
        self.bus.send(can.Message(arbitration_id=arbitration_id, data=data, is_extended_id=False))

    def _publish(self, m: Measurement) -> None:
        status = Status(
            state=self.state,
            contactors_closed=self.contactors_closed,
            soc_percent=self.soc * 100,
            current=m.current,
            pack_voltage=sum(m.cell_voltages),
        )
        discharge, charge = self.current_limits()
        limits = Limits(discharge, charge, round(m.temperature), len(self.dtcs))
        self._transmit(frames.STATUS_ID, status.encode(self._tx_counter))
        self._transmit(frames.LIMITS_ID, limits.encode(self._tx_counter))
        self._tx_counter = (self._tx_counter + 1) & 0xFF

    # --- diagnostics (subset of ISO 14229) ---------------------------------------

    def _uds(self, request: bytes) -> bytes:
        service = request[0]
        if service == 0x3E:  # tester present
            return b"\x7e\x00" if request == b"\x3e\x00" else self._refuse(service, 0x13)
        if service == 0x22:  # read data by identifier
            return self._read_identifier(request)
        if service == 0x19:  # read DTC information, report by status mask
            if len(request) != 3:
                return self._refuse(service, 0x13)
            if request[1] != 0x02:
                return self._refuse(service, 0x12)
            records = b"".join(dtc.to_bytes(3, "big") + b"\x08" for dtc in sorted(self.dtcs))
            return b"\x59\x02\x08" + (records if request[2] & 0x08 else b"")
        if service == 0x14:  # clear diagnostic information
            return self._clear_dtcs(request)
        return self._refuse(service, 0x11)

    @staticmethod
    def _refuse(service: int, code: int) -> bytes:
        return bytes([0x7F, service, code])

    def _read_identifier(self, request: bytes) -> bytes:
        if len(request) != 3:
            return self._refuse(0x22, 0x13)
        values = {
            0xF195: self.SOFTWARE_VERSION,
            0x0101: round((self.soc or 0) * 1000).to_bytes(2, "big"),  # SOC, 0.1 %
        }
        identifier = int.from_bytes(request[1:], "big")
        if identifier not in values:
            return self._refuse(0x22, 0x31)
        return b"\x62" + request[1:] + values[identifier]

    def _clear_dtcs(self, request: bytes) -> bytes:
        if len(request) != 4:
            return self._refuse(0x14, 0x13)
        if request[1:] != b"\xff\xff\xff":
            return self._refuse(0x14, 0x31)
        if self.contactors_closed or self._present:
            return self._refuse(0x14, 0x22)
        self.dtcs.clear()
        return b"\x54"
