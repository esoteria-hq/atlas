"""Asking about a Rolodex page or a document (page.ask, page.history): Atlas answers from that
page's own text, keeps the conversation on the page, and never lists it as an ordinary chat. The
old person screen's asks, by a Rolodex id, find no page."""

import io
from datetime import UTC, datetime
from typing import Any

import docx
import pytest

from atlas import config
from tests.api.document_records import published, routine, run_of, work
from tests.api.rolodex_page_seeds import page as write_page
from tests.api.rpc import Rpc, RpcError
from tests.api.test_briefs import wait_documents
from tests.api.test_ws_notifications import stalls
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, conversation

type Json = dict[str, Any]


def ask_about_page(rpc: Rpc, page: Json, text: str) -> Json:
    accepted = rpc.call("page.ask", {"page": page, "text": text})
    assert accepted["status"] == "streaming"
    complete = rpc.events_until_complete(session_id=accepted["session_id"])[-1]["payload"]
    return {**accepted, "text": complete.get("text", "")}


def dan() -> Json:
    """Dan's Rolodex page, as the ask box names it."""
    write_page(
        "people/dan-ortiz.md",
        "Agreed a pilot in November.",
        name="Dan Ortiz",
        handles=["dan@acme.com"],
    )
    return {"kind": "rolodex", "id": "people/dan-ortiz.md"}


