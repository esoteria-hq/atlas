"""Connections keep working: tokens refresh themselves, a dead sign-in turns into Reconnect,
unticked products and a declined sign-in say so plainly."""

import json
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.google import PRODUCTS
from atlas.integrations.tokens import read_private
from tests.api.google_accounts import connect_google, consent_query, sign_in
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"


def search_email(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "contract"}, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Find the contract")
    return _output(fake_openai.requests[-1], "call-1")


def _output(request: Json, call_id: str) -> Json:
    item = next(
        item
        for item in conversation(request)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


@pytest.fixture
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    connection_id = connect_google(rpc, browser, fake_google, ACCOUNT)
    fake_google.mailbox(ACCOUNT).add(Mail("t1", "Priya <priya@acme.com>", "Contract", text="Hi"))
    return connection_id


def test_a_token_about_to_expire_is_refreshed_before_it_is_used(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    clock: MovableClock,
    connected: str,
    isolated_home: Path,
) -> None:
    clock.now += timedelta(minutes=59, seconds=30)

    result = search_email(fake_openai, rpc)

    assert [thread["thread_id"] for thread in result["threads"]] == ["t1"]
    assert fake_google.refreshes == 1
    refresh = next(r for r in fake_google.requests if r.form.get("grant_type") == "refresh_token")
    assert refresh.form["refresh_token"] == "google-refresh-1"
    gmail = [r for r in fake_google.requests if r.url.host == "gmail.googleapis.com"]
    assert {r.headers["authorization"] for r in gmail} == {"Bearer google-access-2"}
    stored = read_private(isolated_home / "credentials" / f"{connected}.json")
    assert (stored["access_token"], stored["refresh_token"]) == (
        "google-access-2",
        "google-refresh-1",
    )


def test_a_fresh_token_is_used_as_it_is(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, connected: str
) -> None:
    search_email(fake_openai, rpc)

    assert fake_google.refreshes == 0


def test_a_token_google_stopped_accepting_is_refreshed_once_and_the_request_retried(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, connected: str
) -> None:
    fake_google.expire_access(ACCOUNT)

    result = search_email(fake_openai, rpc)

    assert [thread["thread_id"] for thread in result["threads"]] == ["t1"]
    assert fake_google.refreshes == 1


def test_two_runs_needing_a_fresh_token_at_once_refresh_it_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    clock: MovableClock,
    connected: str,
) -> None:
    clock.now += timedelta(hours=2)
    hold = fake_google.refresh_hold = Hold()
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "contract"}, call_id="call-a"))
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "renewal"}, call_id="call-b"))
    fake_openai.reply("Done.")
    fake_openai.reply("Done.")
    first = rpc.call("session.create")["session_id"]
    second = rpc.call("session.create")["session_id"]
    rpc.send("prompt.submit", {"session_id": first, "text": "Find the contract"})
    hold.wait_reached()
    rpc.send("prompt.submit", {"session_id": second, "text": "Find the renewal"})

    hold.release()
    completed: set[str] = set()
    while len(completed) < 2:
        frame = rpc.frame()
        if frame.get("method") == "event" and frame["params"]["type"] == "message.complete":
            completed.add(frame["params"]["session_id"])

    assert fake_google.refreshes == 1
    assert len(fake_google.searches(ACCOUNT)) == 2


def test_a_sign_in_the_rep_took_back_turns_into_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, connected: str
) -> None:
    fake_google.revoke_sign_in(ACCOUNT)

    result = search_email(fake_openai, rpc)

    assert result == {
        "error": "rowan@example.com needs reconnecting: Google revoked Atlas's sign-in. "
        "Reconnect to restore access. Ask the user to press Reconnect on the Connectors page. "
        "This call read nothing from this connection. Tell the user you couldn't check it, and if "
        "you mention anything about it that didn't come from a successful call this turn, mark it "
        "unverified."
    }
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"
    assert connection["sign_out_reason"] == "revoked"
    assert connection["problem"] == "Google revoked Atlas's sign-in. Reconnect to restore access."


def test_the_model_is_told_which_accounts_need_reconnecting(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, connected: str
) -> None:
    fake_google.revoke_sign_in(ACCOUNT)
    search_email(fake_openai, rpc)
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hi")

    text: str = conversation(fake_openai.requests[-1])[-1]["content"]
    assert text.endswith("\n[Connected when sent: rowan@example.com (Google, needs reconnecting)]")


def test_reconnecting_brings_the_connection_back(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, connected: str
) -> None:
    fake_google.revoke_sign_in(ACCOUNT)
    search_email(fake_openai, rpc)

    connect_google(rpc, browser, fake_google, ACCOUNT)

    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["id"], connection["state"], connection["problem"]) == (
        connected,
        "connected",
        None,
    )
    assert search_email(fake_openai, rpc)["threads"]


def test_a_product_the_rep_unticked_is_named_with_how_to_allow_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    calendar_only = [scope for product, scope in PRODUCTS if product == "Calendar"]
    fake_google.accept_code("code-1", ACCOUNT, scopes=["openid", *calendar_only])
    page = sign_in(rpc, browser, "code-1")

    result = search_email(fake_openai, rpc)

    assert (
        "You didn't tick Gmail, Drive, so Atlas can't use"
        " them; connect again and tick them if you want it to." in page
    )

    assert result == {
        "error": "rowan@example.com didn't allow Atlas to use Gmail. The last sign-in did not "
        "grant Gmail (an admin or consent is blocking it). Ask the user to reconnect Google "
        "from Connectors settings to ask again."
    }
    assert fake_google.searches(ACCOUNT) == []


def test_declining_on_googles_page_connects_nothing_and_says_so(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    state = consent_query(rpc)["state"]

    page = browser.get("/oauth/callback", params={"error": "access_denied", "state": state})

    assert page.status_code == 200
    assert "Not connected: you said no on Google's page." in page.text
    assert rpc.call("connection.list")["connections"] == []
    assert fake_google.requests == []


def test_a_workspace_admin_blocking_atlas_is_explained_with_where_they_allow_it(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    state = consent_query(rpc)["state"]

    page = browser.get("/oauth/callback", params={"error": "admin_policy_enforced", "state": state})
    listed = rpc.call("connection.list")

    text = (
        "Not connected: your company's Google Workspace admin needs to allow Atlas first, under"
        " Security, API controls, in their Admin console. Once they have, connect again from"
        " Atlas."
    )
    admin = "https://admin.google.com/ac/owl/list?tab=configuredApps"
    assert text in page.text
    assert admin in page.text
    assert listed["connections"] == []
    assert listed["sign_in_problem"] == {"provider": "google", "text": text, "admin_link": admin}
    assert fake_google.requests == []


def test_refreshing_and_its_failure_are_logged_without_any_token(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    clock: MovableClock,
    connected: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    clock.now += timedelta(hours=2)
    search_email(fake_openai, rpc)
    fake_google.revoke_sign_in(ACCOUNT)
    clock.now += timedelta(hours=2)
    search_email(fake_openai, rpc)

    assert "refreshed the token of a google connection" in caplog.text
    assert "a google connection needs reconnecting: invalid_grant" in caplog.text
    assert "google-access" not in caplog.text and "google-refresh" not in caplog.text


def test_a_refresh_google_couldnt_answer_leaves_the_connection_connected(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    clock: MovableClock,
    connected: str,
) -> None:
    clock.now += timedelta(hours=2)
    fake_google.fail_refreshes(503)

    result = search_email(fake_openai, rpc)

    assert result == {"error": "Google couldn't refresh Atlas's sign-in just now."}
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["state"], connection["problem"]) == ("connected", None)
