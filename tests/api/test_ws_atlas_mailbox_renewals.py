"""Renewing and ending Atlas mailboxes, at the engine's socket with the fake Instantly and the
movable clock: a week before a purchase's mailboxes end, Atlas posts one renewal Quote card
(mailbox lines only, priced from the price list) in the chat that bought them, with a
notification; paying it charges the months and moves their end date on; left unrenewed, at the
end date the campaigns sending from them pause and say why, the mailboxes end at Instantly and
show ended, and nothing sends from them again. A later quote sends from the Atlas mailboxes the
rep already has, buying none. Instantly is never named to the rep."""

import json
import time
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import paths
from atlas.approvals.sales_quotes import PLANNED
from atlas.harness.draft_revising import INSTRUCTIONS as REVISING
from atlas.integrations.blitz import KEY_NAME
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.sales_quotes import (
    Json,
    charges,
    output_of,
    price_list,
    propose,
    receipt_update,
    replied,
    save_address,
)
from tests.api.slack_cards import card_of, decide
from tests.api.test_ws_atlas_mailbox_campaigns import BOUGHT as CAMPAIGN_BOUGHT
from tests.api.test_ws_atlas_mailbox_campaigns import PEOPLE, campaign, launched_id, run_campaign
from tests.api.test_ws_atlas_mailboxes import (
    ATLAS_KEY,
    BOUGHT,
    FOR_SALE,
    MAILBOXES,
    give_workspace,
    pay,
)
from tests.api.test_ws_atlas_run_campaigns import after
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY as BLITZ_KEY
from tests.fakes.fake_blitz import FakeBlitz
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent, task_note
from tests.fakes.side_calls import revised_draft
from tests.waits import HANG_GUARD

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


DOLLAR = 1_000_000
WEEK = 7 * 24 * 3600.0
# When a month's Atlas mailboxes bought at the engine's clock (2026-10-09 15:00 UTC) end, and a
# month after that.
A_MONTH_ON = 1_794_236_400.0  # 2026-11-09 15:00 UTC
TWO_MONTHS_ON = 1_796_828_400.0  # 2026-12-09 15:00 UTC
CANCEL = "/api/v2/dfy-email-account-orders/accounts/cancel"


@pytest.fixture
def app_options() -> dict[str, Any]:
    # The engine looks for its due jobs every hundredth of a second; the clock says when.
    return {"run_briefs": False, "look_every": 0.01}


@pytest.fixture(autouse=True)
def switched_on(
    monkeypatch: pytest.MonkeyPatch, fake_instantly: FakeInstantly, fake_openai: FakeOpenAI
) -> None:
    """The server holds Esoteria's Blitz key and a price list with mailboxes at $10 a month and
    their domains at $15 a year; the Profile has its Atlas-supplied workspace, where Instantly has
    pre-warmed domains for sale; code launches what a paid quote covers."""
    monkeypatch.setenv(KEY_NAME, BLITZ_KEY)
    price_list(mailboxes=True)
    give_workspace(fake_instantly)
    for domain, prefixes in FOR_SALE.items():
        fake_instantly.orders.pre_warmed(domain, prefixes)


def bought(fake_openai: FakeOpenAI, rpc: Rpc, months: int = 1) -> tuple[str, Json]:
    """The rep buys 6 Atlas mailboxes for `months` in a chat; the chat and its Quote card, once
    the quote has settled."""
    quote = {**MAILBOXES, "mailboxes": {"count": 6, "months": months}}
    session_id, card = propose(fake_openai, rpc, quote, "Get me 6 mailboxes")
    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    receipt_update(rpc, card["id"])
    return session_id, card


def moved_to(clock: MovableClock, at: float, *, due: bool = True) -> None:
    """The clock moves to `at`, and the engine's renewal job has looked since (or, not `due`
    then, had many chances to)."""
    clock.now = datetime.fromtimestamp(at, UTC)
    if not due:
        time.sleep(0.3)
        return
    deadline = time.monotonic() + HANG_GUARD
    while not _looked_since(at):
        assert time.monotonic() < deadline, "the renewal job never looked"
        time.sleep(0.01)


