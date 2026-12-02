"""Atlas finds the files it made in the user's other chats: each with the chat it was made in and
its published id, which every file tool and CopyToCloudComputer take. Sweep prompts G02/G03
(2026-10-21): a chat couldn't see a file another chat made, and "what files do I have?" answered
none while dozens existed."""

from types import SimpleNamespace
from uuid import UUID

import pytest

from atlas.store import published_files
from tests.api.cloud_computers import name_cloud_computer
from tests.api.document_records import published, routine, run_of, work
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def test_a_file_made_in_another_chat_is_found_by_its_name(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.file("work/targets.csv", b"company,arr\nAcme,100\n")
    fake_cloud_computer.file("work/notes.md", b"# notes")
    made = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/targets.csv"})
    run_tool(fake_openai, rpc, "PublishFile", {"path": "work/notes.md"})

    found = run_tool(fake_openai, rpc, "SearchPublishedFiles", {"query": "TARGETS"})

    assert found.step["ok"] is True
    [file] = found.result["files"]
    assert file["published_id"] == made.result["file"]["id"]
    assert file["name"] == "targets.csv"
    assert file["kind"] == "text"
    assert "made_in" in file and "made_at" in file


def test_with_no_query_every_file_made_is_listed_newest_first(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identities = iter([UUID(int=2), UUID(int=1)])
    monkeypatch.setattr(published_files, "uuid", SimpleNamespace(uuid4=lambda: next(identities)))
    name_cloud_computer()
    fake_cloud_computer.file("work/a.csv", b"a")
    fake_cloud_computer.file("work/b.csv", b"b")
    first = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/a.csv"})
    second = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/b.csv"})
    assert first.result["file"]["created_at"] == second.result["file"]["created_at"]

    found = run_tool(fake_openai, rpc, "SearchPublishedFiles", {})

    assert [f["name"] for f in found.result["files"]] == ["b.csv", "a.csv"]


def test_tied_chat_and_routine_files_follow_their_combined_publication_order(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    first = published(work("chat", "First chat", clock.now), "first.csv", clock.now)
    report = published(run_of(routine("Pipeline", clock.now), clock.now), "report.csv", clock.now)
    last = published(work("chat", "Last chat", clock.now), "last.csv", clock.now)

    found = run_tool(fake_openai, rpc, "SearchPublishedFiles", {})

    assert [f["published_id"] for f in found.result["files"]] == [last, report, first]


@pytest.mark.parametrize("source", ["chat", "routine"])
def test_tied_versions_keep_the_last_published_file(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
    source: str,
) -> None:
    identities = iter([UUID(int=2), UUID(int=1)])
    monkeypatch.setattr(published_files, "uuid", SimpleNamespace(uuid4=lambda: next(identities)))
    task = (
        work("chat", "File creation", clock.now)
        if source == "chat"
        else run_of(routine("Pipeline", clock.now), clock.now)
    )
    published(task, "report.csv", clock.now, "original")
    newest = published(task, "report.csv", clock.now, "revised")

    found = run_tool(fake_openai, rpc, "SearchPublishedFiles", {})

    assert [f["published_id"] for f in found.result["files"]] == [newest]
