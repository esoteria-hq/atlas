"""The Rolodex and the Mac's folders."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import files_computer
from atlas.devices.devices import ENGINE_DEVICE_ID
from tests.api.fake_mac import mac_on_the_line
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

type Json = dict[str, Any]

FILES_LOCKED = "Files is on for Rowan's MacBook Pro, but no folder is open to Atlas yet"
FOLDER_TOOLS = {"ListChangedComputerDocuments", "SearchComputerFiles", "ListComputerFolder"}
SETTLED = timedelta(minutes=1)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


def test_off_a_mac_the_computers_documents_are_read_back_by_its_own_name(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    files_computer.engine_reads_on("linux")
    fake_openai.reply(log_heading(DONE_WHAT))
    fake_openai.reply("Read back to 2023-10-09.")
    connect_crm("dana@example.com")
    wait_until(lambda: ended("first_fill") == ["completed"])
    quiet()

    fake_openai.reply("Read the documents.")
    clock.now = datetime(2026, 10, 9, 4, 0, tzinfo=UTC)
    with mac_on_the_line(
        client, "mac_files", device_id=ENGINE_DEVICE_ID, name="framework", platform="linux"
    ):
        wait_until(lambda: ended("first_fill") == ["completed", "completed"])

    documents = readings(fake_openai)[-1]
    assert "`computer documents`: start with what is newest" in documents
    assert "the computer's documents back to" in documents
    request = [b for b in fake_openai.requests if ROLE in prompt_sent(b)][-1]
    assert "the documents on the user's computer" in prompt_sent(request)
    assert "Mac" not in documents
    assert "Mac" not in prompt_sent(request).replace("ListChangedComputerDocuments", "")


def _notes(body: Json) -> str:
    return "\n".join(
        str(item.get("content")) for item in body["input"] if item.get("role") == "developer"
    )


def _last_reading(fake_openai: FakeOpenAI) -> Json:
    return [b for b in fake_openai.requests if ROLE in prompt_sent(b)][-1]


def test_the_macs_documents_wait_for_a_folder_and_are_read_back_once_one_opens(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply(log_heading(DONE_WHAT))
    fake_openai.reply("Read back to 2023-10-09.")
    with mac_on_the_line(client, "mac_files", files_open=[]) as mac:
        connect_crm("dana@example.com")
        wait_until(lambda: ended("first_fill") == ["completed"])
        quiet()
        locked = _last_reading(fake_openai)
        assert "mac documents" not in readings(fake_openai)[0]
        assert not {tool["name"] for tool in locked["tools"]} & FOLDER_TOOLS
        assert FILES_LOCKED in _notes(locked)

        fake_openai.reply("Read the documents.")
        clock.now += timedelta(minutes=1)
        mac.switch("mac_files", files_open=["documents"])
        clock.now += SETTLED
        wait_until(lambda: ended("first_fill") == ["completed", "completed"])
        quiet()

    assert ended("nightly") == [] and ended("documents") == [], "read once, by the first fill"
    assert "`mac documents`: start with what is newest" in readings(fake_openai)[-1]
    opened = _last_reading(fake_openai)
    assert "ListChangedComputerDocuments" in {tool["name"] for tool in opened["tools"]}
    assert "no folder is open" not in _notes(opened)


def test_folders_allowed_one_after_another_are_read_by_one_fill_once_they_stay_open(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply(log_heading(DONE_WHAT))
    fake_openai.reply("Read back to 2023-10-09.")
    with mac_on_the_line(client, "mac_files", files_open=[]) as mac:
        connect_crm("dana@example.com")
        wait_until(lambda: ended("first_fill") == ["completed"])
        quiet()

        fake_openai.reply("Read the documents.")
        clock.now += timedelta(minutes=1)
        mac.switch("mac_files", files_open=["desktop"])
        quiet()
        clock.now += timedelta(seconds=10)
        mac.switch("mac_files", files_open=["desktop", "downloads"])
        quiet()
        assert ended("first_fill") == ["completed"], "no fill while the user is still allowing"

        clock.now += SETTLED
        wait_until(lambda: ended("first_fill") == ["completed", "completed"])
        quiet()

    assert ended("first_fill") == ["completed", "completed"], "one fill reads both folders"


def test_a_folder_allowed_after_the_documents_were_read_back_is_read_whole_once(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply(log_heading(DONE_WHAT))
    fake_openai.reply(log_heading("mac documents: done, back to 2021-10-09"))
    fake_openai.reply("Read back to 2021-10-09.")
    with mac_on_the_line(client, "mac_files", files_open=["desktop", "documents"]) as mac:
        connect_crm("dana@example.com")
        wait_until(lambda: ended("first_fill") == ["completed"])
        quiet()
        assert rpc.call("rolodex.pages")["first_fill"]["done"] is True
        changed = mac.next_ask()
        assert changed["method"] == "files.changed"
        mac.answer(changed, {"files": [], "cursor": None})

        fake_openai.reply("Read the documents in Downloads.")
        clock.now += timedelta(minutes=20)
        mac.switch("mac_files", files_open=["desktop", "documents", "downloads"])
        clock.now += SETTLED
        wait_until(lambda: ended("documents") == ["completed"])
        quiet()
        handed = readings(fake_openai)[-1]
        assert "Downloads" in handed and "~/Downloads" in handed
        assert "Desktop" not in handed, "only the folder no reading read whole"

        mac.switch("mac_files", files_open=["desktop", "documents"])
        quiet()
        mac.switch("mac_files", files_open=["desktop", "documents", "downloads"])
        clock.now += SETTLED
        quiet()
        assert ended("documents") == ["completed"], "switched off and on, it isn't read again"

    with mac_on_the_line(client, "mac_files", files_open=["desktop", "documents", "downloads"]):
        clock.now += SETTLED
        quiet()

    assert ended("documents") == ["completed"], "the Mac back with the same folders reads none"
    assert ended("first_fill") == ["completed"]
