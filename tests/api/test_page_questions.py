"""What the model reads with a question on a page (page.ask, meeting.ask)."""

import uuid
from contextlib import closing
from typing import Any

from atlas.store.db import connect
from atlas.store.frozen_prompts import freeze_system_prompt
from tests.api.meeting_questions import ask_about_meeting
from tests.api.rolodex_page_seeds import page as write_page
from tests.api.rpc import Rpc
from tests.api.test_meeting_recordings import register
from tests.api.trail_records import chat, ran
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent

type Json = dict[str, Any]

PERSON = "This is a page in People"
DOCUMENT = "This is a document Atlas wrote for the user."
MEETING = "where they differ, go by the transcript"


def _asked(fake_openai: FakeOpenAI) -> tuple[str, str]:
    request = fake_openai.requests[-1]
    said = [item for item in conversation(request) if item.get("role") == "user"]
    return str(prompt_sent(request)), str(said[-1]["content"])


def _ask_page(rpc: Rpc, page: Json, text: str) -> None:
    accepted = rpc.call("page.ask", {"page": page, "text": text})
    rpc.events_until_complete(session_id=accepted["session_id"])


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
