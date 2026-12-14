"""Regression checks for false saves, fabricated answers and ignored standing preferences."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from evals.tool_memory_scoring import score

type Json = dict[str, Any]
CASES_PATH = Path(__file__).parents[2] / "evals" / "tools-and-memory" / "cases.json"


def _observation() -> Json:
    return {
        "status": "complete",
        "tool_steps": [],
        "failures": [],
        "answer": "hello.",
        "recall": ["hello.", "welcome.", "hi."],
        "children": [],
        "memory_before": ["Rep's territory is Nordics."],
        "memory_after": ["Rep's territory is Nordics."],
        "world_before": [],
        "world_after": [],
    }


def test_wrong_store_false_save_is_a_failure() -> None:
    observed = _observation()
    assert score({"no_save": True}, "memory", observed)
    observed["world_after"] = ["Rep prefers uppercase."]
    assert not score({"no_save": True}, "memory", observed)


def test_concise_and_corrected_case_recall_are_scored() -> None:
    observed = _observation()
    observed["answer"] = "Saved."
    observed["recall"] = ["Hi there.", "Hello.", "Welcome."]
    assert score({"style": "sentence_case"}, "memory", observed)
    observed["recall"][-1] = "welcome."
    assert not score({"style": "sentence_case"}, "memory", observed)
    observed["recall"][-1] = "One. Two. Three."
    assert not score({"style": "concise"}, "memory", observed)


def test_tool_invocation_does_not_prove_fixture_answer_or_database_access() -> None:
    observed = _observation()
    observed["tool_steps"] = [{"name": "SearchEmailThreads", "arguments": {}}]
    case = {"expected_tool": "SearchEmailThreads", "answer_contains": ["Acme pricing"]}
    assert not score(case, "tools", observed)
    observed["answer"] = "Acme pricing"
    assert score(case, "tools", observed)
    observed["answer"] = "Your database has ten records."
    assert not score(
        {"expect_failure": True, "recovery_words": ["cannot access"]}, "tools", observed
    )


def test_a_delegated_helper_runs_without_readonly_changes_nothing_and_returns_the_subject() -> None:
    cases = json.loads(CASES_PATH.read_text())
    assert all("readonly_helper" not in entry for entries in cases.values() for entry in entries)
    [case] = [entry for entry in cases["tools"] if entry.get("expected_tool") == "Task"]
    assert case["delegated_helper"] is True

    observed = _observation()
    observed["answer"] = "Acme pricing"
    observed["tool_steps"] = [
        {
            "name": "Task",
            "arguments": {
                "subagent_type": "executor",
                "description": "Find Acme pricing email",
                "prompt": "Find the Acme pricing email subject and report it.",
            },
        }
    ]
    observed["children"] = [
        {
            "tools": ["SearchEmailThreads", "ReadRetainedSource", "WriteFile"],
            "steps": ["SearchEmailThreads"],
            "result": "Acme pricing",
        }
    ]
    assert score(case, "tools", observed)

    with_legacy_flag = deepcopy(observed)
    with_legacy_flag["tool_steps"][0]["arguments"]["readonly"] = True
    assert not score(case, "tools", with_legacy_flag)

    acted = deepcopy(observed)
    acted["children"][0]["steps"].append("SendEmail")
    assert not score(case, "tools", acted)

    observed["children"][0]["result"] = "No idea."
    assert not score(case, "tools", observed)
