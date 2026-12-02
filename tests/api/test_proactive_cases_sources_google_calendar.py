"""Proof suite, sources: Google Calendar's push channel, each notice verified or refused, and the
rows and Wake-ups it leaves (docs/specs/2026-10-15-atlas-event-workflows.md)."""

import json
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.proactive_cases_sources import (
    Outcome,
    check,
    heard,
    nothing_on_its_way,
    rows_of,
    spare_replies,
    wake_up_tasks,
)
from tests.api.proactive_cases_sources_google import CALENDAR, Channel
from tests.api.proactive_cases_sources_google import app_options as app_options
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until


@pytest.mark.parametrize(("sends", "before", "outcome"), rows_of(CALENDAR))
def test_a_google_calendar_channel_notice(
    sends: tuple[Channel, ...],
    before: str,
    outcome: Outcome,
    rpc: Rpc,
    browser: TestClient,
    fake_google: Any,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.api.test_google_events import ROUTE as GOOGLE_ROUTE
    from tests.api.test_google_events import calendar_read
    from tests.api.test_google_events import configured as google_configured
    from tests.fakes.google_calendar import Event

    fake_google.calendar("rep@acme.com").add(  # allow-word: rep
        Event("watched", "Buyer call", clock() + timedelta(hours=4), clock() + timedelta(hours=5))
    )
    account = google_configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/calendar/v3/calendars/primary/events/watch",
        {
            "resourceId": "calendar-resource",
            "expiration": str(int((clock().timestamp() + 86400) * 1000)),
        },
    )
    binding_file = paths.credentials_dir() / ("google-event-" + GOOGLE_ROUTE + ".json")
    binding = json.loads(binding_file.read_text())
    binding["callback_url"] = "https://atlas.example/events/google/" + GOOGLE_ROUTE
    binding_file.write_text(json.dumps(binding))
    [watch] = until(
        lambda: [
            call.body
            for call in fake_google.calls("www.googleapis.com")
            if call.url.path.endswith("/events/watch")
        ][:1]
    )
    nothing_on_its_way(rpc, fake_openai)
    if before == "removed":
        rpc.call("connection.remove", {"connection_id": account})
    woken, asked = wake_up_tasks(), len(fake_openai.requests)
    spare_replies(fake_openai, len(sends))
    for number, (send, expected) in enumerate(zip(sends, outcome.heard, strict=True)):
        if send.move:
            fake_google.calendar("rep@acme.com").move(  # allow-word: rep
                "watched",
                clock() + timedelta(hours=6 + number),
                clock() + timedelta(hours=7 + number),
            )
        headers = {
            "X-Goog-Channel-Id": send.channel or watch["id"],
            "X-Goog-Channel-Token": send.token or watch["token"],
            "X-Goog-Resource-Id": send.resource_id,
            "X-Goog-Message-Number": send.number,
            "X-Goog-Resource-State": send.state,
        }
        heard(browser.post("/events/google/" + GOOGLE_ROUTE, headers=headers), expected)
    check(rpc, fake_openai, "google.calendar", outcome, woken_before=woken, requests_before=asked)
