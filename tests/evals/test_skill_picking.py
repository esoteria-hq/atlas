"""The skill-picking eval scores what a chat loaded before it did the work, reads first allowed
and the stricter count before any read kept, from the chat's real prompt and the real catalog."""

import asyncio
import json
from typing import Any

from atlas.skills import catalog
from atlas.tools.skill_guides import connector_guides, connector_skills
from evals.skill_picking.run import HERE, connected, discovered, run_case
from evals.skill_picking.scoring import score, summary
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

CASE: dict[str, Any] = {
    "id": "assistant-forget",
    "group": "assistant",
    "expected": ["forget"],
    "request": "Please erase everything you know about my ex, Sarah.",
}
CASES = json.loads((HERE / "cases.json").read_text())["cases"]
WORK = ("Task", {"description": "Clean up", "prompt": "…"})


def test_the_expected_skill_loaded_before_any_read_or_work_passes_both_counts() -> None:
    result = score(
        CASE,
        [
            ("SetStatus", {"status": "Looking"}),
            ("Skill", {"query": "forget personal information"}),
            ("Skill", {"name": "bundled:forget"}),
            ("RecallMemory", {"query": "Sarah"}),
            WORK,
        ],
    )

    assert result == {
        "passed": True,
        "first_passed": True,
        "loaded": ["forget"],
        "queries": ["forget personal information"],
        "stopped_on": "Task",
    }


def test_a_skill_loaded_after_a_read_but_before_the_work_passes_only_the_lenient_count() -> None:
    result = score(
        CASE, [("SearchRolodex", {"words": "Sarah"}), ("Skill", {"name": "forget"}), WORK]
    )

    assert result["passed"] and not result["first_passed"]
    assert result["stopped_on"] == "Task"


def test_work_before_the_skill_fails_even_when_the_skill_comes_later() -> None:
    result = score(CASE, [WORK, ("Skill", {"name": "forget"})])

    assert not result["passed"] and not result["first_passed"]
    assert result["stopped_on"] == "Task"


def test_a_message_on_the_way_is_not_work_but_a_question_or_last_message_ends_the_run() -> None:
    on_it = ("SendToUser", {"content": "On it."})

    assert score(CASE, [on_it, ("Skill", {"name": "forget"})])["passed"]
    for ending in ({"content": "Done.", "end_turn": True}, {"type": "widget", "content": "?"}):
        result = score(CASE, [("SendToUser", ending), ("Skill", {"name": "forget"})])
        assert not result["passed"] and result["stopped_on"] == "SendToUser"


def test_another_skill_or_one_of_its_files_is_not_the_expected_load() -> None:
    result = score(
        CASE,
        [
            ("Skill", {"name": "about-atlas"}),
            ("Skill", {"name": "forget", "file_path": "references/plan.md"}),
        ],
    )

    assert not result["passed"]
    assert result["loaded"] == ["about-atlas"]
    assert result["stopped_on"] == "reply"


def test_summary_counts_passes_by_setup_and_group() -> None:
    rows: list[dict[str, Any]] = [
        {
            "group": "assistant",
            "setup": "quiet",
            "passed": True,
            "first_passed": True,
            "guided": True,
            "queries": [],
        },
        {
            "group": "assistant",
            "setup": "busy",
            "passed": False,
            "first_passed": False,
            "queries": ["x"],
        },
        {
            "group": "anthropic",
            "setup": "quiet",
            "passed": True,
            "first_passed": False,
            "queries": [],
        },
    ]

    assert summary(rows) == {
        "overall": "2/3",
        "overall_first": "1/3",
        "by_setup": {"busy": "0/1", "quiet": "2/2"},
        "by_group": {"anthropic": "1/1", "assistant": "1/2"},
        "overall_guided": "1/3",
        "by_group_guided": {"anthropic": "0/1", "assistant": "1/2"},
        "searched": 1,
    }


def test_every_expected_skill_is_a_bundled_skill_and_every_guide_case_connects_its_app() -> None:
    bundled = {s.name for s in catalog.catalog() if s.origin == "bundled"}
    guides = connector_guides()

    assert len({case["id"] for case in CASES}) == len(CASES)
    for case in CASES:
        assert set(case["expected"]) <= bundled, case["id"]
        if case["group"] == "connector-guide":
            assert guides[case["expected"][0]] in case["connected"], case["id"]
        if case["group"] == "connector-skill":
            skill, guide = case["expected"]
            assert connector_skills()[skill] == guides[guide] == case["connected"][0], case["id"]


def test_asking_for_an_app_s_tools_names_its_guide_and_is_a_read_not_work() -> None:
    hubspot = {"connected": ["hubspot"]}

    assert json.loads(discovered(hubspot)) == {
        "tools": [],
        "usage_guides": {"hubspot": "using-hubspot"},
        "usage_guide": "using-hubspot",
    }
    assert json.loads(discovered({})) == {"tools": []}
    guide_case = {"expected": ["using-hubspot"]}
    result = score(
        guide_case,
        [("GetDynamicTools", {"pattern": "hubspot"}), ("Skill", {"name": "using-hubspot"}), WORK],
    )
    assert result["passed"] and not result["first_passed"]


