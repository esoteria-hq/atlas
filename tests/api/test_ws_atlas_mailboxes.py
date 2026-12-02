"""Atlas mailboxes bought on a Sales quote, at the engine's socket with the fake Instantly: the
operator gives the Profile its Atlas-supplied Instantly workspace, never one of the rep's
connections; a quote's Atlas mailboxes and their domains are priced by Instantly's free price
check for the exact order of pre-warmed domains, never guessed; the months on the card change the
total; Pay and start orders them once, in the rep's name, charging the months at Instantly's price,
never refunded; an order whose outcome is unknown keeps its hold and is looked for among
Instantly's orders before it is ever asked again; and the mailboxes are read over the wire with
their end dates. Instantly is never named to the rep."""

import asyncio
import json
import time
from contextlib import closing, suppress
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.approvals.sales_quotes import PLANNED
from atlas.harness.draft_revising import INSTRUCTIONS
from atlas.instantly_workspace import WorkspaceInUse, save_workspace
from atlas.integrations.blitz import KEY_NAME
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from tests.api.instantly_chat import ACME_KEY, connect_instantly
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.sales_quotes import (
    GRANT,
    NOW,
    Json,
    charges,
    output_of,
    price_list,
    propose,
    receipt_update,
    replied,
)
from tests.api.slack_cards import decide
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY as BLITZ_KEY
from tests.fakes.fake_blitz import FakeBlitz
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent, task_note
from tests.fakes.side_calls import revised_draft
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


ATLAS_KEY = "inst-key-atlas-dana-0123456789"
ORDERS = "/api/v2/dfy-email-account-orders"
# Instantly's pre-warmed domains for sale, two mailboxes each.
FOR_SALE = {
    "reachacme.com": ["sam", "alex"],
    "tryreach.com": ["jo", "kim"],
    "getreach.co": ["ann", "bo"],
    "reachnow.org": ["lee", "max"],
}
MAILBOXES: Json = {
    "who": "Your campaign's mailboxes",
    "lines": [],
    "mailboxes": {"count": 6, "months": 1},
}
DOLLAR = 1_000_000


def give_workspace(fake_instantly: FakeInstantly, key: str = ATLAS_KEY) -> str:
    """The operator sets up the rep's workspace in Esoteria's Instantly account and stores its key
    for the Profile (`atlas instantly-workspace set`); the connection's id."""
    fake_instantly.add_workspace("ws-atlas-dana", "Atlas · Dana", key=key)
    with closing(connect()) as database:
        made = asyncio.run(
            save_workspace(database, key, http=httpx.AsyncClient(transport=fake_instantly), now=NOW)
        )
    fake_instantly.requests.clear()
    return made.id


@pytest.fixture
def workspace() -> bool:
    """Whether the operator gave the Profile its Atlas-supplied workspace."""
    return True


@pytest.fixture(autouse=True)
def switched_on(
    monkeypatch: pytest.MonkeyPatch, fake_instantly: FakeInstantly, workspace: bool
) -> None:
    """The server holds Esoteria's Blitz key and a price list with mailboxes; the Profile has its
    Atlas-supplied workspace; Instantly has pre-warmed domains for sale at $10 a mailbox a month
    and $15 a domain a year."""
    monkeypatch.setenv(KEY_NAME, BLITZ_KEY)
    price_list(mailboxes=True)
    if workspace:
        give_workspace(fake_instantly)
    for domain, prefixes in FOR_SALE.items():
        fake_instantly.orders.pre_warmed(domain, prefixes)


def refused(fake_openai: FakeOpenAI, rpc: Rpc, quote: Json) -> Json:
    """A chat run in which the model asks for `quote` and the engine refuses it; what the call
    gave the model, after which no card was proposed."""
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("ProposeSalesQuote", quote, call_id="call-quote"))
    fake_openai.reply("Atlas can't buy mailboxes just now.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Get me 6 mailboxes")
    assert not [e for e in events if e["type"] == "approval.request"]
    return output_of(fake_openai, "call-quote")


