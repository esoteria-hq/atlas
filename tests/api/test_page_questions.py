"""What the model reads with a question on a page (page.ask, meeting.ask): one shared set of
instructions with the line for that kind of page, and the page's contents headed with the kind,
when it was read and what was cut for length, then the user's question."""

import uuid
from contextlib import closing
from typing import Any

from atlas import config
from atlas.store.db import connect
from atlas.store.frozen_prompts import freeze_system_prompt
from tests.api.meeting_questions import ask_about_meeting
from tests.api.rolodex_page_seeds import page as write_page
from tests.api.rpc import Rpc
from tests.api.test_meeting_recordings import register
from tests.api.trail_records import chat, ran
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent

type Json = dict[str, Any]

# A line only each kind's instructions carry.
PERSON = "This is a page of the user's Rolodex"
DOCUMENT = "This is a document Atlas wrote for the user."
MEETING = "where they differ, go by the transcript"


def _asked(fake_openai: FakeOpenAI) -> tuple[str, str]:
    """The instructions the page's question was sent with, and the question as the model read
    it."""
    request = fake_openai.requests[-1]
    said = [item for item in conversation(request) if item.get("role") == "user"]
    return str(prompt_sent(request)), str(said[-1]["content"])


def _ask_page(rpc: Rpc, page: Json, text: str) -> None:
    accepted = rpc.call("page.ask", {"page": page, "text": text})
    rpc.events_until_complete(session_id=accepted["session_id"])


def _document(body: str) -> str:
    with closing(connect()) as database:
        session_id = chat(database, None, now=1791558000, source="job")
        task = ran(database, session_id, "Brief", now=1791558000, result=body, trigger="job")
        brief_id = uuid.uuid4().hex
        database.execute(
            "INSERT INTO briefs (id, kind, occurrence, for_date, title, created_at, task_id,"
            " skill_id, skill_version, body) VALUES (?, 'morning', ?, '2026-10-09', 'Morning',"
            " 1791558000, ?, 'morning', '1', ?)",
            (brief_id, brief_id, task.id, body),
        )
        database.commit()
    return brief_id


def _write_ups(meeting_id: str, bodies: list[str]) -> None:
    with closing(connect()) as database:
        for at, body in enumerate(bodies):
            session_id = chat(database, None, now=1791558000 + at, source="job")
            task = ran(database, session_id, "Write up", now=1791558000 + at, trigger="job")
            write_up = uuid.uuid4().hex
            database.execute(
                "INSERT INTO briefs(id,kind,occurrence,meeting_id,for_date,title,created_at,"
                "task_id,skill_id,skill_version,body) VALUES(?,'post',?,?,'2026-10-10','Call',"
                "?,?,'post','1',?)",
                (write_up, write_up, meeting_id, 1791558000 + at, task.id, body),
            )
        database.commit()


def dan() -> Json:
    write_page("people/dan-ortiz.md", name="Dan Ortiz", handles=["dan@acme.com"])
    return {"kind": "rolodex", "id": "people/dan-ortiz.md"}


def test_a_question_on_a_rolodex_page_carries_the_rolodex_line_and_when_the_page_was_read(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    page = dan()
    fake_openai.reply("A pilot.")

    _ask_page(rpc, page, "What did we agree?")

    instructions, read = _asked(fake_openai)
    assert PERSON in instructions
    assert DOCUMENT not in instructions and MEETING not in instructions
    # Follow-ups may go further; the main instructions already set where to look.
    assert "Stay on this page's subject unless the user moves on." in instructions
    assert "Keep the conversation on this page" not in instructions
    assert "(mail, calendar, CRM, documents)" not in instructions
    page, question = read.split("\n\nThe user's question:\n")
    assert page.startswith(
        "The person or company's page, as read at Friday, October 09, 2026, 20:30"
        " (Asia/Kolkata):\n{"
    )
    assert "Dan Ortiz" in page
    assert question.startswith("What did we agree?")


def test_a_documents_page_cut_for_length_says_what_was_cut(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    whole = _document("Call Priya first. " * 1000)
    short = _document("Call Priya first.")
    fake_openai.reply("Priya.")
    fake_openai.reply("Priya.")

    _ask_page(rpc, {"kind": "document", "id": whole}, "Who first?")
    instructions, cut = _asked(fake_openai)
    _ask_page(rpc, {"kind": "document", "id": short}, "Who first?")
    _, uncut = _asked(fake_openai)

    assert DOCUMENT in instructions and PERSON not in instructions
    assert cut.startswith("The document's page, as read at ")
    assert "; shortened: its body to the first 16,000 characters:\n" in cut.split("\n{")[0] + "\n"
    assert uncut.startswith("The document's page, as read at ")
    assert "shortened" not in uncut.split("\n{")[0]


def test_a_meetings_page_carries_the_meeting_line_and_says_which_write_ups_were_left_out(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _, meeting_id = register(rpc)
    _write_ups(meeting_id, ["Oldest.", "Long. " * 2000, "Newer.", "Newest."])
    fake_openai.reply("Nothing was decided.")

    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "What was decided?"})

    instructions, read = _asked(fake_openai)
    assert MEETING in instructions and PERSON not in instructions
    header = read.split("\n{")[0]
    assert header.startswith("The meeting's page, as read at ")
    assert "only the 3 latest of its 4 write-ups" in header
    assert "write-ups cut to their first 8,000 characters" in header
    assert '"Oldest."' not in read
    assert read.split("\n\nThe user's question:\n")[1].startswith("What was decided?")


def test_a_meetings_page_with_nothing_cut_says_nothing_was(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _, meeting_id = register(rpc)
    _write_ups(meeting_id, ["Short."])
    fake_openai.reply("Nothing was decided.")

    ask_about_meeting(rpc, {"meeting_id": meeting_id, "text": "What was decided?"})

    _, read = _asked(fake_openai)
    assert "shortened" not in read.split("\n{")[0]


def test_a_page_chat_made_with_earlier_instructions_is_rebuilt_with_the_current_ones(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    earlier = "Answer the rep's question about this person. Keep the conversation on this page."
    page = dan()
    fake_openai.reply("A pilot.")
    _ask_page(rpc, page, "What did we agree?")
    current, _ = _asked(fake_openai)
    with closing(connect()) as database:
        (session_id,) = database.execute("SELECT session_id FROM page_asks").fetchone()
        database.execute(
            "UPDATE sessions SET instructions=?, prompt_version='an-older-version' WHERE id=?",
            (earlier, session_id),
        )
        freeze_system_prompt(database, session_id, f"An older prompt.\n\n{earlier}")
        database.commit()
    fake_openai.reply("By Friday.")

    _ask_page(rpc, page, "And when?")

    rebuilt, _ = _asked(fake_openai)
    assert rebuilt == current
    assert PERSON in rebuilt and earlier not in rebuilt
