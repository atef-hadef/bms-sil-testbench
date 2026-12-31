"""Minimal ISO 15765-2 transport: messages longer than one CAN frame.

Limits: normal addressing, block size 0 and no separation time.
"""

PADDING = 0xCC


def _pad(data: bytes) -> bytes:
    return data + bytes([PADDING]) * (8 - len(data))


class IsoTp:
    """One end of a diagnostic link. `send_frame` transmits 8 raw bytes."""

    def __init__(self, send_frame):
        self._send_frame = send_frame
        self._tx = b""
        self._rx = b""
        self._rx_length = 0
        self._rx_sequence = 0

    def send(self, message: bytes) -> None:
        if not 1 <= len(message) <= 4095:
            raise ValueError("ISO-TP messages carry 1 to 4095 bytes")
        if len(message) <= 7:
            self._send_frame(_pad(bytes([len(message)]) + message))
            return
        header = (0x1000 | len(message)).to_bytes(2, "big")
        self._send_frame(header + message[:6])
        self._tx = message[6:]  # sent once the receiver answers with a flow control

    def on_frame(self, data: bytes) -> bytes | None:
        """Handle one received frame; return the message once it is complete."""
        if not data:
            return None
        kind = data[0] >> 4
        if kind == 0:
            length = data[0] & 0x0F
            return data[1 : 1 + length] if 1 <= length < len(data) else None
        if kind == 1 and len(data) == 8:
            self._rx_length = int.from_bytes(data[:2], "big") & 0x0FFF
            self._rx = data[2:]
            self._rx_sequence = 1
            self._send_frame(_pad(b"\x30\x00\x00"))
        elif kind == 2 and self._rx_length:
            if data[0] & 0x0F != self._rx_sequence:
                self._rx_length = 0  # a frame is missing: drop the whole message
                return None
            self._rx += data[1:]
            self._rx_sequence = (self._rx_sequence + 1) & 0x0F
            if len(self._rx) >= self._rx_length:
                message, self._rx_length = self._rx[: self._rx_length], 0
                return message
        elif kind == 3 and self._tx:
            pending, self._tx = self._tx, b""
            for i in range(0, len(pending), 7):
                sequence = (i // 7 + 1) & 0x0F
                self._send_frame(_pad(bytes([0x20 | sequence]) + pending[i : i + 7]))
        return None
