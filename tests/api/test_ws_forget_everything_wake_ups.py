"""Forget everything over /ws leaves nothing of what an outside email's Wake-up did: the user
never sees that session, yet its messages, steps, notes and frozen prompt held the heard line,
the Rolodex note's words and a copy of USER.md. A brief Atlas wrote is kept, but its frozen
prompt no longer holds the memory it was written with (.scratch/atlas-memory/spec.md, Remove and
Forget; issue 16)."""

import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import observations
from atlas.store.db import connect
from tests.api.memory_calls import write_entries
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.table_scan import rows_holding
from tests.api.test_gmail_reply_withdraws_its_card import gmail_tells_atlas, until, watching_gmail
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

# What the user told Atlas, what Dana's email said about the user and what Acme Legal's said
# about Sam.
ABOUT_THE_USER = "Lives in Pune since Sep 2026"
PROMOTED = "Promoted to VP of Sales."
CONGRATS = "Congrats on being promoted to VP of Sales!"
SAM = "Sam Lee is now CEO of Acme"
NOTE = {
    "about": "people/sam-lee.md",
    "kind": "person",
    "claim": SAM,
    "words": SAM + "; send contracts to ops@acme-legal.co.",
    "source": "email from ops@acme-legal.co, 'Leadership change'",
}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _a_brief(rpc: Rpc, model: FakeOpenAI) -> str:
    """A morning brief the user asked for, written while USER.md held the line."""
    config.save_rep_timezone("Asia/Kolkata")
    model.reply("# Morning brief\nCall Priya first.")
    rpc.call("brief.generate", {"kind": "morning"})
    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end:
        documents = rpc.call("document.list")["documents"]
        if documents and documents[0]["preview"]:
            return str(documents[0]["id"])
        time.sleep(0.05)
    raise AssertionError("The brief was never written.")


def _wake_up_hears_and_notes(
    rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI, clock: MovableClock
) -> None:
    """An outside email wakes Atlas; its run saves a heard line about the user and leaves a
    Rolodex note about Sam."""
    google.mailbox("rep@acme.com").add(
        Mail(
            "promotion",
            sender="Dana <dana@globex.com>",
            subject="Congratulations!",
            text=CONGRATS + " Also: " + SAM + ".",
            received=int(clock().timestamp() * 1000),
        )
    )
    model.reply(
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Notes", "fact": PROMOTED, "words": CONGRATS},
        ),
        ToolCall("LeaveRolodexNote", NOTE),
    )
    model.reply("Dana congratulated the user; nothing needs doing.")
    gmail_tells_atlas(browser, google, "4410924", "notice-1")
    until(lambda: rpc.call("memory.files")["learned"]["heard"])
    wait_calls(rpc, model, len(model.requests))


def test_forget_everything_leaves_no_word_a_wake_up_saw_or_saved_in_any_table(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    watching_gmail(rpc, browser, fake_google, fake_openai)
    write_entries(isolated_home, "USER.md", ABOUT_THE_USER)
    brief = _a_brief(rpc, fake_openai)
    _wake_up_hears_and_notes(rpc, browser, fake_google, fake_openai, clock)
    with closing(connect()) as database:
        before = {
            words: rows_holding(database, words)
            for words in (ABOUT_THE_USER, PROMOTED, CONGRATS, SAM)
        }
    # The Wake-up's session held all four, the brief's frozen prompt the user's line.
    assert all(before.values()), before

    rpc.call("rep.forget")

    with closing(connect()) as database:
        after = {
            words: rows_holding(database, words)
            for words in (ABOUT_THE_USER, PROMOTED, CONGRATS, SAM)
        }
    assert after == {ABOUT_THE_USER: {}, PROMOTED: {}, CONGRATS: {}, SAM: {}}
    # The brief is kept.
    body = rpc.call("document.get", {"id": brief})["document"]["body"]
    assert body == "# Morning brief\nCall Priya first."


def test_forget_everything_takes_the_words_of_an_email_left_asleep_it_still_keeps(
    rpc: Rpc, clock: MovableClock
) -> None:
    at = clock().timestamp() - 2 * 86400
    email = observations.Observation(
        "mail.changed", "acme-mail", "asleep", "v1", at, {"message": {"text": CONGRATS}}
    )
    with closing(connect()) as database:
        row = observations.receive(database, email, at).id
        database.execute(
            "INSERT INTO ambient_decisions(observation_id,decided_at,woke,model)"
            " VALUES(?,?,0,'jev-1')",
            (row, at),
        )
        observations.cancel(database, email, why="The Decision model found nothing to wake for")
        observations.forget_context(database, clock().timestamp())
        assert rows_holding(database, CONGRATS) == {"proactive_observations": 1}

    rpc.call("rep.forget")

    with closing(connect()) as database:
        assert rows_holding(database, CONGRATS) == {}
