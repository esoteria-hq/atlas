"""A Sales quote changed, and a quote gone stale, over /ws: Change in words ("make it 200 people")
revises a waiting Quote card into a new revision the engine prices afresh, the model giving only
the plan; a quote a day old, or one priced before the price list changed, has gone stale, so Pay
is held back with that reason and refused, and the card says so as it happens; Change in words
renews a stale quote at today's prices. A revision is still paid only by a click."""

import json
from datetime import timedelta

import pytest

from atlas import paths
from atlas.harness.draft_revising import INSTRUCTIONS
from atlas.integrations.blitz import KEY_NAME
from tests.api.rpc import Rpc, RpcError
from tests.api.sales_quotes import (
    GRANT,
    NOW,
    SHARE,
    Json,
    blitz_share,
    price_list,
    propose,
    replied,
)
from tests.api.slack_cards import decide
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY
from tests.fakes.fake_openai import FakeOpenAI, Hold, conversation, prompt_sent
from tests.fakes.side_calls import revised_draft

QUOTE = {"who": "The 25 people you listed", "lines": [{"step": "work_emails", "most": 25}]}
ASK = "Find the work emails of the 25 heads of sales I listed."
# The quote's plan as Change in words shows it to the model: who, and how many at most each step.
PLAN = {
    "who": "The 25 people you listed",
    "companies": 0,
    "people": 0,
    "work_emails": 25,
    "phones": 0,
    "jobs": 0,
    "enrichment": 0,
    "research_and_writing": 0,
}
A_DAY_OLD = (
    "This quote has gone stale: Atlas priced it more than a day ago. Ask Atlas for a fresh quote."
)
PRICES_CHANGED = (
    "This quote has gone stale: Atlas's prices have changed since. Ask Atlas for a fresh quote."
)


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server holds Esoteria's Blitz key and its price list."""
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list()


def prices_change(rep_price: str, dated: str = "2026-10-09") -> None:
    """The server's price list gains a newer price for a Blitz result, from `dated`."""
    paths.config_file().write_text(
        "price_list:\n"
        "  blitz_result:\n"
        "    - dated: 2026-10-01\n"
        "      supplier_cost_usd: 0.001\n"
        "      rep_price_usd: 0.001\n"
        f"    - dated: {dated}\n"
        f"      supplier_cost_usd: {rep_price}\n"
        f"      rep_price_usd: {rep_price}\n" + blitz_share(*SHARE)
    )


def _routed(body: Json) -> bool:
    return prompt_sent(body) == INSTRUCTIONS


def revise(rpc: Rpc, card: Json, words: str) -> Json:
    return rpc.call(
        "approval.revise",
        {
            "approval_id": card["id"],
            "words": words,
            "expected_revision": card.get("content_revision", 1),
        },
    )["card"]


def test_change_in_words_revises_the_quote_priced_afresh_by_the_engine(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)
    clock.now += timedelta(hours=1)
    fake_openai.reply(
        revised_draft({**PLAN, "who": "200 heads of sales", "work_emails": 200}), when=_routed
    )

    revised = revise(rpc, card, "make it 200 people")

    asked = json.loads(conversation(fake_openai.side_requests[-1])[-1]["content"])
    assert asked["draft"] == PLAN
    # Atlas priced it again: a Quote card takes no edits.
    assert (revised["status"], revised["edited"], revised["click_only"]) == ("pending", False, True)
    assert revised["summary"] == "Find work emails, up to 200"
    assert revised["quote"] == {
        "who": "200 heads of sales",
        "lines": [
            {
                "step": "work_emails",
                "what": "Find work emails",
                "most": 200,
                "per": None,
                "price_each_micro_usd": 1_000,
                "most_cost_micro_usd": 200_000,
            }
        ],
        "sending": None,
        "footer": None,
        "mailboxes": None,
        "renewing": None,
        "mailboxes_ready": None,
        "maximum_micro_usd": 200_000,
        "set_aside_micro_usd": 200_000,
        "balance_micro_usd": GRANT,
        "left_after_micro_usd": GRANT - 200_000,
        "held_back": None,
        "expires_at": NOW + 3600 + 24 * 3600,
        "receipt": None,
    }


def pay_refused(rpc: Rpc, card: Json) -> str:
    """Why Pay and start was refused; nothing was set aside."""
    with pytest.raises(RpcError) as refused:
        decide(rpc, card, "approve")
    assert rpc.call("balance.read")["held_micro_usd"] == 0
    return refused.value.message


def test_a_quote_a_day_old_has_gone_stale_and_cant_be_paid(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)

    clock.now += timedelta(hours=24)

    [listed] = rpc.call("approval.list")["cards"]
    assert (listed["status"], listed["quote"]["held_back"]) == ("pending", A_DAY_OLD)
    assert pay_refused(rpc, card) == A_DAY_OLD


def test_a_quote_priced_before_the_price_list_changed_has_gone_stale(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)

    prices_change("0.002")

    [listed] = rpc.call("approval.list")["cards"]
    assert listed["quote"]["held_back"] == PRICES_CHANGED
    assert pay_refused(rpc, card) == PRICES_CHANGED


def test_a_newer_price_not_yet_in_effect_leaves_the_quote_payable(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)

    prices_change("0.002", dated="2026-10-20")

    [listed] = rpc.call("approval.list")["cards"]
    assert listed["quote"]["held_back"] is None
    fake_openai.reply("Looking them up.")
    assert decide(rpc, card, "approve")["status"] == "sending"
    rpc.events_until_complete(session_id=session_id)


def next_update_of(rpc: Rpc, card_id: str) -> Json:
    """The card the next approval.update for `card_id` carries."""
    while True:
        event = rpc.event()
        card = event["payload"].get("card") if event["type"] == "approval.update" else None
        if card and card["id"] == card_id:
            return card