def _looked_since(at: float) -> bool:
    with closing(connect()) as database:
        (runs,) = database.execute(
            "SELECT count(*) FROM job_runs WHERE job_id LIKE 'atlas_mailboxes.renewal:%'"
            " AND started_at >= ? AND finished_at IS NOT NULL",
            (at,),
        ).fetchone()
    return int(runs) > 0


def proposed(rpc: Rpc) -> Json:
    """The next card proposed to every client."""
    while (event := rpc.event())["type"] != "approval.request":
        pass
    return event["payload"]["card"]


def renewals(rpc: Rpc) -> list[Json]:
    """The renewal Quote cards waiting for the rep."""
    waiting = rpc.call("approval.list")["cards"]
    return [card for card in waiting if card["quote"] and card["quote"]["renewing"]]


def notices(rpc: Rpc) -> list[Json]:
    """The notifications waiting for this Mac, which it has then shown."""
    claimed = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    if claimed:
        rpc.call("notification.ack", {"device_id": "mac", "ids": [n["id"] for n in claimed]})
    return claimed


def test_a_week_before_they_end_atlas_posts_one_renewal_quote_in_the_chat_that_bought_them(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session_id, _ = bought(fake_openai, rpc)
    notices(rpc)

    moved_to(clock, A_MONTH_ON - WEEK - 60, due=False)
    early = renewals(rpc)
    moved_to(clock, A_MONTH_ON - WEEK)
    renewal = proposed(rpc)
    told = notices(rpc)
    moved_to(clock, A_MONTH_ON - WEEK + 24 * 3600, due=False)

    assert early == []
    assert (renewal["session_id"], renewal["kind"], renewal["click_only"]) == (
        session_id,
        "sales.quote",
        True,
    )
    quote = renewal["quote"]
    assert quote["lines"] == [
        {
            "step": "mailboxes",
            "what": "Atlas mailboxes",
            "most": 6,
            "per": "month",
            "price_each_micro_usd": 10 * DOLLAR,
            "most_cost_micro_usd": 60 * DOLLAR,
        }
    ]
    assert quote["mailboxes"] == {"count": 6, "months": 1}
    assert quote["renewing"] == {"ends_at": A_MONTH_ON, "until": TWO_MONTHS_ON}
    assert (quote["maximum_micro_usd"], quote["held_back"]) == (60 * DOLLAR, None)
    [reply] = rpc.call("session.history", {"session_id": session_id})["messages"][-1:]
    assert "end on November 9, 2026" in reply["text"]
    assert [part["card"]["id"] for part in reply["parts"] if part["kind"] == "approval"] == [
        renewal["id"]
    ]
    assert [(n["session_id"], n["kind"], n["card_id"], n["heading"]) for n in told] == [
        (session_id, "approval", renewal["id"], "Renew your Atlas mailboxes")
    ]
    assert [card["id"] for card in renewals(rpc)] == [renewal["id"]]
    assert "instantly" not in (json.dumps(renewal) + json.dumps(reply) + json.dumps(told)).lower()


def costs(card: Json) -> list[tuple[str, int, int]]:
    """Each line of the card's quote: its step, how many and the most it can cost, in dollars."""
    return [
        (line["step"], line["most"], line["most_cost_micro_usd"] // DOLLAR)
        for line in card["quote"]["lines"]
    ]


def test_the_renewal_is_priced_from_the_price_list_and_its_months_reach_a_new_domain_year(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    # From November 1 a mailbox month is $11 on the price list.
    newer = "    - dated: 2026-11-01\n      supplier_cost_usd: 11\n      rep_price_usd: 11\n"
    written = paths.config_file().read_text()
    paths.config_file().write_text(
        written.replace("  instantly_domain_year:", newer + "  instantly_domain_year:")
    )
    bought(fake_openai, rpc)
    fake_instantly.requests.clear()

    moved_to(clock, A_MONTH_ON - WEEK)
    renewal = proposed(rpc)
    asked = rpc.call
    year = asked("approval.quote_months", {"approval_id": renewal["id"], "months": 12})["card"]
    three = asked(
        "approval.quote_months",
        {"approval_id": renewal["id"], "months": 3, "expected_revision": year["content_revision"]},
    )["card"]
    plan = {"who": "your 6 Atlas mailboxes", **dict.fromkeys(PLANNED, 0), "mailboxes": 6}
    fake_openai.reply(
        revised_draft({**plan, "months": 6}), when=lambda body: prompt_sent(body) == REVISING
    )
    six = asked(
        "approval.revise",
        {
            "approval_id": renewal["id"],
            "words": "for 6 months",
            "expected_revision": three["content_revision"],
        },
    )["card"]

    assert costs(renewal) == [("mailboxes", 6, 66)]
    # Kept 13 months in all, they reach into a second year of their 3 domains.
    assert costs(year) == [("mailboxes", 6, 792), ("domains", 3, 45)]
    assert year["quote"]["renewing"]["until"] == 1_825_772_400.0  # 2027-11-09 15:00 UTC
    assert year["quote"]["maximum_micro_usd"] == 837 * DOLLAR
    assert costs(three) == [("mailboxes", 6, 198)]
    assert three["quote"]["renewing"]["until"] == 1_802_185_200.0  # 2027-02-09 15:00 UTC
    assert three["quote"]["mailboxes"] == {"count": 6, "months": 3}
    assert costs(six) == [("mailboxes", 6, 396)]
    assert six["quote"]["renewing"] == {"ends_at": A_MONTH_ON, "until": 1_809_874_800.0}
    assert (six["status"], six["quote"]["held_back"]) == ("pending", None)
    # Pricing it asks the supplier nothing; the readiness look may read the accounts meanwhile.
    asked = {(r.method, r.path) for r in fake_instantly.requests}
    assert asked <= {("GET", "/api/v2/accounts")}


def test_paying_the_renewal_charges_the_months_and_moves_the_end_date_on(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    bought(fake_openai, rpc)
    moved_to(clock, A_MONTH_ON - WEEK)
    renewal = proposed(rpc)

    paid = decide(rpc, renewal, "approve")
    receipt = receipt_update(rpc, renewal["id"])["quote"]["receipt"]
    listed = rpc.call("atlas_mailbox.list")["mailboxes"]
    moved_to(clock, A_MONTH_ON + 3600, due=False)
    kept = {m["state"] for m in rpc.call("atlas_mailbox.list")["mailboxes"]}
    moved_to(clock, TWO_MONTHS_ON - WEEK)
    again = proposed(rpc)

    assert paid["status"] == "sending"
    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR, 60 * DOLLAR]
    assert [
        (line["step"], line["found"], line["charged_micro_usd"]) for line in receipt["lines"]
    ] == [("mailboxes", 6, 60 * DOLLAR)]
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (60 * DOLLAR, 0)
    assert receipt["mailboxes_end_at"] == TWO_MONTHS_ON
    assert {(m["months"], m["ends_at"]) for m in listed} == {(2, TWO_MONTHS_ON)}
    assert sorted(m["address"] for m in listed) == sorted(BOUGHT)
    assert kept <= {"ordered", "ready"}
    assert again["quote"]["renewing"]["ends_at"] == TWO_MONTHS_ON
    assert [r for r in fake_instantly.requests if r.path == CANCEL] == []


def card_ended(rpc: Rpc, card_id: str) -> Json:
    """The card as its next approval.update leaving it no longer pending. A waiting quote is
    shown again, still pending, when its Pay is held back for a new reason (it went stale as the
    clock moved on), which can come first; those are passed over."""
    while True:
        event = rpc.event()
        card = event["payload"].get("card") if event["type"] == "approval.update" else None
        if card and card["id"] == card_id and card["status"] != "pending":
            return card


def states(rpc: Rpc) -> set[str]:
    """How the rep's Atlas mailboxes stand."""
    return {m["state"] for m in rpc.call("atlas_mailbox.list")["mailboxes"]}


def campaigning(fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz) -> tuple[str, str]:
    """With their business address saved, the rep has Atlas find 3 people's emails and email them
    from 4 Atlas mailboxes it buys for a month; the chat and the campaign, launched."""
    save_address(rpc)
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(str(person["linkedin"]), f"rep{n}@fintech{n}.com")
    session_id, _ = run_campaign(fake_openai, rpc)
    return session_id, str(output_of(fake_openai, "plan")["campaign"]["id"])


def test_at_their_end_unrenewed_the_campaigns_pause_saying_why_and_the_mailboxes_end(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_instantly: FakeInstantly,
    fake_blitz: FakeBlitz,
    clock: MovableClock,
) -> None:
    session_id, campaign_id = campaigning(fake_openai, rpc, fake_blitz)
    external_id = launched_id(fake_instantly)
    moved_to(clock, A_MONTH_ON - WEEK)
    renewal = proposed(rpc)
    notices(rpc)

    moved_to(clock, A_MONTH_ON)
    withdrawn = card_ended(rpc, renewal["id"])
    told = [n for n in notices(rpc) if n["session_id"] == session_id]
    moved_to(clock, A_MONTH_ON + 3600, due=False)

    assert withdrawn["status"] == "dismissed"
    assert rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]["status"] == "paused"
    assert fake_instantly.campaign(external_id)["status"] == 2
    [cancel] = [r for r in fake_instantly.requests if r.path == CANCEL]
    assert (cancel.key, sorted(cancel.body["accounts"])) == (ATLAS_KEY, sorted(CAMPAIGN_BOUGHT))
    assert states(rpc) == {"ended"}
    [said] = rpc.call("session.history", {"session_id": session_id})["messages"][-1:]
    assert said["text"] == (
        "Your 4 Atlas mailboxes ended on November 9, 2026: they weren't renewed, so Atlas ended"
        " them. It paused “Heads of sales”, which sent from them. The replies Atlas already"
        " brought in stay in Atlas."
    )
    # Nothing waits on the rep: it is said in the chat, never notified.
    assert told == []
    assert "instantly" not in (json.dumps(said) + json.dumps(withdrawn)).lower()


def test_ended_mailboxes_never_send_again_and_a_failed_end_is_tried_again_but_never_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    bought(fake_openai, rpc)
    save_address(rpc)
    fake_instantly.fail("POST", CANCEL, 503, "Service unavailable")

    moved_to(clock, A_MONTH_ON)
    ending = states(rpc)
    fake_instantly.recover("POST", CANCEL)
    moved_to(clock, A_MONTH_ON + 3 * 3600)
    moved_to(clock, A_MONTH_ON + 9 * 3600, due=False)
    rpc.settle_review_turns()
    from_them = {**SENDING_QUOTE, "who": "3 heads of sales"}
    fake_openai.reply(ToolCall("ProposeSalesQuote", from_them, call_id="call-quote"))
    fake_openai.reply("You have no Atlas mailboxes to send from.")
    rpc.submit(rpc.call("session.create")["session_id"], "Email them from my Atlas mailboxes")

    assert ending == {"ending"}
    assert states(rpc) == {"ended"}
    assert len(fake_instantly.orders.cancelled) == 6
    assert len([r for r in fake_instantly.requests if r.path == CANCEL]) == 2
    assert "buy Atlas mailboxes" in output_of(fake_openai, "call-quote")["error"]


# A quote finding 3 people's emails and emailing them, naming no mailbox and buying none.
SENDING_QUOTE: Json = {
    "who": "The 3 heads of sales you listed",
    "lines": [
        {"step": "work_emails", "most": 3},
        {"step": "research_and_writing", "most": 3},
    ],
    "sending": {"emails": 2, "over_days": 4},
}


def test_a_later_quote_sends_from_the_atlas_mailboxes_the_rep_has_buying_none(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, fake_blitz: FakeBlitz
) -> None:
    bought(fake_openai, rpc)
    save_address(rpc)
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(str(person["linkedin"]), f"rep{n}@fintech{n}.com")

    _, card = propose(fake_openai, rpc, SENDING_QUOTE, "Email them from my mailboxes")
    told = output_of(fake_openai, "call-quote")
    said = f"{told['quoted']} {told['message']}"
    campaign(fake_openai)
    fake_openai.reply("Launched.", when=after("launch"))
    decide(rpc, card, "approve")
    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]

    assert card["quote"]["sending"] == {
        "mailbox": None,
        "atlas_mailboxes": 6,
        "owned": True,
        "emails": 2,
        "over_days": 4,
    }
    assert [line["step"] for line in card["quote"]["lines"]] == [
        "work_emails",
        "research_and_writing",
    ]
    assert card["quote"]["mailboxes"] is None
    assert "from the user's 6 Atlas mailboxes" in said
    assert len(fake_instantly.orders.placed) == 1
    made = [
        r for r in fake_instantly.requests if (r.method, r.path) == ("POST", "/api/v2/campaigns")
    ]
    assert [sorted(r.body["email_list"]) for r in made] == [sorted(BOUGHT)]
    assert [line["step"] for line in receipt["lines"]] == ["work_emails"]
    assert charges(rpc)[2:] == [1_000, 1_000, 1_000]


def test_a_campaign_from_the_reps_atlas_mailboxes_waits_until_every_one_is_ready(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_instantly: FakeInstantly,
    fake_blitz: FakeBlitz,
    clock: MovableClock,
) -> None:
    fake_instantly.orders.getting_ready()
    bought(fake_openai, rpc)
    save_address(rpc)
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(str(person["linkedin"]), f"rep{n}@fintech{n}.com")
    session_id, card = propose(fake_openai, rpc, SENDING_QUOTE, "Email them from my mailboxes")
    campaign(fake_openai)
    fake_openai.reply("Your mailboxes are getting ready.", when=after("launch"))
    decide(rpc, card, "approve")
    replied(rpc, session_id, "Your mailboxes are getting ready.")
    made = [
        r for r in fake_instantly.requests if (r.method, r.path) == ("POST", "/api/v2/campaigns")
    ]

    campaign_id = output_of(fake_openai, "plan")["campaign"]["id"]
    again = {"campaign_id": campaign_id, "expected_revision": 1}
    fake_openai.reply(
        ToolCall("LaunchCampaign", again, "launch-again"),
        when=lambda body: bool(body.get("tools")) and "ready to send now" in task_note(body),
    )
    fake_openai.reply("Launched.", when=after("launch-again"))
    fake_instantly.orders.ready()
    clock.now = datetime.fromtimestamp(clock.now.timestamp() + 61, UTC)
    replied(rpc, session_id, "Launched.")

    assert made == []
    assert "getting ready to send: 0 of 6" in output_of(fake_openai, "launch")["message"]
    [launched] = [
        r for r in fake_instantly.requests if (r.method, r.path) == ("POST", "/api/v2/campaigns")
    ]
    assert sorted(launched.body["email_list"]) == sorted(BOUGHT)
    assert states(rpc) == {"ready"}


def test_only_the_mailboxes_the_supplier_cancelled_end_and_the_rest_are_cancelled_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    bought(fake_openai, rpc)
    # Instantly's cancel leaves one of them ordered the first time.
    fake_instantly.orders.keeps("sam@reachacme.com")

    moved_to(clock, A_MONTH_ON)
    first = {m["address"]: m["state"] for m in rpc.call("atlas_mailbox.list")["mailboxes"]}
    fake_instantly.orders.keeps()
    moved_to(clock, A_MONTH_ON + 3600)

    assert first.pop("sam@reachacme.com") == "ending"
    assert set(first.values()) == {"ended"}
    assert states(rpc) == {"ended"}
    asked = [sorted(r.body["accounts"]) for r in fake_instantly.requests if r.path == CANCEL]
    assert asked == [sorted(BOUGHT), ["sam@reachacme.com"]]
    assert len(fake_instantly.orders.cancelled) == 6


def asked_to_renew(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, renewing: Json, call_id: str = "renew"
) -> Json:
    """The rep asks in their chat to renew their Atlas mailboxes, and the model asks for a renewal
    quote (`renewing`, its arguments); what the call gave the model and the events of the run."""
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("ProposeMailboxRenewal", renewing, call_id=call_id))
    fake_openai.reply("Here's the quote to renew them.")
    events = rpc.submit(session_id, "Renew my Atlas mailboxes")
    return {"output": output_of(fake_openai, call_id), "events": events}


