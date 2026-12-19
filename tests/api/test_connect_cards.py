"""The Connect card in a chat: Atlas asks for a connector the request
needs and stops; connecting it is the rep's reply and Atlas carries on, and so is Not now, after
which Atlas does what it can without it."""

import json
import time
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from atlas.api import engine_work
from atlas.api.app import create_app
from atlas.harness.prompt_text import ANSWER_BEFORE_THE_CARD, TODO_REMINDER
from atlas.integrations.providers import Providers
from atlas.tools import toolsets
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_hubspot_connections import JORDAN, MAYA, connect_hubspot
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.waits import HANG_GUARD

_NEEDS_HUBSPOT = ToolCall(
    "AskToConnect", {"connector": "hubspot", "why": "to read the Acme deal"}, call_id="ask"
)


def _asked(rpc: Rpc, fake_openai: FakeOpenAI) -> tuple[str, Json]:
    fake_openai.reply(_NEEDS_HUBSPOT)
    fake_openai.reply("Connect HubSpot and I'll carry on.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "What stage is the Acme deal at?")
    [asked] = [event["payload"]["card"] for event in events if event["type"] == "connect.card"]
    return session, asked


def _said(rpc: Rpc, session: str) -> list[str]:
    history = rpc.call("session.history", {"session_id": session})["messages"]
    return [message["text"] for message in history if message["role"] == "rep"]


def test_atlas_asks_to_connect_and_not_now_is_the_reps_reply(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, asked = _asked(rpc, fake_openai)
    assert (asked["connector"], asked["name"], asked["state"]) == ("hubspot", "HubSpot", "waiting")
    assert asked["why"] == "to read the Acme deal"
    assert asked["tool_call_id"] == "ask"
    assert (asked["category"], asked["category_reason"]) == ("answer", "")
    assert rpc.call("connect_card.list", {"session_id": session})["cards"] == [asked]
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")
    fake_openai.reply("Without HubSpot, the last email says the deal is in legal review.")
    settled = rpc.call("connect_card.not_now", {"card_id": asked["id"]})["card"]
    assert settled["state"] == "not_now"
    rpc.events_until_complete(session_id=session)
    assert _said(rpc, session)[-1] == "Not now: do what you can without HubSpot."
    [resumed] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert resumed["id"] == waiting["id"]
    assert resumed["status"] == "completed"


def test_a_connect_card_asked_for_with_no_words_still_ends_with_the_answer(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_NEEDS_HUBSPOT)
    fake_openai.reply("The last email says the Acme deal is in legal review.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What stage is the Acme deal at?")

    assert events[-1]["payload"]["text"] == "The last email says the Acme deal is in legal review."
    assert [event for event in events if event["type"] == "connect.card"]
    answering = fake_openai.requests[-1]
    assert answering["tool_choice"] == "none"
    assert ANSWER_BEFORE_THE_CARD in json.dumps(answering["input"])
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")


def test_the_answer_a_card_was_owed_ends_the_run_with_no_to_do_reminder(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [{"id": "deal", "text": "Check the deal", "status": "pending"}],
            },
        )
    )
    fake_openai.reply(_NEEDS_HUBSPOT)
    fake_openai.reply("The last email says the Acme deal is in legal review.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What stage is the Acme deal at?")

    assert events[-1]["payload"]["text"] == "The last email says the Acme deal is in legal review."
    assert len(fake_openai.requests) == 3
    assert TODO_REMINDER not in json.dumps(fake_openai.requests[-1]["input"])
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")


def test_a_connect_card_that_came_with_its_answer_takes_no_more_calls(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("The last email says the Acme deal is in legal review.", _NEEDS_HUBSPOT)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "What stage is the Acme deal at?")

    assert events[-1]["payload"]["text"] == "The last email says the Acme deal is in legal review."
    assert len(fake_openai.requests) == 1


