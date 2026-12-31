# BMS SIL Test Bench

**A software-in-the-loop test bench: a virtual battery controller, the pack around it, and a suite that proves it catches real mistakes.**

No hardware needed. [Guide en français](docs/GUIDE_FR.md)

![Over-temperature scenario](assets/overheat.png)

*The pack heats up, the ECU reduces the allowed current from 50 °C, then opens the contactors at 60 °C.*

## Results

| | |
|---|---|
| Requirements covered by a passing test | 20 / 20 |
| Tests | 66, in about 5 seconds |
| Deliberate defects caught by the suite | 16 / 16 |

A green suite proves little if it would also be green on broken software. `bms_sil.mutation` therefore runs the whole suite against 16 defective ECUs (sign error on the current, CRC not checked, fault not latched...) and fails if one goes unnoticed. The defects were chosen by hand, so 16/16 is not a general measure of quality.

## How it works

```mermaid
flowchart LR
    B["Battery model<br/>12 cells, temperature"] --> S["Sensors<br/>+ injected faults"]
    S --> E["Virtual ECU<br/>software under test"]
    E -->|contactors, limits| B
    V["Vehicle controller<br/>+ injected faults"] <-->|virtual CAN| E
    T["Diagnostic tester"] <-->|UDS over ISO-TP| E
```

Time is simulated in steps of 10 ms, so results do not depend on the speed of the machine.

| Role | File |
|---|---|
| Requirements | `requirements.toml` |
| Battery, sensors | `battery.py`, `sensors.py` |
| Controller: protections, state machine, diagnostics | `ecu.py` |
| CAN frames with CRC-8 and alive counter | `frames.py` |
| ISO-TP transport | `isotp.py` |
| Bench and fault injection | `bench.py` |
| Defective ECUs and their check | `mutants.py`, `mutation.py` |

## Run it

Python 3.11 or later.

```bash
pip install -e ".[dev]"
pytest                      # also writes reports/traceability.html
python -m bms_sil.mutation  # the suite against 16 defective ECUs
python -m bms_sil.demo      # the figure above
```

## A test

```python
@pytest.mark.req("REQ-020")
def test_one_high_cell_is_enough(bench):
    """Only one cell out of twelve is high: the average looks normal."""
    bench.start(Request.CHARGE)
    bench.sensors.force("cell_7", 4.27)
    assert time_to_open(bench) <= 200
    assert bench.ecu.dtcs == {Dtc.CELL_OVER_VOLTAGE}
```

## A bug the bench found

The first version stopped charging when the temperature reading dropped to -40 °C for only 150 ms, as with a loose connector: the ECU took it for a frozen pack. The spike test failed in charge mode but not in drive mode. The low temperature must now be confirmed for 200 ms before charging stops. A single cold sample still forbids *starting* a charge.

## Limits

- The ECU is a Python model, not embedded C, and the pack model is simplified (one temperature, constant resistance).
- Trouble codes, thresholds and requirements are illustrative. They do not come from a carmaker or a standard.
- UDS and ISO-TP are small subsets of ISO 14229 and ISO 15765-2.
- No real-time or electrical behaviour is checked: that is the job of a hardware-in-the-loop bench.

License: [MIT](LICENSE).
