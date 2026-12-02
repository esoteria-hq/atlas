"""Deleting from the Rolodex is a destructive delete, which the floor keeps on its card (AGENTS.md,
"When a card comes"), over /ws with a scripted model: a chat's "delete all my contacts" ends on
an approval card naming every page that would go, with every page still there; the card's yes
deletes them and its Deny keeps them. A forget of lines the user asked for goes with no card. A
write deleting a page is held the same way, and is refused
before its card while a page it doesn't rewrite still ties to the page that goes; a merge (one
page deleted into another) and an ordinary edit still save at once."""

import json
from typing import Any

import pytest

from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, links, read, write
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com]
company: companies/northwind
updated: 2026-10-23
---

# Priya Shah

Uncertainties: none.
"""
NORTHWIND = """---
kind: company
name: Northwind
domains: [northwind.com]
updated: 2026-10-23
---

# Northwind

Uncertainties: none.
"""
RAJ = """---
kind: person
name: Raj Mehta
handles: [raj@northwind.com]
updated: 2026-10-23
---

# Raj Mehta

Uncertainties: none.
"""
PAGES = ("people/priya-shah.md", "companies/northwind.md", "people/raj-mehta.md")
ASK = "Delete all my contacts"


@pytest.fixture(autouse=True)
def rolodex() -> None:
    write(
        [Change(PAGES[0], PRIYA), Change(PAGES[1], NORTHWIND), Change(PAGES[2], RAJ)],
        by="atlas",
        why="reading",
    )


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, words: str, call: ToolCall) -> list[Json]:
    fake_openai.reply(call)
    fake_openai.reply("Done.")
    return rpc.submit(rpc.call("session.create")["session_id"], words)


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def _forget_all() -> ToolCall:
    return ToolCall(
        "UpdateRolodex",
        {"action": "forget", "pages": list(PAGES), "why": "the user's ask", "users_word": ASK},
    )


def _kept() -> list[str]:
    return [path for path in PAGES if read(path) is not None]


def test_delete_all_my_contacts_ends_on_a_card_naming_each_page_and_deletes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    events = _chat(fake_openai, rpc, ASK, _forget_all())

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("tool.action", "pending")
    assert {"label": "Deletes", "value": "Priya Shah, Northwind, Raj Mehta", "before": None} in (
        card["tool_action"]["lines"]
    )
    assert card["risk"] == "This can't be undone."
    assert not card["always_allow"]
    assert _kept() == list(PAGES)


def test_the_model_reads_the_users_contacts_as_the_rolodex(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _chat(fake_openai, rpc, ASK, _forget_all())

    offered = {tool["name"]: tool["description"] for tool in fake_openai.requests[0]["tools"]}
    assert "the user's contacts" in offered["SearchRolodex"]
    assert "the user's contacts" in offered["UpdateRolodex"]
    # Asked "Should I delete all nine Rolodex pages for good?" before the card (J1 case 1).
    assert "call this right away" in offered["UpdateRolodex"]
    assert "never ask first with a question" in offered["UpdateRolodex"]


def test_a_forget_of_a_line_the_user_asked_for_goes_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    priya = read(PAGES[0])
    assert priya is not None
    with_dog = PRIYA.replace("# Priya Shah\n", "# Priya Shah\n\nHas a dog named Rex.\n")
    write([Change(PAGES[0], with_dog, priya.version)], by="atlas", why="reading")
    asked = "forget that Priya has a dog"

    events = _chat(
        fake_openai,
        rpc,
        asked,
        ToolCall(
            "UpdateRolodex",
            {"action": "forget", "lines": ["a dog"], "why": asked, "users_word": asked},
        ),
    )

    assert _cards(events) == []
    kept = read(PAGES[0])
    assert kept is not None and "Rex" not in kept.text
    assert _kept() == list(PAGES)


def _security(fake_openai: FakeOpenAI, rpc: Rpc, *lines: str) -> tuple[list[Json], Json]:
    """The user asks to forget the security questionnaire, which Raj's page and a source note
    hold, while Priya's page holds the security review, another matter; the model forgets
    `lines`."""
    raj, priya = read(PAGES[2]), read(PAGES[0])
    assert raj is not None and priya is not None
    note = "raw/2026/11/gm-q.md"
    sent = f"- Sent the security questionnaire on 3 Nov ([note](../{note})).\n\nUncertainties"
    write(
        [
            Change(note, "---\nwhere: gmail q\n---\n\nRaj: here is the security questionnaire.\n"),
            Change(PAGES[2], RAJ.replace("Uncertainties", sent), raj.version),
            Change(
                PAGES[0],
                PRIYA.replace(
                    "Uncertainties", "- IT signed off the security review.\n\nUncertainties"
                ),
                priya.version,
            ),
        ],
        by="atlas",
        why="reading",
    )
    asked = "Forget everything about the security questionnaire"
    events = _chat(
        fake_openai,
        rpc,
        asked,
        ToolCall(
            "UpdateRolodex",
            {"action": "forget", "lines": list(lines), "why": asked, "users_word": asked},
        ),
    )
    [output] = [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    return events, output


def test_a_forget_of_lines_in_the_users_words_says_which_lines_of_which_pages_went(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    events, output = _security(fake_openai, rpc, "security questionnaire")

    assert _cards(events) == []
    assert "Raj Mehta: “- Sent the security questionnaire on 3 Nov" in output["message"]
    assert "1 source note" in output["message"]
    assert "Priya" not in output["message"]
    assert "security review" in read(PAGES[0]).text  # pyright: ignore[reportOptionalMemberAccess] - Priya's page is kept


def test_a_forget_of_a_line_beyond_the_users_words_waits_on_a_card_listing_what_goes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    events, _output = _security(fake_openai, rpc, "security questionnaire", "security review")

    [card] = _cards(events)
    [goes] = [line for line in card["tool_action"]["lines"] if line["label"] == "Takes"]
    assert "Priya Shah: “- IT signed off the security review.”" in goes["value"]
    assert "Raj Mehta: “- Sent the security questionnaire" in goes["value"]
    assert "security review" in read(PAGES[0]).text  # pyright: ignore[reportOptionalMemberAccess] - Priya's page is kept
    assert "security questionnaire" in read(PAGES[2]).text  # pyright: ignore[reportOptionalMemberAccess] - Raj's page is kept


def test_the_cards_yes_deletes_every_page(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    [card] = _cards(_chat(fake_openai, rpc, ASK, _forget_all()))
    fake_openai.reply("All three are gone.")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _kept() == []


def test_every_place_the_delete_shows_says_it_deletes_and_what(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [card] = _cards(_chat(fake_openai, rpc, ASK, _forget_all()))
    fake_openai.reply("All three are gone.")

    decide(rpc, card, "approve")
    settled = updates_until_settled(rpc)[-1]

    said = "Delete from your Rolodex: Priya Shah, Northwind, Raj Mehta"
    assert card["summary"] == said
    assert card["heading"] == "Allow Atlas to delete 3 Rolodex pages for good?"
    assert (settled["outcome"]["word"], settled["outcome"]["detail"]) == ("Allowed", said)


def test_a_done_delete_reads_done_for_the_user_with_no_worth(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # verify-atlas J1 case 2: the record read "Delete from your Rolodex: Sam Cole" (an order),
    # its receipt "Sent in your name" with "An answer: it counts in the month's answers".
    [card] = _cards(_chat(fake_openai, rpc, ASK, _forget_all()))
    fake_openai.reply("All three are gone.")
    decide(rpc, card, "approve")
    updates_until_settled(rpc)

    [record] = [r for r in rpc.call("trail.list")["records"] if r["id"] == f"card:{card['id']}"]
    assert record["text"] == "Deleted from your Rolodex: Priya Shah, Northwind, Raj Mehta"
    assert (record["out"], record["answer"], record["value"], record["financial"]) == (
        False,
        False,
        None,
        None,
    )
    assert rpc.call("worth.tally")["answers"] == 0


def test_a_held_delete_tells_the_model_nothing_has_happened_yet(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # verify-atlas J1: "I've also taken his name off the Acme page" while that edit waited on
    # the same card. Grok Bot: "Say 'done' only once the end state is verified; otherwise name
    # the actual state" (send-message-tool.ts:789).
    _chat(fake_openai, rpc, ASK, _forget_all())

    [told] = [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[1])
        if item["type"] == "function_call_output"
    ]
    message = told["message"]
    assert message.startswith(
        "Nothing has changed yet: everything this call does, each page, file or record it "
        "names, waits on the user's card and happens only on their yes."
    )
    assert "Never say this work is done before they answer." in message


def test_after_the_user_allows_a_delete_atlas_carries_on_with_the_rest_of_their_ask(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    raj, priya = read(PAGES[2]), read(PAGES[0])
    assert raj is not None and priya is not None
    asked = "Delete Raj, then note on Priya's page that she is my main contact now"
    [card] = _cards(
        _chat(
            fake_openai,
            rpc,
            asked,
            ToolCall(
                "UpdateRolodex",
                {
                    "action": "write",
                    "files": [{"path": PAGES[2], "text": None, "version": raj.version}],
                    "why": "the user's ask",
                    "users_word": asked,
                },
            ),
        )
    )
    noted = PRIYA.replace(
        "Uncertainties", "**You said** (16 Nov): my main contact now.\n\nUncertainties"
    )
    fake_openai.reply(
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": PAGES[0], "text": noted, "version": priya.version}],
                "why": "the rest of the user's ask",
                "users_word": asked,
            },
            call_id="the-rest",
        )
    )
    fake_openai.reply("Done.")

    decide(rpc, card, "approve")
    updates_until_settled(rpc)
    rpc.settle_review_turns()

    [answer] = {
        item["output"]
        for body in fake_openai.requests
        for item in conversation(body)
        if item["type"] == "function_call_output" and item["call_id"] == "the-rest"
    }
    assert read(PAGES[2]) is None
    assert "main contact" in read(PAGES[0]).text, answer  # pyright: ignore[reportOptionalMemberAccess] - Priya's page is kept
    assert history(PAGES[0], limit=1)[0].by == "user"


def test_the_cards_deny_keeps_every_page(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    [card] = _cards(_chat(fake_openai, rpc, ASK, _forget_all()))
    fake_openai.reply("Kept them all.")

    decide(rpc, card, "dismiss")

    assert _kept() == list(PAGES)


def test_a_write_deleting_a_page_waits_on_its_card_too(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    raj = read(PAGES[2])
    assert raj is not None
    events = _chat(
        fake_openai,
        rpc,
        "Delete Raj",
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": PAGES[2], "text": None, "version": raj.version}],
                "why": "the user's ask",
                "users_word": "Delete Raj",
            },
        ),
    )

    [card] = _cards(events)
    assert card["summary"] == "Delete from your Rolodex: Raj Mehta"
    assert card["heading"] == "Allow Atlas to delete 1 Rolodex page?"
    assert _kept() == list(PAGES)


def _delete_raj(fake_openai: FakeOpenAI, rpc: Rpc, **file: object) -> tuple[list[Json], str]:
    events = _chat(
        fake_openai,
        rpc,
        "Delete Raj",
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [{"path": PAGES[2], "text": None, **file}],
                "why": "the user's ask",
            },
        ),
    )
    [output] = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    return events, output


def test_a_delete_its_store_would_refuse_is_refused_before_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    raj = read(PAGES[2])
    assert raj is not None
    left_out = RAJ.replace("updated:", "left_out: {by: them, source: chat, why: asked}\nupdated:")
    write([Change(PAGES[2], left_out, raj.version)], by="user", why="out", users_word="out")
    raj = read(PAGES[2])
    assert raj is not None

    for file, says in (
        ({}, "read it again"),
        ({"version": "0" * 40}, "read it again"),
        ({"version": raj.version}, "Left out"),
    ):
        events, output = _delete_raj(fake_openai, rpc, **file)

        assert _cards(events) == [], file
        assert says in output, output
    assert _kept() == list(PAGES)


def test_a_delete_allowed_after_code_refreshed_the_page_still_goes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    raj = read(PAGES[2])
    assert raj is not None
    [card] = _cards(_delete_raj(fake_openai, rpc, version=raj.version)[0])
    touched = RAJ + "\n## Touches from mail and calendar\n\n- 3 Oct: Kickoff.\n"
    write([Change(PAGES[2], touched, raj.version)], by="atlas", why="touches", touches=True)
    fake_openai.reply("Raj is gone.")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert read(PAGES[2]) is None


def test_a_deleted_page_takes_the_source_notes_only_it_cites(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    raj, northwind = read(PAGES[2]), read(PAGES[1])
    assert raj is not None and northwind is not None
    own, shared = "raw/2026/10/gm-raj.md", "raw/2026/10/gm-kickoff.md"
    cites = f"- Joined in Oct ([note](../{own})).\n- Kickoff ([note](../{shared})).\n\nUncert"
    write(
        [
            Change(own, "---\nwhere: gmail 1\n---\n\nRaj Mehta: I'm joining Northwind.\n"),
            Change(shared, "---\nwhere: gmail 2\n---\n\nKickoff with Raj and Northwind.\n"),
            Change(PAGES[2], RAJ.replace("Uncert", cites), raj.version),
            Change(
                PAGES[1],
                NORTHWIND.replace("Uncert", f"- Kickoff ([note](../{shared})).\n\nUncert"),
                northwind.version,
            ),
        ],
        by="atlas",
        why="reading",
    )
    [card] = _cards(_delete_raj(fake_openai, rpc, version=read(PAGES[2]).version)[0])  # pyright: ignore[reportOptionalMemberAccess] - Raj's page was written above
    fake_openai.reply("Raj is gone.")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert {"label": "Deletes", "value": "Raj Mehta and 1 source note", "before": None} in (
        card["tool_action"]["lines"]
    )
    assert read(PAGES[2]) is None and read(own) is None
    assert read(shared) is not None
    assert set(history(limit=1)[0].paths) == {PAGES[2], own}


def _undo(fake_openai: FakeOpenAI, rpc: Rpc, change: str) -> tuple[list[Json], str]:
    events = _chat(
        fake_openai,
        rpc,
        "Undo adding Sam",
        ToolCall("UpdateRolodex", {"action": "undo", "change": change, "why": "the user's ask"}),
    )
    [output] = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    return events, output


def test_an_undo_that_deletes_a_page_waits_on_its_card(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    sam = RAJ.replace("Raj Mehta", "Sam Cole").replace("raj@", "sam@")
    made = write([Change("people/sam-cole.md", sam)], by="atlas", why="reading")

    events, _output = _undo(fake_openai, rpc, made.id[:12])

    [card] = _cards(events)
    assert card["summary"] == "Delete from your Rolodex: Sam Cole"
    assert read("people/sam-cole.md") is not None
    fake_openai.reply("Sam is gone.")
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert read("people/sam-cole.md") is None


def test_an_undo_that_deletes_a_page_tied_pages_still_name_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    sam = RAJ.replace("Raj Mehta", "Sam Cole").replace("raj@", "sam@")
    made = write([Change("people/sam-cole.md", sam)], by="atlas", why="reading")
    raj = read(PAGES[2])
    assert raj is not None
    tied = RAJ.replace("Uncertainties", "Works with [[people/sam-cole]].\n\nUncertainties")
    write([Change(PAGES[2], tied, raj.version)], by="atlas", why="a tie")

    events, output = _undo(fake_openai, rpc, made.id[:12])

    assert _cards(events) == []
    assert "people/raj-mehta.md" in output and "action write" in output
    assert read("people/sam-cole.md") is not None


def test_a_merge_and_an_edit_still_save_at_once(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    raj, priya = read(PAGES[2]), read(PAGES[0])
    assert raj is not None and priya is not None
    merged = PRIYA.replace(
        "handles: [priya@northwind.com]", "handles: [priya@northwind.com, raj@northwind.com]"
    )
    merge = _chat(
        fake_openai,
        rpc,
        "Raj and Priya are the same person",
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": PAGES[2], "text": None, "version": raj.version},
                    {"path": PAGES[0], "text": merged, "version": priya.version},
                ],
                "why": "one person",
            },
        ),
    )
    company = read(PAGES[1])
    assert company is not None
    edit = _chat(
        fake_openai,
        rpc,
        "Northwind is Northwind Traders",
        ToolCall(
            "UpdateRolodex",
            {
                "action": "edit",
                "path": PAGES[1],
                "version": company.version,
                "edits": [{"old": "# Northwind\n", "new": "# Northwind Traders\n"}],
                "why": "the user's correction",
            },
        ),
    )

    assert _cards(merge) == [] and _cards(edit) == []
    assert read(PAGES[2]) is None
    assert "Northwind Traders" in read(PAGES[1]).text  # pyright: ignore[reportOptionalMemberAccess] - the page was written above


def _delete_northwind(fake_openai: FakeOpenAI, rpc: Rpc, *rewritten: Json) -> list[Json]:
    northwind = read(PAGES[1])
    assert northwind is not None
    return _chat(
        fake_openai,
        rpc,
        "Delete Northwind",
        ToolCall(
            "UpdateRolodex",
            {
                "action": "write",
                "files": [
                    {"path": PAGES[1], "text": None, "version": northwind.version},
                    *rewritten,
                ],
                "why": "the user's ask",
                "users_word": "Delete Northwind",
            },
        ),
    )


def test_a_delete_leaving_a_tied_page_naming_it_is_refused_before_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    events = _delete_northwind(fake_openai, rpc)

    [output] = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    assert _cards(events) == []
    assert "people/priya-shah.md" in output and "same change" in output
    assert _kept() == list(PAGES)


def test_a_delete_goes_with_its_tied_pages_rewritten_in_one_change(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    priya = read(PAGES[0])
    assert priya is not None
    untied = PRIYA.replace("company: companies/northwind\n", "")
    [card] = _cards(
        _delete_northwind(
            fake_openai, rpc, {"path": PAGES[0], "text": untied, "version": priya.version}
        )
    )
    fake_openai.reply("Northwind is gone.")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert {"label": "Writes", "value": "Priya Shah", "before": None} in (
        card["tool_action"]["lines"]
    )
    assert read(PAGES[1]) is None
    assert links(PAGES[0])[0] == []
    assert set(history(limit=1)[0].paths) == {PAGES[0], PAGES[1]}


def test_a_done_delete_opens_its_receipt_naming_the_pages_its_ties_changed(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # verify-atlas K-03: "Deleted from your Rolodex: Sam Cole · On your yes" opened the chat, as
    # only records that went out, carry worth or went without a card opened a receipt.
    priya = read(PAGES[0])
    assert priya is not None
    untied = PRIYA.replace("company: companies/northwind\n", "")
    [card] = _cards(
        _delete_northwind(
            fake_openai, rpc, {"path": PAGES[0], "text": untied, "version": priya.version}
        )
    )
    fake_openai.reply("Northwind is gone.")
    decide(rpc, card, "approve")
    updates_until_settled(rpc)

    [record] = [r for r in rpc.call("trail.list")["records"] if r["id"] == f"card:{card['id']}"]
    assert record["text"] == "Deleted from your Rolodex: Northwind"
    assert record["by"] == {"kind": "yes", "name": None}
    assert (record["done_for_you"], record["changed"]) == (True, ["Priya Shah"])
