"""Atlas finds work emails itself, paid from the rep's Atlas balance: `ProposeSalesQuote` proposes a
click-only Quote card (`sales.quote`) priced by the engine from the server's price list, never the
model's figure; Pay and start sets the maximum aside and carries the task on at once;
`FindProspectEmails` looks each person up on Esoteria's Blitz key, charging only what was found,
and writes the emails onto a prospect list; when the task ends the quote settles and the card is
the receipt. Blitz is never named to the rep."""

import json
from contextlib import closing

import pytest

from atlas import paths
from atlas.integrations.blitz import KEY_NAME
from atlas.store.db import connect
from atlas.store.left_out import leave_out
from tests.api.rpc import Rpc, RpcError
from tests.api.sales_quotes import (
    GRANT,
    NOW,
    Json,
    output_of,
    price_list,
    receipt_update,
)
from tests.api.sales_quotes import propose as propose_quote
from tests.api.slack_cards import decide
from tests.api.tool_runs import permitted_capabilities
from tests.fakes.fake_blitz import KEY, FakeBlitz
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, task_note

PEOPLE = [
    {
        "name": f"Rep Number{n}",
        "title": "Head of Sales",
        "company": f"Fintech {n}",
        "linkedin": f"https://www.linkedin.com/in/rep-number{n}",
    }
    for n in range(1, 26)
]
# Blitz finds 15 of the 25: not the 2nd, 4th, 7th, 9th, 12th…
FOUND = {
    str(person["linkedin"]): f"rep{n}@fintech{n}.com"
    for n, person in enumerate(PEOPLE, 1)
    if n % 5 not in (2, 4)
}
QUOTE = {"who": "The 25 people you listed", "lines": [{"step": "work_emails", "most": 25}]}


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch, fake_blitz: FakeBlitz) -> None:
    """The server holds Esoteria's Blitz key and its price list; Blitz knows 15 of the people."""
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list()
    for url, email in FOUND.items():
        fake_blitz.email(url, email)


def propose(fake_openai: FakeOpenAI, rpc: Rpc, quote: Json = QUOTE) -> tuple[str, Json]:
    """A chat run in which the model asks for a quote; the session and the Quote card."""
    ask = "Find the work emails of these 25 people: " + json.dumps(PEOPLE)
    return propose_quote(fake_openai, rpc, quote, ask)


def action_cards(body: Json) -> list[Json]:
    """The reviewed cards the Task note of a run's request carries."""
    frame = task_note(body).partition("[CURRENT TASK]\n")[2]
    state, _ = json.JSONDecoder().raw_decode(frame[frame.index("{") :])
    return json.loads(state["action_cards"])


def updates_of(events: list[Json], card_id: str) -> list[Json]:
    return [
        e["payload"]["card"]
        for e in events
        if e["type"] == "approval.update" and e["payload"]["card"]["id"] == card_id
    ]


def pay_and_find(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, card: Json, people: list[Json] = PEOPLE
) -> list[Json]:
    """Pay and start, the task carrying on to look the people up; the events through its reply."""
    fake_openai.reply(
        ToolCall("FindProspectEmails", {"name": "Your 25 people", "people": people}, call_id="find")
    )
    fake_openai.reply("Found 15 of the 25 work emails.")
    decide(rpc, card, "approve")
    return rpc.events_until_complete(session_id=session_id)


