"""The user's chat reads, removes and corrects what Atlas learned with UpdateLessons, offered
where UpdateStandingChecks is offered to the user's own runs and never to work Atlas started
itself, a routine's run or a Subagent."""

import json
from datetime import UTC, date, datetime

from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.tools.registry import assemble_tools, capability_names, subagent_manifest
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

CI = "The user leaves CI failure mail from GitHub alone."
ACME = "The user answers Acme's procurement mail the same day."
SEEN = Evidence(date(2026, 11, 3), date(2026, 11, 19), 5, 0, 2, ("ec_1",))


def written() -> None:
    lessons.edit(
        [Add("Bring less", CI, SEEN, "left alone"), Add("Keep bringing", ACME, SEEN, "acted")],
        by="review",
        now=datetime(2026, 11, 19, tzinfo=UTC),
        forgotten=lambda _: False,
    )


def call(arguments: dict[str, object], call_id: str) -> ToolCall:
    return ToolCall(
        "CallDynamicTool",
        {"namespace": "atlas", "toolName": "UpdateLessons", "arguments": arguments},
        call_id=call_id,
    )


def test_the_chat_and_compose_are_offered_it_and_atlass_own_work_isnt() -> None:
    for toolset in ("chat", "compose"):
        tools, catalog = assemble_tools(toolset)
        assert "UpdateLessons" in capability_names(tools, catalog), toolset
    for toolset in ("wake_up", "round", "proactive", "routine", "brief", "first_discovery"):
        tools, catalog = assemble_tools(toolset)
        assert "UpdateLessons" not in capability_names(tools, catalog), toolset
    for subagent_type in ("executor", "knowledgeWork", "computerUse", "userComputerUse"):
        assert "UpdateLessons" not in subagent_manifest(subagent_type).gives


def test_asked_what_it_learned_the_chat_reads_the_lessons_in_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written()
    fake_openai.reply(call({"action": "read"}, "read"))
    fake_openai.reply("You leave CI failure mail alone; you answer Acme fast.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "What have you learned about what to bring me?")

    output = next(
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    )
    read = json.loads(json.loads(output)["result"]) if "result" in output else json.loads(output)
    assert f"{CI} (5 seen, 0 acted on, 2 dismissed, since Nov 3)" in read["lessons"]
    assert "ec_1" not in output


def test_the_user_says_a_lesson_is_wrong_and_the_chat_removes_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written()
    fake_openai.reply(call({"action": "remove", "line": "CI failure mail", "why": "wrong"}, "rm"))
    fake_openai.reply(
        call(
            {
                "action": "correct",
                "line": ACME,
                "words": "The user answers Acme's procurement mail within the hour.",
            },
            "fix",
        )
    )
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "I do care about CI mail, and I answer Acme within the hour")

    assert [line.words for line in lessons.read().lines] == [
        "The user answers Acme's procurement mail within the hour."
    ]
    assert [(c.op, c.by, c.was.words if c.was else None) for c in lessons.removed_by_user()] == [
        ("remove", "chat", CI),
        ("update", "chat", ACME),
    ], "a corrected line's words before are the user's to keep out too"


def test_update_lessons_treats_null_optional_fields_as_empty_not_literal_none(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written()
    fake_openai.reply(
        ToolCall(
            "UpdateLessons",
            {"action": "correct", "line": ACME, "words": None, "why": None},
            call_id="null-correct",
        )
    )
    fake_openai.reply(
        ToolCall(
            "UpdateLessons",
            {"action": "remove", "line": CI, "why": None},
            call_id="null-remove",
        )
    )
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Update what you learned")

    outputs = {
        item["call_id"]: json.loads(item["output"])
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("type") == "function_call_output"
    }
    assert "error" in outputs["null-correct"]
    assert [line.words for line in lessons.read().lines] == [ACME]
    [removed] = lessons.removed_by_user()
    assert removed.why == ""
