"""A fact about someone the user said in chat reaches their Rolodex page through a note the next
reading applies."""

from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from atlas import config
from atlas.store import rolodex_forgotten, rolodex_notes, rolodex_readings
from atlas.store.db import connect
from atlas.store.rolodex_forgotten import Forgotten
from atlas.store.rolodex_pages import read
from tests.api.loop_passes import Passes, engine_passes
from tests.api.memory_calls import lines_on_disk
from tests.api.memory_handover_cases import (
    QUOTED_REPLY,
    SASHA_PAGE,
    USER,
    at,
    checked_at,
    daily,
    mail_connected,
    message_saying,
    priya_and_the_users_reply,
    until,
    upkeep_read,
    upkeeps,
)
from tests.api.memory_handover_cases import app_options as app_options
from tests.api.memory_handover_cases import clock as clock
from tests.api.memory_handover_cases import envelopes as envelopes
from tests.api.rolodex_readings import ROLE, ended, looked, looked_at_least, readings, to_read
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_memory_upkeep_call


def test_a_fact_about_someone_said_in_chat_reaches_their_page_through_a_note(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    envelopes: Passes,
    isolated_home: Path,
) -> None:
    mail_connected(rpc, browser, fake_google, envelopes)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Congratulations to him.")
    rpc.submit(chat, "Sasha is our new CTO, he started Monday")
    fake_openai.reply(
        {
            "learnings": [
                {
                    "kind": "about_someone_else",
                    "section": "facts",
                    "scope": "always",
                    "change": "add",
                    "line": "Sasha is the new CTO of the user's company",
                    "replaces": None,
                    "words": "Sasha is our new CTO",
                    "message_id": message_saying("Sasha is our new CTO"),
                    "inferred": False,
                    "about": "Sasha",
                    "about_kind": "person",
                }
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now = at(4, 30)
    until(
        lambda: (
            checked_at() == at(4, 30).timestamp()
            and rolodex_notes.pending(connect()) != []
            and daily(isolated_home) != []
        ),
        "the upkeep's note and the day's line",
    )
    engine_passes(fake_openai)
    with closing(connect()) as database:
        assert rolodex_readings.last_began(database, "nightly") is None, (
            "a note left after its hour began waits for the next hour's reading"
        )

    [note] = rolodex_notes.pending(connect())
    assert (note.about, note.kind, note.left_by, note.words, note.session_id) == (
        "Sasha",
        "person",
        "upkeep",
        "Sasha is our new CTO",
        chat,
    )
    assert note.claim == "Sasha is the new CTO of the user's company"
    assert [(day["status"], day["where"]) for day in daily(isolated_home)] == [
        ("handed_to_rolodex", "chat")
    ]
    assert lines_on_disk(isolated_home, "USER.md") == []
    assert lines_on_disk(isolated_home, "MEMORY.md") == []

    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": "people/sasha.md", "text": SASHA_PAGE}],
                "why": "a note",
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SettleRolodexNote",
            {"note": note.id, "outcome": "applied", "why": "the user's own words"},
        )
    )
    fake_openai.reply("Applied the note.")
    clock.now = at(5)
    until(lambda: ended("nightly") == ["completed"], "the hourly reading")

    [reading] = readings(fake_openai)
    assert f"`{note.id}` · about Sasha (person)" in reading
    assert "the memory upkeep, from the user's own words" in reading
    assert '"Sasha is our new CTO"' in reading
    page = read("people/sasha.md")
    assert page is not None and "Sasha is the new CTO" in page.text
    [settled] = rolodex_notes.settled(connect())
    assert (settled.id, settled.status) == (note.id, "applied")


def test_each_source_is_read_by_one_job_the_reading_never_the_chats_the_upkeep_never_the_inbox(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    envelopes: Passes,
) -> None:
    mail_connected(rpc, browser, fake_google, envelopes)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Good to know.")
    rpc.submit(chat, "Priya at Northwind is my favourite customer")
    priya_and_the_users_reply(fake_google, QUOTED_REPLY)
    fake_openai.reply({"learnings": []}, when=is_memory_upkeep_call)
    fake_openai.reply("Read Priya.")

    clock.now = at(10, 16)
    until(
        lambda: len(upkeeps(fake_openai)) == 1 and checked_at() == at(10, 16).timestamp(),
        "the upkeep's pass",
    )
    looked(envelopes, lambda: "priya@northwind.com" in [row[0] for row in to_read()])
    clock.now = at(11)
    until(lambda: ended("nightly") == ["completed"], "the hourly reading")

    [upkeep] = upkeeps(fake_openai)
    sent = upkeep["input"][0]["content"]
    assert "Priya at Northwind is my favourite customer" in sent
    assert "$30 a seat" not in sent and "$50 a seat" not in sent
    [reading] = readings(fake_openai)
    assert chat not in reading and "chats" not in reading
    request = next(b for b in fake_openai.requests if ROLE in prompt_sent(b))
    offered = {tool["name"] for tool in request["tools"]}
    assert "ReadEmailThread" in offered and "SubmitUserFact" in offered
    assert "SearchPastChats" not in offered
    assert "chats with Atlas" not in prompt_sent(request)

    fake_google.mailbox(USER).add(
        Mail(
            "t-pricing",
            sender="Priya Shah <priya@northwind.com>",
            to=USER,
            subject="Re: Pricing",
            text="Thanks, $50 works for us.",
            date="Fri, 09 Oct 2026 11:30:00 +0000",
            received=int(at(11, 30).timestamp() * 1000),
        )
    )
    clock.now = at(11, 31)
    looked(envelopes, lambda: looked_at_least(at(11, 31)))
    until(lambda: checked_at() == at(11, 31).timestamp(), "the next check")
    assert len(upkeeps(fake_openai)) == 1


def test_code_not_the_reading_tells_whether_a_chats_note_holds_what_the_user_said(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    envelopes: Passes,
) -> None:
    mail_connected(rpc, browser, fake_google, envelopes)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Noted.")
    rpc.submit(chat, "Sam left Acme, he's at Ramp now")
    with closing(connect()) as database:
        said, guessed = (
            rolodex_notes.leave(
                database,
                about="Sam Lee",
                kind="person",
                claim=claim,
                words=words,
                source="the user's chat",
                left_by="users_run",
                now=at(3, 30).timestamp(),
                session_id=chat,
            )
            for claim, words in (
                ("Sam Lee moved to Ramp", "Sam left Acme, he's at Ramp now"),
                ("Sam Lee is Ramp's CFO", "Sam is Ramp's CFO"),
            )
        )
    fake_openai.reply("Nothing to apply yet.")

    clock.now = at(4)
    until(lambda: ended("nightly") == ["completed"], "the hourly reading")

    [reading] = readings(fake_openai)
    told = {line.split("`")[1]: line for line in reading.splitlines() if line.startswith("- `n_")}
    assert "in words the user said in that chat" in told[said.id]
    assert "check it against your sources" in told[guessed.id]
    assert chat not in reading


def test_a_fact_naming_someone_the_user_forgot_only_as_whom_it_is_about_leaves_no_note(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, isolated_home: Path
) -> None:
    config.save_rep_timezone("UTC")
    until(lambda: checked_at() == clock.now.timestamp(), "the upkeep's first check")
    with closing(connect()) as database:
        rolodex_forgotten.mark(
            database, [Forgotten(("Dana Smith",), ("dana@acme.com",))], now=clock.now.timestamp()
        )
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Noted.")
    rpc.submit(chat, "She now runs procurement at Acme")
    fake_openai.reply(
        {
            "learnings": [
                {
                    "kind": "about_someone_else",
                    "section": "facts",
                    "scope": "always",
                    "change": "add",
                    "line": "Now runs procurement at Acme",
                    "replaces": None,
                    "words": "She now runs procurement at Acme",
                    "message_id": message_saying("She now runs procurement"),
                    "inferred": False,
                    "about": "Dana Smith",
                    "about_kind": "person",
                }
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now = at(4, 30)
    until(lambda: upkeep_read(chat), "the upkeep's pass")

    with closing(connect()) as database:
        assert rolodex_notes.pending(database) == []
    assert daily(isolated_home) == []
