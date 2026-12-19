"""Incremental untold Slack polling and synthetic fresh-read bindings without a webhook route."""

import json
import time
from collections.abc import AsyncIterator
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI

from atlas.api import slack_event_context, slack_startup
from atlas.api.app import create_app
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.integrations import slack_events
from atlas.integrations.providers import Providers, account, exchange_code
from atlas.integrations.tokens import save_tokens
from atlas.store import connections, db, observations, source_positions
from tests.api.model_calls import wait_calls
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack
from tests.api.test_instant_sources import eventually
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.slack_content import SlackChannel, SlackPost

WORKSPACE = SlackWorkspace("T0ACME", "Acme", "acme")
USER = SlackMember("U1", "user@acme.com", real_name="Alex User", handle="alex")
BUYER = SlackMember("U2", "buyer@acme.com", real_name="Priya Shah", handle="priya")
TEAMMATE = SlackMember("U3", "sam@acme.com", real_name="Sam Lee", handle="sam")


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))


@pytest.fixture
def fake_slack(clock: MovableClock) -> FakeSlack:
    return FakeSlack(clock)


@pytest.fixture
async def using(fake_slack: FakeSlack, clock: MovableClock) -> AsyncIterator[Using]:
    providers = Providers(fake_slack.provider())
    database = db.connect()
    try:
        yield Using(database, providers, clock)
    finally:
        database.close()
        await providers.aclose()


async def _connect_reach(using: Using, fake_slack: FakeSlack) -> Reach:
    provider = using.providers.get("slack")
    assert provider is not None
    fake_slack.accept_code("code-untold", WORKSPACE, USER)
    now = using.clock().timestamp()
    tokens = await exchange_code(
        provider,
        code="code-untold",
        verifier="",
        redirect_uri="https://atlas.test/back",
        now=now,
    )
    signed_in = await account(provider, tokens)
    assert signed_in.workspace is not None
    where = signed_in.workspace
    connection = connections.save_connection(
        using.database,
        provider="slack",
        address=signed_in.address,
        name=signed_in.name,
        scopes=tokens.scopes,
        now=now,
        key=signed_in.key,
        workspace=connections.Workspace(where.id, where.name, where.address),
    )
    save_tokens(connection.id, tokens)
    reach = reach_by_id(using, connection.id)
    assert reach is not None
    return reach


def _stored_slack_observations(database: db.sqlite3.Connection) -> list[observations.Observation]:
    rows = database.execute(
        "SELECT source,connection_id,resource,version,occurred_at,context_json,origin_kind "
        "FROM proactive_observations WHERE source='slack.thread' ORDER BY occurred_at, id"
    ).fetchall()
    return [
        observations.Observation(row[0], row[1], row[2], row[3], row[4], json.loads(row[5]), row[6])
        for row in rows
    ]


