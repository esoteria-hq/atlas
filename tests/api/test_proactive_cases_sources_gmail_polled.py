"""Proof suite, sources: polled Gmail, and the rows and Wake-ups each read leaves
(docs/specs/2026-10-15-atlas-event-workflows.md)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases import is_wake_up
from tests.api.proactive_cases_sources import (
    Outcome,
    check,
    rows,
    rows_of,
    settled,
    spare_replies,
    wake_up_tasks,
)
from tests.api.proactive_cases_sources_google import PO, POLLED, Step
from tests.api.proactive_cases_sources_google import app_options as app_options
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail
from tests.waits import until


@pytest.mark.parametrize(("steps", "before", "outcome"), rows_of(POLLED))
def test_polled_mail(
    steps: tuple[Step, ...],
    before: str,
    outcome: Outcome,
    rpc: Rpc,
    browser: TestClient,
    fake_google: Any,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from dataclasses import replace

    from atlas.store import db
    from tests.api.google_accounts import connect_google
    from tests.api.model_calls import wait_calls
    from tests.api.test_source_observers import gmail_tells_atlas

    box = fake_google.mailbox("sam@acme.com")
    received = int(clock().timestamp() * 1000)
    if before == "mail-before":
        box.add(replace(PO, received=received - 60_000))
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "sam@acme.com")
    wait_calls(rpc, fake_openai, 1)
    if before == "atlas-sent":
        from contextlib import closing

        with closing(db.connect()) as database:
            database.execute(
                "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
                " VALUES ('s-echo', 'chat', 'gpt-5', 1.0, 1.0)"
            )
            database.execute(
                "INSERT INTO approvals (id, session_id, tool_call_id, connection_id, account,"
                " kind, payload, summary, status, result_id, created_at) VALUES ('echo',"
                " 's-echo', 'call-echo', ?, 'sam@acme.com', 'email.send', '{}', 'Email',"
                " 'sent', 'echo-thread-1', 1.0)",
                (account,),
            )
            database.commit()
    woken, asked = wake_up_tasks(), len(fake_openai.requests)
    spare_replies(fake_openai, len(steps))
    for number, step in enumerate(steps):
        if step == "read":
            gmail_tells_atlas(account, clock)
        elif step == "settle":
            until(lambda: wake_up_tasks() - woken and settled(rpc))
        elif step == "forget":
            box.forget_history()
        elif isinstance(step, Mail):
            box.add(replace(step, received=received + number))
    # A row set aside as Atlas's own send is no change: only the others count.
    check(
        rpc,
        fake_openai,
        "mail.changed",
        outcome,
        woken_before=woken,
        requests_before=asked,
        count_rows=lambda: [r for r in rows("mail.changed") if r["stage"] != "cancelled"],
    )
    woken_words = "".join(
        str(body["input"]) for body in fake_openai.requests[asked:] if is_wake_up(body)
    )
    assert "Atlas sent these pilot terms" not in woken_words
