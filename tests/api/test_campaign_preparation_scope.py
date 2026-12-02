"""Paid campaign preparation waits on its spend card, then selects current eligible rows without
altering a shared list; work a receipt shows was done is never done, or paid for, again, even
when its receipt was kept before the tool was renamed."""

import hashlib
import json
from contextlib import closing

from fastapi.testclient import TestClient

from atlas.store.db import connect
from atlas.store.prospects import Prospect, list_rows, make_list
from tests.api.apollo_chat import connect_apollo
from tests.api.rpc import Rpc
from tests.api.sales_quotes import output_of
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.tool_runs import run_tool
from tests.fakes.fake_apollo import ApolloUser, FakeApollo, Recorded
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

ASK = "Find Anna's email using my Apollo credits for this saved campaign; exclude Acme."


def matched(fake_apollo: FakeApollo) -> list[Recorded]:
    """Apollo's paid email lookups so far."""
    return [
        request
        for request in fake_apollo.requests
        if request.body.get("params", {}).get("name") == "apollo_people_bulk_match"
    ]


def _enriched(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_apollo: FakeApollo
) -> tuple[str, str, str]:
    """A saved campaign whose email step the user paid for on its card: its id, its list's and
    the Apollo connection's."""
    connect_apollo(
        rpc, browser, fake_apollo, ApolloUser("rep", "rep@acme.com", name="Rep", team_id="acme")
    )
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "apollo"
    )
    with closing(connect()) as database:
        listed = make_list(
            database,
            name="Shared buyers",
            ask="Founders",
            source="apollo",
            search={},
            people=[
                Prospect(name="Priya Shah", company="Acme", apollo_id="priya"),
                Prospect(name="Anna Weber", company="Werk", apollo_id="anna"),
            ],
            session_id=None,
            now=1.0,
        )
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Werk only",
                "mode": "draft",
                "audience": "Werk founders",
                "desired_count": 1,
                "requirements": ["email"],
                "exclusions": ["Acme"],
                "prospect_list_id": listed.list.id,
                "routes": [
                    {
                        "requirements": ["email"],
                        "connection_id": connection,
                        "tool": "FindApolloEmails",
                    }
                ],
            },
        },
    )
    campaign = made.result["campaign"]["id"]
    fake_apollo.answer(
        "apollo_people_bulk_match", {"matches": [{"id": "anna", "email": "anna@werk.de"}]}
    )
    fake_apollo.requests.clear()
    fake_openai.reply(_step(campaign, listed.list.id, "enrich"))
    fake_openai.reply("Prepared the current selected buyer.")
    rpc.submit(rpc.call("session.create")["session_id"], ASK)
    # Spending the user's credits waits on its card for their click.
    [card] = rpc.call("approval.list")["cards"]
    assert card["kind"] == "credits.spend"
    assert matched(fake_apollo) == []
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    return campaign, listed.list.id, connection


def _step(campaign: str, list_id: str, call_id: str) -> ToolCall:
    return ToolCall(
        "RunCampaignStep",
        {
            "campaign_id": campaign,
            "expected_revision": 1,
            "requirements": ["email"],
            "tool": "FindApolloEmails",
            "arguments": {"list": list_id},
        },
        call_id=call_id,
    )


def test_native_email_lookup_only_spends_on_current_campaign_people(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_apollo: FakeApollo
) -> None:
    _, list_id, _ = _enriched(rpc, browser, fake_openai, fake_apollo)

    matching = matched(fake_apollo)
    assert len(matching) == 1
    assert matching[0].body["params"]["arguments"]["details"] == [{"id": "anna"}]
    with closing(connect()) as database:
        retained = list_rows(database, list_id).rows
    assert len(retained) == 2
    assert retained[0].kept is True
    assert not retained[0].prospect.email
    assert retained[1].prospect.email == "anna@werk.de"


def test_a_step_paid_for_before_its_tool_was_renamed_is_not_paid_for_again(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_apollo: FakeApollo
) -> None:
    campaign, list_id, connection = _enriched(rpc, browser, fake_openai, fake_apollo)
    # The receipt as the release before kept it: under the tool's old name.
    with closing(connect()) as database, database:
        operation, arguments = database.execute(
            "SELECT id, arguments_json FROM campaign_operations WHERE campaign_id = ?",
            (campaign,),
        ).fetchone()
        old_key = hashlib.sha256(
            json.dumps(["prospects_enrich", connection + arguments]).encode()
        ).hexdigest()
        database.execute(
            "UPDATE campaign_operations SET tool = 'prospects_enrich', input_key = ? WHERE id = ?",
            (old_key, operation),
        )
        # Mid-way through its campaign, which has more to do.
        database.execute("UPDATE campaigns SET status = 'running' WHERE id = ?", (campaign,))
    fake_apollo.requests.clear()

    fake_openai.reply(_step(campaign, list_id, "again"))
    fake_openai.reply("Already prepared.")
    rpc.submit(rpc.call("session.create")["session_id"], ASK)

    assert output_of(fake_openai, "again")["operation_id"] == operation
    assert matched(fake_apollo) == []
    assert [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"] == []
