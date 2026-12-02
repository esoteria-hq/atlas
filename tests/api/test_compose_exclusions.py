"""Compose refuses drafts to people Left out on their Rolodex page, including through its lookup
of the pages."""

import json
from contextlib import closing

import pytest

from atlas.store.db import connect
from atlas.store.sessions import active_messages
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.left_out_pages import left_out, person


def test_compose_never_streams_a_draft_to_someone_who_asked_to_be_left_out(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    person("Priya Shah", "priya@acme.com")
    left_out("priya@acme.com", by="them", why="Please stop emailing me")
    fake_openai.reply(ToolCall("SearchRolodex", {"words": "priya@acme.com"}, call_id="lookup"))
    fake_openai.reply("Thursday works for me.")
    rpc.call(
        "compose.submit",
        {
            "instruction": "reply saying Thursday works",
            "screen": {
                "app": "Google Chrome",
                "title": "Email from priya@acme.com",
                "url": "https://mail.google.com/",
            },
        },
    )
    events = rpc.events_until_complete()
    assert "left out" in events[-1]["payload"]["text"]
    assert all("Thursday works" not in str(event) for event in events)


def test_compose_information_about_an_excluded_person_is_still_available(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    person("Priya Shah", "priya@acme.com")
    left_out("priya@acme.com", by="user")
    fake_openai.reply("Priya is Acme's COO.")
    rpc.call("compose.submit", {"instruction": "Who is Priya Shah?", "screen": {}})
    assert rpc.events_until_complete()[-1]["payload"]["text"] == "Priya is Acme's COO."


def test_compose_checks_lookup_recipients_and_stores_only_the_refusal(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    person("Priya Shah", "priya@acme.com")
    left_out("priya@acme.com", by="user")
    fake_openai.reply(ToolCall("SearchRolodex", {"words": "Priya"}, call_id="lookup"))
    fake_openai.reply("Thursday works for me.")
    accepted = rpc.call("compose.submit", {"instruction": "Reply to the sender", "screen": {}})
    events = rpc.events_until_complete()
    assert "left out" in events[-1]["payload"]["text"]
    assert all("Thursday works" not in str(event) for event in events)
    with closing(connect()) as database:
        history = active_messages(database, accepted["session_id"])
        assert "left out" in history[-1].content
        assert all("Thursday works" not in m.content for m in history)
    lookup = next(
        i["output"]
        for i in conversation(fake_openai.requests[-1])
        if i.get("call_id") == "lookup" and i["type"] == "function_call_output"
    )
    assert json.loads(lookup)["pages"][0]["left_out"]["by"] == "user"
    fake_openai.reply("Hi Ana, Tuesday works.")
    rpc.call("compose.submit", {"instruction": "Write to ana@kite.io", "screen": {}})
    assert rpc.events_until_complete()[-1]["payload"]["text"] == "Hi Ana, Tuesday works."


def test_a_question_asking_for_a_reply_is_still_a_draft(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    person("Priya Shah", "priya@acme.com")
    left_out("priya@acme.com", by="them")
    fake_openai.reply("Thursday works for me.")
    rpc.call("compose.submit", {"instruction": "What should I reply to Priya Shah?", "screen": {}})
    assert "left out" in rpc.events_until_complete()[-1]["payload"]["text"]


def test_compose_revision_rechecks_the_previous_recipient(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    person("Priya Shah", "priya@acme.com")
    fake_openai.reply("Thursday works for me.")
    rpc.call("compose.submit", {"instruction": "Reply to Priya Shah", "screen": {}})
    rpc.events_until_complete()
    left_out("priya@acme.com", by="them")
    fake_openai.reply("Thursday works for me, thanks!")
    rpc.call("compose.submit", {"instruction": "Make it warmer", "screen": {}})
    assert "left out" in rpc.events_until_complete()[-1]["payload"]["text"]
    fake_openai.reply("Thursday works!")
    rpc.call("compose.submit", {"instruction": "Shorter", "screen": {}})
    assert "left out" in rpc.events_until_complete()[-1]["payload"]["text"]


def test_a_draft_to_another_person_can_discuss_someone_left_out(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    person("Priya Shah", "priya@acme.com")
    person("Ana Lopez", "ana@kite.io")
    left_out("priya@acme.com", by="them")
    fake_openai.reply("Hi Ana, Priya Shah asked us to stop writing to her.")
    rpc.call("compose.submit", {"instruction": "Write to Ana Lopez about Priya Shah", "screen": {}})
    assert rpc.events_until_complete()[-1]["payload"]["text"].startswith("Hi Ana,")


def test_interrupting_compose_keeps_an_excluded_partial_draft_out_of_history(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    person("Priya Shah", "priya@acme.com")
    left_out("priya@acme.com", by="them")
    hold = Hold()
    fake_openai.reply("Hi Priya, ", hold, "Thursday works.")
    accepted = rpc.call("compose.submit", {"instruction": "Reply to Priya Shah", "screen": {}})
    hold.wait_reached()
    rpc.call("session.interrupt", {"session_id": accepted["session_id"]})
    events = rpc.events_until_complete()
    assert events[-1]["payload"]["status"] == "interrupted"
    assert "left out" in events[-1]["payload"]["text"]
    assert all("Hi Priya" not in str(event) for event in events)
    with closing(connect()) as database:
        assert all(
            "Hi Priya" not in m.content for m in active_messages(database, accepted["session_id"])
        )


@pytest.mark.parametrize("look_up", [False, True])
def test_compose_recovery_preserves_draft_exclusions(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    look_up: bool,
) -> None:
    person("Priya Shah", "priya@acme.com")
    if look_up:
        fake_openai.reply(
            ToolCall("ReadRolodexFile", {"path": "people/priya-shah.md"}, call_id="find-1")
        )
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {"questions": [{"question": "How short?", "options": ["One line", "Two lines"]}]},
            call_id="ask-1",
        )
    )
    accepted = rpc.call(
        "compose.submit",
        {
            "instruction": "Reply to this person" if look_up else "Reply to Priya Shah",
            "screen": {},
        },
    )
    rpc.events_until_complete()
    task = rpc.call("task.list", {"session_id": accepted["session_id"]})["tasks"][0]
    assert task["wait_reason"] == "answer"
    left_out("priya@acme.com", by="them")
    fake_openai.reply("Thursday works for me.")
    assert rpc.call(
        "task.answer", {"task_id": task["id"], "question_id": "ask-1", "text": "One line, please"}
    )["accepted"]
    events = rpc.events_until_complete()
    assert "left out" in events[-1]["payload"]["text"]
    assert all("Thursday works" not in str(event) for event in events)
    with closing(connect()) as database:
        assert all(
            "Thursday works" not in m.content
            for m in active_messages(database, accepted["session_id"])
        )
