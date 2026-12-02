"""The post-meeting write-up a ready transcript starts follows the bundled `meeting-write-up`:
topics under bold headings, then a Next Steps list giving each action, its owner and why, with
a routine run's tools whatever the skill's `sources` name, and the follow-up drafted to a card
(docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md). A personal copy of the skill
replaces the whole default (.scratch/skills-upgrade/spec.md, the one merge). A meeting Atlas
didn't record is written up in the chat from the user's own record of it."""

import base64
import hashlib
import json
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from atlas.skills.catalog import load
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.google_calendar import Event
from tests.waits import HANG_GUARD

TOPICS_THEN_NEXT_STEPS = """\
**Pilot Scope**
- Acme starts with the sales team only
  - Support joins once the pilot review passes
**Next Steps**
- Send the quote on Friday (Dana): Acme's budget closes at month end."""


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def write_up_run(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI, *steps: ToolCall | str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Record a call whose transcript is then ready, its run taking `steps`: the write-up kept
    and its run's first request."""
    rpc.call("brief.configure", {"morning": False, "pre": False})
    recording_id = str(uuid4())
    rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": "Acme pilot review",
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T14:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    for step in steps:
        fake_openai.reply(step)
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    end = time.monotonic() + HANG_GUARD
    while not (documents := rpc.call("document.list")["documents"]):
        assert time.monotonic() < end, "no write-up was kept"
        time.sleep(0.05)
    request = next(r for r in fake_openai.requests if "Skill meeting-write-up" in prompt_sent(r))
    return documents[0], request


def answer(fake_openai: FakeOpenAI, call_id: str) -> Any:
    """What the run's call `call_id` gave back to the model."""
    return next(
        json.loads(item["output"])
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )


def test_a_write_up_groups_the_meeting_by_topic_then_lists_next_steps(
    rpc: Rpc,
    client: TestClient,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_transcriber.turns = [
        {"at_sec": 12.5, "speaker": "Dana", "text": "I'll send the quote on Friday."}
    ]

    document, request = write_up_run(
        rpc,
        client,
        fake_openai,
        ToolCall("ReadBriefTranscript", {"offset": 0}, call_id="page"),
        TOPICS_THEN_NEXT_STEPS,
    )

    assert document["skill_id"] == "bundled:meeting-write-up"
    told = prompt_sent(request)
    assert "Put each topic's bold heading on its own line" in told
    assert "End with a **Next Steps** section" in told
    assert "its owner in parentheses, and one line of why" in told
    assert "Never send the full transcript." in told
    assert "**Next Steps**\n- Send the building the new move date (Dana)" in told
    assert "read its remaining pages with ReadBriefTranscript until next_offset is null" in told
    # A figure the machine transcript garbled stays as heard and unsure everywhere it is used,
    # the follow-up too (issue 41 of .scratch/verification-2026-11-03).
    assert "A transcript is speech turned into text by machine" in told
    assert "give it as heard and say it is unsure wherever it appears" in told
    assert "In the Follow-up, leave it for the user to confirm" in told
    assert "I'll send the quote on Friday." in answer(fake_openai, "page")["content"]


def test_a_write_up_of_a_call_on_the_speakers_is_not_told_about_the_audio(
    rpc: Rpc,
    client: TestClient,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    # The meeting's page alone suggests headphones; a write-up is about the call, not its sound.
    meeting_transcriber.speaker_bleed = True

    _, request = write_up_run(rpc, client, fake_openai, TOPICS_THEN_NEXT_STEPS)

    told = json.dumps(request)
    assert "Send the quote on Friday." in told
    assert "speaker_bleed" not in told


def test_a_personal_write_up_replaces_the_default_layout_but_not_the_runs_tools(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI
) -> None:
    content = (
        "---\nname: meeting-write-up\ndescription: Promises only\nsources: [crm]\n---\n"
        "List only the promises made, newest first."
    )
    rpc.call("skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}})

    document, request = write_up_run(
        rpc,
        client,
        fake_openai,
        ToolCall("SearchEmailThreads", {"query": "Acme"}, call_id="mail"),
        "- Dana sends the quote Friday.",
    )

    assert document["skill_id"] == "personal:meeting-write-up"
    told = prompt_sent(request)
    assert "List only the promises made, newest first." in told
    assert "**Next Steps**" not in told
    # This copy's only source is the CRM, but a brief's run has a routine run's tools whatever its
    # skill names (docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md).
    assert "does not exist" not in json.dumps(answer(fake_openai, "mail"))


def test_a_write_up_run_drafts_its_follow_up_to_a_card_that_sends_nothing(
    rpc: Rpc,
    client: TestClient,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    follow_up = {
        "platform": "email",
        "account": "rep@acme.com",
        "to": ["priya@northwind.com"],
        "subject": "Northwind and Acme, 9 October",
        "body": "Thanks for today. Dana sends the quote on Friday.",
    }
    sent_before = len(fake_google.requests)

    write_up_run(
        rpc,
        client,
        fake_openai,
        ToolCall(
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "DraftExternalMessage", "arguments": follow_up},
            call_id="draft",
        ),
        TOPICS_THEN_NEXT_STEPS,
    )

    assert "error" not in answer(fake_openai, "draft")
    # The write-up is kept while its follow-up's card is still on its way to Approvals.
    end = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("approval.list")["cards"]):
        assert time.monotonic() < end, "the follow-up's card never came"
        time.sleep(0.05)
    [card] = cards
    assert "priya@northwind.com" in json.dumps(card)
    assert not [r for r in fake_google.requests[sent_before:] if r.url.path.endswith("/send")]


def test_a_chat_asking_to_write_up_a_meeting_atlas_never_recorded_is_sent_to_the_users_notes(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
        Event(
            "acme",
            "Acme pilot review",
            datetime(2026, 10, 9, 13, tzinfo=UTC),
            datetime(2026, 10, 9, 14, tzinfo=UTC),
            attendees=[("buyer@acme.com", "accepted")],
        )
    )
    clock.now = datetime(2026, 10, 9, 15, tzinfo=UTC)
    [meeting] = rpc.call(
        "calendar.list", {"start": "2026-10-09T00:00:00Z", "end": "2026-10-10T00:00:00Z"}
    )["meetings"]
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "post", "meeting_id": meeting["id"]}, call_id="post")
    )
    fake_openai.reply("Atlas didn't record it; I'll look in your notes.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Write up my Acme pilot review")

    # Not "the transcript is not ready yet": there is no recording to wait for, and the user's own
    # record of the meeting is where its write-up comes from.
    refused = answer(fake_openai, "post")["error"]
    assert "Atlas didn't record this meeting" in refused
    assert "not ready" not in refused
    assert "Records Atlas didn't make" in refused
    assert rpc.call("document.list")["documents"] == []
    # That section sends a meeting with people from outside to Granola's or Gong's notes first,
    # and the write-up says which record it was written from.
    records = load("meeting-write-up")["content"].split("## Records Atlas didn't make")[1]
    assert "references/granola.md" in records
    assert "references/gong.md" in records
    assert "say which record it was written from" in records
