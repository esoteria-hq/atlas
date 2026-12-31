"""The hourly memory upkeep over /ws."""

import json
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.api.app import create_app
from atlas.api.own_work import OwnWork
from atlas.harness.memory_upkeep import READ_AT_ONCE
from atlas.memory.layout import SELLING_LABELS
from atlas.memory.store import MemoryStore
from atlas.store import rolodex_forgotten as forgotten
from atlas.store.db import connect
from tests.api.memory_calls import entries_on_disk, lines_on_disk
from tests.api.memory_upkeep_calls import (
    answered_learning,
    message_holding,
    upkeep_calls,
    upkeep_checked,
    user_says,
    wait_until,
)
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.side_calls import is_memory_upkeep_call

GMAIL = {
    "app": "Google Chrome",
    "title": "Re: Pricing for Q4 - priya@acme.com - Gmail",
    "url": "https://mail.google.com/mail/u/0/#inbox/FMfcgzQXJWhvbRCnzQ",
    "selection": "Where are you based these days?",
}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"memory_upkeep", "skill_review"}}


def _daily(home: Path) -> list[Json]:
    folder = home / "memories" / "daily"
    if not folder.exists():
        return []
    return [
        json.loads(line)
        for path in sorted(folder.glob("*.jsonl"))
        for line in path.read_text().splitlines()
    ]


@contextmanager
def _engine(fake_openai: FakeOpenAI, clock: MovableClock, *, upkeep: bool) -> Generator[Rpc]:
    work: set[OwnWork] = {"memory_upkeep", "skill_review"} if upkeep else set()
    app = create_app(openai=fake_openai.client(), clock=clock, run_briefs=False, own_work=work)
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield Rpc(socket)


