"""Work started from an area page carries its area: `session.create {area, starter}` keeps the
area on the chat, and every listing of what the chat holds says it (`task.list`, `trail.list`,
`artifact.list`, `approval.list`, `session.list`); a chat started anywhere else says none. An
area is never changed once set."""

from contextlib import closing
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import approvals, db
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, in_session

type Json = dict[str, Any]

pytestmark = pytest.mark.usefixtures("streaming_chat")


def _start(fake_openai: FakeOpenAI, rpc: Rpc, **started_from: str) -> str:
    """A chat started as `started_from` says, whose run writes a PDF; its session id."""
    session_id = rpc.call("session.create", started_from)["session_id"]
    fake_openai.reply(
        ToolCall(
            "WriteDocument",
            {"name": "prospects.pdf", "title": "Prospects", "blocks": [{"text": "Ada, CFO."}]},
            call_id="call-1",
        ),
        when=in_session(session_id),
    )
    fake_openai.reply("Done.", when=in_session(session_id))
    rpc.submit(session_id, "Find me VPs of finance at fintechs")
    return session_id


def _card(session_id: str) -> str:
    """A card waiting in the chat."""
    with closing(db.connect()) as database:
        return approvals.create_card(
            database,
            session_id=session_id,
            tool_call_id="call-card",
            connection_id="mac-1",
            account="Maya's Mac",
            kind="notes.append",
            payload={
                "title": "Prospects",
                "folder": "Notes",
                "account": "iCloud",
                "text": "Call Ada on Thursday.",
            },
            summary="Add to Prospects",
            now=1791558000,
        ).id


def _areas(rpc: Rpc, session_id: str) -> dict[str, object]:
    """What each listing says the chat's things' area is."""
    tasks = rpc.call("task.list", {"session_id": session_id})["tasks"]
    files = [
        file
        for file in rpc.call("artifact.list")["files"]
        if session_id in (file["session_id"], file.get("root_session_id"))
    ]
    card_id = _card(session_id)
    card = next(c for c in rpc.call("approval.list")["cards"] if c["id"] == card_id)
    file_ids = {f"file:{file['id']}" for file in files}
    records = [r for r in rpc.call("trail.list")["records"] if r["id"] in file_ids]
    chat = next(s for s in rpc.call("session.list")["sessions"] if s["id"] == session_id)
    assert tasks and files and records, (tasks, files, records)
    return {
        "tasks": {task["area"] for task in tasks},
        "files": {file["area"] for file in files},
        "card": card["area"],
        "trail": {record["area"] for record in records},
        "chat": chat["area"],
    }


def test_work_started_from_an_area_page_says_its_area(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = _start(fake_openai, rpc, area="sales", starter="prospecting")

    assert _areas(rpc, session_id) == {
        "tasks": {"sales"},
        "files": {"sales"},
        "card": "sales",
        "trail": {"sales"},
        "chat": "sales",
    }


def test_work_started_anywhere_else_says_no_area(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = _start(fake_openai, rpc)

    assert _areas(rpc, session_id) == {
        "tasks": {None},
        "files": {None},
        "card": None,
        "trail": {None},
        "chat": None,
    }


def test_a_chats_area_is_never_changed(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = _start(fake_openai, rpc, area="finance", request_key="start-finance")
    again = rpc.call("session.create", {"area": "operations", "request_key": "start-finance"})
    assert again["session_id"] == session_id
    fake_openai.reply("Still on it.", when=in_session(session_id))
    rpc.submit(session_id, "And the overdue ones?")

    assert _areas(rpc, session_id)["chat"] == "finance"


def test_an_area_atlas_does_not_have_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("session.create", {"area": "legal"})
    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
