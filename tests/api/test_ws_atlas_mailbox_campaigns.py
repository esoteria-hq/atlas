"""An Atlas-run campaign from Atlas mailboxes, at the engine's socket with the fake Instantly: one
Quote card covers the people, their work emails, research and writing (free) and the Atlas
mailboxes, and says the mailboxes send it; after Pay and start Atlas buys the mailboxes, finds,
writes each person's sequence and launches it through the Instantly campaign path in the rep's
Atlas-supplied workspace, the mailboxes its only sending accounts, with no other card, once
Instantly lists every one of them ready; the footer is in the campaign's body before it is made;
replies and bounces come back from that workspace alone, never another Profile's; and the quote
settles as the campaign launches."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.harness.draft_revising import INSTRUCTIONS as REVISING
from atlas.integrations.blitz import KEY_NAME
from atlas.store import stackless_campaigns
from atlas.store.db import connect
from tests.api.instantly_chat import ACME_KEY, connect_instantly
from tests.api.rpc import Rpc, RpcError
from tests.api.sales_quotes import (
    GRANT,
    Json,
    output_of,
    price_list,
    propose,
    receipt_update,
    replied,
    save_address,
)
from tests.api.slack_cards import decide
from tests.api.test_ws_atlas_mailboxes import ATLAS_KEY, give_workspace
from tests.api.test_ws_atlas_run_campaigns import after
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY, FakeBlitz
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent, task_note
from tests.fakes.side_calls import revised_draft
from tests.waits import HANG_GUARD

ATLAS = "ws-atlas-dana"
CAMPAIGNS = "/api/v2/campaigns"
# Instantly's pre-warmed domains for sale, two mailboxes each: the quote buys the first two.
FOR_SALE = {
    "reachacme.com": ["sam", "alex"],
    "tryreach.com": ["jo", "kim"],
    "getreach.co": ["ann", "bo"],
}
BOUGHT = ["sam@reachacme.com", "alex@reachacme.com", "jo@tryreach.com", "kim@tryreach.com"]
ASK = "Find the work emails of these 3 heads of sales and email them from Atlas mailboxes"
PEOPLE = [
    {
        "name": f"Rep Number{n}",
        "title": "Head of Sales",
        "company": f"Fintech {n}",
        "linkedin": f"https://www.linkedin.com/in/rep-number{n}",
    }
    for n in range(1, 4)
]
QUOTE: Json = {
    "who": "The 3 heads of sales you listed",
    "lines": [
        {"step": "work_emails", "most": 3},
        {"step": "research_and_writing", "most": 3},
    ],
    "mailboxes": {"count": 4, "months": 1},
    "sending": {"emails": 2, "over_days": 4},
}
# The footer as Instantly's HTML body carries it, after a blank line.
FOOTER_HTML = (
    "<br/><br/>Acme Inc · 1 Main St, Springfield, IL 62701<br/>"
    'Not interested? Reply "stop" and I won\'t email again.'
)
SEQUENCE: list[Json] = [
    {"id": "intro", "subject": "Hello", "body": "Introduce us"},
    {"id": "follow", "subject": "", "body": "Follow up", "delay_days": 4},
]
WINDOW: Json = {
    "days": ["mon", "tue", "wed", "thu", "fri"],
    "start": "09:00",
    "end": "17:00",
    "timezone": "America/New_York",
    "daily_limit": 40,
}


@pytest.fixture(autouse=True)
def switched_on(
    monkeypatch: pytest.MonkeyPatch,
    fake_blitz: FakeBlitz,
    fake_instantly: FakeInstantly,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
) -> None:
    """The server holds Esoteria's Blitz key and its price list with mailboxes (a cent a find); the
    Profile has its Atlas-supplied workspace, where Instantly has pre-warmed domains for sale;
    Blitz knows each person's email, the rep's business address is saved, and code launches what a
    paid quote covers."""
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list("0.01", mailboxes=True)
    save_address(rpc)
    give_workspace(fake_instantly)
    for domain, prefixes in FOR_SALE.items():
        fake_instantly.orders.pre_warmed(domain, prefixes)
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(str(person["linkedin"]), f"rep{n}@fintech{n}.com")


def campaign(fake_openai: FakeOpenAI, *, plan: Json | None = None) -> None:
    """Script the paid task: find the people's emails, plan the campaign (no sender named: its
    quote's Atlas mailboxes send it), write both emails of each person's sequence, then launch it
    with LaunchCampaign (call "launch"), each call taking the ids the model read from the one
    before; the reply after the launch is the caller's."""
    planned: Json = {
        "name": "Heads of sales",
        "mode": "send",
        "audience": "The 3 heads of sales the rep listed",
        "desired_count": 3,
        "requirements": ["email", "draft", "sending"],
        "schedule": "now",
        "send_window": WINDOW,
        "sequence": SEQUENCE,
        **(plan or {}),
    }
    made: Json = {}
    fake_openai.reply(ToolCall("FindProspectEmails", {"name": "Heads", "people": PEOPLE}, "find"))
    fake_openai.reply(
        ToolCall("UpdateCampaign", {"action": "create", "plan": planned}, "plan"),
        when=after("find", lambda found: planned.update(prospect_list_id=found["list_id"])),
    )
    previous = "plan"
    for n in range(1, 4):
        for step in SEQUENCE:
            draft: Json = {
                "action": "draft",
                "expected_revision": 1,
                "sequence_step_id": step["id"],
                "subject": step["subject"],
                "body": f"Hi Rep Number{n}, {step['body'].lower()}.",
            }

            def fill(read: Json, draft: Json = draft, n: int = n) -> None:
                made.update(read.get("campaign") or {})
                person = f"{planned['prospect_list_id']}:{n}"
                draft.update(campaign_id=made["id"], person_id=person)

            call = f"draft-{n}-{step['id']}"
            fake_openai.reply(
                ToolCall("UpdateCampaignPerson", draft, call), when=after(previous, fill)
            )
            previous = call
    launch: Json = {"expected_revision": 1}
    fake_openai.reply(
        ToolCall("LaunchCampaign", launch, "launch"),
        when=after(previous, lambda _: launch.update(campaign_id=made["id"])),
    )


