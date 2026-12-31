import os
from collections import defaultdict
from pathlib import Path

import pytest

from bms_sil.battery import Battery
from bms_sil.bench import Bench
from bms_sil.ecu import Bms
from bms_sil.mutants import MUTANTS
from bms_sil.report import load_requirements, render

ROOT = Path(__file__).parent.parent
REQUIREMENTS = load_requirements(ROOT / "requirements.toml")
ECU = MUTANTS.get(os.environ.get("BMS_MUTANT", ""), Bms)

_results: dict[str, dict[str, str]] = defaultdict(dict)


@pytest.fixture
def make_bench():
    """Factory of benches; the ECU is swapped during mutation runs."""
    benches = []

    def make(**battery) -> Bench:
        bench = Bench(Battery(**battery), ecu_class=ECU)
        benches.append(bench)
        return bench

    yield make
    for bench in benches:
        bench.close()


@pytest.fixture
def bench(make_bench):
    return make_bench()


def pytest_collection_modifyitems(items):
    for item in items:
        for marker in item.iter_markers("req"):
            if marker.args[0] not in REQUIREMENTS:
                raise pytest.UsageError(f"{item.nodeid}: unknown requirement {marker.args[0]}")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if report.when == "call" or report.outcome != "passed":
        for marker in item.iter_markers("req"):
            _results[marker.args[0]][item.nodeid] = report.outcome


def pytest_sessionfinish(session):
    if os.environ.get("BMS_MUTANT") or session.config.option.collectonly:
        return
    target = ROOT / "reports" / "traceability.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(render(REQUIREMENTS, _results), encoding="utf-8")