def test_connecting_the_connector_carries_the_chat_on_by_itself(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    session, asked = _asked(rpc, fake_openai)
    fake_openai.reply("The Acme deal is in Proposal sent.")
    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    deadline = time.monotonic() + HANG_GUARD
    while rpc.call("connect_card.list", {"session_id": session})["cards"][0]["state"] != (
        "connected"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    while not any(task["status"] == "completed" for task in _tasks(rpc, session)):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert asked["state"] == "waiting"
    assert _said(rpc, session)[-1] == "I connected HubSpot: carry on."
    heard = [e["payload"]["card"] for e in rpc.received() if e["type"] == "connect.card"]
    settled = [card for card in heard if card["id"] == asked["id"]][-1]
    assert settled["state"] == "connected"
    assert (settled["connected_account"], settled["connected_workspace"]) == (
        "maya@northwind.io",
        "northwind.io",
    )
    assert asked["connected_account"] == asked["connected_workspace"] == ""


def _card_until(rpc: Rpc, session: str, settled: Callable[[Json], bool]) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while not settled(card := rpc.call("connect_card.list", {"session_id": session})["cards"][0]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return card


def test_a_card_for_another_account_waits_for_that_one_and_says_which_missed_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    fake_openai.reply(
        "The Acme deal is Jordan's, so Maya's HubSpot can't see it.",
        ToolCall(
            "AskToConnect",
            {"connector": "hubspot", "why": "to read the Acme deal", "account": JORDAN.email},
            call_id="ask",
        ),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "What stage is the Acme deal at?")
    [asked] = rpc.call("connect_card.list", {"session_id": session})["cards"]
    assert (asked["state"], asked["target_account"]) == ("waiting", JORDAN.email)

    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    missed = _card_until(rpc, session, lambda card: bool(card["missed_account"]))
    assert (missed["state"], missed["missed_account"]) == ("waiting", MAYA.email.lower())
    assert _said(rpc, session) == ["What stage is the Acme deal at?"]

    fake_openai.reply("The Acme deal is in Proposal sent.")
    connect_hubspot(rpc, browser, fake_hubspot, JORDAN)
    settled = _card_until(rpc, session, lambda card: card["state"] == "connected")
    assert settled["connected_account"] == JORDAN.email
    assert settled["missed_account"] == ""
    said = f"I connected HubSpot as {JORDAN.email}: carry on."
    _card_until(rpc, session, lambda _: _said(rpc, session)[-1] == said)


def test_atlas_never_asks_for_a_connector_already_connected_or_one_the_rep_cant_add(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    fake_openai.reply(_NEEDS_HUBSPOT)
    fake_openai.reply(
        ToolCall("AskToConnect", {"connector": "acme-crm", "why": "to read it"}, call_id="no")
    )
    fake_openai.reply("Using HubSpot.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "What stage is the Acme deal at?")
    assert not [event for event in events if event["type"] == "connect.card"]
    outputs = [str(request["input"]) for request in fake_openai.requests]
    assert any("HubSpot is already connected: use it." in each for each in outputs)
    assert not any("try_again" in each for each in outputs)
    assert any("a connector the Connectors page has" in each for each in outputs)
    assert rpc.call("connect_card.list", {"session_id": session})["cards"] == []


def test_a_connect_card_is_offered_only_in_a_chat_where_it_works() -> None:
    assert "AskToConnect" in toolsets.tools_in("chat")
    for toolset in ("compose", "proactive", "routine", "child"):
        assert "AskToConnect" not in toolsets.tools_in(toolset), toolset


def test_completing_oauth_settles_a_waiting_connect_card_immediately_without_waiting_for_passes(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
) -> None:
    fake_openai.reply(_NEEDS_HUBSPOT)
    fake_openai.reply("Connect HubSpot and I'll carry on.")
    fake_openai.reply("The Acme deal is in Proposal sent.")
    monkeypatch.setattr(engine_work, "PASS_EVERY", 60.0)
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(fake_hubspot.provider()),
        learn_your_voice=False,
        run_briefs=False,
        restart_within=0,
    )
    with (
        rep_client(app) as client,
        browser_beside(client) as browser,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "What stage is the Acme deal at?")

        connect_hubspot(rpc, browser, fake_hubspot, MAYA)

        [card] = rpc.call("connect_card.list", {"session_id": session})["cards"]
        assert card["state"] == "connected"
        assert card["connected_account"] == MAYA.email.lower()
        rpc.events_until_complete(session_id=session)
        assert _said(rpc, session)[-1] == "I connected HubSpot: carry on."


def _tasks(rpc: Rpc, session: str) -> list[Json]:
    return rpc.call("task.list", {"session_id": session})["tasks"]


def test_writing_past_a_connect_card_injects_no_question_note(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, _ = _asked(rpc, fake_openai)
    fake_openai.reply("No problem, skipping HubSpot.")

    rpc.submit(session, "Skip HubSpot and summarize the email instead.")

    users = [item for item in conversation(fake_openai.requests[-1]) if item.get("role") == "user"]
    assert "they replied in chat instead of answering on the card" not in str(users[-1]["content"])


@pytest.mark.parametrize("how", ["stop", "message"])
def test_a_fresh_connect_card_is_raised_after_the_previous_one_was_stopped_or_moved_on(
    how: str, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, first = _asked(rpc, fake_openai)
    if how == "stop":
        assert rpc.call("session.interrupt", {"session_id": session}) == {"status": "interrupted"}
    else:
        fake_openai.reply("Okay, checking the email first.")
        rpc.submit(session, "Check the email first instead.")

    fake_openai.reply(
        ToolCall(
            "AskToConnect",
            {"connector": "hubspot", "why": "to read the Acme deal"},
            call_id="ask-2",
        )
    )
    fake_openai.reply("Connect HubSpot when you're ready.")
    events = rpc.submit(session, "Now pull the Acme deal stage from HubSpot.")

    raised = [e["payload"]["card"] for e in events if e["type"] == "connect.card"]
    assert len(raised) == 1
    assert raised[0]["id"] != first["id"]
    assert raised[0]["tool_call_id"] == "ask-2"


def _assert_lost_render_reconnects(
    rpc: Rpc, fake_openai: FakeOpenAI, session: str, saved_id: str
) -> None:
    from contextlib import closing

    from atlas.store import connections, custom_mcp, db

    with closing(db.connect()) as database:
        row = custom_mcp.get(database, saved_id)
        conn = connections.find_connection(database, row.id)
        assert conn is not None
        connections.mark_needs_reconnect(database, conn, "Render token expired", now=5)

    fake_openai.reply(
        ToolCall(
            "AskToConnect",
            {"connector": "render", "why": "to inspect Render again"},
            call_id="ask-render-2",
        )
    )
    fake_openai.reply("Sign in again to Render.")
    fake_openai.reply("Render services look good.")
    events2 = rpc.submit(session, "Check Render again")
    [asked2] = [e["payload"]["card"] for e in events2 if e["type"] == "connect.card"]
    assert (asked2["name"], asked2["connection_id"], asked2["reconnect"]) == (
        "Render",
        saved_id,
        True,
    )

    restarted = rpc.call(
        "mcp.start",
        {
            "name": "Render",
            "url": "https://mcp.render.com/mcp",
            "auth": "bearer",
            "token": "rnd-token-2",
            "connection_id": saved_id,
        },
    )
    rpc.call(
        "mcp.connect",
        {"attempt_id": restarted["attempt_id"], "selected_tools": ["find_contact"]},
    )
    [card2] = [
        c
        for c in rpc.call("connect_card.list", {"session_id": session})["cards"]
        if c["id"] == asked2["id"]
    ]
    assert card2["state"] == "connected"
    rpc.events_until_complete(session_id=session)
    assert _said(rpc, session)[-1] == "I connected Render: carry on."
    tasks = _tasks(rpc, session)
    assert len(tasks) == 2
    assert all(t["status"] == "completed" for t in tasks)


def test_mcp_connect_immediately_resumes_a_parked_hosted_preset_connect_card(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import httpx

    from atlas import paths
    from tests.api.test_ws_custom_mcp import Server

    paths.config_file().write_text("hosted_mcp:\n  enabled: [render]\n")
    server = Server()
    monkeypatch.setattr(engine_work, "PASS_EVERY", 60.0)
    fake_openai.reply(
        ToolCall(
            "AskToConnect",
            {"connector": "render", "why": "to inspect Render services"},
            call_id="ask-render",
        )
    )
    fake_openai.reply("Connect Render and I'll check your services.")
    fake_openai.reply("Checked Render services.")
    app = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(
            custom_http=httpx.AsyncClient(transport=httpx.MockTransport(server.answer))
        ),
        learn_your_voice=False,
        run_briefs=False,
        restart_within=0,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        session = rpc.call("session.create")["session_id"]
        events = rpc.submit(session, "Inspect my Render services")
        [asked] = [e["payload"]["card"] for e in events if e["type"] == "connect.card"]
        assert (asked["connector"], asked["name"], asked["server_url"], asked["reconnect"]) == (
            "custom_mcp",
            "Render",
            "https://mcp.render.com/mcp",
            False,
        )

        started = rpc.call(
            "mcp.start",
            {
                "name": "Render",
                "url": "https://mcp.render.com/mcp",
                "auth": "bearer",
                "token": "rnd-token-1",
            },
        )
        saved = rpc.call(
            "mcp.connect",
            {"attempt_id": started["attempt_id"], "selected_tools": ["find_contact"]},
        )["connection"]

        [card] = rpc.call("connect_card.list", {"session_id": session})["cards"]
        assert card["state"] == "connected"
        rpc.events_until_complete(session_id=session)
        assert _said(rpc, session)[-1] == "I connected Render: carry on."

        _assert_lost_render_reconnects(rpc, fake_openai, session, saved["id"])


def test_settled_connected_card_includes_available_companions_and_waiting_or_not_now_do_not(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    session, asked = _asked(rpc, fake_openai)
    assert asked["companions"] == []

    fake_openai.reply("The Acme deal is in Proposal sent.")
    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    settled = _card_until(rpc, session, lambda card: card["state"] == "connected")
    rpc.events_until_complete(session_id=session)
    companion_ids = [c["id"] for c in settled["companions"]]
    assert companion_ids
    assert set(companion_ids) <= {"google", "slack", "apollo"}
    assert all(c["name"] and c["about"] for c in settled["companions"])

    fake_openai.reply(
        ToolCall(
            "AskToConnect",
            {"connector": "slack", "why": "to read Acme channel messages"},
            call_id="ask-slack",
        )
    )
    fake_openai.reply("Connect Slack when you're ready.")
    slack_session = rpc.call("session.create")["session_id"]
    slack_events = rpc.submit(slack_session, "Check Slack for Acme updates")
    [slack_card] = [
        e["payload"]["card"]
        for e in slack_events
        if e["type"] == "connect.card" and e["session_id"] == slack_session
    ]
    assert slack_card["companions"] == []
    fake_openai.reply("Okay, carrying on without Slack.")
    not_now_card = rpc.call("connect_card.not_now", {"card_id": slack_card["id"]})["card"]
    assert not_now_card["companions"] == []
