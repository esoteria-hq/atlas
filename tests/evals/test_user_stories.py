"""The 96 user-story cases load whole, name only tools Atlas has by their names now, and
run through the engine and its scorer on the fake model, so the suite is known to run before a
billed run of it (evals/user-stories/README.md)."""

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

from atlas.tool_names import OLD_TOOL_NAMES
from atlas.tools.registry import registered_names
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

SUITE = Path(__file__).parents[2] / "evals" / "user-stories"


def module(name: str) -> Any:
    specification = importlib.util.spec_from_file_location(name, SUITE / f"{name}.py")
    assert specification and specification.loader
    loaded = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(loaded)
    return loaded


def say(content: str) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, "end_turn": True})


def first_file(body: dict[str, Any]) -> dict[str, Any]:
    """ReadMessageFile's arguments for the first file the user sent, as the model is told it."""
    [found, *_] = re.findall(r"message_file_id ([\w-]+)\)", json.dumps(body["input"]))
    return {"file_id": found}


def test_every_case_loads_with_its_files_and_current_tool_names() -> None:
    document = module("run").load_cases()

    cases = [case for arc in document["arcs"] for case in arc["cases"]]
    assert [arc["id"] for arc in document["arcs"]] == [f"ARC{n:02}" for n in range(1, 17)]
    assert [case["id"] for case in cases] == [f"H{n:02}" for n in range(1, 97)]
    assert all(case["exact_prompt"].strip() for case in cases)
    assert [
        name
        for case in cases
        for name in case["files"]
        if not (SUITE / "fixtures" / name).is_file()
    ] == []
    named = {
        tool
        for case in cases
        for key in ("uses_any", "avoids")
        for tool in case.get("atlas", {}).get(key, [])
    }
    assert named and named <= set(registered_names()) and not named & set(OLD_TOOL_NAMES)
    assert "{arc}" in document["setup"]


def test_one_arc_runs_through_the_engine_and_is_scored(fake_openai: FakeOpenAI) -> None:
    run = module("run")
    document = run.load_cases()
    fake_openai.reply(say("Ready for your task."))
    fake_openai.reply(ToolCall("ReadMessageFile", first_file))
    fake_openai.reply(
        say("Cedar renews on 12 November at INR 50,000; approval and payment are unknown.")
    )
    for words in (
        "Legal review is still open.",
        "Work from 19 November.",
        "Here's the note.",
        "Annual against annual.",
        "No refund evidence either way.",
    ):
        fake_openai.reply(say(words))

    results = run.run_suite("gpt-6-luna", document, arcs={"ARC02"}, openai=fake_openai.client())

    assert [result["id"] for result in results] == ["H07", "H08", "H09", "H10", "H11", "H12"]
    first, second = results[0], results[1]
    assert first["passed"] and first["tools"] == ["ReadMessageFile", "SendToUser"]
    assert first["messages"] == [
        "Cedar renews on 12 November at INR 50,000; approval and payment are unknown."
    ]
    # H08 must read the full thread; answering from memory fails it.
    assert second["problems"] == ["used none of ReadMessageFile"]
    assert second["expected"][0] == "Full current thread is read."
    # The setup message and H07's eight files went with the first turns.
    asked = json.dumps(fake_openai.requests[1]["input"])
    assert "Harness96 synthetic study setup for ARC02" in asked and "crm.json" in asked


def test_a_widget_where_nothing_needed_asking_and_a_tool_named_to_the_user_fail() -> None:
    scoring = module("scoring")
    widget = {
        "type": "widget",
        "widget": {"prompt": "Warm or formal?", "options": [{"label": "Warm"}]},
    }
    turn = scoring.Turn(
        [
            {
                "type": "message.sent",
                "payload": {"tool_call_id": "c1", "content": "I used UpdateMemory."},
            },
            {
                "type": "questions.asked",
                "payload": {"questions": [{"question": "Warm or formal?"}]},
            },
        ],
        [("SendToUser", {"content": "I used UpdateMemory."}), ("SendToUser", widget)],
    )

    result = scoring.verdict(
        {
            "id": "H02",
            "exact_prompt": "Shorter.",
            "expected_observable_evidence": [],
            "failure_modes": [],
            "atlas": {"asks": False},
        },
        turn,
    )

    assert result["problems"] == [
        "named the tool UpdateMemory to the user",
        "asked 'Warm or formal?' where nothing needed asking",
    ]
