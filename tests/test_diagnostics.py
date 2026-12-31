import pytest
from hypothesis import given
from hypothesis import strategies as st

from bms_sil.ecu import Dtc
from bms_sil.frames import Request
from bms_sil.isotp import IsoTp

CLEAR = b"\x14\xff\xff\xff"


@pytest.mark.req("REQ-061")
def test_healthy_ecu_reports_no_code(bench):
    bench.run(300)
    assert bench.uds(b"\x19\x02\x08") == b"\x59\x02\x08"


@pytest.mark.req("REQ-061")
def test_several_codes_need_a_segmented_answer(bench):
    """Three codes make a 15-byte answer, sent over three CAN frames."""
    bench.run(300)
    bench.sensors.force("temperature", 80)
    bench.sensors.force("cell_1", 4.5)
    bench.sensors.force("cell_2", 2.0)
    bench.run(500)
    expected = {Dtc.OVER_TEMPERATURE, Dtc.CELL_OVER_VOLTAGE, Dtc.CELL_UNDER_VOLTAGE}
    assert bench.read_dtcs() == expected


@pytest.mark.req("REQ-062")
@pytest.mark.parametrize(
    ("request_", "code"),
    [
        (b"\x31\x01", 0x11),  # service not supported
        (b"\x19\x0a\x08", 0x12),  # sub-function not supported
        (b"\x22\xf1", 0x13),  # wrong length
        (b"\x14\xff", 0x13),
        (b"\x19\x02", 0x13),
        (b"\x22\x12\x34", 0x31),  # unknown identifier
        (b"\x14\x00\x00\x01", 0x31),
    ],
)
def test_negative_responses(bench, request_, code):
    bench.run(200)
    assert bench.uds(request_) == bytes([0x7F, request_[0], code])


def test_identification_and_live_data(bench):
    bench.run(300)
    assert bench.uds(b"\x22\xf1\x95")[3:].startswith(b"BMS-SIL")
    soc = int.from_bytes(bench.uds(b"\x22\x01\x01")[3:], "big") / 10
    assert soc == pytest.approx(60, abs=0.5)
    assert bench.uds(b"\x3e\x00") == b"\x7e\x00"


@pytest.mark.req("REQ-063")
def test_clear_is_refused_while_the_fault_is_present(bench):
    bench.run(300)
    bench.sensors.cut_temperature_wire()
    bench.run(500)
    assert bench.uds(CLEAR) == b"\x7f\x14\x22"
    bench.sensors.repair()
    bench.run(100)
    assert bench.uds(CLEAR) == b"\x54"
    assert bench.read_dtcs() == set()


@pytest.mark.req("REQ-063")
def test_clear_is_refused_while_driving(bench):
    bench.start(Request.DRIVE)
    assert bench.uds(CLEAR) == b"\x7f\x14\x22"
    assert bench.ecu.contactors_closed


def link():
    """Two ISO-TP ends wired together through queues."""
    to_a, to_b = [], []
    return IsoTp(to_b.append), IsoTp(to_a.append), to_a, to_b


@given(st.binary(min_size=1, max_size=400))
def test_isotp_carries_any_message(message):
    sender, receiver, to_sender, to_receiver = link()
    sender.send(message)
    received = None
    while to_sender or to_receiver:
        if to_receiver:
            received = receiver.on_frame(to_receiver.pop(0)) or received
        else:
            sender.on_frame(to_sender.pop(0))
    assert received == message


def test_isotp_drops_a_message_with_a_missing_frame():
    sender, receiver, to_sender, to_receiver = link()
    sender.send(bytes(range(40)))
    receiver.on_frame(to_receiver.pop(0))
    sender.on_frame(to_sender.pop(0))
    del to_receiver[1]
    assert [receiver.on_frame(f) for f in to_receiver] == [None] * len(to_receiver)


@given(st.lists(st.binary(max_size=8), max_size=20))
def test_isotp_survives_garbage(frames_):
    receiver = IsoTp(lambda data: None)
    for frame in frames_:
        receiver.on_frame(frame)
