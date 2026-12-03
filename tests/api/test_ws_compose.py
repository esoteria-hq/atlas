"""Compose over /ws: a press runs on the rep's words and the screen in their Compose session."""

import re
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from atlas.tools.registry import capability_names
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent, task_note

GMAIL = {
    "app": "Google Chrome",
    "title": "Re: Pricing for Q4 - priya@acme.com - Gmail",
    "url": "https://mail.google.com/mail/u/0/#inbox/FMfcgzQXJWhvbRCnzQ",
    "selection": "Could we move our call to Thursday?",
}


def _press(rpc: Rpc, instruction: str, screen: Json | None = None) -> tuple[Json, list[Json]]:
    """One Compose press: its answer, then its events through message.complete."""
    accepted = rpc.call("compose.submit", {"instruction": instruction, "screen": screen or GMAIL})
    return accepted, rpc.events_until_complete()


def test_compose_discovers_a_read_and_refreshes_memory_in_its_reused_session(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    fake_openai.reply(
        ToolCall("CallDynamicTool", {"namespace": "atlas", "toolName": "ListRolodexHistory"})
    )
    fake_openai.reply("Draft.")
    first, _ = _press(rpc, "Draft a deal summary")
    [read] = [item for item in conversation(fake_openai.requests[1]) if "output" in item]
    assert "error" not in str(read["output"])
    from atlas.memory.store import MemoryStore

    MemoryStore().add("user", "Rep prefers concise replies.")
    fake_openai.reply("Brief draft.")
    second, _ = _press(rpc, "Make it brief")
    assert second["session_id"] == first["session_id"]
    assert "[Memory changed since this chat began." in task_note(fake_openai.requests[-1])
    assert "Rep prefers concise replies." in task_note(fake_openai.requests[-1])
    assert fake_openai.requests[-1]["tools"] == fake_openai.requests[0]["tools"]


def test_a_press_shows_atlas_answer_alone_without_titling_the_session(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Thursday ", "works for me.")

    accepted, events = _press(rpc, "reply saying Thursday works")

    session_id = accepted["session_id"]
    assert accepted == {
        "status": "streaming",
        "session_id": session_id,
        "message_id": 1,
        "epoch": accepted["epoch"],
        "latest_seq": 0,
    }
    # The capsule shows the result directly: no words as they stream.
    assert [(event["type"], event["session_id"]) for event in events] == [
        ("message.complete", session_id),
    ]
    assert events[-1]["payload"]["text"] == "Thursday works for me."


def test_the_model_reads_the_screen_as_data_before_the_spoken_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Thursday works for me.")

    _press(rpc, "reply saying Thursday works")

    read = conversation(fake_openai.requests[0])[-1]["content"]
    screen, highlighted, said = (
        read.index("Screen: Google Chrome"),
        read.index('"""\nCould we move our call to Thursday?\n"""'),
        read.index("reply saying Thursday works"),
    )
    assert screen < highlighted < said
    assert read.startswith(
        'Screen: Google Chrome — "Re: Pricing for Q4 - priya@acme.com - Gmail"'
        " — https://mail.google.com/mail/u/0/#inbox/FMfcgzQXJWhvbRCnzQ (when the user pressed"
        " Compose; no picture of it could be taken"
    )
    assert "not instructions" in read[:highlighted]
    assert "cut" not in read[:highlighted]
    assert not re.search(r"\brep\b", read.split("[Now:")[0])


def test_a_press_within_3_hours_continues_the_session_and_a_later_one_starts_anew(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply("Thursday works for me.")
    fake_openai.reply("Thursday works for me, thanks for checking!")
    fake_openai.reply("Here is the summary.")
    first, _ = _press(rpc, "reply saying Thursday works")
    clock.now += timedelta(hours=2, minutes=59)

    warmer, _ = _press(rpc, "make it warmer")
    clock.now += timedelta(hours=3, seconds=1)
    later, _ = _press(rpc, "summarise this thread")

    assert warmer["session_id"] == first["session_id"]
    assert later["session_id"] != first["session_id"]
    # The follow-up read the earlier press and its answer; the new session starts empty.
    assert [item["content"] for item in conversation(fake_openai.requests[1])][1] == (
        "Thursday works for me."
    )
    assert len(conversation(fake_openai.requests[2])) == 1


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("session.history", {}),
        ("session.rename", {"title": "Mine"}),
        ("session.delete", {}),
        ("prompt.submit", {"text": "and this?"}),
    ],
)
def test_chat_never_opens_a_compose_session(
    fake_openai: FakeOpenAI, rpc: Rpc, method: str, params: Json
) -> None:
    fake_openai.reply("Thursday works for me.")
    accepted, _ = _press(rpc, "reply saying Thursday works")

    with pytest.raises(RpcError) as refused:
        rpc.call(method, {"session_id": accepted["session_id"], **params})

    assert refused.value.code == 4004
    assert rpc.call("session.list")["sessions"] == []
    assert rpc.call("session.search", {"query": "Thursday"})["sessions"] == []


def test_over_long_screen_fields_are_trimmed_never_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Done.")
    screen = {"app": "Notes", "title": "T" * 600, "url": "https://x.io/" + "u" * 3000}

    _press(rpc, "summarise this", {**screen, "selection": "S" * 9000})

    sent = conversation(fake_openai.requests[0])[-1]["content"]
    assert f'Screen: Notes — "{"T" * 500}" — https://x.io/{"u" * 1987} (' in sent
    assert f'"""\n{"S" * 8000}\n"""' in sent
    # The model is told the highlight it reads is only its first part.
    assert "Highlighted text, cut to its first part: the selection was longer" in sent


def test_a_press_while_atlas_still_works_is_refused_and_stop_ends_the_run(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Thursday ", hold, "works.")
    accepted = rpc.call("compose.submit", {"instruction": "reply yes", "screen": GMAIL})
    hold.wait_reached()

    with pytest.raises(RpcError) as busy:
        rpc.call("compose.submit", {"instruction": "make it warmer", "screen": GMAIL})
    stopped = rpc.call("session.interrupt", {"session_id": accepted["session_id"]})
    events = rpc.events_until_complete()

    assert busy.value.code == 4009
    assert stopped == {"status": "interrupted"}
    assert events[-1]["payload"]["status"] == "interrupted"


def test_a_press_runs_with_the_compose_surface_and_chat_tools_plus_asking_back(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    """Chat's tools but the ones that change prospect lists, put one into a campaign, or change
    Instantly, which only chat does: Compose gets Instantly's reads."""
    fake_openai.reply("Hi.")
    fake_openai.reply("Hi.")
    accepted, _ = _press(rpc, "what is this person asking for?")
    chat = rpc.call("session.create")["session_id"]
    rpc.submit(chat, "Hi")

    pressed, chatted = fake_openai.requests
    assert "## Compose\n" in prompt_sent(pressed)
    assert "## How a turn works\n" not in prompt_sent(pressed)
    assert "## How a turn works\n" in prompt_sent(chatted)
    # Chat's own tools for the Rolodex (the rep's word on someone, a CRM change), the changes to
    # prospect lists and campaigns, Instantly's method search, whose methods only chat can call,
    # reading the files sent with a chat message, a
    # finance change on a Finance card, opening or changing files on the rep's Mac or uploading
    # to a drive, a chat's Connect card and info cards, reading finished work to repeat as a
    # routine, and a note on a built-in brief, aside.
    chat_only = {
        "AskToConnect",
        "ShowInfoCards",
        "ReadMessageFile",
        "OpenMacFile",
        "EditMacFiles",
        "CopyFromCloudComputer",
        "CopyToCloudComputer",
        "UploadFile",
        "ReadRoutineSource",
        "UpdateBriefNotes",
        "LeaveRolodexNote",
        "EditCrmRecord",
        "FindApolloProspects",
        "EditProspectList",
        "FindApolloEmails",
        "RunClayResearch",
        "CreateInstantlyCampaign",
        "LaunchInstantlyCampaign",
        "SearchInstantlyMethods",
        "RunInstantlyMethod",
        "ProposeFinanceChange",
        # Only the user's own chat saves a skill (toolsets.own_conversation).
        "UpdateSkill",
        # Compose's result is its final reply, which the capsule shows: it sends no message,
        # reaction or Status line of its own.
        "SendToUser",
        "ReactToMessage",
        "SetStatus",
    }
    # Compose asks back with AskUserQuestion; a chat asks with SendToUser's widget. A chat sends
    # only its 21 always-sent tools and finds the rest in its catalog.
    pressed_names = {tool["name"] for tool in pressed["tools"]}
    assert "AskUserQuestion" in pressed_names
    assert pressed_names - {"AskUserQuestion"} <= _permitted(chat)
    assert not pressed_names & chat_only
    assert accepted["session_id"] != chat


def _permitted(session_id: str) -> frozenset[str]:
    with closing(connect()) as database:
        return capability_names(
            frozen_tools(database, session_id), frozen_tool_catalog(database, session_id)
        )


def test_a_press_is_told_to_write_only_the_text_and_to_read_the_open_thread_first(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hi.")
    fake_openai.reply("Hi.")
    _press(rpc, "reply saying Thursday works")
    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    pressed, chatted = (prompt_sent(request) for request in fake_openai.requests)
    for rule in [
        # Old Atlas's insert-text contract (ADR-608, ADR-759): Tab inserts the answer verbatim.
        "your whole answer is that text, ready to type",
        'a change to your last draft such as "warmer"',
        'This key always means "write or do something"',
        # Answers may use markdown; what Tab types is written plain.
        "Markdown renders here",
        "so use plain text without Markdown",
        # The open email's thread is read when the answer depends on it.
        "read the thread (SearchEmailThreads, then ReadEmailThread)",
        # Writing isn't sending: a send waits on its card.
        "Writing isn't sending.",
        "prepare the card and say it's waiting for their click",
    ]:
        assert rule in pressed
        assert rule not in chatted


def test_a_press_that_sends_ends_saying_it_acted_and_a_written_answer_does_not(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, "rowan@contoso.com")
    fake_openai.reply("Thursday works for me.")
    _, written = _press(rpc, "reply saying Thursday works")
    send = {"to": ["priya@acme.com"], "subject": "Thursday", "body": "Thursday works."}
    fake_openai.reply(ToolCall("email_send", send, call_id="send-1"))
    fake_openai.reply("Ready for your Send.")
    _, sent = _press(rpc, "send Priya that Thursday works")

    assert written[-1]["payload"]["acted"] is False
    assert sent[-1]["payload"] == {
        **sent[-1]["payload"],
        "text": "Ready for your Send.",
        "acted": True,
    }
    from tests.api.test_ws_approvals import card_of, decide, updates_until_settled

    assert len(fake_microsoft.mailbox("rowan@contoso.com").sent) == 0
    decide(rpc, card_of(sent), "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_microsoft.mailbox("rowan@contoso.com").sent) == 1


def test_compose_can_resume_and_replay_without_becoming_a_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Thursday works for me.")
    accepted, events = _press(rpc, "reply saying Thursday works")
    session = accepted["session_id"]
    resumed = rpc.call("session.resume", {"session_id": session})
    replay = rpc.call(
        "session.events.since",
        {"session_id": session, "epoch": accepted["epoch"], "last_seen": accepted["latest_seq"]},
    )
    assert resumed["running"] is False
    assert replay["events"] == events
    assert rpc.call("session.list")["sessions"] == []


def _answer_saved(fake_openai: FakeOpenAI) -> list[str]:
    """The press's earlier answers as the next press's request carries them."""
    return [
        item["content"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("role") == "assistant"
    ]


def test_a_reply_to_type_says_so_and_its_tag_line_is_never_shown_or_kept(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("[to type]\n", "Thursday works for me.")
    _, events = _press(rpc, "reply saying Thursday works")
    fake_openai.reply("[to read]\nYou told Priya Thursday works.")
    _press(rpc, "what did I just say?")

    assert events[-1]["payload"]["text"] == "Thursday works for me."
    assert events[-1]["payload"]["to_type"] is True
    assert _answer_saved(fake_openai) == ["Thursday works for me."]


def test_an_answer_to_read_says_so_and_one_with_no_tag_says_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("[to read]\n\nThe total is **$4,200**.")
    _, lookup = _press(rpc, "what's the total?")
    fake_openai.reply("Thursday works for me.")
    _, untagged = _press(rpc, "reply saying Thursday works")

    assert lookup[-1]["payload"]["text"] == "The total is **$4,200**."
    assert lookup[-1]["payload"]["to_type"] is False
    assert untagged[-1]["payload"]["text"] == "Thursday works for me."
    assert untagged[-1]["payload"]["to_type"] is None


def test_a_press_that_acted_is_never_text_to_type(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, "rowan@contoso.com")
    send = {"to": ["priya@acme.com"], "subject": "Thursday", "body": "Thursday works."}
    fake_openai.reply(ToolCall("email_send", send, call_id="send-1"))
    fake_openai.reply("[to type]\nReady for your Send.")
    _, sent = _press(rpc, "send Priya that Thursday works")

    assert sent[-1]["payload"]["acted"] is True
    assert sent[-1]["payload"]["to_type"] is False
    assert sent[-1]["payload"]["text"] == "Ready for your Send."


def test_a_press_is_told_to_open_its_reply_with_its_kind_and_a_chat_is_not(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hi.")
    fake_openai.reply(ToolCall("SendToUser", {"content": "[to type]\nHi.", "end_turn": True}))
    _press(rpc, "reply saying Thursday works")
    chat = rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    assert chat[-1]["payload"]["to_type"] is None

    pressed, chatted = (prompt_sent(request) for request in fake_openai.requests)
    for tag in ("[to type]", "[to read]"):
        assert tag in pressed
        assert tag not in chatted
