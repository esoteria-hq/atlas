"""Run it now on Atlas's own briefs: the pre-meeting brief prepares the next meeting with outside
guests in the next 7 days (a colleague by their Rolodex page is no outside guest), the write-up
rewrites the latest recorded meeting's, and with nothing to run each says so in a sentence instead
of failing. A brief asked for again while Atlas is still writing it (Run now, `brief.generate`, a
chat's fresh brief) joins that brief instead of writing a second; once it is written, or stuck, a
fresh one is written."""

import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api import brief_request
from atlas.api.contracts.briefs import BriefParams, BriefRunResult
from atlas.connections.reach import Using
from atlas.store import model_holds
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_briefs import wait_new_document
from tests.api.test_meeting_promises import recorded_meeting
from tests.api.test_write_up_actions import PARTS, wait_for, written_up
from tests.api.tool_runs import tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.google_calendar import Event
from tests.fakes.side_calls import is_write_up_parts_call
from tests.waits import HANG_GUARD, until

# When a held brief's model was last tried: later than any test's clock, so no pass tries it again.
NO_RETRY_BEFORE = datetime(2100, 1, 1, tzinfo=UTC).timestamp()


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def meeting(title: str, start: datetime, guest: str) -> Event:
    """An hour's meeting on the rep's calendar with one guest, who accepted."""
    return Event(title, title, start, start + timedelta(hours=1), [(guest, "accepted")])


