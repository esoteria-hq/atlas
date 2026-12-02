"""Every Profile shares Esoteria's one Blitz key fairly, at the engine's socket with the fake Blitz:
the operator's Blitz share in config.yaml paces the Profile's lookups to its requests a second; a
Sales quote that could use more records than the share has left this month holds Pay back, and
lookups stop at the share; Blitz's 429 waits as long as Blitz asks, charging nothing; its 402
pauses Atlas's lookups, saying so on the quote, its receipt and to the model, and charges nothing
more. Blitz is never named to the rep or the model."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from atlas.integrations.blitz import KEY_NAME
from tests.api.rpc import Rpc, RpcError
from tests.api.sales_quotes import (
    Json,
    charges,
    output_of,
    paid_and_found,
    price_list,
    propose,
    receipt_update,
    replied,
)
from tests.api.slack_cards import decide
from tests.api.tool_runs import permitted_capabilities
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY, FakeBlitz
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


PEOPLE = [
    {
        "name": f"Rep Number{n}",
        "company": f"Fintech {n}",
        "linkedin": f"https://www.linkedin.com/in/rep-number{n}",
    }
    for n in range(1, 7)
]
ASK = "Find the work emails of these people"


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch, fake_blitz: FakeBlitz) -> None:
    """The server holds Esoteria's Blitz key and its price list; Blitz knows everyone's email."""
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list()
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(str(person["linkedin"]), f"rep{n}@fintech{n}.com")


def emails(most: int) -> Json:
    return {"who": "The people you listed", "lines": [{"step": "work_emails", "most": most}]}


def find(people: list[Json], call_id: str = "f") -> ToolCall:
    return ToolCall("FindProspectEmails", {"people": people}, call_id=call_id)


def sent_after_the_first(fake_blitz: FakeBlitz) -> list[float]:
    """When each request to Blitz went, in seconds after the first."""
    first = fake_blitz.requests[0].at
    return [request.at - first for request in fake_blitz.requests]


@pytest.mark.parametrize(
    ("a_second", "sent"),
    [(2, [0, 0, 1, 1, 2]), (0.5, [0, 2, 4, 6, 8])],
)
def test_lookups_keep_to_the_profiles_share_of_blitzs_rate(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, a_second: float, sent: list[float]
) -> None:
    price_list(share=(a_second, 100_000))

    paid_and_found(fake_openai, rpc, emails(5), find(PEOPLE[:5]))

    assert sent_after_the_first(fake_blitz) == pytest.approx(sent)


def test_chat_offers_none_of_atlass_lookups_until_the_operator_gives_the_profile_its_share(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    price_list(share=None)

    offered = permitted_capabilities(fake_openai, rpc)

    assert {"ProposeSalesQuote", "FindProspectEmails", "FindProspectCompanies"}.isdisjoint(offered)


def test_a_quote_that_could_use_more_than_the_share_has_left_this_month_holds_pay_back(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    price_list(share=(100, 8))
    _, first = paid_and_found(fake_openai, rpc, emails(5), find(PEOPLE[:5]))
    receipt_update(rpc, first["id"])
    asked = len(fake_blitz.requests)

    _, card = propose(fake_openai, rpc, emails(4), ASK)
    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")

    held_back = (
        "This quote could use up to 4 of Atlas's lookups, more than the 3 left of your share"
        " this month: ask Atlas for fewer."
    )
    assert card["quote"]["held_back"] == refused.value.message == held_back
    assert len(fake_blitz.requests) == asked
    assert rpc.call("balance.read")["held_micro_usd"] == 0


def test_a_paid_quote_keeps_its_lookups_from_the_share_so_another_cant_be_paid_past_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    price_list(share=(100, 8))
    first_session, first = propose(fake_openai, rpc, emails(5), ASK)
    _, second = propose(fake_openai, rpc, emails(5), ASK)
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
        "This quote could use up to 5 of Atlas's lookups, more than the 3 left of your share"
        " this month: ask Atlas for fewer."
    )
    assert second["quote"]["held_back"] is None
    assert refused.value.message == listed[second["id"]]["quote"]["held_back"] == held_back


def test_a_share_used_up_this_month_holds_pay_back_until_the_month_turns(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, clock: MovableClock
) -> None:
    price_list(share=(100, 5))
    clock.now = datetime(2026, 10, 31, 20, 0, tzinfo=UTC)
    paid_and_found(fake_openai, rpc, emails(5), find(PEOPLE[:5]))
    session_id, card = propose(fake_openai, rpc, emails(1), ASK)
    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")
    fake_openai.reply(find(PEOPLE[5:], call_id="november"))
    fake_openai.reply("Found the last one.")

    clock.now = datetime(2026, 11, 1, 0, 5, tzinfo=UTC)
    decide(rpc, card, "approve")
    replied(rpc, session_id, "Found the last one.")

    assert refused.value.message == (
        "Your share of Atlas's lookups is used up for this month: they start again on November 1."
    )
    assert output_of(fake_openai, "november")["found"] == 1
    assert fake_blitz.looked_up[-1] == PEOPLE[5]["linkedin"]


def test_lookups_stop_at_the_share_when_it_runs_out_while_they_work(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    price_list(share=(100, 6))
    session_id, card = propose(fake_openai, rpc, emails(6), ASK)
    fake_openai.reply(find(PEOPLE))
    fake_openai.reply("Found 3: the share ran out.")
    third = Hold()
    fake_blitz.hold_after(2, third)
    decide(rpc, card, "approve")
    third.wait_reached()
    # The operator gives the Profile less of the key while its third lookup is under way.
    price_list(share=(100, 3))
    third.release()
    replied(rpc, session_id, "Found 3: the share ran out.")

    assert len(fake_blitz.looked_up) == 3
    found = output_of(fake_openai, "f")
    assert (found["looked_up"], found["found"], found["charged_micro_usd"]) == (3, 3, 3_000)
    assert found["message"].endswith(
        "It stopped early: The user's share of Atlas's lookups is used up for this month, so"
        " nothing more was looked up or charged; it starts again on November 1."
    )
    assert charges(rpc) == [1_000] * 3


@pytest.mark.parametrize(("retry_after", "waited"), [(30, 30), (None, 60)])
def test_a_busy_answer_waits_as_long_as_blitz_asks_and_charges_nothing_for_it(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_blitz: FakeBlitz,
    waits: list[float],
    retry_after: float | None,
    waited: float,
) -> None:
    fake_blitz.refuse_next(429, "Too many requests", retry_after=retry_after)
    session_id, card = propose(fake_openai, rpc, emails(2), ASK)
    fake_openai.reply(find(PEOPLE[:2]))
    fake_openai.reply("Found both.")

    decide(rpc, card, "approve")
    events = rpc.events_until_complete(session_id=session_id)

    shown = [e["payload"]["wait"] for e in events if e["type"] == "tool.waiting"]
    busy = {
        "provider": "Atlas's data partner",
        "reason": "it's busy",
        "seconds": waited,
        "permission": None,
    }
    assert shown == [busy, None]
    assert waits == [waited]
    first, second = (str(person["linkedin"]) for person in PEOPLE[:2])
    assert fake_blitz.looked_up == [first, first, second]
    assert sent_after_the_first(fake_blitz) == pytest.approx([0, waited, waited])
    found = output_of(fake_openai, "f")
    assert (found["looked_up"], found["found"], found["charged_micro_usd"]) == (2, 2, 2_000)
    assert charges(rpc) == [1_000] * 2


def test_blitz_asking_for_longer_than_atlas_waits_stops_the_lookups_uncharged(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, waits: list[float]
) -> None:
    fake_blitz.refuse_next(429, "Too many requests", retry_after=600)

    paid_and_found(fake_openai, rpc, emails(2), find(PEOPLE[:2]))

    assert waits == []
    assert len(fake_blitz.looked_up) == 1
    found = output_of(fake_openai, "f")
    assert (found["looked_up"], found["charged_micro_usd"]) == (0, 0)
    assert found["message"].endswith(
        "It stopped early: Atlas's data partner is busy and asked Atlas to wait about 10"
        " minutes, so nothing more was looked up or charged. Try again then."
    )
    assert charges(rpc) == []


def test_blitz_still_busy_after_atlas_waited_three_times_stops_the_lookups_uncharged(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, waits: list[float]
) -> None:
    for _ in range(4):
        fake_blitz.refuse_next(429, "Too many requests", retry_after=5)

    paid_and_found(fake_openai, rpc, emails(2), find(PEOPLE[:2]))

    assert waits == [5, 5, 5]
    assert len(fake_blitz.looked_up) == 4
    found = output_of(fake_openai, "f")
    assert found["message"].endswith(
        "It stopped early: Atlas's data partner is still busy after Atlas waited and asked"
        " again, so nothing more was looked up or charged. Try again in a few minutes."
    )
    assert charges(rpc) == []


USED_UP = (
    "Atlas's data allowance is used up for now, so its lookups are paused for an hour and nothing"
    " more was charged."
)


def test_a_used_up_allowance_pauses_atlass_lookups_and_charges_nothing_more(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    fake_blitz.refuse_after(2, 402, "Fair use limit reached")
    session_id, card = propose(fake_openai, rpc, emails(6), ASK)
    fake_openai.reply(find(PEOPLE[:3]))
    fake_openai.reply(find(PEOPLE[3:], call_id="again"))
    fake_openai.reply("Atlas's lookups are paused.")

    decide(rpc, card, "approve")
    replied(rpc, session_id, "Atlas's lookups are paused.")
    settled = receipt_update(rpc, card["id"])

    assert len(fake_blitz.looked_up) == 3
    found = output_of(fake_openai, "f")
    assert (found["looked_up"], found["found"], found["charged_micro_usd"]) == (2, 2, 2_000)
    assert found["message"].endswith(f"It stopped early: {USED_UP}")
    again = output_of(fake_openai, "again")
    assert (again["looked_up"], again["charged_micro_usd"]) == (0, 0)
    assert again["message"].endswith(
        "It stopped early: Atlas's data allowance is used up for now, so its lookups are paused"
        " and nothing was charged: they start again in about 60 minutes."
    )
    assert charges(rpc) == [1_000] * 2
    receipt = settled["quote"]["receipt"]
    assert receipt["paused"] == (
        "Atlas's lookups paused before the work finished: its data allowance was used up, so"
        " nothing more was charged."
    )
    assert [(line["found"], line["quoted"]) for line in receipt["lines"]] == [(2, 6)]
    told = json.dumps([output_of(fake_openai, call) for call in ("f", "again")])
    assert "blitz" not in (json.dumps(settled) + told).lower()


def test_while_atlass_lookups_are_paused_a_quote_holds_pay_back_until_the_pause_ends(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, clock: MovableClock
) -> None:
    fake_blitz.refuse_next(402, "Fair use limit reached")
    paid_and_found(fake_openai, rpc, emails(1), find(PEOPLE[:1]))
    session_id, card = propose(fake_openai, rpc, emails(2), ASK)
    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")
    fake_openai.reply(find(PEOPLE[1:3], call_id="later"))
    fake_openai.reply("Found both.")

    clock.now += timedelta(hours=1)
    decide(rpc, card, "approve")
    replied(rpc, session_id, "Found both.")

    assert (
        card["quote"]["held_back"]
        == refused.value.message
        == (
            "Atlas's lookups are paused for now: its data allowance is used up. They start again in"
            " about 60 minutes."
        )
    )
    assert output_of(fake_openai, "later")["found"] == 2
    assert len(fake_blitz.looked_up) == 3


def paying(fake_openai: FakeOpenAI, rpc: Rpc, quote: Json, lookup: ToolCall) -> None:
    """Atlas quotes `quote` in another chat and the rep pays it, the task carrying on to make
    `lookup`; the events from Pay on are left for the test to read."""
    _, card = propose(fake_openai, rpc, quote, ASK)
    fake_openai.reply(lookup)
    fake_openai.reply("Done.")
    decide(rpc, card, "approve")


def held_back_update(rpc: Rpc, card_id: str, held: bool) -> Json:
    """The next approval.update of the card that shows Pay held back (`held`) or not."""
    while True:
        event = rpc.event()
        card = event["payload"].get("card") if event["type"] == "approval.update" else None
        if card and card["id"] == card_id and (card["quote"]["held_back"] is not None) == held:
            return card


def test_a_quote_on_screen_shows_pay_held_back_while_lookups_are_paused_and_payable_after(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, clock: MovableClock
) -> None:
    _, waiting = propose(fake_openai, rpc, emails(2), ASK)
    # Another quote's lookup finds Blitz's allowance used up, which pauses every quote's lookups.
    fake_blitz.refuse_next(402, "Fair use limit reached")
    paying(fake_openai, rpc, emails(1), find(PEOPLE[:1]))

    held = held_back_update(rpc, waiting["id"], held=True)
    clock.now += timedelta(hours=1)
    payable = held_back_update(rpc, waiting["id"], held=False)

    assert waiting["quote"]["held_back"] is None
    assert held["quote"]["held_back"] == (
        "Atlas's lookups are paused for now: its data allowance is used up. They start again in"
        " about 60 minutes."
    )
    assert (payable["status"], payable["quote"]["held_back"]) == ("pending", None)


def test_a_quote_on_screen_shows_pay_held_back_once_the_share_runs_out(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    price_list(share=(100, 3))
    _, waiting = propose(fake_openai, rpc, emails(1), ASK)

    paying(fake_openai, rpc, emails(3), find(PEOPLE[:3]))
    held = held_back_update(rpc, waiting["id"], held=True)

    assert held["quote"]["held_back"] == (
        "Your share of Atlas's lookups is used up for this month: they start again on November 1."
    )


def test_an_unknown_supplier_outcome_keeps_its_share_without_charging_the_rep(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    price_list(share=(100, 1))
    fake_blitz.cut_off_next()

    paid_and_found(fake_openai, rpc, emails(1), find(PEOPLE[:1]))

    assert fake_blitz.looked_up == [PEOPLE[0]["linkedin"]]
    assert charges(rpc) == []
    _, waiting = propose(fake_openai, rpc, emails(1), ASK)
    assert "share" in waiting["quote"]["held_back"]