def run_campaign(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Json]:
    """The rep asks, Atlas quotes the campaign and the rep presses Pay and start: the task buys the
    mailboxes, then carries on finding, planning, writing and launching, then replies. The session
    and the Quote card."""
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    campaign(fake_openai)
    fake_openai.reply("Launched.", when=after("launch"))
    decide(rpc, card, "approve")
    replied(rpc, session_id, "Launched.")
    return session_id, card


def made_campaigns(fake_instantly: FakeInstantly) -> list[Any]:
    """Each campaign Atlas asked Instantly to make."""
    return [r for r in fake_instantly.requests if (r.method, r.path) == ("POST", CAMPAIGNS)]


def activated(fake_instantly: FakeInstantly) -> list[Any]:
    """Each campaign Atlas asked Instantly to start sending."""
    return [r for r in fake_instantly.requests if r.path.endswith("/activate")]


def test_after_pay_atlas_launches_from_its_mailboxes_in_the_reps_workspace_with_no_other_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    run_campaign(fake_openai, rpc)

    [made] = made_campaigns(fake_instantly)
    assert made.key == ATLAS_KEY
    assert sorted(made.body["email_list"]) == sorted(BOUGHT)
    assert made.body["daily_limit"] == 40 and made.body["stop_on_reply"] is True
    [started] = activated(fake_instantly)
    assert started.key == ATLAS_KEY
    external_id = started.path.split("/")[-2]
    assert fake_instantly.leads_in(external_id) == [f"rep{n}@fintech{n}.com" for n in (1, 2, 3)]
    assert fake_instantly.campaign(external_id)["status"] == 1
    assert rpc.call("approval.list")["cards"] == []