def test_pre_meeting_run_now_prepares_the_next_meeting_with_outside_guests(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    soon = clock.now + timedelta(days=2)
    fake_google.calendar("rep@example.com").add(
        meeting("Team standup", soon, "ana@example.com"),
        meeting("Acme renewal", soon + timedelta(days=1), "priya@acme.com"),
        meeting("Globex intro", soon + timedelta(days=2), "sam@globex.com"),
    )
    fake_openai.reply("Preparation for the Acme renewal.")

    run = rpc.call("routine.run", {"routine_id": "brief:pre"})

    assert run["status"] == "started"
    brief = wait_new_document(rpc, set())
    assert brief["task_id"] == run["task_id"]
    assert brief["title"] == "Acme renewal"


def test_pre_meeting_run_now_again_replaces_the_meetings_brief_so_it_has_one(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    # Live 2026-10-20 a meeting got two pre-meeting briefs.
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    fake_google.calendar("rep@example.com").add(
        meeting("Acme renewal", clock.now + timedelta(days=3), "priya@acme.com")
    )
    fake_openai.reply("Preparation for the Acme renewal.")
    rpc.call("routine.run", {"routine_id": "brief:pre"})
    first = wait_new_document(rpc, set())

    fake_openai.reply("Fresh preparation for the Acme renewal.")
    again = rpc.call("routine.run", {"routine_id": "brief:pre"})
    assert again["status"] == "started"
    second = wait_new_document(rpc, {first["id"]})

    titles = [d["id"] for d in rpc.call("document.list")["documents"] if d["kind"] == "pre"]
    assert titles == [second["id"]]


def test_pre_meeting_run_now_with_no_outside_meeting_this_week_says_so(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    soon = clock.now + timedelta(days=2)
    later = clock.now + timedelta(days=8)
    fake_google.calendar("rep@example.com").add(
        meeting("Team standup", soon, "ana@example.com"),
        meeting("Acme renewal", later, "priya@acme.com"),
    )

    run = rpc.call("routine.run", {"routine_id": "brief:pre"})

    assert run == {
        "status": "nothing",
        "task_id": None,
        "said": "You have no meeting with outside guests in the next 7 days.",
        "connect": None,
    }
    assert rpc.call("document.list")["documents"] == []
    assert fake_openai.requests == []


def test_a_colleague_by_their_page_is_no_outside_guest(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    write(
        [
            Change(
                "people/sam-lee.md",
                "---\nkind: person\nname: Sam Lee\nhandles: [sam.lee.example@gmail.com]\n"
                "colleague: true\nupdated: 2026-10-08\n---\n\nUncertainties: none.\n",
            )
        ],
        by="atlas",
        why="reading",
    )
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "rep@example.com")
    soon = clock.now + timedelta(days=2)
    fake_google.calendar("rep@example.com").add(
        meeting("Pipeline review", soon, "sam.lee.example@gmail.com"),
        meeting("Acme renewal", soon + timedelta(days=1), "priya@acme.com"),
    )
    fake_openai.reply("Preparation for the Acme renewal.")

    run = rpc.call("routine.run", {"routine_id": "brief:pre"})

    assert run["status"] == "started"
    assert wait_new_document(rpc, set())["title"] == "Acme renewal"


def test_write_up_run_now_rewrites_the_latest_recorded_meeting(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, _, first = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    fake_openai.reply("## Outcome\nThe write-up, written again.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)

    run = rpc.call("routine.run", {"routine_id": "brief:post"})

    assert run["status"] == "started"
    earlier = first["meeting"]["write_up_id"]
    again = wait_for(rpc, meeting_id, lambda r: r["meeting"]["write_up_id"] not in (None, earlier))
    rewrite = rpc.call("document.get", {"id": again["meeting"]["write_up_id"]})["document"]
    assert rewrite["task_id"] == run["task_id"]
    assert any(
        "user asked for this write-up again" in str(prompt_sent(r)) for r in fake_openai.requests
    )
    # Its material says so too: asked for again, not due on its schedule.
    assert any(
        "Post-meeting brief: Acme renewal (asked for again by the user)" in str(r.get("input"))
        for r in fake_openai.requests
    )


def test_write_up_run_now_with_no_recorded_meeting_says_so(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    rpc.call("brief.configure", {"morning": False})

    run = rpc.call("routine.run", {"routine_id": "brief:post"})

    assert run == {
        "status": "nothing",
        "task_id": None,
        "said": "You have no recorded meeting to write up yet.",
        "connect": None,
    }
    assert fake_openai.requests == []


def test_pre_meeting_run_now_without_a_calendar_answers_with_the_connector_to_connect(
    rpc: Rpc,
) -> None:
    rpc.call("brief.configure", {"morning": False})

    run = rpc.call("routine.run", {"routine_id": "brief:pre"})

    assert run["status"] == "nothing"
    assert run["connect"] == "google"
    assert run["said"] == "Connect your calendar so Atlas can find your next meeting."


def test_other_runs_name_no_connector(rpc: Rpc) -> None:
    run = rpc.call("routine.run", {"routine_id": "brief:post"})

    assert (run["status"], run["connect"]) == ("nothing", None)


def morning_briefs(rpc: Rpc) -> list[dict[str, Any]]:
    return [d for d in rpc.call("document.list")["documents"] if d["kind"] == "morning"]


def test_run_now_pressed_again_while_the_morning_brief_is_written_joins_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"morning": False})
    hold = Hold()
    fake_openai.reply(hold, "Today: call Acme first.")
    first = rpc.call("routine.run", {"routine_id": "brief:morning"})
    hold.wait_reached()
    try:
        again = rpc.call("routine.run", {"routine_id": "brief:morning"})
        asked = rpc.call("brief.generate", {"kind": "morning"})
    finally:
        hold.release()

    assert (first["status"], again["status"]) == ("started", "running")
    assert asked["task_id"] == first["task_id"]
    brief = wait_new_document(rpc, set())
    assert [d["id"] for d in morning_briefs(rpc)] == [brief["id"]]
    assert len(fake_openai.requests) == 1


def test_brief_generate_twice_the_first_still_running_writes_one_brief(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"morning": False})
    hold = Hold()
    fake_openai.reply(hold, "Today: call Acme first.")
    first = rpc.call("brief.generate", {"kind": "morning"})
    hold.wait_reached()
    try:
        again = rpc.call("brief.generate", {"kind": "morning"})
    finally:
        hold.release()

    assert again == first
    wait_new_document(rpc, set())
    assert len(morning_briefs(rpc)) == 1


def test_a_meetings_brief_asked_for_twice_the_first_still_running_writes_one(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    # A meeting's Try again (`brief.generate`) pressed again once the first was answered.
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
        meeting("Acme renewal", clock.now + timedelta(days=3), "priya@acme.com")
    )
    meeting_id = rpc.call(
        "calendar.list",
        {"start": clock.now.isoformat(), "end": (clock.now + timedelta(days=4)).isoformat()},
    )["meetings"][0]["id"]
    hold = Hold()
    fake_openai.reply(hold, "Preparation for the Acme renewal.")
    first = rpc.call("brief.generate", {"kind": "pre", "meeting_id": meeting_id})
    hold.wait_reached()
    try:
        again = rpc.call("brief.generate", {"kind": "pre", "meeting_id": meeting_id})
    finally:
        hold.release()

    assert again == first
    assert len(fake_openai.requests) == 1


def test_run_now_while_the_scheduled_morning_brief_runs_joins_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    clock.now = datetime(2026, 10, 10, 18, 28, tzinfo=UTC)
    rpc.call("brief.configure", {"morning_time": "23:59"})
    hold = Hold()
    fake_openai.reply(hold, "Morning at 23:59.")
    clock.now = datetime(2026, 10, 10, 18, 29, tzinfo=UTC)
    hold.wait_reached()
    try:
        again = rpc.call("routine.run", {"routine_id": "brief:morning"})
    finally:
        hold.release()

    assert again["status"] == "running"
    wait_new_document(rpc, set())
    assert len(morning_briefs(rpc)) == 1


def test_run_now_after_the_morning_brief_is_written_writes_a_fresh_one(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"morning": False})
    fake_openai.reply("Today: call Acme first.")
    first = rpc.call("routine.run", {"routine_id": "brief:morning"})
    until(
        lambda: (
            rpc.call("task.list", {"task_id": first["task_id"]})["tasks"][0]["status"]
            == "completed"
        )
    )

    fake_openai.reply("Today: Globex moved up.")
    again = rpc.call("routine.run", {"routine_id": "brief:morning"})

    assert again["status"] == "started"
    assert again["task_id"] != first["task_id"]


def written_morning_brief(rpc: Rpc, fake_openai: FakeOpenAI) -> dict[str, Any]:
    """Today's morning brief, asked for and written: its task and document ids."""
    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"morning": False})
    fake_openai.reply("Today: call Acme first.")
    first = rpc.call("brief.generate", {"kind": "morning"})
    wait_new_document(rpc, set())
    return first


