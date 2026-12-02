"""Helpers for Sales quote tests at the engine's socket: the server's price list and the Profile's
Blitz share, the rep's business address and the footer it makes, a chat run that proposes a quote
(and one the user pays, that goes on to look things up), what a tool call gave the model, the
charges on the Atlas balance, and the card's receipt once its task ends."""

import json
from typing import Any

from atlas import paths
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

# The engine's clock: 2026-10-09 15:00 UTC.
NOW = 1_791_558_000.0
GRANT = 1_000_000_000


# A Blitz share so large no test reaches it unless it means to: requests a second, records a month.
SHARE = (100, 100_000)


def price_list(
    rep_price: str = "0.001",
    *,
    share: tuple[float, int] | None = SHARE,
    mailboxes: bool = False,
) -> None:
    """The server's price list, a Blitz result at `rep_price` from 2026-10-01 (and with
    `mailboxes`, an Atlas mailbox at $10 a month and its domain at $15 a year from then), and the
    Profile's Blitz share (`blitz_share`; None: no share set)."""
    paths.config_file().write_text(
        "price_list:\n"
        + _priced("blitz_result", rep_price)
        + (_priced("instantly_mailbox_month", "10") if mailboxes else "")
        + (_priced("instantly_domain_year", "15") if mailboxes else "")
        + (blitz_share(*share) if share else "")
    )


def _priced(unit: str, price: str, dated: str = "2026-10-01") -> str:
    return (
        f"  {unit}:\n"
        f"    - dated: {dated}\n"
        f"      supplier_cost_usd: {price}\n"
        f"      rep_price_usd: {price}\n"
    )


# The rep's business address as they type it, and the footer every email of a campaign Atlas runs
# ends with once it is saved.
ADDRESS: Json = {"company": "Acme Inc", "address": "1 Main St\nSpringfield, IL 62701"}
FOOTER = (
    "Acme Inc · 1 Main St, Springfield, IL 62701\n"
    'Not interested? Reply "stop" and I won\'t email again.'
)


def save_address(rpc: Rpc) -> None:
    """The user's business address saved over the wire, as Atlas keeps it once they give it."""
    rpc.call("rep.save_business_address", ADDRESS)


def blitz_share(requests_a_second: float, records_a_month: int) -> str:
    """config.yaml's `blitz_share:`, the operator's share of the Blitz key for this Profile."""
    return (
        "blitz_share:\n"
        f"  requests_a_second: {requests_a_second}\n"
        f"  records_a_month: {records_a_month}\n"
    )


def propose(fake_openai: FakeOpenAI, rpc: Rpc, quote: Json, ask: str) -> tuple[str, Json]:
    """A chat run in which the model asks for `quote` after the rep's `ask`; the session and the
    Quote card."""
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("ProposeSalesQuote", quote, call_id="call-quote"))
    fake_openai.reply("Here's what it costs: press Pay and start when you're happy.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, ask)
    return session_id, card_of(events)


def output_of(fake_openai: FakeOpenAI, call_id: str) -> Json:
    """What the call `call_id` gave back to the model, as the latest request sending it did (a
    Subagent's own request, for its calls)."""
    return json.loads(
        next(
            item["output"]
            for request in reversed(fake_openai.requests)
            for item in conversation(request)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def receipt_update(rpc: Rpc, card_id: str) -> Json:
    """The approval.update that turns the card into its receipt."""
    while True:
        event = rpc.event()
        card = event["payload"].get("card") if event["type"] == "approval.update" else None
        if card and card["id"] == card_id and card["quote"]["receipt"]:
            return card


def charges(rpc: Rpc) -> list[int]:
    """Each charge on the Atlas balance, oldest first."""
    entries = rpc.call("balance.read")["entries"]
    return [e["amount_micro_usd"] for e in reversed(entries) if e["kind"] == "charge"]


def replied(rpc: Rpc, session_id: str, text: str) -> None:
    """Read the session's events until Atlas replies `text`."""
    while rpc.events_until_complete(session_id=session_id)[-1]["payload"]["text"] != text:
        pass


def paid_and_found(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    plan: Json,
    *calls: ToolCall,
    ask: str = "Find the work emails of these people",
    reply: str = "Done.",
) -> tuple[str, Json]:
    """The rep asks, Atlas quotes `plan`, the rep presses Pay and start and the task carries on
    making `calls`; the session and the Quote card once the task has replied."""
    session_id, card = propose(fake_openai, rpc, plan, ask)
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply(reply)
    decide(rpc, card, "approve")
    replied(rpc, session_id, reply)
    return session_id, card