def test_the_footer_is_in_the_instantly_campaign_body_before_the_campaign_is_made(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    run_campaign(fake_openai, rpc)

    [made] = made_campaigns(fake_instantly)
    bodies = [
        variant["body"]
        for step in made.body["sequences"][0]["steps"]
        for variant in step["variants"]
    ]
    assert bodies == ["{{atlasBody_0}}" + FOOTER_HTML, "{{atlasBody_1}}" + FOOTER_HTML]
    lead = next(r for r in fake_instantly.requests if r.path.endswith("/leads/add"))
    first = lead.body["leads"][0]["custom_variables"]
    assert first["atlasBody_0"] == "Hi Rep Number1, introduce us."
    assert "stop" not in json.dumps(first)


def card_update(rpc: Rpc, card_id: str, matching: Callable[[Json], bool]) -> Json:
    """The next approval.update of the card that `matching` holds for."""
    while True:
        event = rpc.event()
        card = event["payload"].get("card") if event["type"] == "approval.update" else None
        if card and card["id"] == card_id and matching(card):
            return card


def carrying_on(body: Json) -> bool:
    """The run the task's wake starts once its Atlas mailboxes are ready."""
    return bool(body.get("tools")) and "ready to send now" in task_note(body)


def readiness_looks(fake_instantly: FakeInstantly) -> int:
    """How often Atlas has read the Atlas-supplied workspace's sending accounts."""
    return sum(
        (r.method, r.path, r.key) == ("GET", "/api/v2/accounts", ATLAS_KEY)
        for r in fake_instantly.requests
    )


def looked_again(fake_instantly: FakeInstantly, clock: MovableClock) -> None:
    """A minute on, the recovery look reads the workspace's sending accounts once more."""
    before = readiness_looks(fake_instantly)
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while readiness_looks(fake_instantly) == before:
        assert time.monotonic() < deadline, "the recovery look never read the sending accounts"
        time.sleep(0.05)


def states(rpc: Rpc) -> dict[str, str]:
    """Each Atlas mailbox's state, by its address."""
    return {m["address"]: m["state"] for m in rpc.call("atlas_mailbox.list")["mailboxes"]}


def test_atlas_launches_only_once_every_mailbox_is_ready_and_the_card_says_they_are_getting_ready(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    fake_instantly.orders.getting_ready()
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    campaign(fake_openai)
    fake_openai.reply("Your mailboxes are getting ready.", when=after("launch"))

    decide(rpc, card, "approve")
    paid = card_update(rpc, card["id"], lambda shown: shown["status"] == "sent")
    replied(rpc, session_id, "Your mailboxes are getting ready.")

    assert paid["quote"]["mailboxes_ready"] == {"ready": 0, "of": 4}
    assert "getting ready to send: 0 of 4" in output_of(fake_openai, "launch")["message"]
    assert (made_campaigns(fake_instantly), activated(fake_instantly)) == ([], [])
    [task] = [t for t in rpc.call("task.list")["tasks"] if t["session_id"] == session_id]
    assert (task["status"], task["wait_reason"]) == ("waiting", "mailboxes")

    fake_instantly.orders.ready("sam@reachacme.com", "alex@reachacme.com")
    looked_again(fake_instantly, clock)
    half = card_update(rpc, card["id"], lambda shown: shown["quote"]["mailboxes_ready"]["ready"])
    assert half["quote"]["mailboxes_ready"] == {"ready": 2, "of": 4}
    assert set(states(rpc).values()) == {"ready", "ordered"}
    assert made_campaigns(fake_instantly) == []

    campaign_id = output_of(fake_openai, "plan")["campaign"]["id"]
    again = {"campaign_id": campaign_id, "expected_revision": 1}
    fake_openai.reply(ToolCall("LaunchCampaign", again, "launch-again"), when=carrying_on)
    fake_openai.reply("Launched.", when=after("launch-again"))
    fake_instantly.orders.ready()
    looked_again(fake_instantly, clock)
    every = {"ready": 4, "of": 4}
    ready = card_update(rpc, card["id"], lambda shown: shown["quote"]["mailboxes_ready"] == every)
    replied(rpc, session_id, "Launched.")

    assert ready["status"] == "sent"
    assert set(states(rpc).values()) == {"ready"}
    [made] = made_campaigns(fake_instantly)
    assert sorted(made.body["email_list"]) == sorted(BOUGHT)
    assert len(activated(fake_instantly)) == 1


def launched_id(fake_instantly: FakeInstantly) -> str:
    """The id of the Instantly campaign Atlas launched."""
    [started] = activated(fake_instantly)
    return str(started.path.split("/")[-2])


def test_replies_and_bounces_come_back_from_the_atlas_workspace_and_a_reply_stops_follow_ups(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    run_campaign(fake_openai, rpc)
    campaign_id = output_of(fake_openai, "plan")["campaign"]["id"]
    external_id = launched_id(fake_instantly)
    fake_instantly.add_sent(
        ATLAS,
        external_id,
        lead="rep1@fintech1.com",
        at="2026-10-09T16:00:00.000Z",
        frm="sam@reachacme.com",
    )
    fake_instantly.add_reply(
        ATLAS, external_id, lead="rep1@fintech1.com", text="stop", to="sam@reachacme.com"
    )
    fake_instantly.set_lead(external_id, "rep2@fintech2.com", status=-1)

    checked = run_tool(
        fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id}
    ).result

    events = {(event["kind"], event["email"]) for event in checked["events"]}
    assert {("sent", "rep1@fintech1.com"), ("reply", "rep1@fintech1.com")} <= events
    assert ("bounce", "rep2@fintech2.com") in events
    assert checked["campaign"]["progress"]["replied"] == 1
    assert checked["campaign"]["status"] == "running"
    assert fake_instantly.campaign(external_id)["stop_on_reply"] is True
    reply = next(event for event in checked["events"] if event["kind"] == "reply")
    triage = {"action": "triage", "campaign_id": campaign_id, "event_id": reply["id"]}
    opted_out = {**triage, "category": "opt_out", "quote": "stop", "reason": "Asked to stop"}
    assert run_tool(fake_openai, rpc, "UpdateCampaignReply", opted_out).result["saved"] is True
    assert {r.key for r in fake_instantly.requests} == {ATLAS_KEY}


SAM_KEY = "inst-key-atlas-sam-0123456789"


def test_the_campaign_never_touches_the_reps_own_instantly_or_another_profiles_workspace(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    fake_instantly.add_account("ws-acme", "priya@acme-mail.com")
    connect_instantly(rpc, fake_instantly)
    # Another Profile's Atlas-supplied workspace in Esoteria's account, with its own mailbox.
    fake_instantly.add_workspace("ws-atlas-sam", "Atlas · Sam", key=SAM_KEY)
    fake_instantly.add_account("ws-atlas-sam", "lee@reachnow.org")
    fake_instantly.requests.clear()

    run_campaign(fake_openai, rpc)
    campaign_id = output_of(fake_openai, "plan")["campaign"]["id"]
    run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})

    assert {r.key for r in fake_instantly.requests} == {ATLAS_KEY}
    [made] = made_campaigns(fake_instantly)
    assert sorted(made.body["email_list"]) == sorted(BOUGHT)
    assert fake_instantly.leads_in(launched_id(fake_instantly)) == [
        f"rep{n}@fintech{n}.com" for n in (1, 2, 3)
    ]


DOLLAR = 1_000_000
# A month after the engine's clock (2026-10-09 15:00 UTC): when a month's Atlas mailboxes end.
A_MONTH_ON = 1_794_236_400.0


def test_the_quote_says_its_atlas_mailboxes_send_the_campaign_and_never_names_the_supplier(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)

    quote = card["quote"]
    assert quote["sending"] == {
        "mailbox": None,
        "atlas_mailboxes": 4,
        "owned": False,
        "emails": 2,
        "over_days": 4,
    }
    assert quote["mailboxes"] == {"count": 4, "months": 1}
    assert quote["mailboxes_ready"] is None
    assert [line["step"] for line in quote["lines"]] == [
        "work_emails",
        "mailboxes",
        "domains",
        "research_and_writing",
    ]
    told = output_of(fake_openai, "call-quote")
    said = f"{told['quoted']} {told['message']}"
    assert "sending 2 emails to each person over 4 days from the 4 Atlas mailboxes it buys" in said
    assert told["message"] == "Prepared a Quote card. It waits for your Pay and start."
    public = json.dumps(card) + said
    for internal in (
        "FindProspectEmails",
        "UpdateCampaign",
        "UpdateCampaignPerson",
        "LaunchCampaign",
    ):
        assert internal not in public
    assert "never write one" not in public
    after_payment = told["after_payment"]
    assert "find the emails with FindProspectEmails" in after_payment
    assert "plan the campaign with UpdateCampaign, leaving its sender out" in after_payment
    assert (
        "write each email of each person's sequence with UpdateCampaignPerson and launch it with"
        " LaunchCampaign, with no other card."
    ) in after_payment
    assert "Atlas adds the footer to every email itself, so never write one." in after_payment
    assert "instantly" not in (public + after_payment).lower()


def test_a_quote_buying_no_atlas_mailboxes_cant_send_from_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    unbought = {key: value for key, value in QUOTE.items() if key != "mailboxes"}
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("ProposeSalesQuote", unbought, call_id="call-quote"))
    fake_openai.reply("Which mailbox should it send from?")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, ASK)

    assert "buy Atlas mailboxes" in output_of(fake_openai, "call-quote")["error"]
    assert not [e for e in events if e["type"] == "approval.request"]


