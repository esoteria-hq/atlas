"""Reading the rep's money from chat: `ListFinanceActions` lists the actions of the finance apps the
rep connected, with their arguments, and `RunFinanceRead` runs one of Brex's reads at once on every
Brex account (or the one named), each answer naming its account, its amounts as money with a
display string, cut to size; an account that fails is named under problems while the others
answer; anything off Atlas's catalogue, a change, or arguments that don't fit are refused before
Brex hears of it; a provider the profile switched off is refused; an expired token is refreshed."""

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.api.finance_chat import connect_brex, run_tool, switch_finance
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_brex import BrexUser, FakeBrex
from tests.fakes.fake_openai import FakeOpenAI, conversation

type Json = dict[str, Any]

PRIYA = BrexUser("bu-priya", "priya@acme.com", "Priya", "Rao")
PRIYA_AT_GLOBEX = BrexUser("bu-globex", "priya@globex.com", "Priya", "Rao")
DINNER: Json = {
    "id": "ex-1",
    "memo": "Dinner with Acme",
    "merchant": {"raw_descriptor": "NOBU MALIBU"},
    "purchased_amount": {"amount": 18450, "currency": "USD"},
    "purchased_at": "2026-10-07T19:00:00Z",
    "receipts": [],
}
WEEK = {"from_date": "2026-10-05", "to_date": "2026-10-09"}


def read_expenses(fake_openai: FakeOpenAI, rpc: Rpc, **given: Any) -> tuple[Json, Json]:
    arguments = {"app": "brex", "action": "expenses_list", "arguments": WEEK, **given}
    return run_tool(fake_openai, rpc, "RunFinanceRead", arguments)


def test_finance_actions_lists_brexs_actions_with_their_arguments(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)

    result, _ = run_tool(fake_openai, rpc, "ListFinanceActions", {})

    actions = {a["action"]: a for a in result["actions"]}
    assert result["apps"] == [{"app": "brex", "name": "Brex", "accounts": ["priya@acme.com"]}]
    assert actions["expenses_list"]["app"] == "brex"
    assert actions["expenses_list"]["does"] == "read"
    assert set(actions["expenses_list"]["arguments"]["properties"]) == {
        "from_date",
        "to_date",
        "missing",
        "merchant",
        "cursor",
        "limit",
    }
    assert actions["expense_get"]["arguments"]["required"] == ["expense_id"]
    # Chat may propose a change on a Finance card, so its changes are listed too.
    assert actions["memo_set"]["does"] == "change"
    assert result["message"].endswith("propose a change with ProposeFinanceChange.")
    assert fake_brex.tool_calls[1:] == []


def test_finance_actions_finds_actions_by_the_reps_words(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)

    result, _ = run_tool(fake_openai, rpc, "ListFinanceActions", {"app": "Brex", "query": "trips"})

    assert [a["action"] for a in result["actions"]][:2] == ["trips_list", "bookings_list"]


def test_with_no_finance_app_connected_the_tools_say_to_connect_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    listed, step = run_tool(fake_openai, rpc, "ListFinanceActions", {})
    read, _ = read_expenses(fake_openai, rpc)

    assert listed["error"].startswith("No finance app is connected.")
    assert step["ok"] is False
    assert read["error"] == (
        "Brex isn't connected. Ask the user to connect Brex on the Connectors page, under Finance."
    )


