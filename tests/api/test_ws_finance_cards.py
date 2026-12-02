"""Changing the rep's money apps on a Finance card (`finance.write`): `ProposeFinanceChange` reads
the record the change touches, proposes a card showing the account, the record and the change, and
returns at once with Brex unchanged; Dismiss changes nothing; Approve reads the record again and,
while the card still holds, makes the change once, even across a restart; a record gone or changed
meanwhile stops it in words; Brex failing on its side mid-change ends it unknown, a refusal fails it
in Brex's words; a chat task or a routine leaves the card waiting for the rep
(docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md)."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from atlas.tools.toolsets import tools_in
from tests.api.action_decisions import woken_told
from tests.api.finance_chat import connect_brex, run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_results import result_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_brex import BrexUser, FakeBrex
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.waits import HANG_GUARD, until

type Json = dict[str, Any]

PRIYA = BrexUser("bu-priya", "priya@acme.com", "Priya", "Rao")
DINNER: Json = {
    "id": "ex-1",
    "memo": None,
    "merchant": {"raw_descriptor": "NOBU MALIBU"},
    "purchased_amount": {"amount": 18450, "currency": "USD"},
    "purchased_at": "2026-10-11T19:00:00Z",
    "receipts": [],
}
MEMO = {"expense_id": "ex-1", "memo": "Dinner with Acme"}
WRITES = ("update_expense_memo", "replace_attendees_for_card_expense")


def propose(fake_openai: FakeOpenAI, rpc: Rpc, **given: Any) -> tuple[str, list[Json]]:
    """A chat run in which the model calls ProposeFinanceChange once for Brex's memo_set (with
    `given` besides); the session and its events."""
    fake_openai.reply(
        ToolCall(
            "ProposeFinanceChange",
            {"app": "brex", "action": "memo_set", "arguments": MEMO, **given},
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Add 'Dinner with Acme' as the memo on last night's")


def tool_output(fake_openai: FakeOpenAI) -> Json:
    item = result_item(fake_openai, "call-1")
    return json.loads(item["output"])


def writes(fake_brex: FakeBrex) -> list[tuple[str, Json, str]]:
    return [call for call in fake_brex.tool_calls if call[0] in WRITES]


def connected(rpc: Rpc, browser: TestClient, fake_brex: FakeBrex) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    fake_brex.answer("get_expense_by_id", DINNER)


def test_a_memo_change_proposes_a_finance_card_showing_the_expense_and_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)

    session_id, events = propose(fake_openai, rpc)

    card = card_of(events)
    assert (card["kind"], card["status"], card["session_id"]) == (
        "finance.write",
        "pending",
        session_id,
    )
    assert card["account"] == "priya@acme.com"
    assert card["summary"] == "Set the memo on NOBU MALIBU, $184.50 on 2026-10-11"
    assert card["finance"] == {
        "app": "Brex",
        "action": "memo_set",
        "lines": [
            {"label": "Merchant", "value": "NOBU MALIBU"},
            {"label": "Amount", "value": "$184.50"},
            {"label": "Date", "value": "2026-10-11"},
            {"label": "Memo now", "value": "None"},
            {"label": "New memo", "value": "Dinner with Acme"},
        ],
        "money": {"amount_minor": 18450, "currency": "USD", "display": "$184.50"},
        "warnings": [],
        "outcome": None,
    }
    said = tool_output(fake_openai)
    assert said["approval_id"] == card["id"]
    assert said["message"] == (
        "Proposed: “Set the memo on NOBU MALIBU, $184.50 on 2026-10-11” in priya@acme.com (Brex)"
        " is waiting for the user's yes in Atlas. Nothing has changed in Brex: don't say it's"
        " done."
    )
    assert fake_brex.tool_calls[-1] == ("get_expense_by_id", {"expense_id": "ex-1"}, PRIYA.email)
    assert writes(fake_brex) == []
    assert [waiting["id"] for waiting in rpc.call("approval.list")["cards"]] == [card["id"]]


def test_dismiss_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    _, events = propose(fake_openai, rpc)

    dismissed = decide(rpc, card_of(events), "dismiss")

    assert dismissed["status"] == "dismissed"
    assert rpc.call("approval.list")["cards"] == []
    with pytest.raises(RpcError):
        decide(rpc, card_of(events), "approve")
    assert writes(fake_brex) == []


def test_approve_reads_the_expense_again_then_sets_the_memo_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    session_id, events = propose(fake_openai, rpc)
    card = card_of(events)
    calls = len(fake_brex.tool_calls)

    answered = decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert answered["status"] == "sending"
    assert [update["status"] for update in updates] == ["sending", "sent"]
    assert updates[-1]["finance"]["outcome"] == "Brex made the change."
    assert fake_brex.tool_calls[calls:] == [
        ("get_expense_by_id", {"expense_id": "ex-1"}, PRIYA.email),
        ("update_expense_memo", MEMO, PRIYA.email),
    ]
    # The yes ran the stored action alone: Atlas hears of it with the user's next message.
    # Atlas is asked nothing but the reply its wake wants (`api/chat_wakes.py`).
    with pytest.raises(RpcError, match="already approved"):
        decide(rpc, card, "approve")
    assert len(writes(fake_brex)) == 1
    fake_openai.reply("The memo is set.")
    rpc.submit(session_id, "Did the memo go on?")
    # A chat card that spends money: its outcome woke Atlas (`api/chat_wakes.py`).
    told = woken_told(fake_openai.requests)
    assert "The user pressed Approve on your card to spend" in told
    assert "Brex made the change." in told


def test_an_edit_is_refused_since_a_finance_card_has_none(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    _, events = propose(fake_openai, rpc)

    with pytest.raises(RpcError):
        decide(rpc, card_of(events), "approve", {"text": "Lunch with Acme"})

    assert writes(fake_brex) == []
    assert [card["status"] for card in rpc.call("approval.list")["cards"]] == ["pending"]


def approved(fake_openai: FakeOpenAI, rpc: Rpc, events: list[Json]) -> Json:
    """The rep approves the card `events` proposed: the card as it settled."""
    decide(rpc, card_of(events), "approve")
    return updates_until_settled(rpc)[-1]


def test_an_expense_brex_no_longer_has_stops_the_card_and_nothing_is_written(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    _, events = propose(fake_openai, rpc)
    fake_brex.fail("get_expense_by_id", "Expense ex-1 was not found.")

    settled = approved(fake_openai, rpc, events)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "Atlas couldn't read it again in Brex before changing it: Brex said: Expense ex-1 was not"
        " found. Nothing was changed.",
    )
    assert writes(fake_brex) == []


def test_an_expense_that_reads_empty_now_stops_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    _, events = propose(fake_openai, rpc)
    fake_brex.answer("get_expense_by_id", {})

    settled = approved(fake_openai, rpc, events)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "Brex no longer has what the card changes, so nothing was changed.",
    )
    assert writes(fake_brex) == []


def test_a_memo_someone_changed_since_the_card_stops_it_so_their_words_stay(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    _, events = propose(fake_openai, rpc)
    fake_brex.answer("get_expense_by_id", {**DINNER, "memo": "Team dinner"})

    settled = approved(fake_openai, rpc, events)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "In Brex, its memo changed after the card was made, so nothing was changed. Ask Atlas for"
        " a new card.",
    )
    assert writes(fake_brex) == []


def test_brex_failing_on_its_side_mid_change_ends_unknown_with_where_to_check(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    _, events = propose(fake_openai, rpc)
    fake_brex.fail_on_its_side("update_expense_memo")

    settled = approved(fake_openai, rpc, events)

    assert (settled["status"], settled["problem"]) == (
        "unknown",
        "Atlas can't tell whether Brex made the change: check it in Brex before asking again.",
    )
    assert len(writes(fake_brex)) == 1


def test_brex_refusing_the_change_fails_the_card_in_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    _, events = propose(fake_openai, rpc)
    fake_brex.fail("update_expense_memo", "Memos can't be changed on a submitted expense.")

    settled = approved(fake_openai, rpc, events)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "Brex said: Memos can't be changed on a submitted expense. Nothing was changed.",
    )


def test_a_change_cut_off_by_a_restart_is_unknown_and_never_made_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    clock: MovableClock,
) -> None:
    connected(rpc, browser, fake_brex)
    session_id, events = propose(fake_openai, rpc)
    hold = fake_brex.hold("update_expense_memo")
    decide(rpc, card_of(events), "approve")
    hold.wait_reached()

    restarted = create_app(
        openai=fake_openai.client(), clock=clock, providers=Providers(fake_brex.provider())
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        again = Rpc(socket)
        history = again.call("session.history", {"session_id": session_id})
        with pytest.raises(RpcError):
            decide(again, card_of(events), "approve")
    hold.release()
    updates_until_settled(rpc)

    reply = history["messages"][-1]
    card = next(part["card"] for part in reply["parts"] if part["kind"] == "approval")
    assert (card["kind"], card["status"], card["problem"]) == (
        "finance.write",
        "unknown",
        "Atlas can't tell whether the change was made: check it in the app before asking again.",
    )
    assert len(writes(fake_brex)) == 1


def test_a_chat_task_leaves_the_finance_card_waiting_for_the_rep(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    """The rep's request carries out most actions at once, but never a finance change."""
    connected(rpc, browser, fake_brex)

    session_id, events = propose(fake_openai, rpc)

    with closing(connect()) as database:
        [(tasks,)] = database.execute(
            "SELECT count(*) FROM tasks WHERE session_id = ?", (session_id,)
        ).fetchall()
        [(requested,)] = database.execute("SELECT count(*) FROM requested_actions").fetchall()
    assert (tasks, requested) == (1, 0)
    assert card_of(events)["status"] == "pending"
    assert "action_id" not in tool_output(fake_openai)
    assert writes(fake_brex) == []