def leave_waiting(
    task_id: str, wait: str, *, body: str | None = None, unwritten: bool = False
) -> None:
    """The brief's run left waiting on `wait`; with `body`, its brief's words become that.
    `unwritten`: the run has no words at all yet, in its brief or its result. Held for the model,
    the model's problem is kept with it, as a real hold keeps it (`model_holds.hold`): work held
    with no problem kept goes on at the next pass (ESO-575)."""
    with closing(connect()) as database:
        if unwritten:
            database.execute("UPDATE briefs SET body='' WHERE task_id=?", (task_id,))
            database.execute("UPDATE tasks SET result='' WHERE id=?", (task_id,))
        if body is not None:
            database.execute("UPDATE briefs SET body=? WHERE task_id=?", (body, task_id))
        database.execute(
            "UPDATE tasks SET status='waiting', wait_reason=? WHERE id=?", (wait, task_id)
        )
        database.commit()
        if wait == model_holds.MODEL:
            model_holds.noted(
                database, "out", cause="out of credit", now=NO_RETRY_BEFORE, raises=False
            )


def fresh_brief_asked_twice(rpc: Rpc, fake_openai: FakeOpenAI) -> str:
    """Run now, then `brief.generate` while that brief is written: Run now starts a brief and
    the request joins it. Its task's id."""
    hold = Hold()
    fake_openai.reply(hold, "Today: Globex moved up.")
    again = rpc.call("routine.run", {"routine_id": "brief:morning"})
    assert again["status"] == "started"
    hold.wait_reached()
    try:
        asked = rpc.call("brief.generate", {"kind": "morning"})
    finally:
        hold.release()
    assert asked["task_id"] == again["task_id"]
    return str(again["task_id"])


@pytest.mark.parametrize("wait", ["stalled", "provider-exhausted", "check-in", "blocked"])
def test_asking_again_for_a_morning_brief_that_got_stuck_writes_a_fresh_one(
    rpc: Rpc, fake_openai: FakeOpenAI, wait: str
) -> None:
    first = written_morning_brief(rpc, fake_openai)
    leave_waiting(first["task_id"], wait, body="")

    assert fresh_brief_asked_twice(rpc, fake_openai) != first["task_id"]


def test_asking_again_for_a_morning_brief_written_while_its_draft_waits_writes_a_fresh_one(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # A brief's run that ended with its words while a draft it made waits on its card is written.
    first = written_morning_brief(rpc, fake_openai)
    leave_waiting(first["task_id"], "approval")

    assert fresh_brief_asked_twice(rpc, fake_openai) != first["task_id"]


@pytest.mark.parametrize("wait", ["approval", "answer"])
def test_asking_again_for_a_morning_brief_waiting_on_the_user_writes_a_fresh_one(
    rpc: Rpc, fake_openai: FakeOpenAI, wait: str
) -> None:
    # Only a chat's own request takes a brief waiting on the user's yes or answer
    # (`brief_request.stands`); Run now and `brief.generate` don't wait on the user.
    first = written_morning_brief(rpc, fake_openai)
    leave_waiting(first["task_id"], wait, unwritten=True)

    assert fresh_brief_asked_twice(rpc, fake_openai) != first["task_id"]


def test_asking_again_for_a_morning_brief_held_for_the_model_joins_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Held while the model can't be called, it goes on by itself once it can (`model_holds`):
    # a second brief beside it would make two.
    first = written_morning_brief(rpc, fake_openai)
    leave_waiting(first["task_id"], "model", unwritten=True)

    again = rpc.call("routine.run", {"routine_id": "brief:morning"})
    asked = rpc.call("brief.generate", {"kind": "morning"})

    assert again["status"] == "running"
    assert asked == first


@pytest.mark.parametrize("wait", ["model", "approval", "answer"])
def test_a_meetings_brief_held_for_the_model_or_waiting_on_the_user_is_being_written(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    wait: str,
) -> None:
    # The meeting page said "Atlas couldn't write this brief." for a brief that will finish.
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
        meeting("Acme renewal", clock.now + timedelta(days=3), "priya@acme.com")
    )
    meeting_id = rpc.call(
        "calendar.list",
        {"start": clock.now.isoformat(), "end": (clock.now + timedelta(days=4)).isoformat()},
    )["meetings"][0]["id"]
    fake_openai.reply("Preparation for the Acme renewal.")
    first = rpc.call("brief.generate", {"kind": "pre", "meeting_id": meeting_id})
    wait_new_document(rpc, set())
    leave_waiting(first["task_id"], wait, unwritten=True)

    read = rpc.call("meeting.get", {"meeting_id": meeting_id})["meeting"]

    assert (read["brief_id"], read["brief_state"]) == (None, "drafting")


