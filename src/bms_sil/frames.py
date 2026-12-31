"""CAN messages exchanged between the vehicle controller (VCU) and the BMS.

Every cyclic frame ends with an alive counter (byte 6) and a CRC-8 (byte 7).
"""

from dataclasses import dataclass
from enum import IntEnum

COMMAND_ID = 0x100
STATUS_ID = 0x200
LIMITS_ID = 0x201
UDS_REQUEST_ID = 0x7E0
UDS_RESPONSE_ID = 0x7E8


class Request(IntEnum):
    OPEN = 0
    DRIVE = 1
    CHARGE = 2


class State(IntEnum):
    INIT = 0
    STANDBY = 1
    DRIVE = 2
    CHARGE = 3
    FAULT = 4


def crc8(data: bytes) -> int:
    """CRC-8 SAE J1850 (polynomial 0x1D, init and final xor 0xFF)."""
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1D) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc ^ 0xFF


def seal(payload: bytes, counter: int) -> bytes:
    """Add the alive counter and the CRC to a 6-byte payload."""
    if len(payload) != 6:
        raise ValueError("a protected frame carries exactly 6 payload bytes")
    body = payload + bytes([counter & 0xFF])
    return body + bytes([crc8(body)])


def is_valid(data: bytes) -> bool:
    return len(data) == 8 and crc8(data[:7]) == data[7]


def _clamp(value: float, low: int, high: int) -> int:
    return max(low, min(high, round(value)))


def encode_command(request: Request, counter: int) -> bytes:
    return seal(bytes([request, 0, 0, 0, 0, 0]), counter)


@dataclass(frozen=True)
class Status:
    state: State
    contactors_closed: bool
    soc_percent: float
    current: float
    pack_voltage: float

    def encode(self, counter: int) -> bytes:
        payload = bytes([self.state | (0x80 if self.contactors_closed else 0)])
        payload += bytes([_clamp(self.soc_percent * 2, 0, 200)])
        payload += _clamp(self.current * 10, -32768, 32767).to_bytes(2, "big", signed=True)
        payload += _clamp(self.pack_voltage * 10, 0, 65535).to_bytes(2, "big")
        return seal(payload, counter)

    @classmethod
    def decode(cls, data: bytes) -> "Status":
        return cls(
            state=State(data[0] & 0x7F),
            contactors_closed=bool(data[0] & 0x80),
            soc_percent=data[1] / 2,
            current=int.from_bytes(data[2:4], "big", signed=True) / 10,
            pack_voltage=int.from_bytes(data[4:6], "big") / 10,
        )


@dataclass(frozen=True)
class Limits:
    max_discharge: int  # A
    max_charge: int  # A
    temperature: int  # °C
    dtc_count: int

    def encode(self, counter: int) -> bytes:
        payload = self.max_discharge.to_bytes(2, "big") + self.max_charge.to_bytes(2, "big")
        payload += bytes([_clamp(self.temperature + 50, 0, 255), min(self.dtc_count, 255)])
        return seal(payload, counter)

    @classmethod
    def decode(cls, data: bytes) -> "Limits":
        return cls(
            max_discharge=int.from_bytes(data[0:2], "big"),
            max_charge=int.from_bytes(data[2:4], "big"),
            temperature=data[4] - 50,
            dtc_count=data[5],
        )