def test_the_quote_settles_as_the_campaign_launches_with_the_mailboxes_end_date(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    campaign(fake_openai)
    one_more = {**PEOPLE[0], "linkedin": "https://www.linkedin.com/in/one-more"}
    more = ToolCall("FindProspectEmails", {"name": "More", "people": [one_more]}, "more")
    fake_openai.reply(more, when=after("launch"))
    hold = Hold()
    fake_openai.reply(hold, "Launched.", when=after("more"))
    decide(rpc, card, "approve")

    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]
    hold.wait_reached()
    running = [t["status"] for t in rpc.call("task.list")["tasks"] if t["session_id"] == session_id]
    hold.release()
    replied(rpc, session_id, "Launched.")

    assert running == ["running"]
    assert [(line["step"], line["found"], line["quoted"]) for line in receipt["lines"]] == [
        ("work_emails", 3, 3),
        ("mailboxes", 4, 4),
        ("domains", 2, 2),
    ]
    # Three emails at a cent each, 4 mailboxes for a month and 2 domains for a year.
    charged = 30_000 + 40 * DOLLAR + 30 * DOLLAR
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (charged, 0)
    assert receipt["balance_micro_usd"] == GRANT - charged
    assert receipt["mailboxes_end_at"] == A_MONTH_ON
    assert receipt["stopped"] is False
    assert "No accepted Sales quote" in output_of(fake_openai, "more")["error"]
    assert fake_blitz.looked_up == [person["linkedin"] for person in PEOPLE]


