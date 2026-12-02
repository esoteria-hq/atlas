"""The rep's own figure on a card (`approval.value`): it replaces Atlas's worth, marked as the rep's
word, every client hears the card with it, the month counts it, and clearing it brings Atlas's
figure back."""

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.approvals import create_card
from atlas.store.db import connect
from atlas.store.rolodex_pages import INDEX, Change, read, write
from atlas.store.sessions import create_session
from tests.api.google_accounts import connect_google
from tests.api.rolodex_page_seeds import page, pilot_how, write_pilot
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_financial_call
from tests.tools.test_rolodex_page_tools import run
from tests.waits import until

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
READ_ON = datetime(2026, 10, 3, 9, tzinfo=UTC).timestamp()


def atlas_said() -> Json:
    return {
        "amount_cents": 4_000_000,
        "currency": "USD",
        "book": "grow",
        "basis": "Acme pilot",
        "how": pilot_how(),
        "source": "HubSpot deal 18273645",
        "by": "atlas",
    }


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")


@pytest.fixture
def pilot() -> str:
    """Priya at Acme, on Acme's open pilot deal of $40,000 read from HubSpot; the deal's key."""
    return write_pilot()


def emailed(fake_openai: FakeOpenAI, rpc: Rpc, to: str) -> Json:
    """The email card a chat run proposed to `to`."""
    arguments = {"to": [to], "subject": "Pilot", "body": "Thursday works."}
    fake_openai.reply(ToolCall("email_send", arguments, call_id="call-1"))
    fake_openai.reply("Drafted it for your yes.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Email: " + json.dumps(arguments))
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def updated(rpc: Rpc, card_id: str) -> Json:
    """The card as the next approval.update for it carried it."""
    while True:
        event = rpc.event()
        if event["type"] == "approval.update" and event["payload"]["card"]["id"] == card_id:
            return event["payload"]["card"]