@pytest.mark.anyio
async def test_first_run_backlog_guard_records_cursor_and_emits_zero_observations(
    using: Using, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    start_ts = clock().timestamp()
    fake_slack.content(WORKSPACE).add(
        USER,
        BUYER,
        SlackChannel("D0BUYER", kind="im", members=("U1", "U2")),
        SlackChannel("C0DEAL", "deal", members=("U1", "U2")),
        SlackPost("D0BUYER", "U2", f"{start_ts - 60:.6f}", "Old DM before connection."),
        SlackPost("C0DEAL", "U2", f"{start_ts - 30:.6f}", "<@U1> old mention before connection."),
    )
    reach = await _connect_reach(using, fake_slack)

    await slack_startup.collect(reach)

    assert _stored_slack_observations(using.database) == []
    assert fake_slack.calls("conversations.history") == []
    position = source_positions.find(using.database, reach.connection.id, slack_startup.UNTOLD_KEY)
    assert position is not None
    assert position.marker == str(start_ts)
    assert position.next_at == start_ts + slack_startup.READ_UNTOLD_SLACK_EVERY
    passed = using.database.execute(
        "SELECT source,reason,item_id FROM passed_over WHERE connection_id=?",
        (reach.connection.id,),
    ).fetchall()
    assert passed == [("slack", "baseline", slack_startup.UNTOLD_ROUTE)]


@pytest.mark.anyio
async def test_untold_poll_emits_dms_group_dms_and_channel_triggers_and_advances_cursor(
    using: Using, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    content = fake_slack.content(WORKSPACE)
    content.add(
        USER,
        BUYER,
        TEAMMATE,
        SlackChannel("D0BUYER", kind="im", members=("U1", "U2")),
        SlackChannel("G0TRIO", kind="mpim", members=("U1", "U2", "U3")),
        SlackChannel("C0DEAL", "deal", members=("U1", "U2", "U3")),
        SlackChannel("C0OTHER", "other", members=("U2", "U3")),
    )
    reach = await _connect_reach(using, fake_slack)

    await slack_startup.collect(reach)
    clock.now += timedelta(seconds=slack_startup.READ_UNTOLD_SLACK_EVERY + 5)
    base = clock().timestamp()

    content.add(
        SlackPost("D0BUYER", "U2", f"{base - 10:.6f}", "Sent over the signed SOW."),
        SlackPost("D0BUYER", "U1", f"{base - 9:.6f}", "Thanks, looking now."),
        SlackPost("G0TRIO", "U3", f"{base - 8:.6f}", "Syncing on the Q4 rollout."),
        SlackPost("C0DEAL", "U2", f"{base - 7:.6f}", "Hey <@U1> please review the pricing."),
        SlackPost("C0DEAL", "U3", f"{base - 6:.6f}", "<!here> staging deploy starting."),
        SlackPost("C0DEAL", "U2", f"{base - 5:.6f}", "Can we confirm Friday for kickoff?"),
        SlackPost("C0DEAL", "U3", f"{base - 4:.6f}", "Regular channel update without mention."),
        SlackPost("C0DEAL", "U2", f"{base - 3:.6f}", "<@U2> has joined the channel"),
        SlackPost("C0DEAL", "U2", f"{base - 2:.6f}", "   "),
        SlackPost(
            "C0OTHER",
            "U2",
            f"{base - 1:.6f}",
            "<@U1> in a channel the user is not in?",
        ),
    )

    await slack_startup.collect(reach)

    found = _stored_slack_observations(using.database)
    assert [obs.context["text"] for obs in found] == [
        "Sent over the signed SOW.",
        "Syncing on the Q4 rollout.",
        "Hey <@U1> please review the pricing.",
        "<!here> staging deploy starting.",
        "Can we confirm Friday for kickoff?",
    ]
    assert all(obs.context["route"] == slack_startup.UNTOLD_ROUTE for obs in found)
    assert all(obs.context["binding_revision"] == 1 for obs in found)
    assert all(obs.context["transport"] == "untold_poll" for obs in found)
    assert all(obs.context["from_user"] is False for obs in found)
    assert found[0].context["kind"] == "im"
    assert found[1].context["kind"] == "mpim"
    assert found[2].context["kind"] == "channel"

    position = source_positions.find(using.database, reach.connection.id, slack_startup.UNTOLD_KEY)
    assert position is not None
    assert float(position.marker or "0") == pytest.approx(base - 2)

    clock.now += timedelta(seconds=slack_startup.READ_UNTOLD_SLACK_EVERY + 5)
    await slack_startup.collect(reach)
    assert len(_stored_slack_observations(using.database)) == 5


@pytest.mark.anyio
async def test_untold_poll_caps_emissions_per_pass_and_records_provider_problems(
    using: Using, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    content = fake_slack.content(WORKSPACE)
    content.add(
        USER,
        BUYER,
        TEAMMATE,
        SlackChannel("D0BUYER", kind="im", members=("U1", "U2")),
        SlackChannel("D0TEAM", kind="im", members=("U1", "U3")),
    )
    reach = await _connect_reach(using, fake_slack)
    await slack_startup.collect(reach)

    clock.now += timedelta(seconds=slack_startup.READ_UNTOLD_SLACK_EVERY + 5)
    base = clock().timestamp()
    for idx in range(10):
        content.add(SlackPost("D0BUYER", "U2", f"{base - 25 + idx:.6f}", f"Buyer update {idx}"))
        content.add(SlackPost("D0TEAM", "U3", f"{base - 15 + idx:.6f}", f"Team update {idx}"))

    await slack_startup.collect(reach)
    assert len(_stored_slack_observations(using.database)) == 15

    clock.now += timedelta(seconds=slack_startup.READ_UNTOLD_SLACK_EVERY + 5)
    fake_slack.fail("conversations.list", "internal_error")
    await slack_startup.collect(reach)
    position = source_positions.find(using.database, reach.connection.id, slack_startup.UNTOLD_KEY)
    assert position is not None
    assert position.problem is not None


@pytest.mark.anyio
async def test_bound_route_skips_untold_polling(using: Using, fake_slack: FakeSlack) -> None:
    fake_slack.content(WORKSPACE).add(
        USER,
        BUYER,
        SlackChannel("C0DEAL", "deal", members=("U1", "U2")),
    )
    reach = await _connect_reach(using, fake_slack)
    slack_events.save(
        "a" * 32,
        slack_events.Binding(
            connection_id=reach.connection.id,
            workspace_id=WORKSPACE.team_id,
            channel_ids=("C0DEAL",),
            revision=1,
            secret="slack-signing-test-only-0123456789",
            user_id=USER.member_id,
        ),
    )

    await slack_startup.collect(reach)

    assert (
        source_positions.find(using.database, reach.connection.id, slack_startup.UNTOLD_KEY) is None
    )


@pytest.mark.anyio
async def test_synthetic_untold_binding_validates_connection_and_revision(
    using: Using, fake_slack: FakeSlack
) -> None:
    reach = await _connect_reach(using, fake_slack)
    obs = observations.Observation(
        source="slack.thread",
        connection_id=reach.connection.id,
        resource="D0BUYER:1791558000.000100",
        version="1791558000.000100",
        occurred_at=1791558000.0,
        context={
            "route": slack_startup.UNTOLD_ROUTE,
            "binding_revision": 1,
            "account_grants": observations.grants_of(reach.connection),
        },
    )

    bound = slack_event_context.binding(using.database, obs)
    assert bound == slack_events.Binding(
        connection_id=reach.connection.id,
        workspace_id=WORKSPACE.team_id,
        channel_ids=("D0BUYER",),
        revision=1,
        secret="",
        user_id=USER.member_id,
    )

    wrong_revision = observations.Observation(
        source="slack.thread",
        connection_id=reach.connection.id,
        resource="D0BUYER:1791558000.000100",
        version="1791558000.000100",
        occurred_at=1791558000.0,
        context={"route": slack_startup.UNTOLD_ROUTE, "binding_revision": 2},
    )
    assert slack_event_context.binding(using.database, wrong_revision) is None

    connections.mark_needs_reconnect(
        using.database, reach.connection, "token_revoked", now=reach.now()
    )
    assert slack_event_context.binding(using.database, obs) is None


def test_untold_slack_dm_flows_through_decision_model_and_fresh_read_end_to_end(
    fake_slack: FakeSlack, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    start_ts = clock().timestamp()
    content = fake_slack.content(WORKSPACE)
    content.add(
        USER,
        BUYER,
        SlackChannel("D0BUYER", kind="im", members=("U1", "U2")),
        SlackPost("D0BUYER", "U2", f"{start_ts - 120:.6f}", "Old DM before connect."),
    )
    decider = FakeTypeSafe(yes={"ask_or_promise": 0.9})
    app: FastAPI = create_app(
        openai=fake_openai.client(),
        providers=Providers(fake_slack.provider()),
        clock=clock,
        observe_sources=True,
        learn_your_voice=False,
        decider=decider,
    )

    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        fake_openai.reply("Connection assessed quietly.")
        connect_slack(rpc, browser, fake_slack, WORKSPACE, USER)
        wait_calls(rpc, fake_openai, 1)

        def untold_cursor_saved() -> bool:
            with closing(db.connect()) as database:
                row = database.execute(
                    "SELECT 1 FROM source_positions WHERE product=?",
                    (slack_startup.UNTOLD_KEY,),
                ).fetchone()
            return row is not None

        eventually(untold_cursor_saved, bool)
        time.sleep(0.5)
        assert len(fake_openai.requests) == 1

        clock.now += timedelta(minutes=4)
        new_ts = f"{clock().timestamp() - 5:.6f}"
        content.add(
            SlackPost(
                "D0BUYER",
                "U2",
                new_ts,
                "Can you send the updated order form today?",
            )
        )
        fake_openai.reply("Assessed the buyer's Slack DM after fresh read.")

        wait_calls(rpc, fake_openai, 2)
        assert any("updated order form today" in state for state in decider.states)
        assert "updated order form today" in str(fake_openai.requests[-1]["input"])
