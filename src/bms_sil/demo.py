"""Over-temperature scenario, drawn to assets/overheat.png: `python -m bms_sil.demo`."""

from pathlib import Path

from .battery import Battery
from .bench import Bench
from .frames import Request


def record():
    """High current with failed cooling, then an external heat source."""
    with Bench(Battery(soc=0.9, temperature=44, cooling=0.0)) as bench:
        bench.start(Request.DRIVE, demand=250)
        bench.run(100_000)
        while bench.ecu.contactors_closed:
            bench.battery.temperature += 0.002
            bench.step()
        bench.run(10_000)
        return bench.trace, bench.read_dtcs()


def main() -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    trace, dtcs = record()
    seconds = [t / 1000 for t in trace.time]
    trip = seconds[max(i for i, closed in enumerate(trace.contactors) if closed)]
    figure, (top, bottom) = plt.subplots(2, 1, figsize=(9, 5.2), sharex=True)
    top.plot(seconds, trace.temperature, color="#c2410c")
    top.axhspan(50, 60, color="#fde68a", alpha=0.5, label="derating zone")
    top.axhline(60, color="#991b1b", linestyle="--", label="trip threshold")
    top.set_ylabel("Pack temperature (°C)")
    top.legend(loc="upper left", frameon=False)
    bottom.plot(seconds, trace.limit, color="#64748b", linestyle="--", label="allowed current")
    bottom.plot(seconds, trace.current, color="#1d4ed8", label="actual current")
    bottom.set_ylabel("Current (A)")
    bottom.set_xlabel("Simulated time (s)")
    bottom.legend(loc="lower left", frameon=False)
    for axis in (top, bottom):
        axis.axvline(trip, color="#111827", linewidth=1)
        axis.spines[["top", "right"]].set_visible(False)
    bottom.annotate("contactors open", (trip, 200), xytext=(-8, 0), textcoords="offset points",
                    ha="right")  # fmt: skip
    figure.tight_layout()
    Path("assets").mkdir(exist_ok=True)
    figure.savefig("assets/overheat.png", dpi=130)
    print(f"contactors opened at {trip:.2f} s, trouble codes: {[hex(d) for d in dtcs]}")


if __name__ == "__main__":
    main()
