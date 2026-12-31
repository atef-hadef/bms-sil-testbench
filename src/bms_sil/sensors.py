"""Sensors between the battery and the ECU, with fault injection."""

from dataclasses import dataclass, field

from .battery import Battery

OPEN_CIRCUIT_C = -40.0  # what the converter reads when the thermistor wire is cut
SHORT_CIRCUIT_C = 150.0


@dataclass(frozen=True)
class Measurement:
    cell_voltages: list[float]
    current: float
    temperature: float


@dataclass
class Sensors:
    current_gain: float = 1.005  # 0.5 % gain error, always present
    overrides: dict[str, float] = field(default_factory=dict)

    def cut_temperature_wire(self) -> None:
        self.overrides["temperature"] = OPEN_CIRCUIT_C

    def short_temperature_wire(self) -> None:
        self.overrides["temperature"] = SHORT_CIRCUIT_C

    def force(self, signal: str, value: float) -> None:
        """Force 'temperature', 'current' or 'cell_0'..'cell_11' to a value."""
        self.overrides[signal] = value

    def repair(self) -> None:
        self.overrides.clear()

    def read(self, battery: Battery, current: float) -> Measurement:
        cells = battery.cell_voltages(current)
        cells = [self.overrides.get(f"cell_{i}", v) for i, v in enumerate(cells)]
        return Measurement(
            cell_voltages=cells,
            current=self.overrides.get("current", current * self.current_gain),
            temperature=self.overrides.get("temperature", battery.temperature),
        )
