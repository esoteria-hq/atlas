"""What a Comeback's first Task note says of the Open item that came due: the item itself (its
text, next step, who it waits on and when it is done, each it has) right after why it is due
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import json
import sqlite3
from contextlib import closing
from zoneinfo import ZoneInfo

from atlas.harness import comeback_news
from atlas.store import comebacks, open_items, open_items_file, sessions, tasks
from atlas.store.db import connect
from tests.store.comeback_turns import DUE, came_back, chats_item, sends


def test_the_note_names_the_item_right_after_why_it_is_due() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE + 60)

        told = comeback_news.take(database, turn.id, now=DUE + 60, zone=ZoneInfo("UTC"))

        assert told[0].startswith(f"This run follows up Open item {item.id}.")
        assert told[1] == (
            "The item: “The user is choosing between two hotels for the Lisbon trip.”. "
            "Next: Ask which hotel to book. Waiting on: user. "
            "Done when: A hotel is booked or the user drops it."
        )


def test_an_item_with_no_sources_points_the_comeback_at_what_the_chat_used() -> None:
    # Live re-drive 2026-11-16 (P3 BERG-cb1): "Its sources: none recorded", and the Comeback read
    # nothing and said "Nothing new to say here, so I'm staying quiet."
    with closing(connect()) as database:
        chat, item = chats_item(database)
        turn = came_back(database, chat, item.id, DUE + 60)

        told = comeback_news.take(database, turn.id, now=DUE + 60, zone=ZoneInfo("UTC"))

        assert told[0].endswith(
            "Its sources: none recorded; re-read what this chat used (the pages, files or threads "
            "in its earlier turns)."
        )


def _read(
    database: sqlite3.Connection, turn: tasks.Task, tool: str, arguments: dict[str, str], ok: bool
) -> None:
    """A call of the chat turn `turn` and its result, as its run stores them."""
    call = sessions.ToolCall(f"call-{tool}-{len(str(arguments))}", tool, json.dumps(arguments))
    result = {"text": "…"} if ok else {"error": "No such page."}
    for message in (
        sessions.Message("assistant", "", tool_calls=(call,)),
        sessions.Message("tool", json.dumps(result), tool_call_id=call.call_id, tool_name=tool),
    ):
        sessions.add_message(database, turn.session_id, message, now=DUE - 600, task_id=turn.id)


def test_an_item_with_no_sources_names_what_the_chat_read() -> None:
    # Live run 2026-11-17-00-03-14-6030 (Turku, F6): told only "re-read what this chat used",
    # the Comeback read one of the two hotel pages the chat had read.
    with closing(connect()) as database:
        chat, item = chats_item(database)
        _read(database, chat, "SearchRolodex", {"words": "Turku"}, ok=True)
        _read(database, chat, "ReadRolodexFile", {"path": "companies/turku-grand.md"}, ok=True)
        _read(database, chat, "ReadRolodexFile", {"path": "companies/turku-lofts.md"}, ok=True)
        _read(database, chat, "ReadRolodexFile", {"path": "companies/turku-grand.md"}, ok=True)
        _read(database, chat, "ReadRolodexFile", {"path": "companies/turku-inn.md"}, ok=False)
        _read(database, chat, "WebFetch", {"url": "https://turku-lofts.example/rates"}, ok=True)
        turn = came_back(database, chat, item.id, DUE + 60)

        told = comeback_news.take(database, turn.id, now=DUE + 60, zone=ZoneInfo("UTC"))

        assert told[0].endswith(
            "Its sources: none recorded; re-read each thing this chat read: ReadRolodexFile "
            "companies/turku-lofts.md; ReadRolodexFile companies/turku-grand.md; WebFetch "
            "https://turku-lofts.example/rates."
        )


def test_a_rolodex_page_the_item_names_is_a_page_the_note_names() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        block = open_items_file.parse(
            "## Bergen hotel choice\n"
            "- Done when: The user picks one.\n"
            "- Deadline: none\n"
            "- Opened: 2026-11-17\n"
            "- People: none\n"
            "- Whose move: user\n"
            "- Tracking: active\n"
            "- Next check: none (waiting)\n"
            "- Sources: rolodex · companies/bergen-grand.md; rolodex · companies/bergen-lofts.md\n",
            now=DUE - 60,
        )
        refs = block.values["source_refs"]
        open_items.change(
            database,
            item.id,
            item.revision,
            {"source_refs": refs},
            evidence="Named its pages.",
            task_id=chat.id,
            now=DUE - 60,
        )
        turn = came_back(database, chat, item.id, DUE + 60)

        told = comeback_news.take(database, turn.id, now=DUE + 60, zone=ZoneInfo("UTC"))

        assert told[0].endswith(
            "Its sources: Rolodex page companies/bergen-grand.md; Rolodex page "
            "companies/bergen-lofts.md"
        )


def test_the_note_leaves_out_what_the_item_lacks() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        open_items.change(
            database,
            item.id,
            item.revision,
            {"next": "", "waiting_on": "none", "done_when": "The trip is booked"},
            evidence="Nothing waits on anyone.",
            task_id=chat.id,
            now=DUE - 60,
        )
        turn = came_back(database, chat, item.id, DUE + 60)

        told = comeback_news.take(database, turn.id, now=DUE + 60, zone=ZoneInfo("UTC"))

        assert told[1] == (
            "The item: “The user is choosing between two hotels for the Lisbon trip.”. "
            "Done when: The trip is booked."
        )


def _finished(database: sqlite3.Connection, turn: tasks.Task, now: float) -> None:
    """The Comeback `turn` ended at `now`, and its item's check came due again."""
    assert tasks.finish(database, turn, "completed", now=now)
    item = open_items.get(database, comebacks.item_of(database, turn.id) or "")
    assert item is not None
    again = {"check_at": now + 60, "check_reason": "look again"}
    open_items.change(
        database, item.id, item.revision, again, evidence="Looked.", task_id="", now=now
    )


