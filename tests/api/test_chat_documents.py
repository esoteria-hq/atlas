"""A document Atlas made in one of the user's chats and sent the user is in Documents
(`.scratch/documents/spec.md`): a PDF, Office, Markdown, text or web-page file, never a picture or
media nor a draft made on the way, read from the moment it is sent, the newest copy of a name per
chat only, listed thirty days and never deleted. Work that isn't one of the user's chats (Compose,
a page's ask, a brief's own session, an event) adds none."""

import uuid
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime

from atlas import config
from atlas.store import published_files
from atlas.store.db import connect, transaction
from tests.api.document_records import brief, helper_of, published, work
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

MADE = datetime(2026, 10, 9, 6, 0, tzinfo=UTC)


def listed(rpc: Rpc) -> dict[str, dict[str, object]]:
    return {document["id"]: document for document in rpc.call("document.list")["documents"]}


def test_a_document_atlas_made_in_a_chat_is_listed_read_with_its_chats_name(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    clock.now = MADE
    chat = work("chat", "Dashboard creation", MADE)
    page = published(chat, "IPL dashboard.html", MADE, "<!doctype html><title>IPL</title>")
    plan = published(chat, "Territory plan.docx", MADE)
    picture = published(chat, "Chart.png", MADE)
    data = published(chat, "Seasons.json", MADE)
    # A CSV the user asked for is a table to read, as a spreadsheet is (live 2026-11-03 a chat's
    # Rolodex CSV was missing from Documents).
    table = published(chat, "Rolodex people.csv", MADE)
    shown = listed(rpc)
    assert page in shown and plan in shown and table in shown
    assert picture not in shown and data not in shown
    assert shown[page]["kind"] == "document"
    assert shown[page]["title"] == "IPL"
    assert shown[page]["made_in"] == "Dashboard creation"
    assert shown[page]["file_id"] == page
    assert shown[page]["for_date"] == "2026-10-09"
    assert shown[page]["read_at"] is not None


def test_a_file_from_work_that_isnt_one_of_the_reps_chats_is_no_chat_document(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    event = published(work("event", "Inbox check", MADE), "Notes.md", MADE)
    spoken = published(work("compose", "Said over Atlas", MADE), "Notes.md", MADE)
    asked = work("chat", "Ask about Acme", MADE)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO page_asks(kind,page_id,session_id) VALUES('person',?,?)",
            (uuid.uuid4().hex, asked.session_id),
        )
    on_a_page = published(asked, "Notes.md", MADE)
    brief_run = brief("morning", for_date="2026-10-09", at=MADE)
    with closing(connect()) as database:
        (session,) = database.execute(
            "SELECT t.session_id FROM briefs b JOIN tasks t ON t.id=b.task_id WHERE b.id=?",
            (brief_run,),
        ).fetchone()
    in_a_brief = published(
        replace(work("chat", "Brief chat", MADE), session_id=session), "N.md", MADE
    )
    assert not {event, spoken, on_a_page, in_a_brief} & set(listed(rpc))


def test_only_the_newest_copy_of_a_name_from_one_chat_is_listed(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    chat = work("chat", "Dashboard creation", MADE)
    first = published(chat, "IPL dashboard.html", MADE, "light")
    later = datetime(2026, 10, 9, 7, 0, tzinfo=UTC)
    newest = published(chat, "IPL dashboard.html", later, "dark")
    other_chat = published(work("chat", "Another chat", MADE), "IPL dashboard.html", MADE, "x")
    shown = listed(rpc)
    assert newest in shown and other_chat in shown
    assert first not in shown


def test_only_the_files_a_chat_sent_the_user_are_listed_never_its_drafts_on_the_way(
    rpc: Rpc, clock: MovableClock
) -> None:
    """Live 2026-11-07 (results-E, E032): one "one-page PDF" ask left 22 trial files in Documents,
    a Subagent's among them, and the line said the user had read them all. Grok Bot keeps scratch
    work in the task's workspace and copies only what it delivers
    (~/code/atlas-studies/grokbot/official-docs/files-and-results.md:133-134)."""
    clock.now = MADE
    chat = work("chat", "Acme one-pager", MADE)
    probes = [published(chat, f"probe-{n}.pdf", MADE, sent=False) for n in "abc"]
    helper = helper_of(chat, MADE)
    helpers_draft = published(helper, "v2-a.pdf", MADE, sent=False)
    plan = published(chat, "Acme plan.pdf", MADE)
    later = datetime(2026, 10, 9, 7, 0, tzinfo=UTC)
    remade = published(chat, "Acme plan.pdf", later, "smaller type", sent=False)

    shown = listed(rpc)

    assert plan in shown
    assert not {*probes, helpers_draft, remade} & set(shown)
    assert [doc["id"] for doc in shown.values() if doc["made_in"] == "Acme one-pager"] == [plan]
    assert shown[plan]["read_at"] is not None


def test_a_doc_or_canvas_a_chat_makes_shows_there_by_itself_and_is_listed(
    rpc: Rpc, clock: MovableClock
) -> None:
    """A Doc's or a Canvas's card shows in its chat as it is made, with no message to carry it;
    a Subagent's stays its own until the chat sends it."""
    clock.now = MADE
    chat = work("chat", "Account plans", MADE)
    page = published(chat, "Acme plan" + published_files.CANVAS, MADE, sent=False)
    helpers = published(
        helper_of(chat, MADE), "Globex plan" + published_files.CANVAS, MADE, sent=False
    )
    shown = listed(rpc)
    assert page in shown
    assert helpers not in shown


def test_a_chat_document_is_listed_thirty_days_and_still_opens_after(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    clock.now = MADE
    plan = published(work("chat", "Planning", MADE), "Territory plan.pdf", MADE)
    clock.now = datetime(2026, 11, 7, 18, 0, tzinfo=UTC)  # 7 Nov, 23:30 in Kolkata: day 30
    assert plan in listed(rpc)
    clock.now = datetime(2026, 11, 7, 18, 31, tzinfo=UTC)  # 8 Nov in Kolkata
    assert plan not in listed(rpc)
    opened = rpc.call("document.get", {"id": plan})["document"]
    assert (opened["kind"], opened["file_id"]) == ("document", plan)


def test_opening_a_chat_document_reads_it_and_keeps_it_read(rpc: Rpc, clock: MovableClock) -> None:
    clock.now = MADE
    plan = published(work("chat", "Planning", MADE), "Territory plan.pdf", MADE)
    stamp = rpc.call("document.read", {"id": plan})["read_at"]
    assert listed(rpc)[plan]["read_at"] == stamp
