"""Which pictures a turn's summary names, against picture_names.json, the cases the desktop's
coding jobs must pass too."""

import json
from pathlib import Path
from typing import Any

import pytest

from cloud_computer.coding_pictures import named_in

CASES: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "picture_names.json").read_text()
)["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: f"{case['name']} in {case['summary']}")
def test_a_summary_names_a_picture_by_its_whole_file_name(
    tmp_path: Path, case: dict[str, Any]
) -> None:
    (tmp_path / "atlas-artifacts").mkdir()
    (tmp_path / "atlas-artifacts" / case["name"]).write_bytes(b"\x89PNG")

    named = named_in(tmp_path, case["summary"], [])

    assert named == ([case["name"]] if case["named"] else []), (
        "change coding_pictures.py and desktop/src/main/coding-jobs/progress.ts together, and"
        " tests/picture_names.json with them: both sides pass that file"
    )
