"""Daily files and evidence over /ws: a fact the user says in chat is kept with the day and place
it was learned, that day's daily file keeps their exact words and the message under the same
learning id, RecallMemory finds a line with its day, place and words and searches the daily files,
What Atlas knows' Recently learned reads them, and they never reach the prompt."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas.config import save_rep_timezone
from atlas.memory import daily
from atlas.store.db import connect
from tests.api.memory_calls import memory_file
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation

SAID = "I'm moving to Delhi next month, the flat in Saket is booked"
# 20:00 UTC on Friday, October 30 is 01:30 on Saturday, October 31 in Kolkata.
SAID_AT = datetime(2026, 10, 30, 20, 0, tzinfo=UTC)
USERS_DAY = date(2026, 10, 31)


@pytest.fixture(autouse=True)
def in_kolkata(clock: MovableClock) -> None:
    save_rep_timezone("Asia/Kolkata")
    clock.now = SAID_AT


def say_im_moving(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """The user tells Atlas in chat; the model saves it. The session and the message's id."""
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Context", "fact": "Moving to Delhi next month."},
        )
    )
    fake_openai.reply("Congratulations! I'll remember that.")
    rpc.submit(session, SAID)
    with connect() as database:
        (message_id,) = database.execute(
            "SELECT id FROM messages WHERE session_id=? AND role='user'", (session,)
        ).fetchone()
    return session, str(message_id)


def last_tool_result(fake_openai: FakeOpenAI) -> dict[str, Any]:
    (result,) = [i for i in conversation(fake_openai.requests[-1]) if "output" in i][-1:]
    return json.loads(result["output"])


def test_a_fact_said_in_chat_keeps_its_day_and_place_and_the_days_file_keeps_the_words(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    session, message_id = say_im_moving(fake_openai, rpc)

    (learned,) = daily.day(USERS_DAY)
    assert learned.learning == "Moving to Delhi next month."
    assert (learned.said.words, learned.said.where, learned.said.status) == (
        SAID,
        "chat",
        "you_said",
    )
    assert (learned.said.session_id, learned.said.message_id) == (session, message_id)
    assert (
        f"- Moving to Delhi next month. <!-- on=2026-10-31 in=chat by=you "
        f"learning={learned.id} message={message_id} at=01:30:00+05:30 -->\n"
    ) in memory_file(isolated_home, "USER.md").read_text()


def test_why_do_you_think_that_answers_with_the_day_the_place_and_the_users_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, message_id = say_im_moving(fake_openai, rpc)
    fake_openai.reply(ToolCall("RecallMemory", {"query": "moving to Delhi"}))
    fake_openai.reply("You told me in chat on Saturday, October 31.")

    rpc.submit(rpc.call("session.create")["session_id"], "Why do you think I'm moving to Delhi?")

    assert last_tool_result(fake_openai)["facts"] == [
        {
            "fact": "Moving to Delhi next month.",
            "date": "Saturday, October 31, 2026",
            "at": "01:30",
            "file": "USER.md",
            "section": "Context",
            "learned": "you said in chat",
            "words": SAID,
            "message_id": message_id,
            "session_id": session,
        }
    ]


def test_recall_memory_searches_the_words_each_fact_was_learned_from(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    say_im_moving(fake_openai, rpc)
    fake_openai.reply(ToolCall("RecallMemory", {"query": "saket"}))
    fake_openai.reply("You said the flat in Saket is booked.")

    rpc.submit(rpc.call("session.create")["session_id"], "Where's my new flat?")

    facts = last_tool_result(fake_openai)["facts"]
    assert [(f["fact"], f["words"]) for f in facts] == [("Moving to Delhi next month.", SAID)]


def test_the_prompt_shows_the_lines_day_and_source_but_never_the_daily_file_or_its_ids(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    say_im_moving(fake_openai, rpc)
    fake_openai.reply("Hello")

    rpc.submit(rpc.call("session.create")["session_id"], "Hi")

    sent = json.dumps(fake_openai.requests[-1], ensure_ascii=False)
    assert "- Moving to Delhi next month. (you said in chat, Oct 31, 2026)" in sent
    assert "Saket" not in sent
    assert "learning=" not in sent and "lrn_" not in sent


def test_recently_learned_lists_the_days_learnings_with_their_sources_and_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, _ = say_im_moving(fake_openai, rpc)
    rpc.call("session.rename", {"session_id": session, "title": "Moving"})

    (learned,) = rpc.call("memory.files")["learned"]["lines"]

    assert learned["key"] == daily.day(USERS_DAY)[0].id
    assert (learned["text"], learned["file"], learned["said"]) == (
        "Moving to Delhi next month.",
        "context",
        SAID,
    )
    assert learned["source"] == {
        "kind": "chat",
        "title": "Moving",
        "to": None,
        "channel": None,
        "computer": None,
    }
    assert learned["at"] == SAID_AT.timestamp()


def test_a_delayed_save_uses_the_messages_time_instead_of_the_saves_time(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    hold = Hold()
    fake_openai.reply(
        hold,
        ToolCall("UpdateMemory", {"action": "write", "section": "Notes", "fact": "Lives in Pune"}),
    )
    fake_openai.reply("Remembered.")
    rpc.call("prompt.submit", {"session_id": session, "text": "I live in Pune"})
    hold.wait_reached()
    clock.now += timedelta(seconds=5)
    hold.release()
    rpc.events_until_complete(session_id=session)

    [learned] = daily.day(USERS_DAY)
    assert learned.said.at.timestamp() == SAID_AT.timestamp()
