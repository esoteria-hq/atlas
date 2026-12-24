import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from atlas.api import ambient_decision
from atlas.store import db
from evals.noise.gate import build_observation, load, world_items


def test_the_gates_own_cases_load() -> None:
    corpus = load()

    ids = [case["id"] for case in corpus["cases"]]
    assert corpus["cases"] and corpus["items"]
    assert len(ids) == len(set(ids)), "every gate case id must be unique"
    kinds = {case["kind"] for case in corpus["cases"]}
    assert {"mail", "slack", "calendar", "drive", "linear", "github", "custom_mcp"} <= kinds


def test_every_gate_case_builds_valid_ambient_decision_state(isolated_home: Path) -> None:
    corpus = load()
    items = corpus["items"]
    with closing(db.connect()) as database:
        reads = cast(Any, SimpleNamespace(database=database, clock=lambda: datetime.now(UTC)))
        for case in corpus["cases"]:
            observation = build_observation(case, 1_791_558_000.0)
            open_now = world_items(case, items)
            assert observation.source in ambient_decision.DECIDED, case["id"]
            state = ambient_decision.state(reads, observation, open_now)
            assert state, case["id"]


def test_a_case_naming_an_open_item_the_file_lacks_is_refused(tmp_path: Path) -> None:
    case = {"id": "x", "kind": "slack", "expect": "wake", "why": "y", "preview": "z"}
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"items": {}, "cases": [{**case, "items": ["gone"]}]}))

    with pytest.raises(ValueError, match="no open item"):
        load(cases)


def test_duplicate_case_ids_are_refused(tmp_path: Path) -> None:
    case = {"id": "dup", "kind": "slack", "expect": "wake", "why": "y", "preview": "z"}
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"items": {}, "cases": [case, case]}))

    with pytest.raises(ValueError, match="duplicate"):
        load(cases)
