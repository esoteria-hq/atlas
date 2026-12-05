"""Connecting a Slack workspace: Slack's page asking for user scopes only, the sign-in's return,
one connection per workspace and member, listing, removing (with a refreshed token once the old
one ran out), a workspace that needs reconnecting and connecting it again, and what the model is
told."""

import base64
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.tokens import read_private
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack, run_tool, slack_state
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_slack import (
    CLIENT_ID,
    CLIENT_SECRET,
    FakeSlack,
    SlackMember,
    SlackWorkspace,
)
from tests.fakes.google_data import Mail
from tests.fakes.slack_content import SlackChannel

type Json = dict[str, Any]

EVERY_SLACK_SCOPE = {
    "channels:history",
    "groups:history",
    "im:history",
    "mpim:history",
    "channels:read",
    "groups:read",
    "im:read",
    "mpim:read",
    "users:read",
    "users:read.email",
    "search:read",
    "files:read",
    "files:write",
    "chat:write",
    "im:write",
    # Opening a new group DM to send in it.
    "mpim:write",
    # Reacting to a message, and setting the user's status.
    "reactions:write",
    "users.profile:write",
}

ACME = SlackWorkspace("T0ACME", "Acme", "acme")
PRIYA = SlackMember("U0PRIYA", "Priya@Acme.com", real_name="Priya Rao", display_name="Priya")
# Unix seconds of the test clock (2026-10-09 15:00 UTC).
NOW = 1_791_558_000.0


def slack_call_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> str | None:
    """Chat looks the rep up in Slack (`FindSlackPeopleAndChannels`): what the tool was refused
    with; None when Slack answered."""
    return run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", {"person": "U0PRIYA"}).get(
        "error"
    )


def listed(rpc: Rpc) -> list[tuple[str, str, str | None]]:
    """Each connection as (address, name, workspace's name)."""
    return [
        (c["address"], c["name"], c["workspace"] and c["workspace"]["name"])
        for c in rpc.call("connection.list")["connections"]
    ]


def test_connect_slack_opens_slacks_page_asking_for_user_scopes_only(rpc: Rpc) -> None:
    url: str = rpc.call("connection.start", {"provider": "slack"})["url"]

    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "slack.com", "/oauth/v2/authorize")
    assert set(query) == {"client_id", "user_scope", "redirect_uri", "state"}
    assert query["client_id"] == CLIENT_ID
    assert set(query["user_scope"].split(",")) == EVERY_SLACK_SCOPE
    assert query["redirect_uri"] == "http://testserver/oauth/callback"
    assert query["state"].startswith("v1.")


def test_coming_back_from_slack_connects_the_workspace_as_the_rep(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, isolated_home: Path
) -> None:
    fake_slack.accept_code("code-1", ACME, PRIYA)
    state = slack_state(rpc)

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert page.status_code == 200
    assert "priya@acme.com in Acme is connected. You can go back to Atlas." in page.text
    exchange, signed_in, profile = fake_slack.requests
    basic = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    assert (exchange.method, str(exchange.url)) == ("POST", "https://slack.com/api/oauth.v2.access")
    assert exchange.headers["authorization"] == f"Basic {basic}"
    assert exchange.form == {"code": "code-1", "redirect_uri": "http://testserver/oauth/callback"}
    assert str(signed_in.url) == "https://slack.com/api/auth.test"
    assert signed_in.headers["authorization"] == "Bearer xoxe.xoxp-1-1"
    assert (str(profile.url), profile.form) == (
        "https://slack.com/api/users.info",
        {"user": "U0PRIYA"},
    )
    [connection] = rpc.call("connection.list")["connections"]
    assert connection == {
        "id": connection["id"],
        "provider": "slack",
        "address": "priya@acme.com",
        "name": "Priya",
        "state": "connected",
        "products": [],
        "problem": None,
        "workspace": {"id": "T0ACME", "name": "Acme", "address": "acme.slack.com"},
        "crm_account": None,
        "settings": {},
        "notice": None,
        "connected_by": None,
    }
    stored = read_private(isolated_home / "credentials" / f"{connection['id']}.json")
    assert (stored["access_token"], stored["refresh_token"]) == (
        "xoxe.xoxp-1-1",
        "xoxe-1-refresh-1",
    )
    assert stored["expires_at"] == NOW + 12 * 3600
    assert set(stored["scopes"]) == EVERY_SLACK_SCOPE


