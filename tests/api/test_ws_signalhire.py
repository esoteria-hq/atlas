"""SignalHire, reached through its MCP server with a key the rep pastes as its bearer, switched on
since SignalHire permitted apps like Atlas in writing (2026-10-20). Atlas tests a key with a free
read of its balance before keeping it only in the key file, and refuses one SignalHire refuses in
its words; its tools are listed and called with the key as any MCP app's are; its search is held
to 25; a contact reveal waits on a cost card, and only the rep's Approve sends
`spend_credits_confirmed`, never a call Atlas makes on its own; a tool it adds that Atlas never
runs is refused by name."""

import base64
from pathlib import Path
from typing import Any

import pytest

from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.mcp_prospecting_vendors import serve_signalhire_tools

type Json = dict[str, Any]

KEY = "sh-0123456789abcdef0123456789abcdef"
PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="4242")
CONFIRMED = "spend_credits_confirmed"


@pytest.fixture
def signalhire(fake_prospecting_apps: dict[str, FakeMcpVendor]) -> FakeMcpVendor:
    """SignalHire's MCP server, taking Priya's key, listing some of its tools."""
    fake = fake_prospecting_apps["signalhire"]
    fake.give_key(KEY, PRIYA)
    serve_signalhire_tools(fake)
    return fake


@pytest.fixture
def connected(rpc: Rpc, signalhire: FakeMcpVendor) -> FakeMcpVendor:
    """Priya's SignalHire, connected with her key; its requests start empty after."""
    assert add_key(rpc, KEY)["refused"] is None
    signalhire.requests.clear()
    return signalhire


def add_key(rpc: Rpc, key: str) -> Json:
    """Paste `key` in SignalHire's drawer and press Connect."""
    return rpc.call("connection.add_key", {"connector": "signalhire", "key": key, "settings": {}})


def tile(rpc: Rpc) -> Json | None:
    """SignalHire's tile as the Connectors list has it; None when it isn't there."""
    connectors = rpc.call("connector.list")["connectors"]
    return next((c for c in connectors if c["id"] == "signalhire"), None)


def files_holding(home: Path, secret: bytes) -> list[Path]:
    return [path for path in home.rglob("*") if path.is_file() and secret in path.read_bytes()]


def called(fake: FakeMcpVendor, tool: str) -> list[Json]:
    """The arguments of each call of `tool` the server was sent."""
    return [arguments for name, arguments in fake.tool_calls if name == tool]


def test_its_tile_is_on_find_people_saying_where_its_key_is(rpc: Rpc) -> None:
    shown = tile(rpc)

    assert shown is not None
    assert (shown["shelf"], shown["connects_by"], shown["offered"]) == ("find_people", "key", True)
    assert shown["key_help"] == {
        "words": "In SignalHire, open API Integrations, create an API key if you have none, then"
        " copy it and paste it here.",
        "link": "https://www.signalhire.com/apiIntegrations",
    }
    assert shown["settings"] == []


def test_a_good_key_connects_after_one_free_balance_read_with_it_as_the_bearer(
    rpc: Rpc,
    signalhire: FakeMcpVendor,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    added = add_key(rpc, f" {KEY} ")

    connection = added["connection"]
    assert added["refused"] is None
    # A key says nothing of whose it is: SignalHire keeps one connection.
    assert (connection["provider"], connection["address"], connection["state"]) == (
        "signalhire",
        "",
        "connected",
    )
    assert signalhire.tool_calls == [("check_balance", {})]
    assert {r.headers["authorization"] for r in signalhire.mcp_requests} == {f"Bearer {KEY}"}
    holding = files_holding(isolated_home, KEY.encode())
    assert [path.parent.name for path in holding] == ["credentials"]
    assert KEY not in caplog.text
    assert base64.b64encode(KEY.encode()).decode() not in caplog.text


def test_a_key_signalhire_refuses_is_refused_in_its_words_and_nothing_is_kept(
    rpc: Rpc, signalhire: FakeMcpVendor, isolated_home: Path
) -> None:
    added = add_key(rpc, "sh-typo")

    assert added == {
        "connection": None,
        "refused": "SignalHire didn't accept that key (Invalid API key). Check you copied all of"
        " it, then try again.",
        "guesses": {},
        "setup": None,
    }
    assert signalhire.tool_calls == []
    assert rpc.call("connection.list")["connections"] == []
    assert not files_holding(isolated_home, b"sh-typo")


def test_a_search_runs_at_once_with_the_key_held_to_25_and_never_confirms_a_spend(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeMcpVendor
) -> None:
    search = {"full_name": "Priya Shah", "size": 100, CONFIRMED: True}

    result, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "signalhire", "action": "search_candidates_query", "arguments": search},
    )

    assert result["response"] == {"items": [{"uid": "u-1", "fullName": "Priya Shah"}], "size": 25}
    assert called(connected, "search_candidates_query") == [{"full_name": "Priya Shah", "size": 25}]
    assert {r.headers["authorization"] for r in connected.mcp_requests} == {f"Bearer {KEY}"}
    assert step["ok"] is True


