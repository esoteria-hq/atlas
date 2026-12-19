"""Mail observation passes over self-reconnect OAuth access-granted alerts as echoes while real
security alerts still wake Atlas."""

from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import connections, db, passed_over
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_self_reconnect_oauth_alert_is_passed_over_as_echo_while_other_security_alerts_wake(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)

    with closing(db.connect()) as database:
        connections.save_connection(
            database,
            provider="github",
            address="user",
            name="User",
            scopes=(),
            now=clock().timestamp(),
        )

    received = int((clock().timestamp() + 120) * 1000)
    fake_google.mailbox("user@acme.com").add(
        Mail(
            "google-atlas-echo",
            sender="Google <no-reply@accounts.google.com>",
            subject="Security alert",
            text="Atlas was granted access to your Google Account.",
            received=received,
        ),
        Mail(
            "github-atlas-echo",
            sender="GitHub <noreply@github.com>",
            subject="[GitHub] A third-party OAuth application has been added to your account",
            text="A third-party OAuth application (Atlas) with repo scopes was recently "
            "authorized to access your account.",
            received=received + 1000,
        ),
        Mail(
            "mac-signin",
            sender="Google <no-reply@accounts.google.com>",
            subject="Security alert",
            text="New sign-in on Mac.",
            received=received + 2000,
        ),
        Mail(
            "other-app",
            sender="Google <no-reply@accounts.google.com>",
            subject="Security alert",
            text="Notion was granted access to your Google Account.",
            received=received + 3000,
        ),
    )
    fake_openai.reply("Investigated Mac sign-in.")
    fake_openai.reply("Investigated Notion access.")
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 3)

    seen_inputs = [str(req["input"]) for req in fake_openai.requests[1:]]
    assert any("New sign-in on Mac." in text for text in seen_inputs)
    assert any("Notion was granted access" in text for text in seen_inputs)
    assert not any("Atlas was granted access" in text for text in seen_inputs)
    assert not any("application (Atlas)" in text for text in seen_inputs)

    with closing(db.connect()) as database:
        skipped = passed_over.matching(database, source="mail")
    echoed = {rec.item.container: rec.item.reason for rec in skipped}
    assert echoed.get("google-atlas-echo") == "echo"
    assert echoed.get("github-atlas-echo") == "echo"

    clock.now += timedelta(minutes=20)
    fake_google.mailbox("user@acme.com").add(
        Mail(
            "late-atlas-grant",
            sender="Google <no-reply@accounts.google.com>",
            subject="Security alert",
            text="Atlas was granted access to your Google Account.",
            received=int(clock().timestamp() * 1000),
        )
    )
    fake_openai.reply("Investigated late Atlas grant.")
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 4)
    assert "Atlas was granted access" in str(fake_openai.requests[-1]["input"])