def test_each_workspace_is_its_own_connection_and_the_same_one_again_updates_it(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    globex = SlackWorkspace("T0GLOBEX", "Globex", "globex")
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    [first] = rpc.call("connection.list")["connections"]

    connect_slack(rpc, browser, fake_slack, globex, SlackMember("U0RAO", "priya.rao@globex.com"))
    renamed = SlackMember("U0PRIYA", "priya@acme.com", real_name="Priya R", display_name="")
    connect_slack(rpc, browser, fake_slack, SlackWorkspace("T0ACME", "Acme Corp", "acme"), renamed)

    connections = rpc.call("connection.list")["connections"]
    assert connections[0]["id"] == first["id"]
    assert listed(rpc) == [
        ("priya@acme.com", "Priya R", "Acme Corp"),
        ("priya.rao@globex.com", "", "Globex"),
    ]


def test_the_same_email_in_two_workspaces_is_two_connections(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    partner = SlackWorkspace("T0PARTNER", "Acme + Initech", "acme-initech")

    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    page = connect_slack(
        rpc, browser, fake_slack, partner, SlackMember("U0GUEST", "priya@acme.com")
    )

    assert "priya@acme.com in Acme + Initech is connected." in page
    assert listed(rpc) == [
        ("priya@acme.com", "Priya", "Acme"),
        ("priya@acme.com", "", "Acme + Initech"),
    ]


def test_cancel_on_slacks_page_connects_nothing_and_says_so(rpc: Rpc, browser: TestClient) -> None:
    state = slack_state(rpc)

    page = browser.get("/oauth/callback", params={"error": "access_denied", "state": state})

    said = "Not connected: you said no on Slack's page. You can connect from Atlas any time."
    assert said in page.text
    answer = rpc.call("connection.list")
    assert answer["connections"] == []
    assert answer["sign_in_problem"] == {"provider": "slack", "text": said, "admin_link": None}


def test_a_code_slack_refuses_connects_nothing(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    state = slack_state(rpc)

    page = browser.get("/oauth/callback", params={"code": "never-given", "state": state})

    assert page.status_code == 400
    assert "Start again from Atlas." in page.text
    assert [r.url.path for r in fake_slack.requests] == ["/api/oauth.v2.access"]
    assert rpc.call("connection.list")["connections"] == []


def test_removing_a_workspace_signs_atlas_out_at_slack_then_forgets_it(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, isolated_home: Path
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}

    assert fake_slack.revoked == ["xoxe.xoxp-1-1"]
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()


def test_removing_a_workspace_whose_token_ran_out_signs_out_with_a_refreshed_one(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]
    clock.now += timedelta(hours=13)

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    [refresh] = fake_slack.refreshes
    assert refresh.form == {"grant_type": "refresh_token", "refresh_token": "xoxe-1-refresh-1"}
    assert fake_slack.revoked == ["xoxe.xoxp-1-2"]
    assert rpc.call("connection.list")["connections"] == []


def test_a_workspace_slack_signed_atlas_out_of_is_still_removed(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    clock: MovableClock,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]
    fake_slack.refuse_refreshes("U0PRIYA", "token_revoked")
    clock.now += timedelta(hours=13)

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert fake_slack.revoked == []
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()
    assert (
        "couldn't sign Atlas out of a slack connection in workspace T0ACME: Slack no longer"
        " accepts Atlas's sign-in." in caplog.text
    )


def test_a_workspace_is_removed_even_when_slack_refuses_to_sign_atlas_out(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, isolated_home: Path
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]
    fake_slack.expire_access("U0PRIYA")

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert [r.url.path for r in fake_slack.requests][-1] == "/api/auth.revoke"
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()


def test_a_workspace_slack_signed_atlas_out_of_shows_reconnect_with_the_reason(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    clock: MovableClock,
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    fake_slack.refuse("U0PRIYA", "account_inactive")

    told = slack_call_refused(fake_openai, rpc)

    reason = "Your account in this Slack workspace was deactivated."
    assert told == (
        f"priya@acme.com in Acme needs reconnecting: {reason} Ask the user to press Reconnect on"
        " the Connectors page."
    )
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["state"], connection["problem"]) == (
        "needs_reconnect",
        f"{reason} Press Reconnect.",
    )
    fake_openai.reply("Hi.")
    rpc.submit(rpc.call("session.create")["session_id"], "Hi")
    text = conversation(fake_openai.requests[-1])[-1]["content"]
    assert text.endswith(
        "\n[Connected when sent: priya@acme.com (Slack, Acme, needs reconnecting)]"
    )


def test_connecting_the_workspace_again_brings_it_back(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    fake_slack.refuse("U0PRIYA", "token_revoked")
    slack_call_refused(fake_openai, rpc)
    [signed_out] = rpc.call("connection.list")["connections"]

    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)

    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["id"], connection["state"], connection["problem"]) == (
        signed_out["id"],
        "connected",
        None,
    )
    assert slack_call_refused(fake_openai, rpc) is None


def test_each_message_names_slack_connections_with_their_workspace(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_slack: FakeSlack,
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    fake_openai.reply("Hi.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Hi")

    text = conversation(fake_openai.requests[0])[-1]["content"]
    assert text.endswith(
        "\n[Connected when sent: rowan@example.com (Google), priya@acme.com (Slack, Acme)]"
    )


def test_email_still_answers_from_the_mailboxes_when_slack_is_connected_first(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_slack: FakeSlack,
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.mailbox("rowan@example.com").add(Mail("t1", "Priya <priya@acme.com>", "Contract"))

    found = run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "contract"})

    assert [(t["account"], t["subject"]) for t in found["threads"]] == [
        ("rowan@example.com", "Contract")
    ]
    assert "problems" not in found


def test_a_new_email_goes_from_the_first_account_with_email_not_from_slack(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_slack: FakeSlack,
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    connect_google(rpc, browser, fake_google, "rowan.k@example.com")

    email = {"to": ["raj@acme.com"], "subject": "Hi", "body": "Hi."}
    fake_openai.reply(ToolCall("email_send", email, call_id="call-1"))
    fake_openai.reply("Sent.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Email Raj")

    from tests.api.action_decisions import commit

    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert len(fake_google.sent("rowan@example.com")) == 1
    assert fake_google.sent("rowan.k@example.com") == []


def test_with_only_slack_connected_there_is_no_email_to_search(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)

    result = run_tool(fake_openai, rpc, "SearchEmailThreads", {"words": "contract"})

    assert result == {
        "error": "No email account is connected. Ask the user to connect Google or Microsoft on"
        " the Connectors page."
    }
    assert [r.url.path for r in fake_slack.requests if r.url.path != "/api/oauth.v2.access"] == [
        "/api/auth.test",
        "/api/users.info",
    ]


_NONE_FOR = (
    "No Google or Microsoft account is connected for {}. Ask the user to connect one on the"
    " Connectors page."
)


@pytest.mark.parametrize(
    ("tool", "arguments", "error"),
    [
        ("ReadConnectedFile", {"file_id": "d1"}, _NONE_FOR.format("files")),
        (
            "SearchConnectedFiles",
            {"words": "deck", "account": "priya@acme.com"},
            _NONE_FOR.format("files"),
        ),
        (
            "FindFreeTime",
            {"account": "priya@acme.com", "start": "2026-10-12", "end": "2026-10-13"},
            _NONE_FOR.format("calendar"),
        ),
        (
            "FindContacts",
            {"query": "Raj", "account": "priya@acme.com"},
            _NONE_FOR.format("contacts"),
        ),
        (
            "ReadEmailThread",
            {"thread_id": "t1"},
            "No email account is connected. Ask the user to connect Google or Microsoft on"
            " the Connectors page.",
        ),
    ],
)
def test_with_only_slack_connected_each_kind_of_work_says_what_is_missing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    tool: str,
    arguments: Json,
    error: str,
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)

    assert run_tool(fake_openai, rpc, tool, arguments) == {"error": error}


def test_with_only_slack_connected_a_drive_file_to_share_says_no_files_are_connected(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    fake_slack.content(ACME).add(SlackChannel("C0DEAL", "acme-deal", members=("U0PRIYA",)))

    shared = run_tool(
        fake_openai,
        rpc,
        "slack_send",
        {"channel": "#acme-deal", "text": "The deck.", "files": [{"file_id": "d1"}]},
    )

    assert shared == {"error": _NONE_FOR.format("files")}


def test_an_email_address_also_in_slack_reads_its_mailbox(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_slack: FakeSlack,
) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    connect_google(rpc, browser, fake_google, "priya@acme.com")
    fake_google.mailbox("priya@acme.com").add(Mail("t1", "Raj <raj@acme.com>", "Renewal"))

    thread = run_tool(
        fake_openai, rpc, "ReadEmailThread", {"account": "priya@acme.com", "thread_id": "t1"}
    )

    assert (thread["account"], thread["subject"]) == ("priya@acme.com", "Renewal")


def test_the_logs_name_the_workspace_and_never_a_token_or_the_code(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    fake_slack.accept_code("one-time-code", ACME, PRIYA)
    browser.get("/oauth/callback", params={"code": "one-time-code", "state": slack_state(rpc)})
    [connection] = rpc.call("connection.list")["connections"]
    fake_slack.expire_access("U0PRIYA")

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    logged = [r.getMessage() for r in caplog.records if r.name.startswith("atlas")]
    assert "connected a slack account in workspace T0ACME" in logged
    assert "a slack connection in workspace T0ACME refused to sign Atlas out: token_expired" in (
        logged
    )
    assert "removed a slack connection in workspace T0ACME" in logged
    assert not [line for line in logged if "one-time-code" in line]
    for token in ("xoxe.xoxp-1-1", "xoxe-1-refresh-1"):
        assert token not in caplog.text