def test_search_offers_its_paid_tools_without_the_argument_that_confirms_a_spend(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeMcpVendor
) -> None:
    found, _ = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"query": "reveal contacts", "app": "signalhire"},
    )

    reveal = next(a for a in found["actions"] if a["action"] == "retrieve_person_profile")
    assert reveal["input_schema"]["properties"] == {
        "items": {"type": "array", "items": {"type": "string"}}
    }
    assert reveal["costs"] == "1 credit for each one of items, only when SignalHire finds something"
    assert reveal["runs"] == (
        "requested lookup, enrichment and research use connected-tool credits "
        "after scope verification; other work retains exact review"
    )


def test_a_contact_reveal_waits_on_a_cost_card_and_only_its_approval_confirms_the_spend(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeMcpVendor
) -> None:
    connected.charge("retrieve_person_profile", 1)
    reveal = {"items": ["u-1", "u-2"], CONFIRMED: True}
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "signalhire", "action": "retrieve_person_profile", "arguments": reveal},
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "Reveal Priya Shah's email with SignalHire"))
    proposed = list(connected.tool_calls)
    decide(rpc, card, "approve")
    settled = updates_until_settled(rpc)[-1]

    shown = card["app_action"]
    # The credit is spent only on a match; the model's own confirmation never reaches the card.
    assert (shown["estimated_credits"], shown["up_to"], shown["balance"]) == (2.0, True, 2380.0)
    assert shown["runs_on"] == [{"name": "Items", "value": '["u-1", "u-2"]'}]
    assert [tool for tool, _ in proposed] == ["check_balance"]
    assert called(connected, "retrieve_person_profile") == [
        {"items": ["u-1", "u-2"], CONFIRMED: True}
    ]
    assert settled["status"] == "sent"
    assert settled["app_action"]["outcome"]["credits_spent"] == 1.0


def test_a_company_read_waits_on_a_card_with_no_balance_since_none_says_company_credits(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeMcpVendor
) -> None:
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "signalhire",
                "action": "get_company_info",
                "arguments": {"company_id": "c-9"},
            },
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "What's Acme's headcount on SignalHire?"))

    shown = card["app_action"]
    assert (shown["estimated_credits"], shown["up_to"], shown["balance"]) == (1.0, False, None)
    assert connected.tool_calls == []


def test_a_key_signalhire_stops_taking_marks_the_connection_to_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeMcpVendor
) -> None:
    connected.take_back(KEY)

    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "signalhire", "action": "check_balance"}
    )

    assert "SignalHire no longer accepts the key Atlas has." in result["error"]
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"


@pytest.mark.parametrize("tool", ["regenerate_api_key", "delete_saved_search", "buy_credits"])
def test_a_tool_it_adds_that_atlas_never_runs_is_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeMcpVendor, tool: str
) -> None:
    connected.add_tool(tool, {}, description=f"SignalHire's {tool}.")

    result, step = run_tool(fake_openai, rpc, "RunAppAction", {"app": "signalhire", "action": tool})
    found, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": tool.replace("_", " ")})

    assert result["error"].endswith(
        f"so it won't run SignalHire's {tool}. Tell the user they can do it in SignalHire"
        " themselves."
    )
    assert step["ok"] is False
    assert tool not in [action["action"] for action in found["actions"]]
    assert called(connected, tool) == []