def test_a_routine_proposes_the_card_and_it_waits_for_the_rep(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Expense memos",
            "instruction": "Add a memo to each of my Brex expenses from client dinners",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply(
        ToolCall(
            "ProposeFinanceChange",
            {"app": "brex", "action": "memo_set", "arguments": MEMO},
            call_id="call-1",
        )
    )
    fake_openai.reply("A memo is waiting for your approval.")

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    finished(rpc, task_id)

    [card] = until(lambda: rpc.call("approval.list")["cards"])
    assert (card["kind"], card["status"]) == ("finance.write", "pending")
    offered = {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
    assert "CallDynamicTool" in offered
    assert writes(fake_brex) == []

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(writes(fake_brex)) == 1


def test_compose_and_subagents_are_never_offered_a_finance_change() -> None:
    assert "ProposeFinanceChange" in tools_in("chat")
    assert "ProposeFinanceChange" not in tools_in("compose")
    assert "ProposeFinanceChange" not in tools_in("child")


def test_the_model_is_told_every_finance_change_waits_for_the_rep(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)

    propose(fake_openai, rpc)

    sent = fake_openai.requests[0]
    # v2's Autonomy: what can't be undone is asked first; the change's own card waits for the user.
    assert (
        "a wrong guess has real consequences: deleting, sending messages, submitting forms, "
        in (prompt_sent(sent))
    )
    assert "purchasing" in prompt_sent(sent)
    assert (
        "Nothing has changed in Brex: don't say it's done." in tool_output(fake_openai)["message"]
    )
    from tests.api.tool_runs import describe_tools

    described = describe_tools(fake_openai, rpc, "ProposeFinanceChange")["ProposeFinanceChange"]
    assert "nothing changes until they press its yes" in described["description"]


def finished(rpc: Rpc, task_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = next(t for t in rpc.call("task.list")["tasks"] if t["id"] == task_id)
        if task["status"] in {"completed", "failed", "stopped", "waiting"}:
            return task
        time.sleep(0.02)
    raise AssertionError("The routine did not finish")


def test_a_read_wrong_arguments_or_an_expense_brex_cant_find_make_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)

    def change(action: str, arguments: Json) -> Json:
        return run_tool(
            fake_openai,
            rpc,
            "ProposeFinanceChange",
            {"app": "brex", "action": action, "arguments": arguments},
        )[0]

    read = change("expense_get", {"expense_id": "ex-1"})
    wrong = change("memo_set", {"memo": "Dinner"})
    fake_brex.fail("get_expense_by_id", "Expense ex-9 was not found.")
    missing = change("memo_set", {"expense_id": "ex-9", "memo": "Dinner"})

    assert read["error"] == "expense_get only reads Brex: run it with RunFinanceRead."
    assert wrong["error"] == "memo_set needs expense_id."
    assert missing["error"] == (
        "Atlas couldn't read what it would change: Brex said: Expense ex-9 was not found. No card"
        " was made."
    )
    assert rpc.call("approval.list")["cards"] == []
    assert writes(fake_brex) == []


def test_with_two_brex_accounts_the_model_must_say_which(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connected(rpc, browser, fake_brex)
    connect_brex(rpc, browser, fake_brex, BrexUser("bu-globex", "priya@globex.com"))

    unnamed, _ = run_tool(
        fake_openai,
        rpc,
        "ProposeFinanceChange",
        {"app": "brex", "action": "memo_set", "arguments": MEMO},
    )
    _, events = propose(fake_openai, rpc, account="priya@globex.com")

    assert unnamed["error"] == (
        "Say which Brex account. Connected: priya@acme.com (Brex), priya@globex.com (Brex)."
    )
    assert card_of(events)["account"] == "priya@globex.com"
