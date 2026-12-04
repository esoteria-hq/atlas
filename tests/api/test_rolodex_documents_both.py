"""The Rolodex's readings of the user's documents while both a Mac app and the engine's own Device
answer for Files (a Self-hosted Atlas off a Mac, beside a Mac app with Files on): what the reading
is told and what the user reads as its heading name both computers, never the Mac alone, while
log.md keeps the documents under the name it always had, `mac documents`, so they aren't read
back again as a Mac comes and goes. A Mac alone keeps its words."""

from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, files_computer
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.fake_mac_files import MacFolders
from tests.api.rolodex_readings import (
    DONE_WHAT,
    ROLE,
    connect_crm,
    ended,
    log_heading,
    quiet,
    readings,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent

DOCUMENTS_DONE = "mac documents: done, back to 2021-10-09"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def _fill_done(fake_openai: FakeOpenAI, *whats: str) -> None:
    for what in whats:
        fake_openai.reply(log_heading(what))
    fake_openai.reply("Read back to 2023-10-09.")


def _headings(kind: str) -> list[str]:
    """What the user reads as each reading of `kind`'s heading, oldest first."""
    with closing(connect()) as database:
        return [
            heading
            for (heading,) in database.execute(
                "SELECT m.content FROM rolodex_readings r JOIN tasks t ON t.id = r.task_id"
                " JOIN messages m ON m.id = t.message_id WHERE r.kind = ? ORDER BY r.started_at",
                (kind,),
            )
        ]


def _documents_back_after_a_night_away(
    client: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> str:
    """The message of the reading of the documents once they are back after a night's reading
    ran without them."""
    config.save_rep_timezone("UTC")
    _fill_done(fake_openai, DONE_WHAT, DOCUMENTS_DONE)
    with mac_on_the_line(client, "mac_files"):
        connect_crm("dana@example.com")
        wait_until(lambda: ended("first_fill") == ["completed"])
    fake_openai.reply("No documents tonight: mail only.")
    clock.now = datetime(2026, 10, 9, 21, 0, tzinfo=UTC)
    wait_until(lambda: ended("nightly") == ["completed"])
    quiet()

    fake_openai.reply("Read the new documents.")
    with mac_on_the_line(client, "mac_files"):
        wait_until(lambda: ended("documents") == ["completed"])
    return readings(fake_openai)[-1]


def test_beside_a_mac_the_first_fill_reads_the_documents_on_both_computers(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True)
    _fill_done(fake_openai, DONE_WHAT)
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    quiet()

    fake_openai.reply("Read the documents.")
    clock.now = datetime(2026, 10, 9, 4, 0, tzinfo=UTC)
    with mac_on_the_line(client, "mac_files"):
        wait_until(lambda: ended("first_fill") == ["completed", "completed"])

    documents = readings(fake_openai)[-1]
    assert "`mac documents`: start with what is newest" in documents
    assert "the documents on the user's computers back to" in documents
    assert "the Mac's documents" not in documents
    request = [b for b in fake_openai.requests if ROLE in prompt_sent(b)][-1]
    assert "the documents on the user's computers" in prompt_sent(request)
    assert "documents on the user's Mac" not in prompt_sent(request)


def test_beside_a_mac_a_reading_after_the_computers_were_away_names_both(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True)

    back = _documents_back_after_a_night_away(client, fake_openai, clock)

    assert "the user's computers were away when the last reading ran and are back" in back
    assert "the Mac was away" not in back
    assert _headings("documents") == ["Rolodex reading of the documents on the user's computers"]
    assert ended("first_fill") == ["completed"], "the documents aren't read back again"


def test_beside_a_mac_a_changed_document_is_on_one_of_the_users_computers(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True)
    config.save_rep_timezone("UTC")
    folders = MacFolders()
    folders.add(
        "~/Desktop/Call notes.txt", b"$87,500, two weeks", changed=clock.now.timestamp() - 86_400
    )
    _fill_done(fake_openai, DONE_WHAT, DOCUMENTS_DONE)
    with mac_on_the_line(client, "mac_files") as mac, mac.serving(folders):
        connect_crm("dana@example.com")
        wait_until(lambda: ended("first_fill") == ["completed"])
        clock.now = datetime(2026, 10, 9, 4, 0, tzinfo=UTC)
        quiet()

        edited = datetime(2026, 10, 9, 4, 20, tzinfo=UTC).timestamp()
        folders.change("~/Desktop/Call notes.txt", b"$92,000, three weeks", changed=edited)
        fake_openai.reply("Read the edited call notes.")
        clock.now = datetime(2026, 10, 9, 5, 0, tzinfo=UTC)
        wait_until(lambda: ended("documents") == ["completed"])

    changed = readings(fake_openai)[-1]
    assert "a document on one of the user's computers changed" in changed
    assert "on the Mac" not in changed
    assert ended("first_fill") == ["completed"], "the documents aren't read back again"


def test_on_a_mac_alone_the_documents_reading_says_the_mac(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    back = _documents_back_after_a_night_away(client, fake_openai, clock)

    assert "the user's documents: the Mac was away when the last reading ran and is back." in back
    assert _headings("documents") == ["Rolodex reading of the Mac's documents"]