@pytest.mark.parametrize("wait", ["model", "approval"])
def test_a_write_up_held_for_the_model_or_waiting_on_the_user_is_being_written(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
    wait: str,
) -> None:
    # A rewrite read as anything but `drafting` threw "Atlas couldn't rewrite it."
    meeting_id, _, _ = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    [write_up] = [d for d in rpc.call("document.list")["documents"] if d["kind"] == "post"]
    leave_waiting(write_up["task_id"], wait, unwritten=True)

    read = rpc.call("meeting.get", {"meeting_id": meeting_id})["meeting"]

    assert read["write_up_state"] == "drafting"


def test_a_write_ups_brief_generate_while_it_is_written_joins_it(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, meeting_transcriber)
    hold = Hold()
    fake_openai.reply(hold, "## Outcome\nThe first write-up.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    hold.wait_reached()
    try:
        asked = rpc.call("brief.generate", {"kind": "post", "meeting_id": meeting_id})
    finally:
        hold.release()

    written = wait_for(rpc, meeting_id, lambda r: r["meeting"]["write_up_id"] is not None)
    assert written["meeting"]["write_up_id"] == asked["document_id"]
    write_ups = [d for d in rpc.call("document.list")["documents"] if d["kind"] == "post"]
    assert [(d["id"], d["task_id"]) for d in write_ups] == [
        (asked["document_id"], asked["task_id"])
    ]


class Joined:
    """Signals once a chat's request for a fresh brief has looked for the one being written."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.looked = threading.Event()
        going = brief_request.going

        async def looked(using: Using, params: BriefParams) -> BriefRunResult | None:
            try:
                return await going(using, params)
            finally:
                self.looked.set()

        monkeypatch.setattr(brief_request, "going", looked)

    def wait(self) -> None:
        assert self.looked.wait(HANG_GUARD), "the chat never asked for its brief"


def chat_asking_for_a_fresh_brief_while_one_is_written(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, hold: Hold
) -> tuple[dict[str, Any], str]:
    """Today's morning brief held before its words, and a chat asking for a fresh one, its
    request made: the brief's ids and the chat's session."""
    config.save_rep_timezone("Asia/Kolkata")
    rpc.call("brief.configure", {"morning": False})
    joined = Joined(monkeypatch)
    fake_openai.reply(hold, "Today: call Acme first.")
    first = rpc.call("brief.generate", {"kind": "morning"})
    hold.wait_reached()
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "morning", "refresh": True}, call_id="fresh")
    )
    fake_openai.reply("Here is your brief.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Give me a fresh morning brief"})
    joined.wait()
    return first, session


def test_a_chat_asking_for_a_fresh_brief_while_one_is_written_gets_that_one(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold = Hold()
    try:
        first, session = chat_asking_for_a_fresh_brief_while_one_is_written(
            rpc, fake_openai, monkeypatch, hold
        )
    finally:
        hold.release()
    rpc.events_until_complete(session_id=session)

    fresh = tool_output(fake_openai, "fresh")
    assert (fresh["task_id"], fresh["document_id"]) == (first["task_id"], first["document_id"])
    assert (fresh["status"], fresh["body"]) == ("completed", "Today: call Acme first.")
    assert [d["id"] for d in morning_briefs(rpc)] == [first["document_id"]]


def test_stopping_a_chat_that_joined_the_brief_being_written_leaves_the_brief(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold = Hold()
    try:
        first, session = chat_asking_for_a_fresh_brief_while_one_is_written(
            rpc, fake_openai, monkeypatch, hold
        )
        stopped = rpc.call("session.interrupt", {"session_id": session})
        rpc.events_until_complete(session_id=session)
    finally:
        hold.release()

    assert stopped == {"status": "interrupted"}
    assert wait_new_document(rpc, set())["id"] == first["document_id"]
    brief = rpc.call("document.get", {"id": first["document_id"]})["document"]
    assert brief["body"] == "Today: call Acme first."
    task = rpc.call("task.list", {"task_id": first["task_id"]})["tasks"][0]
    assert task["status"] == "completed"