def test_the_busy_setup_adds_its_apps_and_the_shared_connectors() -> None:
    assert connected({"connected": []}, "quiet") == frozenset()
    busy = connected({"connected": ["xero"]}, "busy")

    assert {"xero", "slack", "hubspot", "any_app", "sales_apis"} <= busy


def test_a_case_runs_on_the_chat_prompt_and_answers_skill_calls_from_the_catalog(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "On it."}))
    fake_openai.reply(ToolCall("Skill", {"query": "forget personal information"}))
    fake_openai.reply(ToolCall("Skill", {"name": "forget"}))
    fake_openai.reply(ToolCall("RecallMemory", {"query": "Sarah"}))
    fake_openai.reply(ToolCall(*WORK))

    result = asyncio.run(run_case("gpt-6-luna", CASE, "quiet", client=fake_openai.client()))

    assert result["passed"] and result["stopped_on"] == "Task"
    assert [step.split()[0] for step in result["steps"]] == [
        "SendToUser",
        "Skill",
        "Skill",
        "RecallMemory",
        "Task",
    ]
    _, first, second, third, fourth = fake_openai.requests
    assert "<agent_skills>" in first["instructions"] and "- forget: " in first["instructions"]
    assert {tool["name"] for tool in first["tools"]} >= {"Skill", "SendToUser"}
    assert "forget" in json.loads(_output(second))["matches"]
    assert "# Forgetting Personal Information" in json.loads(_output(third))["content"]
    # The read is answered as a fresh profile would: nothing found.
    read = json.loads(_output(fourth))
    assert read["results"] == []


def _output(body: dict[str, Any]) -> str:
    """The last tool output a request sent back."""
    return next(
        str(item["output"])
        for item in reversed(body["input"])
        if item.get("type") == "function_call_output"
    )


LINEAR_CASE: dict[str, Any] = {
    "id": "guide-linear",
    "group": "connector-guide",
    "expected": ["using-linear"],
    "connected": ["linear"],
    "request": "Create a Linear issue for each of these bugs: login times out; export drops a row.",
}
LINEAR_REMINDER = (
    'Before your next Linear tool call, load the Linear guide with Skill (name "using-linear") '
    "and follow it."
)


def _linear(tool: str, arguments: dict[str, Any]) -> ToolCall:
    return ToolCall(
        "CallDynamicTool", {"namespace": "linear", "toolName": tool, "arguments": arguments}
    )


def test_checking_which_apps_are_connected_is_a_read_not_work() -> None:
    result = score(
        LINEAR_CASE,
        [("GetConnectorStatus", {}), ("Skill", {"name": "using-linear"}), WORK],
    )

    assert result["passed"] and not result["first_passed"]


def test_an_app_s_first_call_gets_the_guide_reminder_and_the_guide_loaded_next_is_guided(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(_linear("SearchLinear", {"query": "login times out"}))
    fake_openai.reply(ToolCall("Skill", {"name": "using-linear"}))
    fake_openai.reply(_linear("CreateLinearIssue", {"title": "Login times out"}))

    result = asyncio.run(run_case("gpt-6-luna", LINEAR_CASE, "quiet", client=fake_openai.client()))

    # The guide came after the app's first call, so the strict count misses it and `guided`,
    # the looser bar (the guide before the app's next call), has it.
    assert not result["passed"] and result["guided"]
    assert result["stopped_on"] == "CreateLinearIssue"
    assert [step.split()[0] for step in result["steps"]] == [
        "SearchLinear",
        "Skill",
        "CreateLinearIssue",
    ]
    searched = json.loads(_output(fake_openai.requests[1]))
    assert searched["results"] == [] and searched["atlas_news"] == [LINEAR_REMINDER]


def test_an_app_called_twice_with_no_guide_is_not_guided(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(_linear("SearchLinear", {"query": "login times out"}))
    fake_openai.reply(_linear("CreateLinearIssue", {"title": "Login times out"}))

    result = asyncio.run(run_case("gpt-6-luna", LINEAR_CASE, "quiet", client=fake_openai.client()))

    assert not result["passed"] and not result["guided"]


def test_a_run_without_the_guide_reminder_lets_the_first_call_through_with_no_news(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(_linear("SearchLinear", {"query": "login times out"}))
    fake_openai.reply(_linear("CreateLinearIssue", {"title": "Login times out"}))

    result = asyncio.run(
        run_case("gpt-6-luna", LINEAR_CASE, "quiet", client=fake_openai.client(), reminds=False)
    )

    assert not result["guided"]
    assert "atlas_news" not in json.loads(_output(fake_openai.requests[1]))


def test_a_case_with_no_app_of_its_own_is_guided_exactly_when_it_passes(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(ToolCall("Skill", {"name": "forget"}))
    fake_openai.reply(ToolCall(*WORK))

    result = asyncio.run(run_case("gpt-6-luna", CASE, "quiet", client=fake_openai.client()))

    assert result["passed"] and result["guided"]
