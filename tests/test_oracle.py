# SPDX-License-Identifier: Apache-2.0
import json
import sys
from pathlib import Path

import pytest

from waymark_sim.gen.recipes import available_recipes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from run_oracle_eval import evaluate

BASELINE = Path(__file__).resolve().parents[1] / "docs/results/oracle-report.json"
MIN_SUCCESS_RATE = 0.95
SPL_ABSOLUTE_TOLERANCE = 0.001


@pytest.mark.slow
@pytest.mark.parametrize("recipe", available_recipes())
def test_oracle_matches_published_results(recipe, tmp_path):
    baseline = json.loads(BASELINE.read_text())
    expected = baseline["recipes"][recipe]
    actual = evaluate([recipe], len(baseline["seeds"]), tmp_path)["recipes"][recipe]
    assert actual["success_rate"] >= MIN_SUCCESS_RATE
    assert actual["failed_seeds"] == expected["failed_seeds"]
    assert actual["total_collisions"] == expected["total_collisions"]
    assert actual["mean_spl"] == pytest.approx(expected["mean_spl"], abs=SPL_ABSOLUTE_TOLERANCE)
