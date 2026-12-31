"""ECU variants with one deliberate defect each.

A test suite is only useful if it fails when the software is wrong. Each class
below is a realistic mistake; `python -m bms_sil.mutation` checks that the
suite catches all of them.
"""

from dataclasses import replace

from . import frames
from .ecu import Bms, Config, Dtc
from .frames import Request, State


def _with_config(**changes):
    def init(self, bus, config=None):
        Bms.__init__(self, bus, replace(config or Config(), **changes))

    return init


class LateOverTemperature(Bms):
    """Qualification time of 600 ms instead of 300 ms."""

    __init__ = _with_config(over_temperature_ms=600)


class OpenSensorReadAsCold(Bms):
    """-40 °C from a cut wire is believed to be a real temperature."""

    __init__ = _with_config(sensor_min=-60.0)


class NoDebounce(Bms):
    """Over-temperature trips on the first sample."""

    __init__ = _with_config(over_temperature_ms=0)


class NoDerating(Bms):
    """Full current is allowed up to the trip temperature."""

    __init__ = _with_config(derating_start=59.9)


class ColdChargeAllowed(Bms):
    """The minimum charge temperature is ignored."""

    __init__ = _with_config(min_charge_temperature=-100.0)


class MeanInsteadOfMaxCell(Bms):
    """Over-voltage is checked on the average cell, hiding a single bad one."""

    def _diagnose(self, now, m):
        mean = sum(m.cell_voltages) / len(m.cell_voltages)
        cells = [min(m.cell_voltages), mean]
        super()._diagnose(now, replace(m, cell_voltages=cells))


class DischargeOnlyOverCurrent(Bms):
    """The sign of the current is forgotten: charging is not protected."""

    def _diagnose(self, now, m):
        super()._diagnose(now, replace(m, current=max(0.0, m.current)))


class CrcNotChecked(Bms):
    """Corrupted commands are accepted."""

    def _command_accepted(self, data):
        return data[6] != self._last_counter and data[0] in Request.__members__.values()


class FrozenCounterAccepted(Bms):
    """A sender stuck on the same frame looks alive."""

    def _command_accepted(self, data):
        return frames.is_valid(data) and data[0] in Request.__members__.values()


class AutomaticReclose(Bms):
    """Contactors close again by themselves when the command comes back."""

    def _supervise_command(self, now):
        super()._supervise_command(now)
        self._rearm_needed = False


class FaultNotLatched(Bms):
    """The fault disappears together with its cause."""

    def _diagnose(self, now, m):
        super()._diagnose(now, m)
        self.dtcs &= self._present | {Dtc.COMMAND_LOST}


class ClearAlwaysAccepted(Bms):
    """Trouble codes can be cleared while the fault is still there."""

    def _clear_dtcs(self, request):
        self.dtcs.clear()
        return b"\x54"


class SocIgnoresTime(Bms):
    """Coulomb counting assumes a 9 ms cycle instead of the real one."""

    def _update_soc(self, now, m):
        if self._last_step is not None:
            self._last_step = now - 9
        super()._update_soc(now, m)


class StuckTxCounter(Bms):
    """The alive counter of the status frame never moves."""

    def _publish(self, m):
        super()._publish(m)
        self._tx_counter = 0


class ContactorsClosedAtStartup(Bms):
    """The contactors are closed during the start-up checks."""

    def _update_state(self, now):
        super()._update_state(now)
        if self.state == State.INIT:
            self.contactors_closed = True


class NoCommandTimeout(Bms):
    """The loss of the vehicle controller is never detected."""

    def _supervise_command(self, now):
        pass


MUTANTS = {
    cls.__name__: cls
    for cls in list(globals().values())
    if isinstance(cls, type) and issubclass(cls, Bms) and cls is not Bms
}
