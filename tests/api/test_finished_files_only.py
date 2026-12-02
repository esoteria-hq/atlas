"""What Atlas did lists the file a chat finished with, never the working copies it made on the way
(.scratch/verification-2026-11-03/issues/76-what-atlas-did-one-page-small-changes.md): the files a
chat sent the user are its finished ones; work that sent none keeps the newest of each name."""

from contextlib import closing
from typing import Any

import pytest

from atlas.store import published_files, trail
from atlas.store.db import connect
from tests.api import trail_records as seed
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call

NOW = 1_793_000_000.0


class _NoCloudComputer:
    def client(self) -> None:
        return None


@pytest.fixture
def fake_cloud_computer() -> Any:
    return _NoCloudComputer()


def _chat(body: Json) -> bool:
    return not is_side_call(body)


def _document(name: str, words: str) -> Json:
    return {"name": name, "blocks": [{"text": words}]}


def _attach(name: str) -> Any:
    def attachment(_: Json) -> Json:
        with closing(connect()) as database:
            made = next(f for f in published_files.list_files(database) if f.name == name)
        return {"type": "attachment", "url": made.id}

    return attachment


def _written() -> list[str]:
    with closing(connect()) as database:
        return [entry.text for entry in trail.files(database)]


def test_only_the_file_the_chat_sent_is_written_for_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-11-04 a PDF chat left inspect.pdf, a -v2 and its .html beside the finished PDF.
    for name, words in [
        ("inspect.docx", "Looking."),
        ("Checklist-v2.docx", "Five points."),
        ("Checklist.docx", "Five short points."),
    ]:
        fake_openai.reply(ToolCall("WriteDocument", _document(name, words)), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", _attach("Checklist.docx")), when=_chat)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here it is.", "end_turn": True}), when=_chat
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make me a one-page follow-up checklist")

    assert _written() == ["Checklist.docx"]


def test_work_that_sent_nothing_keeps_the_newest_of_each_name() -> None:
    with closing(connect()) as database:
        session = seed.chat(database, "Territory", now=NOW)
        seed.published(database, session, "territory.pdf", now=NOW - 120)
        newest = seed.published(database, session, "territory.pdf", now=NOW - 60)
        seed.published(database, session, "accounts.csv", now=NOW)

        made = trail.files(database)

    assert [(entry.text, entry.id) for entry in made] == [
        ("accounts.csv", made[0].id),
        ("territory.pdf", f"file:{newest}"),
    ]
