import json
from pathlib import Path

import pytest

from evals.noise.gate import load


def test_the_gates_own_cases_load() -> None:
    corpus = load()

    assert corpus["cases"] and corpus["items"]


def test_a_case_naming_an_open_item_the_file_lacks_is_refused(tmp_path: Path) -> None:
    case = {"id": "x", "kind": "slack", "expect": "wake", "why": "y", "preview": "z"}
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"items": {}, "cases": [{**case, "items": ["gone"]}]}))

    with pytest.raises(ValueError, match="no open item"):
        load(cases)
