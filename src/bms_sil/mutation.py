"""Run the test suite against every defective ECU: `python -m bms_sil.mutation`."""

import os
import subprocess
import sys

from .mutants import MUTANTS


def suite_fails(mutant: str) -> bool:
    env = os.environ | {"BMS_MUTANT": mutant}
    command = [sys.executable, "-m", "pytest", "-x", "-q", "--no-header", "-p", "no:cacheprovider"]
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    if result.returncode not in (0, 1):  # anything else is a broken run, not a verdict
        raise RuntimeError(result.stdout + result.stderr)
    return result.returncode == 1


def main() -> int:
    survivors = []
    for name, cls in MUTANTS.items():
        caught = suite_fails(name)
        print(f"{'caught  ' if caught else 'SURVIVED'}  {name:<26} {cls.__doc__.splitlines()[0]}")
        if not caught:
            survivors.append(name)
    print(f"\n{len(MUTANTS) - len(survivors)}/{len(MUTANTS)} defects caught")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
