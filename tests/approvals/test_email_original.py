"""Original email HTML drops script elements (including malformed closing tags), Google Calendar
filters only exact/subdomain calendar.google.com addresses, and ambient_decision strips multiline
Markdown comments from Preferences."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import httpx
import pytest

from atlas.api import ambient_decision
from atlas.approvals import email_original
from atlas.connections import mail
from atlas.connections.reach import Reach
from atlas.integrations import google_calendar_reading
from atlas.integrations.mail_types import MailMessage, MailThread


def test_original_email_drops_standard_malformed_and_unclosed_script_tags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = (
        '<p class="lead">Hello &amp; &#39;welcome&#39;</p>'
        "<script>alert(1)</script>"
        "<SCRIPT type='text/javascript'>var a = 1 < 2;</script\t\n bar>"
        "<script src='https://evil.example/x.js'/>"
        "<div>Kept</div>"
        "<script>unclosed()"
    )
    message = MailMessage(
        message_id="m1",
        sender="sender@example.com",
        to="user@example.com",
        cc="",
        date="2026-12-08T10:00:00Z",
        subject="Hi",
        text="Hello",
        attachments=[],
        html=raw,
    )

    async def fake_read_thread(reach: Reach, thread_id: str) -> MailThread:
        return MailThread(thread_id=thread_id, subject="Hi", messages=[message])

    monkeypatch.setattr(mail, "read_thread", fake_read_thread)
    reach = cast(Reach, SimpleNamespace(account="user@example.com"))

    rendered = asyncio.run(email_original.original(reach, "t1", "m1", pictures=False, quoted=True))

    assert '<p class="lead">Hello &amp; &#39;welcome&#39;</p><div>Kept</div>' in rendered.page
    assert "<script" not in rendered.page.lower()
    assert "alert(1)" not in rendered.page
    assert "unclosed()" not in rendered.page


def test_calendar_person_filter_checks_exact_or_subdomain_of_calendar_google_com() -> None:
    payload = {
        "items": [
            {
                "id": "e1",
                "summary": "Sync",
                "start": {"dateTime": "2026-12-08T10:00:00Z"},
                "organizer": {"email": "room@calendar.google.com"},
                "attendees": [
                    {"email": "alice@example.com"},
                    {"email": "alice@mycalendar.google.com"},
                    {"email": "room@group.calendar.google.com"},
                    {"email": "room@calendar.google.com"},
                    {"email": "not-an-email"},
                ],
            }
        ]
    }

    async def fetch() -> list[str]:
        transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            meetings, _ = await google_calendar_reading.meetings_between(
                client, "tok", since=0.0, before=100.0, page_token=None
            )
        assert len(meetings) == 1
        assert meetings[0].organizer is None
        return [a.email for a in meetings[0].attendees]

    assert asyncio.run(fetch()) == ["alice@example.com", "alice@mycalendar.google.com"]


def test_ambient_decision_rules_strips_multiline_markdown_comments(tmp_path: Path) -> None:
    memory = tmp_path / "MEMORY.md"
    memory.write_text(
        "## Preferences\n<!-- line one\nline two -->\n- Keep replies short.\n## Facts\n- Other\n",
        encoding="utf-8",
    )

    assert ambient_decision.rules(memory) == "- Keep replies short."
