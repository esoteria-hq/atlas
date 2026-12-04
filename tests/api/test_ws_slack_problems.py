"""When Slack can't answer chat: nothing connected, a workspace's token run out on a server with no
Slack app (set up for the user's own app's token, so nothing refreshes it), a workspace that
needs reconnecting, Slack's refusals in plain words, a busy Slack waited out, a Slack that never
answers, and warnings kept out of what the model reads."""

import json
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.conftest import Waits
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack, run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel, SlackPost

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


ACME = SlackWorkspace("T0ACME", "Acme", "acme")
PRIYA = SlackMember("U0PRIYA", "priya@acme.com", real_name="Priya Rao")
GLOBEX = SlackWorkspace("T0GLOBEX", "Globex", "globex")
ROWAN = SlackMember("U0ROWAN", "rowan@globex.com", real_name="Rowan K", handle="rowan")
CONNECT_SLACK = (
    "No Slack workspace is connected. Ask the user to connect Slack on the Connectors page."
)


@pytest.fixture
def acme(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_slack(rpc, browser, fake_slack, ACME, PRIYA)
    fake_slack.content(ACME).add(
        SlackChannel("C0DEAL", "acme-deal"),
        SlackPost("C0DEAL", "U0PRIYA", "1791558000.000100", "Pricing"),
    )


def test_with_no_slack_connected_the_tools_say_to_connect_slack(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert result == {"error": CONNECT_SLACK}


@pytest.mark.usefixtures("acme")
def test_a_server_without_the_slack_app_asks_for_a_new_token_once_the_old_one_runs_out(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    providers = Providers(
        fake_google.provider(), own_app_http=lambda: httpx.AsyncClient(transport=fake_slack)
    )
    without_slack = create_app(openai=fake_openai.client(), clock=clock, providers=providers)
    clock.now += timedelta(hours=13)
    with rep_client(without_slack) as client, client.websocket_connect("/ws") as socket:
        result = run_tool(fake_openai, Rpc(socket), "SearchSlack", {"words": "pricing"})

    assert "priya@acme.com in Acme needs reconnecting" in result["error"]
    assert fake_slack.refreshes == []


@pytest.mark.usefixtures("acme")
def test_a_workspace_that_needs_reconnecting_tells_chat_why(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.refuse("U0PRIYA", "account_inactive")

    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert result == {
        "error": "priya@acme.com in Acme needs reconnecting: Your account in this Slack workspace"
        " was deactivated. Ask the user to press Reconnect on the Connectors page."
    }
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"


@pytest.mark.usefixtures("acme")
def test_a_workspace_that_fails_is_named_while_the_others_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_slack(rpc, browser, fake_slack, GLOBEX, ROWAN)
    fake_slack.refuse("U0ROWAN", "token_revoked")

    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert [m["workspace"] for m in result["messages"]] == ["Acme"]
    assert result["problems"] == [
        "Globex: rowan@globex.com in Globex needs reconnecting: You were signed out of this Slack"
        " workspace, or its admin removed Atlas. Ask the user to press Reconnect on the"
        " Connectors page."
    ]


@pytest.mark.usefixtures("acme")
@pytest.mark.parametrize(
    ("error", "fields", "said"),
    [
        (
            "missing_scope",
            {"needed": "search:read", "provided": "users:read"},
            "Atlas's sign-in to this Slack workspace doesn't allow search:read. Ask the user to"
            " connect the workspace again: Connect Slack on the Connectors page.",
        ),
        (
            "not_in_channel",
            {},
            "The user isn't in that Slack channel, so Atlas can't read it.",
        ),
        (
            "restricted_action",
            {},
            "This Slack workspace's admin doesn't allow that.",
        ),
        (
            "channel_not_found",
            {},
            "Slack has no such channel, or it is private and the user isn't in it.",
        ),
        ("fatal_error", {}, "Slack answered with an error (fatal_error)."),
    ],
)
def test_slacks_refusals_are_told_in_plain_words(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_slack: FakeSlack,
    error: str,
    fields: dict[str, str],
    said: str,
) -> None:
    fake_slack.fail("search.messages", error, **fields)

    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert result == {"error": said}
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "connected"


@pytest.mark.usefixtures("acme")
def test_a_busy_slack_is_waited_out_as_long_as_it_asks(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, waits: Waits
) -> None:
    fake_slack.busy("search.messages", 2, retry_after=7)

    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert waits == [7, 7]
    assert [m["text"] for m in result["messages"]] == ["Pricing"]


@pytest.mark.usefixtures("acme")
def test_a_busy_slack_that_doesnt_say_how_long_is_waited_out_on_the_ladder(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, waits: Waits
) -> None:
    fake_slack.busy("search.messages", 10)

    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert waits == [2, 10, 30, 65]
    assert result == {
        "error": "Slack says Atlas is asking too often. Atlas waited and tried again; try again"
        " in a minute."
    }


@pytest.mark.usefixtures("acme")
def test_a_wait_longer_than_atlas_will_wait_is_given_up_on_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, waits: Waits
) -> None:
    fake_slack.busy("search.messages", 1, retry_after=600)

    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert waits == []
    assert result == {
        "error": "Slack says Atlas is asking too often. Try again in about 10 minutes."
    }


@pytest.mark.usefixtures("acme")
def test_stop_while_atlas_waits_on_a_busy_slack_ends_the_run_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, waits: Waits
) -> None:
    waits.hold = Hold()
    fake_slack.busy("search.messages", 1, retry_after=30)
    fake_openai.reply(
        ToolCall("SearchSlack", {"words": "pricing"}, call_id="call-1"),
        ToolCall("SearchSlack", {"words": "renewal"}, call_id="call-2"),
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Search Slack twice"})
    assert rpc.session_event(session_id)["type"] == "tool.start"
    waits.hold.wait_reached()
    assert rpc.session_event(session_id)["type"] == "tool.waiting"

    stopped = rpc.call("session.interrupt", {"session_id": session_id})
    events = rpc.events_until_complete()

    assert stopped == {"status": "interrupted"}
    assert events[-1]["payload"]["status"] == "interrupted"
    assert (waits, fake_slack.searches(ACME)) == ([30], ["pricing"])


@pytest.mark.usefixtures("acme")
def test_a_slack_that_never_answers_is_named_plainly(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.time_out("search.messages")

    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert result == {"error": "Slack didn't answer."}


@pytest.mark.usefixtures("acme")
def test_slacks_warnings_are_logged_never_shown(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_slack: FakeSlack,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_slack.warn("search.messages", "superfluous_charset")

    result = run_tool(fake_openai, rpc, "SearchSlack", {"words": "pricing"})

    assert "Slack warned about search.messages: superfluous_charset" in caplog.text
    assert "superfluous_charset" not in json.dumps(result)