def test_the_step_above_an_asked_for_renewal_leaves_its_months_and_figures_to_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session_id, _ = bought(fake_openai, rpc)
    moved_to(clock, A_MONTH_ON - WEEK)
    decide(rpc, proposed(rpc), "dismiss")

    asked = asked_to_renew(fake_openai, rpc, session_id, {"months": 3})
    again = card_of(asked["events"])
    longer = rpc.call("approval.quote_months", {"approval_id": again["id"], "months": 150})

    [step] = [e["payload"] for e in asked["events"] if e["type"] == "tool.complete"]
    assert step["summary"].startswith(
        "Atlas proposed renewing your 6 Atlas mailboxes, which end on November 9, 2026. It waits"
        " on its card for your Pay and renew, a click;"
    )
    assert "3 months" not in step["summary"] and "$" not in step["summary"]
    assert asked["output"]["quoted"] == "Renewing them for 3 months, up to $180.00."
    assert longer["card"]["quote"]["mailboxes"] == {"count": 6, "months": 150}


def test_a_dismissed_renewal_is_quoted_again_when_the_rep_asks_and_renews_them(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session_id, _ = bought(fake_openai, rpc)
    moved_to(clock, A_MONTH_ON - WEEK)
    decide(rpc, proposed(rpc), "dismiss")

    asked = asked_to_renew(fake_openai, rpc, session_id, {"months": 3})
    again = card_of(asked["events"])
    decide(rpc, again, "approve")
    receipt = receipt_update(rpc, again["id"])["quote"]["receipt"]

    assert (again["session_id"], again["status"], again["click_only"]) == (
        session_id,
        "pending",
        True,
    )
    assert again["quote"]["renewing"]["ends_at"] == A_MONTH_ON
    assert again["quote"]["mailboxes"] == {"count": 6, "months": 3}
    assert costs(again) == [("mailboxes", 6, 180)]
    assert "Pay and renew" in asked["output"]["message"]
    assert receipt["mailboxes_end_at"] == 1_802_185_200.0  # 2027-02-09 15:00 UTC
    assert charges(rpc)[-1] == 180 * DOLLAR


def test_asking_to_renew_is_refused_while_a_renewal_waits_and_once_the_mailboxes_ended(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session_id, _ = bought(fake_openai, rpc)
    moved_to(clock, A_MONTH_ON - WEEK)
    proposed(rpc)

    waiting = asked_to_renew(fake_openai, rpc, session_id, {})
    moved_to(clock, A_MONTH_ON)
    moved_to(clock, A_MONTH_ON + 3600, due=False)
    ended = asked_to_renew(fake_openai, rpc, session_id, {}, "renew-again")

    assert "already waits" in waiting["output"]["error"]
    assert "have ended" in ended["output"]["error"]
    assert not [e for e in waiting["events"] + ended["events"] if e["type"] == "approval.request"]
    assert len(renewals(rpc)) == 0
