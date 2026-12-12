"""Write tests/fixtures/baseline_0_1_3.json from the unchanged 0.1.3 code.

    git show ea0addfd16afa483d8b1b0dd469bd8768dda5e43:custom_components/gwm_anz/api.py > /tmp/api_0_1_3.py
    python -m tests.make_baseline /tmp/api_0_1_3.py

tests/fixtures/entities_0_1_3.json holds the output of ``describe`` in
test_entities.py, run with the synthetic Tank response against the 0.1.3 code.
"""
import importlib.util
import json
import sys
from unittest.mock import patch

from tests.common import BASELINE_CASES, BASICS, CAPABILITIES, FIXTURES, PLAIN_VIN, VEHICLE, VIN

CLOCK = 1790000100.0


def main(path: str) -> None:
    """Run the old mapping over every baseline case."""
    spec = importlib.util.spec_from_file_location("api_0_1_3", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    with patch("time.time", return_value=CLOCK):
        result = {
            name: module.map_snapshot(VEHICLE, case, BASICS, CAPABILITIES, VIN, PLAIN_VIN)
            for name, case in BASELINE_CASES.items()
        }
    (FIXTURES / "baseline_0_1_3.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
