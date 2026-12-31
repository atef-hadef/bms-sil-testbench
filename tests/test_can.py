import pytest
from hypothesis import given
from hypothesis import strategies as st

from bms_sil import frames
from bms_sil.ecu import Dtc
from bms_sil.frames import Limits, Request, State, Status


@pytest.mark.req("REQ-040")
@pytest.mark.parametrize("frame_id", [frames.STATUS_ID, frames.LIMITS_ID])
def test_period_of_cyclic_frames(bench, frame_id):
    bench.run(5000)
    times = [m.time for m in bench.log if m.arbitration_id == frame_id]
    assert len(times) == 50
    assert all(90 <= b - a <= 110 for a, b in zip(times, times[1:], strict=False))


@pytest.mark.req("REQ-041")
@pytest.mark.parametrize("frame_id", [frames.STATUS_ID, frames.LIMITS_ID])
def test_crc_and_counter_including_rollover(bench, frame_id):
    bench.run(30_000)  # 300 frames: the 8-bit counter wraps around once
    data = [m.data for m in bench.log if m.arbitration_id == frame_id]
    assert all(frames.is_valid(d) for d in data)
    assert all((b[6] - a[6]) % 256 == 1 for a, b in zip(data, data[1:], strict=False))


@pytest.mark.req("REQ-042")
def test_silent_vehicle_controller(bench):
    bench.start(Request.DRIVE, demand=50)
    bench.vcu.online = False
    elapsed = bench.time_until(lambda: not bench.ecu.contactors_closed, 3000)
    assert 400 <= elapsed <= 600
    assert bench.ecu.dtcs == {Dtc.COMMAND_LOST}


@pytest.mark.req("REQ-042")
def test_no_automatic_reclose_when_the_command_returns(bench):
    bench.start(Request.DRIVE)
    bench.vcu.online = False
    bench.run(1000)
    bench.vcu.online = True  # still requesting DRIVE
    bench.run(2000)
    assert not bench.ecu.contactors_closed
    bench.vcu.request = Request.OPEN
    bench.run(200)
    bench.vcu.request = Request.DRIVE
    bench.run(200)
    assert bench.ecu.contactors_closed


@pytest.mark.req("REQ-043")
@pytest.mark.parametrize("fault", ["corrupt_crc", "freeze_counter"])
def test_untrusted_commands_count_as_missing(bench, fault):
    bench.start(Request.DRIVE)
    setattr(bench.vcu, fault, True)
    bench.run(700)
    assert not bench.ecu.contactors_closed


@pytest.mark.req("REQ-043")
def test_unknown_request_and_short_frames_are_ignored(bench):
    bench.run(300)
    bench.vcu.online = False
    for counter in range(100, 110):
        bench.send(frames.COMMAND_ID, frames.seal(bytes([7, 0, 0, 0, 0, 0]), counter))
        bench.send(frames.COMMAND_ID, b"\x01")
        bench.send(frames.COMMAND_ID, b"")
        bench.run(20)
    assert bench.ecu.state == State.STANDBY


def test_crc_reference_value():
    assert frames.crc8(b"123456789") == 0x4B  # published check value for SAE J1850


@given(st.binary(min_size=6, max_size=6), st.integers(0, 255), st.integers(0, 63))
def test_any_single_bit_error_is_detected(payload, counter, bit):
    data = bytearray(frames.seal(payload, counter))
    data[bit // 8] ^= 1 << (bit % 8)
    assert not frames.is_valid(bytes(data))


@given(
    st.sampled_from(State),
    st.booleans(),
    st.integers(0, 200),
    st.integers(-32768, 32767),
    st.integers(0, 65535),
)
def test_status_round_trip(state, closed, soc, current, voltage):
    status = Status(state, closed, soc / 2, current / 10, voltage / 10)
    assert Status.decode(status.encode(0)) == status


@given(st.integers(0, 65535), st.integers(0, 65535), st.integers(-50, 205), st.integers(0, 255))
def test_limits_round_trip(discharge, charge, temperature, count):
    limits = Limits(discharge, charge, temperature, count)
    assert Limits.decode(limits.encode(0)) == limits
