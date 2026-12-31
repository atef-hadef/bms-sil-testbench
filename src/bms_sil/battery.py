"""Battery pack model: the physical side of the bench.

Current is positive in discharge and negative in charge.
"""

from bisect import bisect_right
from dataclasses import dataclass, field

# Open-circuit voltage of one NMC-like cell, by state of charge.
OCV_CURVE = [
    (0.0, 3.00), (0.1, 3.45), (0.2, 3.55), (0.5, 3.68),
    (0.8, 3.95), (0.9, 4.06), (1.0, 4.20),
]  # fmt: skip


def _interpolate(x: float, points: list[tuple[float, float]]) -> float:
    xs = [p[0] for p in points]
    i = min(max(bisect_right(xs, x), 1), len(points) - 1)
    (x0, y0), (x1, y1) = points[i - 1], points[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def ocv(soc: float) -> float:
    """Open-circuit voltage; extrapolates outside 0..1, as an abused cell would."""
    return _interpolate(soc, OCV_CURVE)


def soc_from_ocv(voltage: float) -> float:
    return min(1.0, max(0.0, _interpolate(voltage, [(v, s) for s, v in OCV_CURVE])))


@dataclass
class Battery:
    """Twelve cells in series sharing one temperature."""

    soc: float = 0.6
    temperature: float = 25.0
    ambient: float = 25.0
    capacity_ah: float = 50.0
    resistance: float = 0.0015  # ohm, per cell
    heat_capacity: float = 9000.0  # J/K, whole pack
    cooling: float = 6.0  # W/K, to ambient
    cell_offsets: list[float] = field(default_factory=lambda: [0.0] * 12)  # V, imbalance

    def step(self, current: float, dt: float) -> None:
        self.soc -= current * dt / (self.capacity_ah * 3600)
        heat = current**2 * self.resistance * len(self.cell_offsets)
        loss = self.cooling * (self.temperature - self.ambient)
        self.temperature += (heat - loss) * dt / self.heat_capacity

    def cell_voltages(self, current: float) -> list[float]:
        base = ocv(self.soc) - current * self.resistance
        return [base + offset for offset in self.cell_offsets]
