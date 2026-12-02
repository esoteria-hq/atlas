"""The shipped cash helper computes dated scenarios without fabricated confidence bands."""

import json
import subprocess
import sys
from pathlib import Path


def test_negative_cash_scenarios_have_ordered_bounds_and_preserve_timing() -> None:
    helper = Path(__file__).parents[1] / "skills/cash-forecast/scripts/forecast.py"
    request = {
        "currency": "USD",
        "as_of": "2026-10-13",
        "through": "2026-10-16",
        "opening_balance": "100.00",
        "scenarios": {
            "base": [
                {"date": "2026-10-14", "amount": "-150.00"},
                {"date": "2026-10-16", "amount": "20.00"},
            ],
            "delayed": [{"date": "2026-10-14", "amount": "-150.00"}],
        },
    }
    run = subprocess.run(
        [sys.executable, str(helper)],
        input=json.dumps(request),
        text=True,
        capture_output=True,
        check=True,
    )
    result = json.loads(run.stdout)
    assert result["ending_range"] == {"minimum": "-50.00", "maximum": "-30.00"}
    assert result["scenarios"]["base"]["minimum_balance"] == "-50.00"
    assert result["scenarios"]["base"]["minimum_date"] == "2026-10-14"
    assert result["scenarios"]["base"]["balances"][0] == {"date": "2026-10-13", "balance": "100.00"}
