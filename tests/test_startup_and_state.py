import pytest

from bms_sil.ecu import Dtc
from bms_sil.frames import Request, State


@pytest.mark.req("REQ-001")
def test_reaches_standby_with_contactors_open(bench):
    closed_seen = []

    def in_standby():
        closed_seen.append(bench.ecu.contactors_closed)
        return bench.ecu.state == State.STANDBY

    assert bench.time_until(in_standby, 1000) <= 200
    assert not any(closed_seen)


@pytest.mark.req("REQ-002")
@pytest.mark.parametrize(
    ("request_", "state"), [(Request.DRIVE, State.DRIVE), (Request.CHARGE, State.CHARGE)]
)
def test_request_closes_contactors(bench, request_, state):
    bench.run(300)
    bench.vcu.request = request_
    assert bench.time_until(lambda: bench.ecu.contactors_closed, 1000) <= 200
    assert bench.ecu.state == state


@pytest.mark.req("REQ-002")
def test_open_request_opens_contactors(bench):
    bench.start(Request.DRIVE)
    bench.vcu.request = Request.OPEN
    assert bench.time_until(lambda: not bench.ecu.contactors_closed, 1000) <= 200


@pytest.mark.req("REQ-060")
def test_fault_stays_latched_until_cleared(bench):
    bench.start(Request.DRIVE)
    bench.sensors.cut_temperature_wire()
    bench.run(1000)
    bench.sensors.repair()
    bench.run(5000)
    assert bench.ecu.state == State.FAULT
    assert bench.read_dtcs() == {Dtc.TEMPERATURE_SENSOR}


@pytest.mark.req("REQ-060")
def test_clearing_does_not_close_contactors_by_itself(bench):
    """The DRIVE request is still active when the technician clears the fault."""
    bench.start(Request.DRIVE)
    bench.sensors.cut_temperature_wire()
    bench.run(1000)
    bench.sensors.repair()
    bench.run(100)
    assert bench.uds(b"\x14\xff\xff\xff") == b"\x54"
    bench.run(1000)
    assert bench.ecu.state == State.STANDBY
    bench.vcu.request = Request.OPEN
    bench.run(200)
    bench.vcu.request = Request.DRIVE
    bench.run(200)
    assert bench.ecu.contactors_closed