def test_a_keyed_figure_is_answered_before_the_cards_update(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    # Fix brief 2026-11-16 (item 6): under its request key the card's update went out first.
    card = emailed(fake_openai, rpc, "priya@acme.com")
    rpc.received()

    asked = rpc.send(
        "approval.value",
        {"approval_id": card["id"], "amount_cents": 3_000_000, "request_key": "worth-1"},
    )

    assert "approval.update" not in rpc.before_answer(asked)
    assert updated(rpc, card["id"])["value"]["amount_cents"] == 3_000_000


def test_the_reps_figure_replaces_atlass_on_the_deal_and_clearing_it_brings_atlass_back(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = emailed(fake_openai, rpc, "priya@acme.com")

    said = rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": 3_000_000})

    yours = {
        "deal_id": pilot,
        "amount_cents": 3_000_000,
        "currency": "USD",
        "book": "grow",
        "basis": "Acme pilot",
        "how": "You said it's worth $30,000",
        "source": "You said",
        "by": "rep",
    }
    assert said["card"]["value"] == yours
    assert updated(rpc, card["id"])["value"] == yours
    [listed] = rpc.call("approval.list")["cards"]
    assert listed["value"] == yours

    cleared = rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": None})
    assert cleared["card"]["value"] == {"deal_id": pilot, **atlas_said()}


def test_a_figure_on_an_answer_rests_on_the_reps_word_alone(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = emailed(fake_openai, rpc, "sam@globex.com")
    assert card["value"] is None

    said = rpc.call(
        "approval.value",
        {"approval_id": card["id"], "amount_cents": 1_200_000, "currency": "EUR", "book": "save"},
    )

    assert said["card"]["value"] == {
        "deal_id": None,
        "amount_cents": 1_200_000,
        "currency": "EUR",
        "book": "save",
        "basis": "your figure",
        "how": "You said it's worth €12,000",
        "source": "You said",
        "by": "rep",
    }
    cleared = rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": None})
    assert cleared["card"]["value"] is None


def test_the_month_counts_the_reps_figure_for_its_deal_once(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = emailed(fake_openai, rpc, "priya@acme.com")
    rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": 3_000_000})
    fake_openai.reply("Sent.")
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    while updated(rpc, card["id"])["status"] in ("pending", "sending"):
        pass

    [figure] = rpc.call("worth.tally")["figures"]
    assert (figure["book"], figure["amount_cents"], figure["basis"]) == (
        "grow",
        3_000_000,
        "Acme pilot",
    )


def test_a_figure_for_no_card_or_a_spend_is_refused(rpc: Rpc) -> None:
    with closing(connect()) as database:
        create_session(database, "spending", source="chat", model="gpt-5", now=READ_ON)
        spend = create_card(
            database,
            session_id="spending",
            tool_call_id="call-1",
            connection_id=None,
            account="Apollo",
            kind="credits.spend",
            payload={},
            summary="Get work emails for 25 people",
            now=READ_ON,
        )

    for approval_id in ("no-such-card", spend.id):
        with pytest.raises(RpcError) as refused:
            rpc.call("approval.value", {"approval_id": approval_id, "amount_cents": 3_000_000})
        assert refused.value.code == -32602


def test_a_figure_with_no_currency_takes_the_deals_own(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    write_pilot(currency="EUR")
    card = emailed(fake_openai, rpc, "priya@acme.com")

    said = rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": 3_000_000})

    assert (said["card"]["value"]["currency"], said["card"]["value"]["how"]) == (
        "EUR",
        "You said it's worth €30,000",
    )


def test_a_figure_with_no_currency_and_no_deal_asks_which_and_keeps_none(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = emailed(fake_openai, rpc, "sam@globex.com")

    with pytest.raises(RpcError) as refused:
        rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": 3_000_000})

    assert refused.value.code == -32602
    assert "Which currency" in refused.value.message
    [listed] = rpc.call("approval.list")["cards"]
    assert listed["value"] is None


def acme_pilot(rpc: Rpc) -> Json:
    """The Acme pilot as Acme's Rolodex page lists it."""
    page = rpc.call("rolodex.page", {"path": "companies/acme.md"})["page"]
    return next(deal for deal in page["deals"] if deal["name"] == "Acme pilot")


def test_the_users_figure_on_a_deals_card_is_the_deals_amount_in_the_rolodex_as_their_word(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = emailed(fake_openai, rpc, "priya@acme.com")

    rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": 3_000_000})

    deal = acme_pilot(rpc)
    assert (deal["amount"], deal["currency"]) == (30_000, "USD")
    [change, *_] = rpc.call("rolodex.history", {"path": "companies/acme.md"})["changes"]
    assert (change["by"], change["why"]) == ("user", "You said the Acme pilot is worth $30,000")
    # The user's History undoes it like any change.
    rpc.call("rolodex.undo", {"change": change["id"]})
    assert acme_pilot(rpc)["amount"] == 40_000


ACME_SAYS = "The Acme pilot is for US${}, {} at Proposal. Acme has 40000 staff."


def money(rpc: Rpc, card_id: str) -> tuple[Json, ...]:
    """Every place the card's deal is said: its Deals line and words on Acme's page, the card's
    figure and its tag's on Needs you, and Home's In play."""
    page = rpc.call("rolodex.page", {"path": "companies/acme.md"})["page"]
    pilot = next(deal for deal in page["deals"] if deal["name"] == "Acme pilot")
    card = next(c for c in rpc.call("approval.list")["cards"] if c["id"] == card_id)
    tag: Json = card["financial"] or {}
    return (
        {"deals": (pilot["amount"], pilot["currency"])},
        {"words": page["body"].split("\n\n")[1]},
        {"card": (card["value"]["amount_cents"], card["value"]["by"])},
        {"tag": (tag.get("category"), tag.get("amount_cents"))},
        {"home": rpc.call("financial.summary")["in_play"]},
    )


def test_the_users_figure_and_its_undo_reach_every_place_the_deal_is_said(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-11-07 (K case 6) after "it's worth 30k" Acme's Deals read $30,000 while its words
    # said "for US$40,000"; after Undo in History the page read $40,000 again while the card and
    # Home kept Grow $30,000.
    write_pilot(body=ACME_SAYS.format("40,000", "40k"))
    researched_as_an_answer(fake_openai)
    card = emailed(fake_openai, rpc, "priya@acme.com")
    assessed(rpc, card["id"])

    rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": 3_000_000})

    assert money(rpc, card["id"]) == (
        {"deals": (30_000, "USD")},
        {"words": ACME_SAYS.format("30,000", "30k")},
        {"card": (3_000_000, "rep")},
        {"tag": ("grow", 3_000_000)},
        {"home": [{"book": "grow", "currency": "USD", "amount_cents": 3_000_000}]},
    )

    [change, *_] = rpc.call("rolodex.history", {"path": "companies/acme.md"})["changes"]
    rpc.call("rolodex.undo", {"change": change["id"]})

    assert money(rpc, card["id"]) == (
        {"deals": (40_000, "USD")},
        {"words": ACME_SAYS.format("40,000", "40k")},
        {"card": (4_000_000, "atlas")},
        {"tag": ("answer", None)},
        {"home": []},
    )
    # Every client hears the card back at the deal's figure, after hearing it at the user's.
    heard = updated(rpc, card["id"])
    while heard["value"]["by"] == "rep":
        heard = updated(rpc, card["id"])
    assert heard["value"]["amount_cents"] == 4_000_000


def test_undoing_the_users_figure_in_a_chat_takes_it_off_the_card_too(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    write_pilot(body=ACME_SAYS.format("40,000", "40k"))
    researched_as_an_answer(fake_openai)
    card = emailed(fake_openai, rpc, "priya@acme.com")
    assessed(rpc, card["id"])
    rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": 3_000_000})
    [change, *_] = rpc.call("rolodex.history", {"path": "companies/acme.md"})["changes"]

    said = "Undo that, the pilot is back at 40k"
    (undone,) = run(
        fake_openai,
        rpc,
        said,
        (
            "UpdateRolodex",
            {"action": "undo", "change": change["id"], "why": "taken back", "users_word": said},
        ),
    )

    assert "came off its cards" in undone["message"]
    assert money(rpc, card["id"]) == (
        {"deals": (40_000, "USD")},
        {"words": ACME_SAYS.format("40,000", "40k")},
        {"card": (4_000_000, "atlas")},
        {"tag": ("answer", None)},
        {"home": []},
    )


PRIYA_SAYS = 'Deal: "Acme pilot", {} USD, at a proposal.'
INDEX_SAYS = (
    "# Rolodex\n\n## People\n\n"
    "- [[people/priya-shah]] — VP Operations at Acme; the Acme pilot ({} USD) — 2026-11-07\n\n"
    "## Companies\n\n"
    "- [[companies/acme]] — prospect; the {} USD pilot — 2026-11-07\n"
)


def repeated(rpc: Rpc) -> tuple[str, str]:
    """The pilot's figure as Priya's page's words and the Rolodex index say it."""
    priya = rpc.call("rolodex.page", {"path": "people/priya-shah.md"})["page"]["body"]
    index = read(INDEX)
    assert index is not None
    return next(line for line in priya.split("\n\n") if line.startswith("Deal:")), index.text


def test_the_users_figure_and_its_undo_reach_the_deals_people_and_the_index(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Live 2026-11-07 (L case 2) while the pilot was the user's $30,000, Priya's page said
    # "Deal: \"Acme pilot\", 40,000 USD" and the index "the 40,000 USD pilot".
    write_pilot()
    page(
        "people/priya-shah.md",
        PRIYA_SAYS.format("40,000"),
        name="Priya Shah",
        handles=["priya@acme.com"],
    )
    index = read(INDEX)
    said = INDEX_SAYS.format("40,000", "40,000")
    write([Change(INDEX, said, index.version if index else None)], by="atlas", why="reading")
    card = emailed(fake_openai, rpc, "priya@acme.com")

    rpc.call("approval.value", {"approval_id": card["id"], "amount_cents": 3_000_000})

    assert repeated(rpc) == (PRIYA_SAYS.format("30,000"), INDEX_SAYS.format("30,000", "30,000"))
    [change, *_] = rpc.call("rolodex.history", {"path": "companies/acme.md"})["changes"]
    rpc.call("rolodex.undo", {"change": change["id"]})
    assert repeated(rpc) == (PRIYA_SAYS.format("40,000"), said)


def researched_as_an_answer(fake_openai: FakeOpenAI) -> None:
    """The engine's own money research finds the card carries no money of its own, as K's did
    for Acme's cards. The engine claims a card's research as soon as it shows, so a test that
    claimed it by hand would race it."""
    fake_openai.reply(
        ToolCall(
            "SubmitFinancialFindings",
            {
                "category": "answer",
                "reason": "Confirming a time carries no money of its own.",
                "goal": "Agree the time",
                "success_condition": "Priya has the time.",
                "evidence": [{"source": "card", "quote": "Thursday works."}],
            },
        ),
        isolated=True,
        when=is_financial_call,
    )


def assessed(rpc: Rpc, card_id: str) -> None:
    """Until the card's research has ended assessed."""
    until(
        lambda: (
            next(c for c in rpc.call("approval.list")["cards"] if c["id"] == card_id)["financial"][
                "status"
            ]
            == "assessed"
        )
    )


def test_a_figure_on_a_card_of_no_deal_changes_no_rolodex_page(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = emailed(fake_openai, rpc, "sam@globex.com")
    before = rpc.call("rolodex.history")["changes"]

    rpc.call(
        "approval.value",
        {"approval_id": card["id"], "amount_cents": 1_200_000, "currency": "EUR"},
    )

    assert rpc.call("rolodex.history")["changes"] == before
    assert acme_pilot(rpc)["amount"] == 40_000
