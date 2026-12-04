"""Meeting preparations as the calendar changes, through authenticated engine calls."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.loop_passes import brief_passes
from tests.api.rpc import Rpc
from tests.api.test_briefs import app_options as app_options
from tests.api.test_briefs import wait_documents, wait_new_document
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent
from tests.waits import HANG_GUARD, until


def test_a_meetings_brief_loads_the_current_personal_workflow(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import base64
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        ),
        Event(
            "globex",
            "Globex call",
            datetime(2026, 10, 11, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 11, 16, 1, tzinfo=UTC),
        ),
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    [first] = wait_documents(rpc, 1)
    assert first["kind"] == "pre"
    assert first["skill_id"] == "bundled:meeting-brief"
    content = (
        "---\nname: meeting-brief\ndescription: CRM-only preparation\n"
        "sources: [crm]\n---\nRead CRM only. Never read Slack. Return only "
        "risks."
    )
    rpc.call("skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}})
    fake_openai.reply("Globex risks from CRM.")
    clock.now = datetime(2026, 10, 11, 14, 1, tzinfo=UTC)
    second = wait_new_document(rpc, {first["id"]})
    assert second["skill_id"] == "personal:meeting-brief"
    assert "Return only risks" in prompt_sent(fake_openai.requests[-1])


def test_a_brief_written_within_the_hour_before_its_meeting_isnt_refreshed(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    # Live 2026-10-20 a meeting set up 34 minutes ahead was briefed, then rewritten 4 minutes on.
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 0, tzinfo=UTC),
            datetime(2026, 10, 10, 15, 30, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 26, tzinfo=UTC)
    [first] = wait_documents(rpc, 1)
    asked = len(fake_openai.requests)

    clock.now = datetime(2026, 10, 10, 14, 31, tzinfo=UTC)
    time.sleep(1)

    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [first["id"]]
    assert len(fake_openai.requests) == asked


def test_a_brief_that_fails_is_not_started_again_by_itself(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Live 2026-10-25 a failed refresh started again about once a second until its meeting.
    from datetime import UTC, datetime, timedelta

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    for _ in range(3):
        fake_openai.fail(400, message="The request was refused.")

    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    passes = brief_passes(monkeypatch, "premeetings")
    until(lambda: len(fake_openai.requests) > 0)
    for _ in range(4):
        clock.now += timedelta(seconds=30)
        passes.wait()  # whole passes of the brief loop, each seeing the clock moved

    assert len(fake_openai.requests) == 1
    assert rpc.call("document.list")["documents"] == []


def test_cancelled_meeting_hides_its_preparation_and_starts_no_other(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
        Event(
            "cancel",
            "Cancelled call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation before cancellation.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    doc = wait_documents(rpc, 1)[0]
    fake_google.calendar("user@example.com").cancel("cancel")
    clock.now = datetime(2026, 10, 10, 14, 31, tzinfo=UTC)
    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end and rpc.call("document.get", {"id": doc["id"]})["document"]:
        time.sleep(0.05)
    assert rpc.call("document.get", {"id": doc["id"]})["document"] is None
    assert rpc.call("document.list")["documents"] == []
    assert len(fake_openai.requests) == 1


def test_only_accepted_invites_are_prepared_automatically_but_the_rep_can_ask(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import UTC, datetime, timedelta

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    start = datetime(2026, 10, 10, 15, 1, tzinfo=UTC)
    fake_google.calendar("user@example.com").add(
        *(
            Event(
                answer,
                answer.title() + " call",
                start,
                start + timedelta(hours=1),
                [("user@example.com", answer)],
                "buyer@acme.com",
            )
            for answer in ("tentative", "needsAction", "accepted")
        )
    )
    fake_openai.reply("Preparation for the accepted call.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    prepared = wait_documents(rpc, 1)[0]
    runs = next(r["runs"] for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:pre")
    assert len(runs) == 1
    assert rpc.call("meeting.get", {"meeting_id": prepared["meeting_id"]})["meeting"]["accepted"]
    maybe = next(
        m
        for m in rpc.call(
            "calendar.list",
            {"start": clock.now.isoformat(), "end": (clock.now + timedelta(days=2)).isoformat()},
        )["meetings"]
        if m["title"] == "Tentative call"
    )
    fake_openai.reply("Preparation the user asked for.")
    run = rpc.call("brief.generate", {"kind": "pre", "meeting_id": maybe["id"]})
    assert wait_new_document(rpc, {prepared["id"]})["task_id"] == run["task_id"]


def test_moving_a_meeting_back_to_its_old_time_creates_a_fresh_edition(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import UTC, datetime, timedelta

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    start = datetime(2026, 10, 10, 15, 1, tzinfo=UTC)
    box = fake_google.calendar("user@example.com")
    box.add(Event("move", "Buyer call", start, start + timedelta(hours=1)))
    fake_openai.reply("Original preparation.")
    clock.now = start - timedelta(minutes=59)
    original = wait_documents(rpc, 1)[0]
    box.move("move", start + timedelta(hours=2), start + timedelta(hours=3))
    clock.now += timedelta(minutes=1)
    wait_listed(rpc, [])
    box.move("move", start, start + timedelta(hours=1))
    fake_openai.reply("New preparation after moving back.")
    clock.now += timedelta(minutes=1)
    back = wait_new_document(rpc, {original["id"]})
    assert back["id"] != original["id"]


def wait_listed(rpc: Rpc, ids: list[str]) -> None:
    import time

    end = time.monotonic() + HANG_GUARD
    while [d["id"] for d in rpc.call("document.list")["documents"]] != ids:
        assert time.monotonic() < end, rpc.call("document.list")["documents"]
        time.sleep(0.05)


def test_on_demand_preparation_refuses_a_cancelled_live_invite(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import timedelta

    from tests.api.google_accounts import connect_google
    from tests.api.rpc import RpcError
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False, "pre": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    box = fake_google.calendar("user@example.com")
    box.add(
        Event(
            "cancel-request",
            "Buyer call",
            clock.now + timedelta(hours=1),
            clock.now + timedelta(hours=2),
        )
    )
    meeting = rpc.call(
        "calendar.list",
        {"start": clock.now.isoformat(), "end": (clock.now + timedelta(days=1)).isoformat()},
    )["meetings"][0]
    box.cancel("cancel-request")
    with pytest.raises(RpcError):
        rpc.call("brief.generate", {"kind": "pre", "meeting_id": meeting["id"]})
    assert not fake_openai.requests


def brief_cards(rpc: Rpc) -> list[dict[str, Any]]:
    return [
        c for c in rpc.call("execution.list")["cards"] if c["origin"]["id"].startswith("brief:")
    ]


def test_a_meeting_keeps_one_brief_card_on_home_until_it_ends(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from datetime import UTC, datetime

    from tests.api.google_accounts import connect_google
    from tests.fakes.google_calendar import Event

    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    brief = wait_documents(rpc, 1)[0]

    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = brief_cards(rpc)
        if len(cards) == 1 and cards[0]["task"]["id"] == brief["task_id"]:
            break
        assert time.monotonic() < deadline, cards
        time.sleep(0.05)

    clock.now = datetime(2026, 10, 10, 16, 2, tzinfo=UTC)
    assert brief_cards(rpc) == []