def test_a_silent_comeback_is_not_counted_as_writing_here() -> None:
    """The one reminder is used up only by writing: rC V2-r3 counted a silent Comeback as one,
    and the next skipped the reminder it never got."""
    with closing(connect()) as database:
        chat, item = chats_item(database)
        silent = came_back(database, chat, item.id, DUE + 60)
        _finished(database, silent, DUE + 120)
        turn = came_back(database, chat, item.id, DUE + 3 * 3600)

        told = comeback_news.take(database, turn.id, now=DUE + 3 * 3600, zone=ZoneInfo("UTC"))

        assert told[2].endswith(
            "You have written here on your own 0 times since then. You last came back here "
            "2 hours ago."
        )


def test_a_comeback_that_spoke_counts_with_its_words() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        spoke = came_back(database, chat, item.id, DUE + 60)
        sends(database, spoke, "The Harbour dropped to €180.", DUE + 90)
        _finished(database, spoke, DUE + 120)
        silent = came_back(database, chat, item.id, DUE + 3600)
        _finished(database, silent, DUE + 3660)
        turn = came_back(database, chat, item.id, DUE + 7200)

        told = comeback_news.take(database, turn.id, now=DUE + 7200, zone=ZoneInfo("UTC"))

        assert told[2].endswith(
            "You have written here on your own 1 time since then; the last time you said: "
            '"The Harbour dropped to €180.". You last came back here 1 hour ago.'
        )


def _due_by(database: sqlite3.Connection, item_id: str, deadline: float) -> None:
    """The item records `deadline`."""
    item = open_items.get(database, item_id)
    assert item is not None
    open_items.change(
        database,
        item.id,
        item.revision,
        {"deadline": deadline},
        evidence="The hold lapses then.",
        task_id="",
        now=DUE - 60,
    )


def test_a_deadline_within_the_hour_is_told_to_say_so_once_now() -> None:
    # Live run 2026-11-17-01-59-13-1892 (Tartu, F12): reminded 63 minutes before the hold ended,
    # it stayed silent 20 minutes before, "I already told them the deadline once".
    with closing(connect()) as database:
        chat, item = chats_item(database)
        _due_by(database, item.id, DUE + 60 + 20 * 60)
        turn = came_back(database, chat, item.id, DUE + 60)

        told = comeback_news.take(database, turn.id, now=DUE + 60, zone=ZoneInfo("UTC"))

        assert told[2] == (
            "Its deadline is Friday, January 15, 2027, 09:21 (UTC, UTC+00:00), 20 minutes from "
            "now: tell them once now."
        )


def test_a_deadline_is_not_told_further_out_or_once_said_within_its_hour() -> None:
    with closing(connect()) as database:
        chat, item = chats_item(database)
        _due_by(database, item.id, DUE + 3 * 3600)
        early = came_back(database, chat, item.id, DUE + 60)
        far = comeback_news.take(database, early.id, now=DUE + 60, zone=ZoneInfo("UTC"))
        sends(database, early, "The hold lapses at noon.", DUE + 120)
        _finished(database, early, DUE + 180)
        # A Comeback inside the last hour that wrote has said it.
        within = came_back(database, chat, item.id, DUE + 2 * 3600 + 600)
        sends(database, within, "One hour left on the hold.", DUE + 2 * 3600 + 630)
        _finished(database, within, DUE + 2 * 3600 + 660)
        later = came_back(database, chat, item.id, DUE + 2 * 3600 + 1800)

        again = comeback_news.take(
            database, later.id, now=DUE + 2 * 3600 + 1800, zone=ZoneInfo("UTC")
        )

        assert not any(line.startswith("Its deadline is") for line in far)
        assert not any(line.startswith("Its deadline is") for line in again)