def test_a_compose_press_and_a_two_message_chat_are_learned_within_the_hour(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    fake_openai.reply("Draft.")
    rpc.call(
        "compose.submit",
        {"instruction": "Tell her I live in Pune now, I moved in September", "screen": GMAIL},
    )
    rpc.events_until_complete()
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "Hi, I'm Rowan Holland", "Call me Viv, by the way")
    fake_openai.reply(
        {
            "learnings": [
                answered_learning("I live in Pune now", "Lives in Pune since Sep 2026"),
                answered_learning("I'm Rowan Holland", "Rowan Holland", section="name"),
                answered_learning("Call me Viv", "Viv", section="what_to_call_them"),
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    wait_until(lambda: len(entries_on_disk(isolated_home, "USER.md")) == 3, "the learnings kept")

    assert entries_on_disk(isolated_home, "USER.md") == [
        "Name: Rowan Holland",
        "What to call them: Viv",
        "Lives in Pune since Sep 2026",
    ]
    [upkeep] = upkeep_calls(fake_openai)
    assert upkeep["prompt_cache_key"] == f"{config.profile_name()}:memory_upkeep"
    sent = json.loads(upkeep["input"][0]["content"])
    assert [(m["where"], m["words"]) for m in sent["messages"] if m["by"] == "the user"] == [
        ("compose", "Tell her I live in Pune now, I moved in September"),
        ("chat", "Hi, I'm Rowan Holland"),
        ("chat", "Call me Viv, by the way"),
    ]
    assert [(day["where"], day["words"], day["status"]) for day in _daily(isolated_home)] == [
        ("compose", "I live in Pune now", "you_said"),
        ("chat", "I'm Rowan Holland", "you_said"),
        ("chat", "Call me Viv", "you_said"),
    ]
    pune = next(line for line in lines_on_disk(isolated_home, "USER.md") if "Pune" in line.text)
    assert "in=compose by=you" in pune.evidence
    assert f"message={message_holding('I live in Pune now')}" in pune.evidence


def test_an_hour_with_nothing_new_makes_no_model_call(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "I'm based in Pune")
    fake_openai.reply(
        {"learnings": [answered_learning("I'm based in Pune", "Lives in Pune")]},
        when=is_memory_upkeep_call,
    )
    clock.now += timedelta(hours=1)
    wait_until(lambda: entries_on_disk(isolated_home, "USER.md") == ["Lives in Pune"], "learned")
    upkeep_checked(clock)

    clock.now += timedelta(minutes=59)
    time.sleep(0.5)
    clock.now += timedelta(minutes=1)
    upkeep_checked(clock)
    time.sleep(0.3)

    assert len(upkeep_calls(fake_openai)) == 1


def test_give_acme_ten_percent_off_stays_about_acme(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "Give Acme 10% off on this renewal")
    fake_openai.reply(
        {
            "learnings": [
                answered_learning(
                    "Give Acme 10% off",
                    "Give Acme 10% off",
                    kind="preference",
                    section="preferences",
                    scope="this_project",
                ),
                answered_learning(
                    "Give Acme 10% off",
                    "Acme gets 10% off its renewal",
                    kind="fact",
                    section="facts",
                    scope="this_once",
                ),
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    wait_until(lambda: len(_daily(isolated_home)) == 2, "both learnings in the daily file")

    assert entries_on_disk(isolated_home, "MEMORY.md") == []
    assert [day["learning"] for day in _daily(isolated_home)] == [
        "Give Acme 10% off",
        "Acme gets 10% off its renewal",
    ]


def test_stop_ccing_sasha_said_in_passing_becomes_a_preference(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall("UpdateMemory", {"action": "write", "section": "Notes", "fact": "AE"})
    )
    fake_openai.reply("Drafted, and I noted you're an AE.")
    rpc.submit(
        chat, "I'm an AE. Draft the Globex follow-up, and stop cc’ing Sasha on customer emails"
    )
    fake_openai.reply(
        {
            "learnings": [
                answered_learning(
                    "stop cc'ing Sasha on customer emails",
                    "Don't cc Sasha on customer emails",
                    kind="preference",
                    section="facts",
                    in_message="Draft the Globex follow-up",
                )
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    wait_until(lambda: entries_on_disk(isolated_home, "MEMORY.md") != [], "the preference kept")

    [line] = lines_on_disk(isolated_home, "MEMORY.md")
    assert (line.section, line.text) == ("preferences", "Don't cc Sasha on customer emails")
    assert "in=chat by=you" in line.evidence


def test_a_three_year_old_message_never_overwrites_yesterdays_correction(
    fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
) -> None:
    clock.now = datetime(2023, 10, 9, 15, 0, tzinfo=UTC)
    with _engine(fake_openai, clock, upkeep=False) as rpc:
        user_says(
            fake_openai, rpc, rpc.call("session.create")["session_id"], "I'm based in Bangalore"
        )
    clock.now = datetime(2026, 10, 8, 15, 0, tzinfo=UTC)
    with _engine(fake_openai, clock, upkeep=False) as rpc:
        fake_openai.reply(
            ToolCall(
                "UpdateMemory", {"action": "write", "section": "Notes", "fact": "Lives in Delhi"}
            )
        )
        fake_openai.reply("Saved: you live in Delhi.")
        rpc.submit(rpc.call("session.create")["session_id"], "No, I live in Delhi now")
    fake_openai.reply(
        {
            "learnings": [
                answered_learning(
                    "I'm based in Bangalore",
                    "Lives in Bangalore",
                    change="update",
                    replaces="Lives in Delhi",
                )
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
    with _engine(fake_openai, clock, upkeep=True):
        wait_until(lambda: len(_daily(isolated_home)) == 2, "the old words in the daily file")

    assert entries_on_disk(isolated_home, "USER.md") == ["Lives in Delhi"]
    assert [(day["learning"], day["at"][:10]) for day in _daily(isolated_home)] == [
        ("Lives in Bangalore", "2023-10-09"),
        ("Lives in Delhi", "2026-10-08"),
    ]


def test_the_users_edit_on_what_atlas_knows_survives_their_earlier_chat_message_that_day(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    user_says(fake_openai, rpc, rpc.call("session.create")["session_id"], "I'm based in Bangalore")
    clock.now += timedelta(minutes=30)
    rpc.call("memory.add_line", {"file": "about", "text": "Lives in Delhi"})
    fake_openai.reply(
        {
            "learnings": [
                answered_learning(
                    "I'm based in Bangalore",
                    "Lives in Bangalore",
                    change="update",
                    replaces="Lives in Delhi",
                )
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(minutes=30)
    wait_until(
        lambda: "Lives in Bangalore" in [day["learning"] for day in _daily(isolated_home)],
        "the chat message's learning in the daily file",
    )

    assert entries_on_disk(isolated_home, "USER.md") == ["Lives in Delhi"]
    [delhi] = lines_on_disk(isolated_home, "USER.md")
    assert "in=what_atlas_knows by=you" in delhi.evidence
    assert "at=15:30:00+00:00" in delhi.evidence


def test_a_later_chat_message_that_day_still_updates_a_line_from_what_atlas_knows(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    rpc.call("memory.add_line", {"file": "about", "text": "Lives in Bangalore"})
    clock.now += timedelta(minutes=30)
    user_says(fake_openai, rpc, rpc.call("session.create")["session_id"], "I moved to Delhi")
    fake_openai.reply(
        {
            "learnings": [
                answered_learning(
                    "I moved to Delhi",
                    "Lives in Delhi since Oct 2026; Bangalore before",
                    change="update",
                    replaces="Lives in Bangalore",
                )
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(minutes=30)
    wait_until(
        lambda: (
            entries_on_disk(isolated_home, "USER.md")
            == ["Lives in Delhi since Oct 2026; Bangalore before"]
        ),
        "the update",
    )


def test_a_changed_fact_keeps_its_previous_value_and_dates_in_the_line(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "I live in Bangalore")
    fake_openai.reply(
        {"learnings": [answered_learning("I live in Bangalore", "Lives in Bangalore")]},
        when=is_memory_upkeep_call,
    )
    clock.now += timedelta(hours=1)
    wait_until(lambda: entries_on_disk(isolated_home, "USER.md") == ["Lives in Bangalore"], "first")
    upkeep_checked(clock)
    user_says(fake_openai, rpc, chat, "I moved to Delhi this week")
    fake_openai.reply(
        {
            "learnings": [
                answered_learning(
                    "I moved to Delhi",
                    "Lives in Delhi since Oct 2026; Bangalore before",
                    change="update",
                    replaces="Lives in Bangalore",
                )
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    wait_until(
        lambda: "Bangalore" not in entries_on_disk(isolated_home, "USER.md")[0][:20], "update"
    )

    assert entries_on_disk(isolated_home, "USER.md") == [
        "Lives in Delhi since Oct 2026; Bangalore before"
    ]
    why = MemoryStore().evidence("user", "Lives in Delhi")
    assert [shown["words"] for shown in why["evidence"]] == [
        "I moved to Delhi",
        "I live in Bangalore",
    ]


def test_an_engine_stopped_in_the_middle_of_a_pass_learns_it_once_after_the_restart(
    fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
) -> None:
    with _engine(fake_openai, clock, upkeep=False) as rpc:
        user_says(fake_openai, rpc, rpc.call("session.create")["session_id"], "I'm Rowan")
    hold = Hold()
    learned = {"learnings": [answered_learning("I'm Rowan", "Rowan", section="name")]}
    fake_openai.reply(hold, learned, when=is_memory_upkeep_call)
    with _engine(fake_openai, clock, upkeep=True):
        hold.wait_reached()
    assert entries_on_disk(isolated_home, "USER.md") == []

    fake_openai.reply(learned, when=is_memory_upkeep_call)
    with _engine(fake_openai, clock, upkeep=True):
        clock.now += timedelta(hours=1)
        wait_until(lambda: entries_on_disk(isolated_home, "USER.md") != [], "learned after restart")

    assert entries_on_disk(isolated_home, "USER.md") == ["Name: Rowan"]
    assert [day["learning"] for day in _daily(isolated_home)] == ["Name: Rowan"]


def test_a_pass_run_again_after_its_progress_was_lost_adds_nothing_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "I'm Rowan, and never email the board. Book the Acme demo")
    learned = {
        "learnings": [
            answered_learning("I'm Rowan", "Rowan", section="name"),
            answered_learning(
                "never email the board",
                "Never email the board",
                kind="preference",
                section="preferences",
            ),
            answered_learning(
                "Book the Acme demo", "Wants the Acme demo booked", scope="this_once"
            ),
        ]
    }
    fake_openai.reply(learned, when=is_memory_upkeep_call)
    clock.now += timedelta(hours=1)
    wait_until(lambda: len(_daily(isolated_home)) == 3, "the first pass")
    upkeep_checked(clock)
    with closing(connect()) as database:
        database.execute("DELETE FROM memory_upkeep_read")
        database.commit()
    fake_openai.reply(learned, when=is_memory_upkeep_call)

    clock.now += timedelta(hours=1)
    wait_until(lambda: len(upkeep_calls(fake_openai)) == 2, "the pass run again")
    upkeep_checked(clock)
    time.sleep(0.3)

    assert entries_on_disk(isolated_home, "USER.md") == ["Name: Rowan"]
    assert entries_on_disk(isolated_home, "MEMORY.md") == ["Never email the board"]
    assert len(_daily(isolated_home)) == 3


def test_what_atlas_knows_says_when_memory_was_last_and_is_next_kept_up_to_date(
    rpc: Rpc, clock: MovableClock
) -> None:
    upkeep_checked(clock)
    looked = clock.now.timestamp()

    facts = rpc.call("memory.files")["business"]

    assert (facts["rewritten_at"], facts["next_at"]) == (looked, looked + 3600)


def test_what_atlas_knows_keeps_the_previous_check_time_while_a_pass_is_still_running(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    before = clock.now.timestamp()
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "I'm Rowan")
    hold = Hold()
    fake_openai.reply(
        hold,
        {"learnings": [answered_learning("I'm Rowan", "Rowan", section="name")]},
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    hold.wait_reached()

    assert rpc.call("memory.files")["business"]["rewritten_at"] == before

    hold.release()
    upkeep_checked(clock)

    assert rpc.call("memory.files")["business"]["rewritten_at"] == clock.now.timestamp()
    assert entries_on_disk(isolated_home, "USER.md") == ["Name: Rowan"]


def test_the_upkeep_never_learns_again_what_the_user_said_to_forget(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "Priya is moving to Lisbon, and I'm Rowan")
    with closing(connect()) as database:
        mark = forgotten.of_words("moving to Lisbon")
        assert mark is not None
        forgotten.mark(database, [mark], now=1.0)
        database.commit()
    fake_openai.reply(
        {
            "learnings": [
                answered_learning(
                    "Priya is moving to Lisbon", "Priya is moving to Lisbon", kind="fact"
                ),
                answered_learning("I'm Rowan", "Rowan", section="name"),
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    wait_until(lambda: entries_on_disk(isolated_home, "USER.md") != [], "the rest learned")

    assert entries_on_disk(isolated_home, "MEMORY.md") == []
    assert [day["learning"] for day in _daily(isolated_home)] == ["Name: Rowan"]


def test_a_chat_messages_id_answered_in_quotes_still_names_that_message(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "We only do annual billing now")
    learning = answered_learning(
        "We only do annual billing now", "Only does annual billing", kind="fact", section="facts"
    )
    learning["message_id"] = str(learning["message_id"])
    fake_openai.reply({"learnings": [learning]}, when=is_memory_upkeep_call)

    clock.now += timedelta(hours=1)
    wait_until(lambda: len(entries_on_disk(isolated_home, "MEMORY.md")) == 1, "the learning kept")

    assert entries_on_disk(isolated_home, "MEMORY.md") == ["Only does annual billing"]


def _read_by_the_upkeep(fake_openai: FakeOpenAI) -> list[tuple[str, str]]:
    [upkeep] = upkeep_calls(fake_openai)
    sent = json.loads(upkeep["input"][0]["content"])
    return [(message["by"], message["words"]) for message in sent["messages"]]


def test_what_atlas_sent_in_a_chat_is_read_beside_the_users_answer_and_its_unsent_words_never(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    asked = "Should I always cc Sasha on customer emails?"
    fake_openai.reply(ToolCall("SendToUser", {"content": asked}))
    fake_openai.reply("I asked about Sasha and wait for the answer.")
    rpc.submit(chat, "Draft the Acme follow-up")
    fake_openai.reply(ToolCall("SendToUser", {"content": "Okay, never.", "end_turn": True}))
    rpc.submit(chat, "No, never")
    fake_openai.reply({"learnings": []}, when=is_memory_upkeep_call)

    clock.now += timedelta(hours=1)
    wait_until(lambda: len(upkeep_calls(fake_openai)) == 1, "the upkeep's call")

    assert _read_by_the_upkeep(fake_openai) == [
        ("the user", "Draft the Acme follow-up"),
        ("Atlas", asked),
        ("the user", "No, never"),
        ("Atlas", "Okay, never."),
    ]


def test_a_long_reply_of_atlas_takes_only_what_is_shown_of_it_from_the_passs_budget(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("A long answer. " * (READ_AT_ONCE // 15 + 1))
    rpc.submit(chat, "Summarise the Acme account for me")
    user_says(fake_openai, rpc, chat, "By the way, never cc Sasha on customer emails")
    fake_openai.reply({"learnings": []}, when=is_memory_upkeep_call)

    clock.now += timedelta(hours=1)
    wait_until(lambda: len(upkeep_calls(fake_openai)) == 1, "the upkeep's call")

    assert [words for by, words in _read_by_the_upkeep(fake_openai) if by == "the user"] == [
        "Summarise the Acme account for me",
        "By the way, never cc Sasha on customer emails",
    ]


def test_the_upkeep_is_told_how_you_sells_labels_and_keeps_a_fact_without_one_under_facts(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "We sell payroll software to mid-market hospitals")
    learning = answered_learning(
        "We sell payroll software to mid-market hospitals",
        "Sells payroll software to mid-market hospitals",
        kind="fact",
        section="how_you_sell",
    )
    fake_openai.reply({"learnings": [learning]}, when=is_memory_upkeep_call)

    clock.now += timedelta(hours=1)
    wait_until(lambda: len(entries_on_disk(isolated_home, "MEMORY.md")) == 1, "the learning kept")

    assert [(line.section, line.text) for line in lines_on_disk(isolated_home, "MEMORY.md")] == [
        ("facts", "Sells payroll software to mid-market hospitals")
    ]
    [upkeep] = upkeep_calls(fake_openai)
    assert [label for label in SELLING_LABELS.values() if label not in upkeep["instructions"]] == []


def test_the_upkeep_keeps_no_name_quoted_alone_out_of_words_about_someone_else(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    user_says(fake_openai, rpc, chat, "Draft a reply to Dana Whitfield at Acme", "I'm Rowan Rao")
    fake_openai.reply(
        {
            "learnings": [
                answered_learning("Dana Whitfield", "Dana Whitfield", section="name"),
                answered_learning("Rowan Rao", "Rowan Rao", section="what_to_call_them"),
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    wait_until(lambda: len(entries_on_disk(isolated_home, "USER.md")) == 1, "the learning kept")

    assert entries_on_disk(isolated_home, "USER.md") == ["What to call them: Rowan Rao"]


def _read_through(session_id: str) -> bool:
    with closing(connect()) as database:
        read = database.execute(
            "SELECT 1 FROM memory_upkeep_read WHERE session_id = ?", (session_id,)
        ).fetchone()
    return read is not None


def test_a_line_the_user_removed_is_not_learned_again_from_what_they_said_before_removing_it(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    save = {"action": "write", "section": "Notes", "fact": "Lives in Pune"}
    fake_openai.reply(ToolCall("UpdateMemory", save))
    fake_openai.reply("Remembered.")
    rpc.submit(chat, "By the way, I live in Pune now")
    assert entries_on_disk(isolated_home, "USER.md") == ["Lives in Pune"]
    clock.now += timedelta(minutes=5)
    rpc.call("memory.remove_line", {"file": "about", "text": "Lives in Pune"})
    fake_openai.reply(
        {"learnings": [answered_learning("I live in Pune now", "Now lives in Pune")]},
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    wait_until(lambda: _read_through(chat), "the upkeep's pass")

    assert len(upkeep_calls(fake_openai)) == 1
    assert entries_on_disk(isolated_home, "USER.md") == []
    assert [day["learning"] for day in _daily(isolated_home)] == ["Lives in Pune"]


def test_a_line_the_user_removed_is_learned_again_from_what_they_say_after_removing_it(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    upkeep_checked(clock)
    chat = rpc.call("session.create")["session_id"]
    save = {"action": "write", "section": "Notes", "fact": "Lives in Pune"}
    fake_openai.reply(ToolCall("UpdateMemory", save))
    fake_openai.reply("Remembered.")
    rpc.submit(chat, "By the way, I live in Pune now")
    rpc.call("memory.remove_line", {"file": "about", "text": "Lives in Pune"})
    clock.now += timedelta(minutes=5)
    user_says(fake_openai, rpc, chat, "Sorry, I do live in Pune")
    fake_openai.reply(
        {"learnings": [answered_learning("Sorry, I do live in Pune", "Lives in Pune")]},
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    wait_until(lambda: _read_through(chat), "the upkeep's pass")

    assert entries_on_disk(isolated_home, "USER.md") == ["Lives in Pune"]
