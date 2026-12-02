"""A write deleting a Rolodex page is checked whole before its card, over /ws with a scripted
model: every check its own run would make (the store's and the tool's) refuses it before the card,
so the user's Allow never meets a refusal; and a page it rewrites to drop its tie to the page that
goes is no word of the user's, so it needs no **You said** line (live 2026-11-16: "Delete Leo Grant
from my Rolodex" was allowed, then refused for Brightwater's rewritten words). An undo deleting a
page is checked against the pages as the undo leaves them: a tie the same change wrote goes with
it."""

from typing import Any

import pytest

from atlas.store.rolodex_pages import Change, read, write
from tests.api.rpc import Rpc
from tests.api.test_rolodex_deletes_keep_their_card import NORTHWIND, PAGES, PRIYA, RAJ
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]


@pytest.fixture(autouse=True)
def rolodex() -> None:
    write(
        [Change(PAGES[0], PRIYA), Change(PAGES[1], NORTHWIND), Change(PAGES[2], RAJ)],
        by="atlas",
        why="reading",
    )


def _deleting(
    fake_openai: FakeOpenAI, rpc: Rpc, asked: str, gone: str, *written: tuple[str, str]
) -> tuple[list[Json], str]:
    """The user asks `asked`; the model deletes `gone` with their word, writing `written` (each
    a path and its whole new text) in the same change. The chat's cards and the call's answer."""
    page = read(gone)
    assert page is not None
    files: list[Json] = [{"path": gone, "text": None, "version": page.version}]
    for path, text in written:
        now = read(path)
        assert now is not None
        files.append({"path": path, "text": text, "version": now.version})
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {"action": "write", "files": files, "why": "the user's ask", "users_word": asked},
        )
    )
    fake_openai.reply("Done.")
    events = rpc.submit(rpc.call("session.create")["session_id"], asked)
    [output] = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"], output


def test_a_tied_page_rewritten_without_the_tie_needs_no_you_said_and_the_delete_goes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    untied = PRIYA.replace("company: companies/northwind\n", "").replace(
        "# Priya Shah\n", "# Priya Shah\n\nHer company is no longer kept in this Rolodex.\n"
    )
    cards, _output = _deleting(
        fake_openai, rpc, "Delete Northwind from my Rolodex", PAGES[1], (PAGES[0], untied)
    )
    [card] = cards
    fake_openai.reply("Northwind is gone.")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert read(PAGES[1]) is None
    assert "no longer kept" in read(PAGES[0]).text  # pyright: ignore[reportOptionalMemberAccess] - Priya's page is kept


def test_a_delete_noting_the_users_word_unmarked_on_another_page_is_refused_before_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    asked = "Delete Raj, and Priya is my main contact now"
    noted = PRIYA.replace("Uncertainties", "Main contact now.\n\nUncertainties")

    cards, output = _deleting(fake_openai, rpc, asked, PAGES[2], (PAGES[0], noted))

    assert cards == []
    assert "**You said**" in output
    assert read(PAGES[2]) is not None


def test_a_delete_its_store_would_refuse_for_a_tied_pages_words_is_refused_before_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    untied = PRIYA.replace("company: companies/northwind\n", "").replace("Uncertainties: none.", "")

    cards, output = _deleting(
        fake_openai, rpc, "Delete Northwind from my Rolodex", PAGES[1], (PAGES[0], untied)
    )

    assert cards == []
    assert "Uncertainties" in output
    assert read(PAGES[1]) is not None


def test_an_undo_of_a_page_added_with_its_tie_waits_on_its_card_and_takes_both(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-11-16: "Add Dana Whitfield, CFO at Kestrel" wrote her page and Kestrel's line
    # naming her in one change; "Undo change <id>" was refused, as Kestrel's page names her.
    sam = RAJ.replace("Raj Mehta", "Sam Cole").replace("raj@", "sam@")
    northwind = read(PAGES[1])
    assert northwind is not None
    tied = NORTHWIND.replace("Uncertainties", "- CFO: [[people/sam-cole]].\n\nUncertainties")
    added = write(
        [Change("people/sam-cole.md", sam), Change(PAGES[1], tied, northwind.version)],
        by="user",
        why="Add Sam Cole, CFO at Northwind",
        users_word="Add Sam Cole, CFO at Northwind",
    )
    fake_openai.reply(
        ToolCall("UpdateRolodex", {"action": "undo", "change": added.id[:12], "why": "asked"})
    )
    fake_openai.reply("Done.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "Undo adding Sam")

    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert card["summary"] == "Delete from your Rolodex: Sam Cole"
    fake_openai.reply("Sam is gone.")
    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert settled["status"] == "sent"
    # Live 2026-11-16 (run 2026-11-16-19-56-49-17423): once done it read "Allow Atlas to delete
    # 0 Rolodex pages?", counting the pages still there.
    assert settled["heading"] == "Allow Atlas to delete 1 Rolodex page?"
    assert read("people/sam-cole.md") is None
    assert read(PAGES[1]).text == NORTHWIND  # pyright: ignore[reportOptionalMemberAccess] - Northwind's page is kept


def test_a_delete_card_names_pages_on_its_lines_never_a_file_or_an_empty_takes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-11-16: "Writes: Helix, index.md", and a forget of pages alone read "Takes: No
    # line holds them now."
    index = read("index.md")
    assert index is not None
    forget = {
        "action": "forget",
        "pages": [PAGES[2]],
        "lines": [],
        "why": "asked",
        "users_word": "Forget Raj",
    }
    fake_openai.reply(ToolCall("UpdateRolodex", forget))
    fake_openai.reply("Done.")
    forgotten = rpc.submit(rpc.call("session.create")["session_id"], "Forget Raj")
    untied = PRIYA.replace("company: companies/northwind\n", "")
    cards, _output = _deleting(
        fake_openai,
        rpc,
        "Delete Northwind from my Rolodex",
        PAGES[1],
        (PAGES[0], untied),
        ("index.md", index.text + "\n"),
    )

    [forgets] = [e["payload"]["card"] for e in forgotten if e["type"] == "approval.request"]
    [deletes] = cards
    assert [line["label"] for line in forgets["tool_action"]["lines"]] == ["Deletes", "Why"]
    assert {"label": "Writes", "value": "Priya Shah", "before": None} in (
        deletes["tool_action"]["lines"]
    )