def test_finance_read_reads_brex_at_once_naming_the_account_with_money_shown(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    fake_brex.answer("list_expenses", {"items": [DINNER], "next_cursor": None})

    result, step = read_expenses(fake_openai, rpc)

    assert fake_brex.tool_calls[-1] == (
        "list_expenses",
        {"purchased_at_start": "2026-10-05", "purchased_at_end": "2026-10-09"},
        "priya@acme.com",
    )
    [answered] = result["accounts"]
    assert answered["account"] == "priya@acme.com (Brex)"
    [expense] = answered["response"]["items"]
    assert expense["purchased_amount"] == {
        "amount_minor": 18450,
        "currency": "USD",
        "display": "$184.50",
    }
    assert expense["memo"] == "Dinner with Acme"
    assert "problems" not in result
    assert step["ok"] is True
    sent = [str(item.get("output", "")) for item in conversation(fake_openai.requests[-1])]
    assert any("$184.50" in output and "priya@acme.com (Brex)" in output for output in sent)


def test_each_brex_account_answers_and_one_that_fails_is_named_under_problems(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    connect_brex(rpc, browser, fake_brex, PRIYA_AT_GLOBEX)
    fake_brex.answer("list_expenses", {"items": [DINNER], "next_cursor": None})
    fake_brex.fail("list_expenses", "Expenses are unavailable.", user="priya@globex.com")

    result, step = read_expenses(fake_openai, rpc)
    named, _ = read_expenses(fake_openai, rpc, account="priya@acme.com")

    assert [a["account"] for a in result["accounts"]] == ["priya@acme.com (Brex)"]
    assert result["problems"] == [
        {"account": "priya@globex.com (Brex)", "problem": "Brex said: Expenses are unavailable."}
    ]
    assert step["ok"] is True
    assert [a["account"] for a in named["accounts"]] == ["priya@acme.com (Brex)"]
    assert "problems" not in named


def test_every_account_failing_fails_the_read_naming_each(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    fake_brex.fail("list_expenses", "Expenses are unavailable.")

    result, step = read_expenses(fake_openai, rpc)

    assert result["error"] == "No Brex account answered."
    assert result["problems"] == [
        {"account": "priya@acme.com (Brex)", "problem": "Brex said: Expenses are unavailable."}
    ]
    assert step["ok"] is False


def test_anything_off_the_catalogue_a_change_or_wrong_arguments_never_reach_brex(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    calls = len(fake_brex.tool_calls)

    off, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {"app": "brex", "action": "assign_limit_for_card_expenses", "arguments": {}},
    )
    change, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {"app": "brex", "action": "memo_set", "arguments": {"expense_id": "ex-1", "memo": "x"}},
    )
    wrong, _ = read_expenses(fake_openai, rpc, arguments={"from_date": 5, "to_day": "x"})

    assert off["error"] == (
        "Brex has no action assign_limit_for_card_expenses, and Atlas never calls anything off its"
        " list. Find one with ListFinanceActions."
    )
    assert change["error"] == "memo_set changes Brex, and RunFinanceRead only reads."
    assert wrong["error"] == "expenses_list takes no to_day."
    assert len(fake_brex.tool_calls) == calls


def test_a_provider_the_profile_switched_off_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    calls = len(fake_brex.tool_calls)
    switch_finance(brex=False)

    read, _ = read_expenses(fake_openai, rpc)
    listed, _ = run_tool(fake_openai, rpc, "ListFinanceActions", {})

    assert read["error"] == "Brex isn't switched on for this Atlas."
    assert listed["error"].startswith("No finance app is connected.")
    assert len(fake_brex.tool_calls) == calls


def test_an_expired_token_is_refreshed_and_the_read_goes_on(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    clock: MovableClock,
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    fake_brex.answer("list_expenses", {"items": [DINNER], "next_cursor": None})
    clock.now += timedelta(hours=2)

    result, _ = read_expenses(fake_openai, rpc)

    assert len(fake_brex.refreshes) == 1
    assert [a["account"] for a in result["accounts"]] == ["priya@acme.com (Brex)"]


def test_a_sign_in_brex_no_longer_honours_asks_the_rep_to_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    fake_brex.expire_access("priya@acme.com")
    fake_brex.refuse_refreshes("priya@acme.com")

    result, _ = read_expenses(fake_openai, rpc)

    [problem] = result["problems"]
    assert problem["problem"].startswith("priya@acme.com needs reconnecting:")
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"


def test_a_long_answer_is_cut_to_size_and_saved_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    many = [{**DINNER, "id": f"ex-{n}"} for n in range(400)]
    fake_brex.answer("list_expenses", {"items": many, "next_cursor": "c-2"})

    result, _ = read_expenses(fake_openai, rpc)

    [answered] = result["accounts"]
    assert "response" not in answered
    assert answered["saved_as"].startswith("saved/")
    assert len(answered["response_cut"]) < 31_000


def test_a_compose_press_reads_money_too(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Hi.")
    rpc.call("compose.submit", {"instruction": "what did I spend?", "screen": {"app": "Mail"}})
    rpc.events_until_complete()

    offered = {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
    assert {"GetDynamicTools", "CallDynamicTool"} <= offered
    from tests.api.tool_runs import describe_tools

    assert {"ListFinanceActions", "RunFinanceRead"} <= describe_tools(
        fake_openai, rpc, "ListFinanceActions", "RunFinanceRead"
    ).keys()
