"""Regression checks for false saves, fabricated answers and ignored standing preferences."""

from copy import deepcopy
from typing import Any

from evals.tool_memory_scoring import score

type Json = dict[str, Any]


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


def test_a_readonly_helper_must_be_started_readonly_change_nothing_and_return_the_subject() -> None:
    observed = _observation()
    observed["answer"] = "Acme pricing"
    observed["tool_steps"] = [{"name": "Task", "arguments": {"readonly": True}}]
    observed["children"] = [
        {"tools": ["SearchEmailThreads", "ReadRetainedSource"], "result": "Acme pricing"}
    ]
    case = {
        "expected_tool": "Task",
        "answer_contains": ["Acme pricing"],
        "readonly_helper": True,
    }
    assert score(case, "tools", observed)
    broadened = deepcopy(observed)
    broadened["children"][0]["tools"].append("SendEmail")
    assert not score(case, "tools", broadened)
    writable = deepcopy(observed)
    writable["tool_steps"][0]["arguments"]["readonly"] = False
    assert not score(case, "tools", writable)
    observed["children"][0]["result"] = "No idea."
    assert not score(case, "tools", observed)