def test_a_rolodex_page_answers_from_its_text_and_keeps_the_conversation(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    page = dan()
    assert rpc.call("page.history", {"page": page}) == {"asks": [], "session_id": None}

    fake_openai.reply("You agreed a pilot in November.")
    answer = ask_about_page(rpc, page, "What did we agree last time?")

    assert answer["text"] == "You agreed a pilot in November."
    sent = str(conversation(fake_openai.requests[-1]))
    assert "Agreed a pilot in November." in sent
    assert "Dan Ortiz" in sent
    history = rpc.call("page.history", {"page": page})
    assert history["asks"] == [
        {"question": "What did we agree last time?", "answer": "You agreed a pilot in November."}
    ]
    assert history["session_id"] == answer["session_id"]
    assert rpc.call("session.list")["sessions"] == []

    fake_openai.reply("Send the pilot terms.")
    again = ask_about_page(rpc, page, "What next?")
    assert again["session_id"] == answer["session_id"]
    assert len(rpc.call("page.history", {"page": page})["asks"]) == 2


def test_an_ask_the_model_cant_answer_tells_the_user_at_once(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.fail(402, message="Insufficient Balance")

    ask_about_page(rpc, dan(), "What did we agree last time?")

    problem = rpc.call("model.health")["problem"]
    assert problem is not None and "out of credit" in problem


def test_a_document_answers_from_its_body_on_its_own_page(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Call Priya at Acme before noon.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    page = {"kind": "document", "id": run["document_id"]}

    fake_openai.reply("Priya, before noon.")
    answer = ask_about_page(rpc, page, "Who do I call first?")

    assert answer["text"] == "Priya, before noon."
    assert "Call Priya at Acme before noon." in str(conversation(fake_openai.requests[-1]))
    assert rpc.call("page.history", {"page": page})["asks"] == [
        {"question": "Who do I call first?", "answer": "Priya, before noon."}
    ]
    other = {"kind": "person", "id": "someone"}
    assert rpc.call("page.history", {"page": other}) == {"asks": [], "session_id": None}
    listed = [session["id"] for session in rpc.call("session.list")["sessions"]]
    assert answer["session_id"] not in listed


MADE = datetime(2026, 11, 6, 15, 0, tzinfo=UTC)


def docx_saying(words: str) -> bytes:
    made = docx.Document()
    made.add_paragraph(words)
    out = io.BytesIO()
    made.save(out)
    return out.getvalue()


@pytest.mark.parametrize(
    ("made_by", "name", "content", "words"),
    [
        (
            "chat",
            "IPL winners.html",
            "<!doctype html><title>IPL winners</title><p>Chennai won five titles.</p>",
            "Chennai won five titles.",
        ),
        ("chat", "Acme proposal.docx", docx_saying("Acme pays 14,000 USD."), "14,000 USD"),
        ("routine", "Pipeline check.md", "# Pipeline check\n\nAcme moved to Proposal.", "Proposal"),
    ],
    # Named, not by their content: the .docx made at collection carries the time it was made, so
    # xdist's workers collecting in different seconds disagreed on the tests' names.
    ids=["chat-html", "chat-docx", "routine-markdown"],
)
def test_every_file_document_answers_from_its_words(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    made_by: str,
    name: str,
    content: str | bytes,
    words: str,
) -> None:
    """Live 2026-11-06: a chat's file, a routine report and a .docx all answered "Atlas cannot
    find this document." (results-D1, D:unmapped:documents:ask-about-a-file)."""
    clock.now = MADE
    task = run_of(routine("Pipeline check", MADE), MADE) if made_by == "routine" else None
    file_id = published(task or work("chat", "Dashboard creation", MADE), name, MADE, content)
    assert file_id in {d["id"] for d in rpc.call("document.list")["documents"]}

    fake_openai.reply("From the document.")
    answer = ask_about_page(rpc, {"kind": "document", "id": file_id}, "What does it say?")

    assert answer["text"] == "From the document."
    sent = str(conversation(fake_openai.requests[-1]))
    assert words in sent
    assert rpc.call("page.history", {"page": {"kind": "document", "id": file_id}})["asks"] == [
        {"question": "What does it say?", "answer": "From the document."}
    ]


@pytest.mark.parametrize(
    ("kind", "page_id"),
    [("person", "nobody"), ("document", "nobody"), ("rolodex", "people/nobody.md")],
)
def test_a_page_atlas_cannot_find_is_refused(rpc: Rpc, kind: str, page_id: str) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("page.ask", {"page": {"kind": kind, "id": page_id}, "text": "Who?"})
    assert refused.value.code == -32602


def test_rolodex_page_work_stuck_is_told(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    page = dan()
    fake_openai.reply("Dan runs operations.")
    ask_about_page(rpc, page, "Who is Dan?")
    assert rpc.call("notification.claim", {"device_id": "away"})["notifications"] == []

    stalls(fake_openai)
    answer = ask_about_page(rpc, page, "What do I owe Dan?")
    notices = rpc.call("notification.claim", {"device_id": "away"})["notifications"]
    assert [n["session_id"] for n in notices] == [answer["session_id"]]


def test_document_work_stuck_is_told_on_that_document(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Call Priya at Acme before noon.")
    run = rpc.call("brief.generate", {"kind": "morning"})
    wait_documents(rpc, 1)
    stalls(fake_openai)
    answer = ask_about_page(rpc, {"kind": "document", "id": run["document_id"]}, "Who first?")
    notices = rpc.call("notification.claim", {"device_id": "away"})["notifications"]
    told = [n for n in notices if n["session_id"] == answer["session_id"]]
    assert told and all(n["document_id"] == run["document_id"] for n in told)


def test_forget_everything_forgets_what_the_rep_asked_on_a_page(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    page = dan()
    fake_openai.reply("You agreed a pilot.")
    ask_about_page(rpc, page, "What did we agree?")

    assert rpc.call("rep.forget")["sessions"] == 1

    assert rpc.call("page.history", {"page": page}) == {"asks": [], "session_id": None}


# The user, 2026-11-06: an answer is a card's tag; a reply in a chat or a page's ask box is no
# record of What Atlas did and none of the month's answers.
def test_an_answer_on_a_page_is_no_record_of_what_atlas_did(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    write_page("people/priya-shah.md", name="Priya Shah", handles=["priya@acme.com"])
    fake_openai.reply("She runs procurement.")
    ask_about_page(rpc, {"kind": "rolodex", "id": "people/priya-shah.md"}, "Who is Priya?")

    records = rpc.call("trail.list", {"before": None})["records"]

    assert not any(record["text"].startswith("Answered") for record in records)
    assert rpc.call("worth.tally")["answers"] == 0