def next_held_back_of(rpc: Rpc, card_id: str, other_than: str | None) -> str | None:
    """Why the next approval.update for `card_id` that says something else holds Pay back: the
    engine's own pass may yet repeat what the card last said."""
    while (held := next_update_of(rpc, card_id)["quote"]["held_back"]) == other_than:
        pass
    return held


def test_a_waiting_quote_says_it_has_gone_stale_as_it_happens(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)
    clock.now += timedelta(hours=24)

    assert next_update_of(rpc, card["id"])["quote"]["held_back"] == A_DAY_OLD

    revised_plan = {**PLAN, "work_emails": 30}
    fake_openai.reply(revised_draft(revised_plan), when=_routed)
    assert revise(rpc, card, "make it 30")["quote"]["held_back"] is None
    assert next_update_of(rpc, card["id"])["quote"]["held_back"] is None
    prices_change("0.002")
    assert next_held_back_of(rpc, card["id"], other_than=None) == PRICES_CHANGED


def test_a_message_after_the_quote_leaves_it_payable(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    """Live 2026-11-03 "yes, pay it" in the chat after the quote stopped its Pay and start ("This
    card's task was stopped or changed") while Atlas said to press it: a new message decides
    nothing about the quote waiting on the card, which still pays as shown
    (`.scratch/ci-runs-per-pr/issues/20-a-message-keeps-a-waiting-card.md`)."""
    session_id, _ = propose(fake_openai, rpc, QUOTE, ASK)
    fake_openai.reply("Press Pay and start on the card when you're ready.")
    rpc.submit(session_id, "yes, pay it")

    [listed] = rpc.call("approval.list")["cards"]
    assert (listed["status"], listed["review_problem"]) == ("pending", None)
    fake_openai.reply("Done.")
    paid = decide(rpc, listed, "approve")
    assert paid["status"] != "pending"
    replied(rpc, session_id, "Done.")


def test_change_in_words_renews_a_stale_quote_at_todays_prices(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    prices_change("0.002")
    fake_openai.reply(revised_draft(PLAN), when=_routed)

    renewed = revise(rpc, card, "a fresh quote, please")

    assert renewed["quote"]["lines"][0]["price_each_micro_usd"] == 2_000
    assert (renewed["quote"]["maximum_micro_usd"], renewed["quote"]["held_back"]) == (50_000, None)
    working = Hold()
    fake_openai.reply("Looking them up.", working)
    try:
        assert decide(rpc, renewed, "approve")["status"] == "sending"
        working.wait_reached()
        assert rpc.call("balance.read")["held_micro_usd"] == 50_000
    finally:
        working.release()
    rpc.events_until_complete(session_id=session_id)


def test_a_fresh_quote_the_words_dont_change_says_so(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)
    fake_openai.reply(revised_draft(PLAN), when=_routed)

    with pytest.raises(RpcError) as refused:
        revise(rpc, card, "what's the weather?")

    assert refused.value.message == (
        "Atlas didn't find anything to change for that. The draft is as it was."
    )


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ({**PLAN, "work_emails": 5_000}, "Each step can be up to 1,000: ask for fewer."),
        ({**PLAN, "work_emails": -5}, "Each step can be up to 1,000: ask for fewer."),
        ({**PLAN, "work_emails": 0}, "Say who it's for and what to find: a quote needs both."),
        (
            {**PLAN, "work_emails": 0, "research_and_writing": 25},
            "Research and writing is free, so it needs no quote: quote the steps Atlas looks up.",
        ),
        # A figure the model writes never reaches a quote.
        (
            {**PLAN, "work_emails": 200, "price_each": 1},
            "Atlas couldn't make that change. The draft is as it was: try saying it another way.",
        ),
    ],
)
def test_a_plan_atlas_cant_quote_leaves_the_quote_as_it_was(
    fake_openai: FakeOpenAI, rpc: Rpc, answer: Json, why: str
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)
    fake_openai.reply(revised_draft(answer), when=_routed)

    with pytest.raises(RpcError) as refused:
        revise(rpc, card, "change it")

    assert refused.value.message == why
    [listed] = rpc.call("approval.list")["cards"]
    assert (listed["edited"], listed["quote"]) == (False, card["quote"])


def test_undo_puts_back_the_quote_before_and_a_revision_is_still_paid_only_by_a_click(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)
    fake_openai.reply(revised_draft({**PLAN, "work_emails": 200}), when=_routed)
    revised = revise(rpc, card, "make it 200 people")

    with pytest.raises(RpcError) as spoken:
        rpc.call(
            "approval.decide",
            {
                "approval_id": revised["id"],
                "decision": "approve",
                "by": "spoken",
                "expected_revision": revised["content_revision"],
            },
        )
    undone = rpc.call(
        "approval.revise_undo",
        {"approval_id": revised["id"], "expected_revision": revised["content_revision"]},
    )["card"]

    assert spoken.value.message == "This one needs a click."
    assert (undone["edited"], undone["summary"], undone["quote"]) == (
        False,
        "Find work emails, up to 25",
        card["quote"],
    )
    assert rpc.call("balance.read")["held_micro_usd"] == 0


def test_changing_only_the_supplier_cost_invalidates_an_existing_quote(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)
    path = paths.config_file()
    path.write_text(
        path.read_text().replace("supplier_cost_usd: 0.001", "supplier_cost_usd: 0.002")
    )

    [waiting] = rpc.call("approval.list")["cards"]

    assert waiting["id"] == card["id"]
    assert waiting["quote"]["held_back"] == PRICES_CHANGED