def _revising(body: Json) -> bool:
    """The side call that rewrites a card in the rep's words."""
    return prompt_sent(body) == INSTRUCTIONS


def orders_read(fake_instantly: FakeInstantly) -> int:
    """How many times Atlas read the workspace's orders, looking for one whose answer was lost."""
    return sum((r.method, r.path) == ("GET", ORDERS) for r in fake_instantly.requests)


def read_orders(fake_instantly: FakeInstantly, times: int) -> None:
    """Wait until Atlas has read the workspace's orders `times` times in all."""
    deadline = time.monotonic() + HANG_GUARD
    while orders_read(fake_instantly) < times:
        assert time.monotonic() < deadline, "Atlas never looked among Instantly's orders"
        time.sleep(0.01)


def looked(fake_instantly: FakeInstantly, clock: MovableClock, times: int = 1) -> None:
    """The clock moves a minute on `times` times, Atlas looking among the orders after each."""
    for _ in range(times):
        before = orders_read(fake_instantly)
        clock.now += timedelta(seconds=61)
        read_orders(fake_instantly, before + 1)


def order_asks(fake_instantly: FakeInstantly, *, simulation: bool) -> list[list[str]]:
    """The domains of each order Atlas asked Instantly for, its price checks or its orders."""
    return [
        [item["domain"] for item in r.body["items"]]
        for r in fake_instantly.requests
        if (r.method, r.path) == ("POST", ORDERS) and bool(r.body.get("simulation")) == simulation
    ]


