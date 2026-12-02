"""Every document Atlas makes reaches Documents (.scratch/home-today-output/issues/10): a
Subagent's file is listed under the work at the root of its task, and a file made while the user
discussed a card under that card's work, each with that work's kind, window and name; a Canvas is
listed under its title, once however many versions it has. Page asks and Compose still add
none."""

import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas.store.db import connect, transaction
from tests.api.document_records import (
    atlas_s_own_work,
    canvas,
    canvas_version,
    card_of_run,
    discussion_of,
    helper_of,
    published,
    routine,
    run_of,
    work,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

MADE = datetime(2026, 11, 4, 6, 0, tzinfo=UTC)


def listed(rpc: Rpc) -> dict[str, dict[str, object]]:
    return {document["id"]: document for document in rpc.call("document.list")["documents"]}


def test_a_subagents_file_is_listed_under_the_chat_that_started_it(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    chat = work("chat", "Q4 board prep", MADE)
    deck = published(helper_of(helper_of(chat, MADE), MADE), "Board deck.pptx", MADE)
    shown = listed(rpc)[deck]
    assert (shown["kind"], shown["made_in"], shown["title"]) == (
        "document",
        "Q4 board prep",
        "Board deck",
    )
    assert shown["read_at"] is not None
    assert shown["session_id"] == chat.session_id
    clock.now = MADE + timedelta(days=29)
    assert deck in listed(rpc)


def test_a_subagents_file_is_listed_under_its_routine_and_atlas_s_own_work(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    pipeline = routine("Pipeline check", MADE)
    run = run_of(pipeline, MADE)
    report = published(helper_of(run, MADE), "Stalled deals.md", MADE, "# Stalled deals\n")
    noticed = atlas_s_own_work("Globex went quiet", MADE)
    own = published(helper_of(noticed, MADE), "Globex timeline.md", MADE)
    shown = listed(rpc)
    assert (shown[report]["kind"], shown[report]["made_in"], shown[report]["routine_id"]) == (
        "routine",
        "Pipeline check",
        pipeline,
    )
    assert shown[report]["task_id"] == run.id
    assert shown[report]["read_at"] is None
    assert (shown[own]["kind"], shown[own]["made_in"], shown[own]["task_id"]) == (
        "atlas",
        "Globex went quiet",
        noticed.id,
    )
    clock.now = MADE + timedelta(days=8)
    assert not {report, own} & set(listed(rpc))


def test_a_file_made_while_the_user_discussed_a_card_is_listed_under_its_cards_work(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    pipeline = routine("Pipeline check", MADE)
    run = run_of(pipeline, MADE)
    card_of_run(run, pipeline, MADE)
    asked_of_run = discussion_of(run, MADE)
    report = published(asked_of_run, "One-pager.docx", MADE)
    noticed = atlas_s_own_work("Globex went quiet", MADE)
    own = published(helper_of(discussion_of(noticed, MADE), MADE), "Globex plan.md", MADE)
    shown = listed(rpc)
    assert (shown[report]["kind"], shown[report]["made_in"]) == ("routine", "Pipeline check")
    assert (shown[own]["kind"], shown[own]["made_in"]) == ("atlas", "Globex went quiet")


def test_a_name_made_again_by_a_subagent_is_listed_once_the_newest(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    chat = work("chat", "Q4 board prep", MADE)
    first = published(chat, "Board deck.pptx", MADE, "first")
    newest = published(helper_of(chat, MADE), "Board deck.pptx", MADE + timedelta(hours=1), "2")
    shown = listed(rpc)
    assert newest in shown and first not in shown


def test_a_canvas_is_listed_by_its_title_once_its_newest_version(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    chat = work("chat", "Dashboard creation", MADE)
    first = canvas(chat, "Pipeline dashboard", MADE)
    with closing(connect()) as database:
        (canvas_id,) = database.execute(
            "SELECT canvas_id FROM canvas_versions WHERE file_id=?", (first,)
        ).fetchone()
    later = MADE + timedelta(hours=1)
    # A routine rewriting the chat's Canvas under a new title is still that one Canvas.
    run = run_of(routine("Pipeline check", MADE), later)
    newest = canvas_version(run, canvas_id, "Q4 pipeline", later)
    shown = listed(rpc)
    assert first not in shown
    assert shown[newest]["title"] == "Q4 pipeline"
    assert shown[newest]["file_name"] == "Q4 pipeline.canvas.tsx"
    # A Canvas is a page, like a web page, which the desktop draws with the dashboard icon.
    page = published(chat, "IPL dashboard.html", later)
    notes = published(chat, "Notes.md", later)
    assert (shown[newest]["page"], listed(rpc)[page]["page"], listed(rpc)[notes]["page"]) == (
        True,
        True,
        False,
    )
    assert rpc.call("document.get", {"id": first})["document"]["title"] == "Q4 pipeline"


def test_a_subagent_under_a_page_ask_or_compose_adds_no_document(
    rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = MADE
    spoken = published(helper_of(work("compose", "Said over Atlas", MADE), MADE), "N.md", MADE)
    asked = work("chat", "Ask about Acme", MADE)
    with closing(connect()) as database, transaction(database):
        database.execute(
            "INSERT INTO page_asks(kind,page_id,session_id) VALUES('person',?,?)",
            (uuid.uuid4().hex, asked.session_id),
        )
    on_a_page = published(helper_of(asked, MADE), "N.md", MADE)
    assert not {spoken, on_a_page} & set(listed(rpc))
