import pytest

from bms_sil.ecu import Dtc
from bms_sil.frames import Request, State

BOTH_MODES = pytest.mark.parametrize("mode", [Request.DRIVE, Request.CHARGE])


def time_to_open(bench) -> int:
    return bench.time_until(lambda: not bench.ecu.contactors_closed, 3000)


@pytest.mark.req("REQ-010")
@BOTH_MODES
def test_over_temperature_opens_contactors(bench, mode):
    bench.start(mode)
    bench.battery.temperature = 61
    assert time_to_open(bench) <= 500
    assert Dtc.OVER_TEMPERATURE in bench.ecu.dtcs


@pytest.mark.req("REQ-010")
def test_59_degrees_is_tolerated(bench):
    bench.start(Request.DRIVE)
    bench.sensors.force("temperature", 59.0)
    bench.run(5000)
    assert bench.ecu.contactors_closed


@pytest.mark.req("REQ-011")
@pytest.mark.parametrize(
    ("temperature", "discharge", "charge"),
    [(25, 250, 100), (50, 250, 100), (55, 125, 50), (57.5, 62, 25), (60, 0, 0)],
)
def test_current_limits_derate_with_temperature(bench, temperature, discharge, charge):
    bench.sensors.force("temperature", temperature)
    bench.run(400)
    assert (bench.limits.max_discharge, bench.limits.max_charge) == (discharge, charge)


@pytest.mark.req("REQ-012")
@BOTH_MODES
@pytest.mark.parametrize("failure", ["cut_temperature_wire", "short_temperature_wire"])
def test_broken_temperature_sensor_opens_contactors(bench, mode, failure):
    bench.start(mode)
    getattr(bench.sensors, failure)()
    assert time_to_open(bench) <= 500
    bench.run(500)
    assert bench.ecu.dtcs == {Dtc.TEMPERATURE_SENSOR}


@pytest.mark.req("REQ-013")
@BOTH_MODES
@pytest.mark.parametrize(
    ("signal", "value", "duration"),
    [
        ("temperature", 90.0, 200),
        ("temperature", -40.0, 150),
        ("cell_3", 4.9, 80),
        ("cell_3", 1.0, 200),
        ("current", 600.0, 40),
    ],
)
def test_short_spike_is_ignored(bench, mode, signal, value, duration):
    bench.start(mode)
    bench.sensors.force(signal, value)
    bench.run(duration)
    bench.sensors.repair()
    bench.run(1000)
    assert all(bench.trace.contactors[-(1000 + duration) // 10 :])
    assert bench.ecu.dtcs == set()


@pytest.mark.req("REQ-014")
@pytest.mark.parametrize(("temperature", "allowed"), [(-10, False), (-0.5, False), (1, True)])
def test_charging_is_refused_below_zero(make_bench, temperature, allowed):
    bench = make_bench(temperature=temperature, ambient=temperature)
    bench.run(300)
    bench.vcu.request = Request.CHARGE
    bench.run(500)
    assert bench.ecu.contactors_closed is allowed
    assert (bench.limits.max_charge > 0) is allowed


@pytest.mark.req("REQ-014")
def test_charging_stops_when_the_pack_becomes_cold(bench):
    bench.start(Request.CHARGE, demand=-50)
    bench.battery.temperature = -5
    bench.run(1000)
    assert bench.ecu.state == State.STANDBY


@pytest.mark.req("REQ-020")
def test_one_high_cell_is_enough(bench):
    """Only one cell out of twelve is high: the average looks normal."""
    bench.start(Request.CHARGE)
    bench.sensors.force("cell_7", 4.27)
    assert time_to_open(bench) <= 200
    assert bench.ecu.dtcs == {Dtc.CELL_OVER_VOLTAGE}


@pytest.mark.req("REQ-021")
def test_one_low_cell_is_enough(bench):
    bench.start(Request.DRIVE)
    bench.sensors.force("cell_0", 2.75)
    assert time_to_open(bench) <= 500
    assert bench.ecu.dtcs == {Dtc.CELL_UNDER_VOLTAGE}


@pytest.mark.req("REQ-022")
def test_charge_stops_at_full_voltage(make_bench):
    bench = make_bench(soc=0.985)
    bench.start(Request.CHARGE, demand=-60)
    bench.time_until(lambda: bench.limits.max_charge == 0, 120_000)
    bench.run(60_000)
    assert max(bench.battery.cell_voltages(0)) <= 4.21
    assert bench.ecu.dtcs == set()


@pytest.mark.req("REQ-030")
@pytest.mark.parametrize(("mode", "demand"), [(Request.DRIVE, 320), (Request.CHARGE, -320)])
def test_over_current_opens_contactors(bench, mode, demand):
    bench.start(mode)
    bench.obey_limits = False  # e.g. a short circuit or a faulty charger
    bench.demand = demand
    assert time_to_open(bench) <= 100
    assert Dtc.OVER_CURRENT in bench.ecu.dtcs


@pytest.mark.req("REQ-050")
def test_soc_error_over_a_long_discharge(make_bench):
    bench = make_bench(soc=0.9)
    bench.start(Request.DRIVE, demand=100)
    bench.time_until(lambda: bench.battery.soc <= 0.2, 1_500_000)
    assert abs(bench.ecu.soc - bench.battery.soc) < 0.03
    bench.run(200)
    assert bench.status.soc_percent == pytest.approx(bench.battery.soc * 100, abs=3)