def test_a_quotes_mailboxes_and_domains_are_priced_by_the_price_check_for_the_exact_order(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    written = {**MAILBOXES, "mailboxes": {"count": 6, "months": 1, "price_each": 1}}

    _, card = propose(fake_openai, rpc, written, "Get me 6 mailboxes for a month")

    assert card["quote"]["lines"] == [
        {
            "step": "mailboxes",
            "what": "Atlas mailboxes",
            "most": 6,
            "per": "month",
            "price_each_micro_usd": 10 * DOLLAR,
            "most_cost_micro_usd": 60 * DOLLAR,
        },
        {
            "step": "domains",
            "what": "Mailbox domains",
            "most": 3,
            "per": "year",
            "price_each_micro_usd": 15 * DOLLAR,
            "most_cost_micro_usd": 45 * DOLLAR,
        },
    ]
    assert card["quote"]["mailboxes"] == {"count": 6, "months": 1}
    assert card["quote"]["maximum_micro_usd"] == 105 * DOLLAR
    assert card["quote"]["left_after_micro_usd"] == GRANT - 105 * DOLLAR
    assert order_asks(fake_instantly, simulation=True)[-1] == [
        "reachacme.com",
        "tryreach.com",
        "getreach.co",
    ]
    assert order_asks(fake_instantly, simulation=False) == []
    told = output_of(fake_openai, "call-quote")
    said = f"{told['quoted']} {told['message']}"
    assert "6 Atlas mailboxes for 1 month" in said
    assert "instantly" not in (json.dumps(card) + said).lower()


# A month after the engine's clock (2026-10-09 15:00 UTC): when a month's Atlas mailboxes end.
A_MONTH_ON = 1_794_236_400.0
BOUGHT = [
    "sam@reachacme.com",
    "alex@reachacme.com",
    "jo@tryreach.com",
    "kim@tryreach.com",
    "ann@getreach.co",
    "bo@getreach.co",
]


def pay(fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, card: Json, reply: str) -> None:
    """Pay and start; the task carries on to `reply`."""
    fake_openai.reply(reply)
    decide(rpc, card, "approve")
    replied(rpc, session_id, reply)


def test_pay_and_start_buys_the_ready_now_mailboxes_once_in_the_reps_name(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    rpc.call("rep.rename", {"name": "Dana Whitfield"})
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes for a month")

    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")

    assert order_asks(fake_instantly, simulation=False) == [
        ["reachacme.com", "tryreach.com", "getreach.co"]
    ]
    assert fake_instantly.orders.placed == [
        ("ws-atlas-dana", ["reachacme.com", "tryreach.com", "getreach.co"])
    ]
    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR]
    listed = rpc.call("atlas_mailbox.list")["mailboxes"]
    assert [m["address"] for m in listed] == sorted(BOUGHT)
    assert {(m["months"], m["ends_at"], m["state"]) for m in listed} == {(1, A_MONTH_ON, "ordered")}
    assert {m["domain"] for m in listed} == {"reachacme.com", "tryreach.com", "getreach.co"}
    assert len({m["order_id"] for m in listed}) == 1
    named = {
        r.path.rsplit("/", 1)[-1]: r.body for r in fake_instantly.requests if r.method == "PATCH"
    }
    assert named == {
        address: {"first_name": "Dana", "last_name": "Whitfield"} for address in BOUGHT
    }
    told = task_note(fake_openai.requests[-1])
    assert "Atlas bought 6 Atlas mailboxes on 3 domains, theirs until November 9, 2026" in told
    # The supplier behind Atlas's mailboxes is never named; "Not connected: … Instantly" in the
    # capability line is about the user's own Instantly, which is a different thing.
    bought = [line for line in told.splitlines() if "Atlas bought" in line]
    assert bought and all("instantly" not in line.lower() for line in bought)


def test_the_receipt_shows_the_mailboxes_bought_their_charge_and_when_they_end(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes for a month")

    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")

    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]
    assert receipt["lines"] == [
        {
            "step": "mailboxes",
            "what": "Atlas mailboxes",
            "quoted": 6,
            "found": 6,
            "not_found": 0,
            "charged_micro_usd": 60 * DOLLAR,
        },
        {
            "step": "domains",
            "what": "Mailbox domains",
            "quoted": 3,
            "found": 3,
            "not_found": 0,
            "charged_micro_usd": 45 * DOLLAR,
        },
    ]
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (105 * DOLLAR, 0)
    assert receipt["balance_micro_usd"] == GRANT - 105 * DOLLAR
    assert receipt["mailboxes_end_at"] == A_MONTH_ON


def costs(card: Json) -> list[tuple[str, int]]:
    """Each line of the card's quote and the most it can cost, in dollars."""
    return [
        (line["step"], line["most_cost_micro_usd"] // DOLLAR) for line in card["quote"]["lines"]
    ]


def test_the_months_buttons_keep_the_mailboxes_longer_and_the_total_follows(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    checks = len(order_asks(fake_instantly, simulation=True))

    three = rpc.call("approval.quote_months", {"approval_id": card["id"], "months": 3})["card"]
    twelve = rpc.call(
        "approval.quote_months",
        {"approval_id": card["id"], "months": 12, "expected_revision": three["content_revision"]},
    )["card"]

    assert (three["status"], three["quote"]["mailboxes"]) == ("pending", {"count": 6, "months": 3})
    assert costs(three) == [("mailboxes", 180), ("domains", 45)]
    assert three["quote"]["maximum_micro_usd"] == 225 * DOLLAR
    assert twelve["quote"]["mailboxes"] == {"count": 6, "months": 12}
    assert costs(twelve) == [("mailboxes", 720), ("domains", 45)]
    assert twelve["quote"]["left_after_micro_usd"] == GRANT - 765 * DOLLAR
    assert len(order_asks(fake_instantly, simulation=True)) == checks
    pay(fake_openai, rpc, session_id, twelve, "Your mailboxes are on their way.")
    assert charges(rpc) == [720 * DOLLAR, 45 * DOLLAR]
    a_year_on = 1_823_094_000.0  # 2027-10-09 15:00 UTC
    assert {m["ends_at"] for m in rpc.call("atlas_mailbox.list")["mailboxes"]} == {a_year_on}


def test_a_keyed_months_choice_is_answered_before_its_update(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Fix brief 2026-11-16 (item 6): under its request key the card's update went out first.
    _, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    rpc.received()

    asked = rpc.send(
        "approval.quote_months", {"approval_id": card["id"], "months": 3, "request_key": "m-1"}
    )

    assert "approval.update" not in rpc.before_answer(asked)
    assert any(event["type"] == "approval.update" for event in rpc.received())


def test_a_months_choice_is_no_edit_of_the_quote_once_paid_and_settled(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")

    three = rpc.call("approval.quote_months", {"approval_id": card["id"], "months": 3})["card"]
    pay(fake_openai, rpc, session_id, three, "Your mailboxes are on their way.")
    settled = receipt_update(rpc, card["id"])

    assert (three["edited"], settled["edited"]) == (False, False)
    assert settled["quote"]["receipt"]["mailboxes_end_at"] == 1_799_506_800.0  # 2027-01-09


def test_the_step_above_a_quote_leaves_its_months_and_figures_to_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("ProposeSalesQuote", MAILBOXES, call_id="call-quote"))
    fake_openai.reply("Here's what they cost.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Get me 6 mailboxes")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]

    rpc.call("approval.quote_months", {"approval_id": card["id"], "months": 12})

    [step] = [e["payload"] for e in events if e["type"] == "tool.complete"]
    [kept] = [
        part
        for message in rpc.call("session.history", {"session_id": session_id})["messages"]
        for part in message["parts"]
        if part["kind"] == "tool"
    ]
    # A step that made a card says nothing of its own: the card holds the months and figures.
    assert (step["summary"], kept["summary"]) == ("", "")
    assert "6 Atlas mailboxes for 1 month" in output_of(fake_openai, "call-quote")["quoted"]


def test_any_number_of_months_in_words_and_a_new_count_checked_afresh(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    _, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    checks = len(order_asks(fake_instantly, simulation=True))
    plan = {"who": "Your campaign's mailboxes", **dict.fromkeys(PLANNED, 0), "mailboxes": 6}

    fake_openai.reply(revised_draft({**plan, "months": 6}), when=_revising)
    six = rpc.call("approval.revise", {"approval_id": card["id"], "words": "for 6 months"})["card"]
    checked_for_six = len(order_asks(fake_instantly, simulation=True)) - checks
    fake_openai.reply(revised_draft({**plan, "mailboxes": 4, "months": 13}), when=_revising)
    four = rpc.call(
        "approval.revise", {"approval_id": card["id"], "words": "4 mailboxes for 13 months"}
    )["card"]

    assert (six["quote"]["mailboxes"], costs(six)) == (
        {"count": 6, "months": 6},
        [("mailboxes", 360), ("domains", 45)],
    )
    assert checked_for_six == 0
    assert order_asks(fake_instantly, simulation=True)[-1] == ["reachacme.com", "tryreach.com"]
    # 4 mailboxes for 13 months; their 2 domains for 2 years.
    assert (four["quote"]["mailboxes"], costs(four)) == (
        {"count": 4, "months": 13},
        [("mailboxes", 520), ("domains", 60)],
    )


def test_any_whole_number_of_months_is_priced_and_only_the_balance_bounds_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")

    long = rpc.call("approval.quote_months", {"approval_id": card["id"], "months": 121})["card"]

    assert long["quote"]["mailboxes"] == {"count": 6, "months": 121}
    # 6 mailboxes for 121 months; their 3 domains for 11 years.
    assert costs(long) == [("mailboxes", 7_260), ("domains", 495)]
    assert (long["status"], long["quote"]["held_back"]) == (
        "pending",
        "That's more than your Atlas balance of $1,000.00: ask Atlas for fewer.",
    )


def test_months_that_arent_a_whole_number_or_a_quote_without_mailboxes_are_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    _, lookups = propose(
        fake_openai,
        rpc,
        {"who": "25 people", "lines": [{"step": "work_emails", "most": 25}]},
        "Emails",
    )

    for approval, months in ((card, 0), (card, -3), (lookups, 3)):
        with pytest.raises(RpcError) as refused:
            rpc.call("approval.quote_months", {"approval_id": approval["id"], "months": months})
        assert refused.value.code == -32602
    waiting = {c["id"]: c for c in rpc.call("approval.list")["cards"]}
    assert costs(waiting[card["id"]]) == [("mailboxes", 60), ("domains", 45)]


def test_when_the_price_check_fails_atlas_says_it_cant_quote_mailboxes_and_never_guesses(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    fake_instantly.fail("POST", ORDERS, 500, "Internal server error")

    said = refused(fake_openai, rpc, MAILBOXES)

    assert said["error"] == (
        "Atlas can't check the price of its mailboxes right now, so it can't quote them: ask"
        " again in a few minutes."
    )
    assert order_asks(fake_instantly, simulation=False) == []


def test_with_no_pre_warmed_domains_for_sale_there_are_no_mailboxes_to_quote(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    fake_instantly.orders.sold_out()

    said = refused(fake_openai, rpc, MAILBOXES)

    assert said["error"].startswith("Atlas has no mailboxes ready to buy right now")
    assert order_asks(fake_instantly, simulation=True) == []


@pytest.mark.parametrize("workspace", [False])
def test_without_its_atlas_supplied_workspace_a_profile_is_offered_no_mailboxes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    said = refused(fake_openai, rpc, MAILBOXES)

    assert said["error"].startswith("Atlas mailboxes aren't switched on for this user")
    assert fake_instantly.requests == []


def test_without_mailbox_prices_a_profile_is_offered_no_mailboxes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    price_list()

    said = refused(fake_openai, rpc, MAILBOXES)

    assert said["error"].startswith("Atlas mailboxes aren't switched on for this user")
    assert fake_instantly.requests == []


@pytest.mark.parametrize("workspace", [False])
def test_the_atlas_supplied_workspace_is_never_the_reps_connector_nor_theirs_to_disconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    connect_instantly(rpc, fake_instantly)
    atlas_supplied = give_workspace(fake_instantly)

    listed = rpc.call("connection.list")["connections"]
    with pytest.raises(RpcError):
        rpc.call("connection.remove", {"connection_id": atlas_supplied})
    _, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")

    assert [(c["provider"], c["name"]) for c in listed] == [("instantly", "Acme Outbound")]
    assert {r.key for r in fake_instantly.requests} == {ATLAS_KEY}
    assert card["quote"]["mailboxes"] == {"count": 6, "months": 1}


def test_bought_months_are_kept_when_the_work_stops_and_only_the_rest_goes_back(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    quote = {**MAILBOXES, "lines": [{"step": "work_emails", "most": 25}]}
    _, card = propose(fake_openai, rpc, quote, "Find their emails and get me 6 mailboxes")
    fake_openai.fail(400, "invalid_prompt", "The request was refused.")
    decide(rpc, card, "approve")

    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]

    assert receipt["stopped"] is True
    assert [
        (line["step"], line["found"], line["charged_micro_usd"]) for line in receipt["lines"]
    ] == [
        ("work_emails", 0, 0),
        ("mailboxes", 6, 60 * DOLLAR),
        ("domains", 3, 45 * DOLLAR),
    ]
    # $105.025 at most, $105.03 set aside: the mailboxes' $105.00 charged, the lookups' 3¢ back.
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (
        105 * DOLLAR,
        30_000,
    )
    assert len(rpc.call("atlas_mailbox.list")["mailboxes"]) == 6


def test_an_order_cut_off_keeps_its_hold_and_is_found_among_the_orders_never_ordered_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    fake_instantly.cut_off("POST", ORDERS)

    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    # A recovery look later the quote still waits for the order: its hold stays.
    time.sleep(0.7)
    held = rpc.call("balance.read")["held_micro_usd"]
    told = task_note(fake_openai.requests[-1])
    clock.now += timedelta(seconds=61)
    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]

    assert held == 105 * DOLLAR
    assert "answer was lost" in told and "never buys twice" in told
    assert len(order_asks(fake_instantly, simulation=False)) == 1
    assert [r.path for r in fake_instantly.requests if r.method == "GET"][:1] == [ORDERS]
    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR]
    assert [(line["found"], line["charged_micro_usd"]) for line in receipt["lines"]] == [
        (6, 60 * DOLLAR),
        (3, 45 * DOLLAR),
    ]
    assert sorted(m["address"] for m in rpc.call("atlas_mailbox.list")["mailboxes"]) == sorted(
        BOUGHT
    )


def test_an_order_lost_before_it_was_placed_is_asked_again_only_once_the_orders_lack_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    fake_instantly.fail("POST", ORDERS, 502, "Bad gateway")
    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    fake_instantly.recover("POST", ORDERS)
    fake_instantly.requests.clear()

    # Two looks a minute apart lack it: not yet enough to ask again.
    looked(fake_instantly, clock, 2)
    held = rpc.call("balance.read")["held_micro_usd"]
    asked_so_far = order_asks(fake_instantly, simulation=False)
    looked(fake_instantly, clock)
    receipt_update(rpc, card["id"])

    assert held == 105 * DOLLAR
    assert asked_so_far == []
    asked = [(r.method, r.path) for r in fake_instantly.requests if r.path.startswith(ORDERS)]
    assert asked[:4] == [("GET", ORDERS), ("GET", ORDERS), ("GET", ORDERS), ("POST", ORDERS)]
    assert fake_instantly.orders.placed == [
        ("ws-atlas-dana", ["reachacme.com", "tryreach.com", "getreach.co"])
    ]
    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR]


def test_the_months_are_charged_at_the_price_the_order_was_placed_at(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    fake_instantly.orders.prices(account_month=8, domain_year=15)

    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")

    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]
    assert charges(rpc) == [48 * DOLLAR, 45 * DOLLAR]
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (
        93 * DOLLAR,
        12 * DOLLAR,
    )


def test_a_mailbox_quote_priced_before_its_price_list_entry_changed_has_gone_stale(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    _, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    # A mailbox month's rep price from 2026-10-05 is $11.
    newer = "    - dated: 2026-10-05\n      supplier_cost_usd: 10\n      rep_price_usd: 11\n"
    written = paths.config_file().read_text()
    paths.config_file().write_text(
        written.replace("  instantly_domain_year:", newer + "  instantly_domain_year:")
    )

    with pytest.raises(RpcError) as held_back:
        decide(rpc, card, "approve")

    assert "Atlas's prices have changed since" in held_back.value.message
    assert order_asks(fake_instantly, simulation=False) == []


PEOPLE = [
    {"name": f"Rep Number{n}", "linkedin": f"https://www.linkedin.com/in/rep-number{n}"}
    for n in range(1, 4)
]


def test_an_unknown_order_found_after_the_quotes_lookups_settles_them_all_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_instantly: FakeInstantly,
    fake_blitz: FakeBlitz,
    clock: MovableClock,
) -> None:
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(person["linkedin"], f"rep{n}@fintech{n}.com")
    quote = {**MAILBOXES, "lines": [{"step": "work_emails", "most": 3}]}
    session_id, card = propose(fake_openai, rpc, quote, "Find their emails and get 6 mailboxes")
    fake_instantly.cut_off("POST", ORDERS)
    fake_openai.reply(ToolCall("FindProspectEmails", {"people": PEOPLE}, call_id="find"))

    pay(fake_openai, rpc, session_id, card, "Found all 3.")
    time.sleep(0.7)
    held = rpc.call("balance.read")["held_micro_usd"]
    clock.now += timedelta(seconds=61)
    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]

    # Set aside: $105.003 up to the cent. Charged: the exact sum, rounded once.
    assert held == 105_010_000
    assert charges(rpc) == [1_000, 1_000, 1_000, 60 * DOLLAR, 45 * DOLLAR]
    assert [(line["step"], line["found"]) for line in receipt["lines"]] == [
        ("work_emails", 3),
        ("mailboxes", 6),
        ("domains", 3),
    ]
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (
        105 * DOLLAR,
        10_000,
    )


def test_an_order_the_last_process_was_asking_is_looked_for_at_the_next_start(
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
    fake_blitz: FakeBlitz,
    clock: MovableClock,
) -> None:
    def engine() -> TestClient:
        providers = Providers(fake_instantly.provider())
        return rep_client(
            create_app(
                openai=fake_openai.client(),
                clock=clock,
                providers=providers,
                blitz=fake_blitz.client(),
            )
        )

    ordering = Hold()
    with engine() as client, client.websocket_connect("/ws") as socket:
        _, card = propose(fake_openai, Rpc(socket), MAILBOXES, "Get me 6 mailboxes")
        fake_instantly.hold("POST", ORDERS, ordering)
        decide(Rpc(socket), card, "approve")
        # The process ends hard while the order waits for Instantly's answer.
        ordering.wait_reached()
    # The order it was waiting at went with the first engine's loop: only the release stands.
    with suppress(RuntimeError):
        ordering.release()
    fake_openai.reply("Your mailboxes are on their way.")

    with engine() as client, client.websocket_connect("/ws") as socket:
        # Looked for at once, and asked again only once two more looks a minute apart lack it.
        read_orders(fake_instantly, 1)
        looked(fake_instantly, clock, 2)
        receipt = receipt_update(Rpc(socket), card["id"])["quote"]["receipt"]

    asked = [(r.method, r.path) for r in fake_instantly.requests if r.path == ORDERS]
    assert asked[-5:] == [("POST", ORDERS), *[("GET", ORDERS)] * 3, ("POST", ORDERS)]
    assert len(fake_instantly.orders.placed) == 1
    assert [line["found"] for line in receipt["lines"]] == [6, 3]


def test_the_workspace_isnt_replaced_by_another_while_its_atlas_mailboxes_havent_ended(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    fake_instantly.add_workspace("ws-atlas-dana-2", "Atlas · Dana 2", key="inst-key-other-0123")
    fake_instantly.add_key("ws-atlas-dana", "inst-key-atlas-dana-new-4567")
    http = httpx.AsyncClient(transport=fake_instantly)

    with closing(connect()) as database, pytest.raises(WorkspaceInUse) as refused:
        asyncio.run(save_workspace(database, "inst-key-other-0123", http=http, now=NOW))
    with closing(connect()) as database:
        kept = asyncio.run(
            save_workspace(database, "inst-key-atlas-dana-new-4567", http=http, now=NOW)
        )
    listed = rpc.call("atlas_mailbox.list")["mailboxes"]

    assert "6 Atlas mailboxes" in str(refused.value)
    assert "November 9, 2026" in str(refused.value)
    assert "Atlas · Dana" in str(refused.value)
    assert kept.name == "Atlas · Dana"
    assert len(listed) == 6


def test_changing_only_the_listed_supplier_cost_invalidates_a_mailbox_quote(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(fake_openai, rpc, MAILBOXES, "Buy six Atlas mailboxes")
    path = paths.config_file()
    path.write_text(path.read_text().replace("supplier_cost_usd: 10", "supplier_cost_usd: 9"))

    [waiting] = rpc.call("approval.list")["cards"]

    assert waiting["id"] == card["id"]
    assert "prices have changed" in waiting["quote"]["held_back"]
