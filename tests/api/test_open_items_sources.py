"""An Open item says what it is about on its Sources line, and every change goes through its block
(docs/adr/2026-11-03-open-items-are-written-only-as-blocks.md): an email thread the chat read is
named by its id and kept as the source it was read from, an id no tool result gave is refused, the
same heading about the same thread lands on the item it already is, a rewrite never takes a
source off, and a call naming one of the store's old row actions is refused, by either door."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.google_accounts import connect_google
from tests.api.open_item_writes import raw_write
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail

ACCOUNT = "rep@acme.com"

BLOCK = (
    "## Priya needs the order form{id}\n"
    "- Done when: Priya has the signed order form\n"
    "- Deadline: none\n"
    "- Opened: 2026-10-09\n"
    "- People: Priya Shah\n"
    "- Whose move: user\n"
    "- Tracking: active\n"
    "- Next check: 2026-10-12 09:00 (she asked for it by Monday)\n"
    "- Sources: {sources}\n"
)


@pytest.fixture
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    connection_id = connect_google(rpc, browser, fake_google, ACCOUNT)
    fake_google.mailbox(ACCOUNT).add(
        Mail("order-thread", "Priya <priya@acme.com>", "Order form", text="Please send it.")
    )
    return connection_id


def _file() -> str:
    """OPEN_ITEMS.md as it reads now; "" before anything was written."""
    path = paths.open_items_file()
    return path.read_text() if path.exists() else ""


def _outputs(fake_openai: FakeOpenAI) -> list[dict[str, Any]]:
    return [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]


def _read_then_write(fake_openai: FakeOpenAI, rpc: Rpc, session: str, block: str) -> Any:
    """A chat turn that reads Priya's thread, then writes `block`: what the write gave."""
    fake_openai.reply(
        ToolCall("ReadEmailThread", {"account": ACCOUNT, "thread_id": "order-thread"})
    )
    fake_openai.reply(ToolCall("UpdateOpenItems", raw_write(block, "Priya's email.")))
    fake_openai.reply("Tracked.")
    rpc.submit(session, "Keep track of what Priya needs.")
    return _outputs(fake_openai)[-1]


def test_a_thread_the_chat_read_is_named_by_its_id_and_kept_as_its_source(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: str
) -> None:
    session = rpc.call("session.create")["session_id"]

    item = _read_then_write(fake_openai, rpc, session, BLOCK.format(id="", sources="order-thread"))[
        "item"
    ]

    assert item["source_refs"] == [
        {"source": "mail.thread", "connection_id": connected, "resource": "order-thread"}
    ]
    # The file shows it as Atlas copies it back: kind · account · id.
    assert f"- Sources: mail.thread · {connected} · order-thread" in _file()


def test_an_id_no_tool_result_gave_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: str
) -> None:
    session = rpc.call("session.create")["session_id"]

    refused = _read_then_write(
        fake_openai, rpc, session, BLOCK.format(id="", sources="a-thread-nobody-read")
    )

    assert "No email thread you read in this conversation has the id" in refused["error"]
    assert "## Priya needs the order form" not in _file()


def test_the_same_heading_about_the_same_thread_lands_on_the_item_it_already_is(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = _read_then_write(fake_openai, rpc, session, BLOCK.format(id="", sources="order-thread"))

    again = _read_then_write(fake_openai, rpc, session, BLOCK.format(id="", sources="order-thread"))

    assert again["item"]["id"] == first["item"]["id"]
    assert _file().count("## Priya needs the order form") == 1


def test_a_rewrite_never_takes_a_source_off(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = _read_then_write(fake_openai, rpc, session, BLOCK.format(id="", sources="order-thread"))[
        "item"
    ]

    rewritten = _read_then_write(
        fake_openai,
        rpc,
        session,
        BLOCK.format(id=f" (id: {item['id']})", sources="none").replace(
            "Whose move: user", "Whose move: them"
        ),
    )["item"]

    assert rewritten["waiting_on"] == "them"
    assert [ref["resource"] for ref in rewritten["source_refs"]] == ["order-thread"]


@pytest.mark.parametrize("action", ["add", "edit", "advance", "resolve"])
def test_a_call_naming_an_old_row_action_is_refused_by_either_door(
    fake_openai: FakeOpenAI, rpc: Rpc, action: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    old = {"action": action, "text": "Old shape.", "evidence": "An older conversation."}
    fake_openai.reply(ToolCall("UpdateOpenItems", old))
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "UpdateOpenItems", "arguments": old},
        )
    )
    fake_openai.reply("Refused.")

    rpc.submit(session, "Track this the old way.")

    direct, through_the_catalog = _outputs(fake_openai)[-2:]
    assert "read the item, then write its block" in direct["error"]
    assert "error" in through_the_catalog
    assert "Old shape." not in _file()


# Live run 2026-11-17-01-59-13-1892: 11 of 14 chats wrote their hotel pages this way, were refused
# ("it needs kind · account · id"), and wrote the item with no sources.
BERGEN = "rolodex · companies/bergen-grand.md; rolodex · companies/bergen-lofts.md"


def test_a_rolodex_page_is_named_as_the_model_writes_it(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall("UpdateOpenItems", raw_write(BLOCK.format(id="", sources=BERGEN), "Asked."))
    )
    fake_openai.reply("Tracked.")
    rpc.submit(session, "Grand Hotel Bergen or Bergen Lofts? I'll decide in 10 minutes.")

    written = _outputs(fake_openai)[-1]

    assert "error" not in written
    assert [ref["resource"] for ref in written["item"]["source_refs"]] == [
        "companies/bergen-grand.md",
        "companies/bergen-lofts.md",
    ]
    assert f"- Sources: {BERGEN}" in _file()


@pytest.mark.parametrize(
    "written",
    [
        "rolodex · companies · bruges-grand.md",
        "rolodex · company · companies/bruges-grand.md",
        "Rolodex · companies/bruges-grand.md",
    ],
)
def test_a_rolodex_page_written_with_an_account_is_the_same_page(
    fake_openai: FakeOpenAI, rpc: Rpc, written: str
) -> None:
    # The same run's other forms: "rolodex · companies · bruges-grand.md" (Bruges) and
    # "rolodex · company · companies/tallinn-grand.md" (Tallinn).
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall("UpdateOpenItems", raw_write(BLOCK.format(id="", sources=written), "Asked."))
    )
    fake_openai.reply("Tracked.")
    rpc.submit(session, "Grand Hotel Bruges or Bruges Lofts?")

    assert "- Sources: rolodex · companies/bruges-grand.md" in _file()