def test_without_the_business_address_nothing_is_made_so_no_email_goes_without_its_footer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    price_list("0.01", mailboxes=True)  # config.yaml loses the address after the quote
    campaign(fake_openai)
    fake_openai.reply("Stopped.", when=after("launch"))

    decide(rpc, card, "approve")
    replied(rpc, session_id, "Stopped.")

    assert "business address" in output_of(fake_openai, "launch")["error"]
    assert (made_campaigns(fake_instantly), activated(fake_instantly)) == ([], [])


def test_the_campaigns_sending_from_given_atlas_mailboxes_can_be_found(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    run_campaign(fake_openai, rpc)
    campaign_id = output_of(fake_openai, "plan")["campaign"]["id"]

    with closing(connect()) as database:
        sending = stackless_campaigns.sending_from(database, ["Jo@tryreach.com"])
        elsewhere = stackless_campaigns.sending_from(database, ["ann@getreach.co"])

    assert [found.id for found in sending] == [campaign_id]
    assert elsewhere == []


def revising(body: Json) -> bool:
    """The side call that rewrites a card in the rep's words."""
    return prompt_sent(body) == REVISING


def test_change_in_words_changes_the_sequence_and_the_mailboxes_but_they_still_send_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = propose(fake_openai, rpc, QUOTE, ASK)
    plan = {
        "who": QUOTE["who"],
        **{
            "companies": 0,
            "people": 0,
            "work_emails": 3,
            "phones": 0,
            "jobs": 0,
            "enrichment": 0,
            "research_and_writing": 3,
        },
        **{"mailboxes": 6, "months": 1, "emails": 3, "over_days": 7},
    }
    fake_openai.reply(revised_draft(plan), when=revising)
    words = {"approval_id": card["id"], "words": "6 mailboxes, and 3 emails over a week"}
    revised = rpc.call("approval.revise", words)["card"]
    fake_openai.reply(revised_draft({**plan, "mailboxes": 0}), when=revising)

    with pytest.raises(RpcError) as refused:
        rpc.call("approval.revise", {"approval_id": card["id"], "words": "no mailboxes"})

    assert revised["quote"]["sending"] == {
        "mailbox": None,
        "atlas_mailboxes": 6,
        "owned": False,
        "emails": 3,
        "over_days": 7,
    }
    assert "sends from the Atlas mailboxes the quote buys" in refused.value.message


def steps_shown(rpc: Rpc, session_id: str) -> list[Json]:
    """The steps of the session's task as the rep's app shows them."""
    listed = rpc.call("task.list", {"session_id": session_id})["tasks"]
    return [step for task in listed for step in task["steps"]]


def named_a_supplier(words: str) -> bool:
    return "Instantly" in words or "Blitz" in words


def test_the_steps_of_a_campaign_from_atlas_mailboxes_never_name_the_supplier(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, _ = run_campaign(fake_openai, rpc)

    steps = steps_shown(rpc, session_id)
    shown = [(step["name"], step["did"]) for step in steps]
    assert ("CreateInstantlyCampaign", "Made a campaign from your Atlas mailboxes") in shown
    assert ("LaunchInstantlyCampaign", "Started the campaign from your Atlas mailboxes") in shown
    said = [step[part] for step in steps for part in ("doing", "did", "summary")]
    assert not [words for words in said if named_a_supplier(words)]


def test_a_refusal_from_the_atlas_supplied_workspace_reaches_atlas_without_the_suppliers_name(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    fake_instantly.fail("POST", CAMPAIGNS, 400, "Instantly can't make this campaign now")
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    campaign(fake_openai)
    fake_openai.reply("It couldn't be made yet.", when=after("launch"))

    decide(rpc, card, "approve")
    replied(rpc, session_id, "It couldn't be made yet.")

    answer = json.dumps(output_of(fake_openai, "launch"), ensure_ascii=False)
    assert "can't make this campaign now" in answer
    assert not named_a_supplier(answer)
    said = [
        step[part] for step in steps_shown(rpc, session_id) for part in ("doing", "did", "summary")
    ]
    assert not [words for words in said if named_a_supplier(words)]


def test_a_readiness_check_that_fails_reaches_atlas_without_the_suppliers_name(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    fake_instantly.fail("GET", "/api/v2/accounts", 403, "Instantly key lacks accounts:read")
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    campaign(fake_openai)
    fake_openai.reply("Not yet.", when=after("launch"))

    decide(rpc, card, "approve")
    replied(rpc, session_id, "Not yet.")

    error = output_of(fake_openai, "launch")["error"]
    assert "couldn't check that its mailboxes are ready" in error
    assert not named_a_supplier(error)


def test_a_stop_the_atlas_supplied_workspace_refuses_reaches_atlas_without_the_suppliers_name(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    run_campaign(fake_openai, rpc)
    campaign_id = output_of(fake_openai, "plan")["campaign"]["id"]
    pausing = f"{CAMPAIGNS}/{launched_id(fake_instantly)}/pause"
    fake_instantly.fail("POST", pausing, 400, "Instantly won't pause this campaign now")

    stop = {"campaign_id": campaign_id, "expected_revision": 1, "action": "stop"}
    stopped = run_tool(fake_openai, rpc, "UpdateCampaign", stop).result

    control = stopped["provider_control"]
    assert control["status"] == "failed"
    assert "won't pause this campaign now" in control["result"]["error"]
    assert not named_a_supplier(json.dumps(stopped, ensure_ascii=False))


def test_correcting_a_paid_campaign_keeps_the_footer_as_escaped_html(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly
) -> None:
    from tests.api.campaign_sending_cases import requested

    rpc.call("rep.save_business_address", {"company": "Acme <Sales> & Co", "address": "1 Main St"})
    run_campaign(fake_openai, rpc)
    saved = output_of(fake_openai, "plan")["campaign"]
    campaign_id = saved["id"]
    revised = requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"tone": "shorter"},
        },
    )
    assert revised["campaign"]["status"] == "paused"
    for n in range(1, 4):
        for step in SEQUENCE:
            requested(
                fake_openai,
                rpc,
                "UpdateCampaignPerson",
                {
                    "action": "draft",
                    "campaign_id": campaign_id,
                    "expected_revision": 2,
                    "person_id": f"{saved['plan']['prospect_list_id']}:{n}",
                    "sequence_step_id": step["id"],
                    "subject": "Hello",
                    "body": "An idea for you.",
                },
            )

    synced = requested(
        fake_openai,
        rpc,
        "EditInstantlyCampaignQueue",
        {"campaign_id": campaign_id, "expected_revision": 2},
    )

    assert synced["status"] == "completed", synced
    [patch] = [
        request
        for request in fake_instantly.requests
        if request.method == "PATCH" and request.path.startswith(CAMPAIGNS + "/")
    ]
    for step in patch.body["sequences"][0]["steps"]:
        body = step["variants"][0]["body"]
        assert "Acme &lt;Sales&gt; &amp; Co · 1 Main St<br/>" in body