def test_a_quote_is_a_click_only_card_the_engine_prices_from_the_price_list(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    written = [{"step": "work_emails", "most": 25, "price_each": 5, "most_cost": 125}]

    _, card = propose(
        fake_openai, rpc, {"who": "The 25 people you listed", "lines": written, "total": 125}
    )

    assert (card["kind"], card["status"], card["click_only"]) == ("sales.quote", "pending", True)
    assert card["summary"] == "Find work emails, up to 25"
    assert card["quote"] == {
        "who": "The 25 people you listed",
        "lines": [
            {
                "step": "work_emails",
                "what": "Find work emails",
                "most": 25,
                "per": None,
                "price_each_micro_usd": 1_000,
                "most_cost_micro_usd": 25_000,
            }
        ],
        "sending": None,
        "footer": None,
        "mailboxes": None,
        "renewing": None,
        "mailboxes_ready": None,
        "maximum_micro_usd": 25_000,
        "set_aside_micro_usd": 30_000,
        "balance_micro_usd": GRANT,
        "left_after_micro_usd": GRANT - 30_000,
        "held_back": None,
        "expires_at": NOW + 24 * 3600,
        "receipt": None,
    }
    assert output_of(fake_openai, "call-quote") == {
        "card": f"“{card['summary']}” is now a card in the chat (id: {card['id']}).",
        "approval_id": card["id"],
        "quoted": "finding work emails for up to 25 people at $0.001 each, up to $0.025.",
        "message": "Prepared a Quote card. It waits for your Pay and start.",
        "after_payment": "Once the user pays, this task carries on by itself: find the emails"
        " with FindProspectEmails.",
    }
    assert fake_blitz.requests == []
    assert rpc.call("balance.read")["available_micro_usd"] == GRANT


def test_pay_and_start_sets_the_maximum_aside_and_carries_the_task_on_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    session_id, card = propose(fake_openai, rpc)
    asked_before = len(fake_openai.requests)

    events = pay_and_find(fake_openai, rpc, session_id, card)

    assert [c["status"] for c in updates_of(events, card["id"])][:2] == ["sending", "sent"]
    [shown] = action_cards(fake_openai.requests[asked_before])
    assert shown["id"] == card["id"]
    assert (shown["kind"], shown["status"]) == ("sales.quote", "sent")
    assert fake_blitz.looked_up == [person["linkedin"] for person in PEOPLE]
    assert events[-1]["payload"]["text"] == "Found 15 of the 25 work emails."


def test_each_email_found_is_charged_and_written_onto_the_list_and_misses_are_free(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    session_id, card = propose(fake_openai, rpc)

    pay_and_find(fake_openai, rpc, session_id, card)

    found = output_of(fake_openai, "find")
    assert (found["looked_up"], found["found"], found["not_found"]) == (25, 15, 10)
    assert found["charged_micro_usd"] == 15_000
    assert found["list"] == "Your 25 people"
    assert found["rows"][0] == {
        "row": 1,
        "name": "Rep Number1",
        "title": "Head of Sales",
        "company": "Fintech 1",
        "linkedin": "https://www.linkedin.com/in/rep-number1",
        "email": "rep1@fintech1.com",
        "email_status": "from_atlas_data_partner",
    }
    assert found["rows"][1]["email_status"] == "not_found"
    assert "email" not in found["rows"][1]
    assert found["message"] == (
        "Looked up 25 people: found 15 work emails, $0.015 from the Sales quote; 10 not found,"
        " free. They're on the list “Your 25 people”."
    )
    charges = [e for e in rpc.call("balance.read")["entries"] if e["kind"] == "charge"]
    assert [e["amount_micro_usd"] for e in charges] == [1_000] * 15


def test_each_lookup_is_charged_the_records_blitz_counted(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    three = PEOPLE[:3]
    fake_blitz.email(str(three[0]["linkedin"]), "rep1@fintech1.com", records=2)
    session_id, card = propose(
        fake_openai, rpc, {"who": "Three people", "lines": [{"step": "work_emails", "most": 3}]}
    )

    pay_and_find(fake_openai, rpc, session_id, card, three)

    found = output_of(fake_openai, "find")
    assert (found["found"], found["not_found"], found["charged_micro_usd"]) == (2, 1, 3_000)
    charges = [e for e in rpc.call("balance.read")["entries"] if e["kind"] == "charge"]
    assert sorted(e["amount_micro_usd"] for e in charges) == [1_000, 2_000]


def test_a_quote_never_looks_up_more_people_than_it_covers(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    session_id, card = propose(
        fake_openai, rpc, {"who": "Two people", "lines": [{"step": "work_emails", "most": 2}]}
    )

    pay_and_find(fake_openai, rpc, session_id, card, PEOPLE[:3])

    found = output_of(fake_openai, "find")
    assert fake_blitz.looked_up == [PEOPLE[0]["linkedin"], PEOPLE[1]["linkedin"]]
    assert found["looked_up"] == 2
    assert "1 more is past what the quote covers" in found["message"]


def test_when_the_task_ends_the_quote_settles_and_the_card_shows_the_receipt(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, card = propose(fake_openai, rpc)
    pay_and_find(fake_openai, rpc, session_id, card)

    settled = receipt_update(rpc, card["id"])

    assert settled["status"] == "sent"
    assert settled["quote"]["receipt"] == {
        "lines": [
            {
                "step": "work_emails",
                "what": "Find work emails",
                "quoted": 25,
                "found": 15,
                "not_found": 10,
                "charged_micro_usd": 15_000,
            }
        ],
        "charged_micro_usd": 20_000,
        "returned_micro_usd": 10_000,
        "balance_micro_usd": GRANT - 20_000,
        "stopped": False,
        "paused": None,
        "mailboxes_end_at": None,
    }
    balance = rpc.call("balance.read")
    assert (balance["available_micro_usd"], balance["held_micro_usd"]) == (GRANT - 20_000, 0)
    assert [e["kind"] for e in balance["entries"]][:2] == ["release", "charge"]


def test_a_spoken_approve_never_pays(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, card = propose(fake_openai, rpc)

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "approval.decide", {"approval_id": card["id"], "decision": "approve", "by": "spoken"}
        )

    assert (refused.value.code, refused.value.message) == (4011, "This one needs a click.")
    assert rpc.call("approval.list")["cards"][0]["status"] == "pending"
    assert rpc.call("balance.read")["held_micro_usd"] == 0


def test_pay_is_held_back_with_its_reason_when_the_most_it_can_cost_is_past_the_balance(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    price_list("2")

    _, card = propose(
        fake_openai, rpc, {"who": "Heads of sales", "lines": [{"step": "work_emails", "most": 600}]}
    )
    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")

    held_back = "That's more than your Atlas balance of $1,000.00: ask Atlas for fewer."
    assert card["quote"]["maximum_micro_usd"] == 1_200_000_000
    assert card["quote"]["held_back"] == held_back
    assert refused.value.message == held_back
    assert rpc.call("balance.read")["held_micro_usd"] == 0
    assert fake_blitz.requests == []


def test_a_quote_the_balance_no_longer_covers_cant_be_paid(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    price_list("2")
    plan = {"who": "Heads of sales", "lines": [{"step": "work_emails", "most": 300}]}
    first_session, first = propose(fake_openai, rpc, plan)
    _, second = propose(fake_openai, rpc, plan)
    working = Hold()
    fake_openai.reply("Looking them up.", working)

    decide(rpc, first, "approve")
    working.wait_reached()
    try:
        with pytest.raises(RpcError) as refused:
            decide(rpc, second, "approve")
        listed = {c["id"]: c for c in rpc.call("approval.list")["cards"]}
    finally:
        working.release()
    rpc.events_until_complete(session_id=first_session)

    held_back = (
        "Your Atlas balance has gone down to $400.00 since this quote, so it no longer covers the"
        " $600.00 it sets aside: ask Atlas for fewer."
    )
    assert refused.value.message == held_back
    assert listed[second["id"]]["quote"]["held_back"] == held_back
    assert listed[second["id"]]["status"] == "pending"


def test_lookups_are_refused_without_an_accepted_quote_and_ask_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("FindProspectEmails", {"people": PEOPLE[:2]}, call_id="find"))
    fake_openai.reply("I need a quote first.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Find their work emails")

    assert output_of(fake_openai, "find") == {
        "error": "No accepted Sales quote covers finding work emails in this task. Propose one"
        " with ProposeSalesQuote; the lookups start once the user presses Pay and start."
    }
    assert fake_blitz.requests == []


def test_people_the_rep_left_out_are_dropped_before_any_lookup(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    with closing(connect()) as database:
        leave_out(database, name="Rep Number1", company="Fintech 1", now=1.0)
    session_id, card = propose(fake_openai, rpc)

    pay_and_find(fake_openai, rpc, session_id, card)

    found = output_of(fake_openai, "find")
    assert (found["looked_up"], found["found"], found["left_out"]) == (24, 14, 1)
    assert PEOPLE[0]["linkedin"] not in fake_blitz.looked_up


def test_blitz_is_never_named_to_the_rep_or_the_model(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id, card = propose(fake_openai, rpc)
    events = pay_and_find(fake_openai, rpc, session_id, card)
    settled = receipt_update(rpc, card["id"])

    shown = json.dumps([card, settled, events, rpc.call("balance.read")])
    told = json.dumps([conversation(r) for r in fake_openai.requests])
    noted = json.dumps([task_note(r) for r in fake_openai.requests])
    assert "blitz" not in (shown + told + noted).lower()


@pytest.mark.parametrize("missing", ["key", "price list"])
def test_chat_offers_neither_tool_until_the_server_has_the_key_and_the_price_list(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    if missing == "key":
        monkeypatch.delenv(KEY_NAME)
    else:
        paths.config_file().unlink()

    offered = permitted_capabilities(fake_openai, rpc)

    assert {"ProposeSalesQuote", "FindProspectEmails"}.isdisjoint(offered)


def test_chat_offers_both_tools_once_the_server_has_the_key_and_the_price_list(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert {"ProposeSalesQuote", "FindProspectEmails"} <= set(
        permitted_capabilities(fake_openai, rpc)
    )
