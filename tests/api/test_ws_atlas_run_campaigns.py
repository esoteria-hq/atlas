"""An Atlas-run campaign from the rep's own email: one Quote card covers the whole chain (people,
their work emails, research and writing free) and names the sender, the rep's connected mailbox,
and the sequence, with the footer every email ends with. After Pay and start Atlas finds the
people, writes each one's sequence and launches it from that mailbox with no other card; code adds
the footer to every email, a Stacked campaign's emails stay as written, a "stop" reply leaves the
person out of every later campaign, and the quote settles as the campaign launches."""

import json
import time
from collections.abc import Callable
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.harness.draft_revising import INSTRUCTIONS as REVISING
from atlas.integrations.blitz import KEY_NAME
from atlas.store import campaigns, stackless_campaigns
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.sales_quotes import (
    FOOTER,
    Json,
    output_of,
    price_list,
    propose,
    receipt_update,
    replied,
    save_address,
)
from tests.api.slack_cards import decide
from tests.api.tool_runs import run_tool
from tests.fakes.fake_blitz import KEY, FakeBlitz
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import revised_draft
from tests.waits import HANG_GUARD

ACCOUNT = "rep@acme.com"
ASK = "Find the work emails of these 3 heads of sales and email them from my Gmail"
PEOPLE = [
    {
        "name": f"Rep Number{n}",
        "title": "Head of Sales",
        "company": f"Fintech {n}",
        "linkedin": f"https://www.linkedin.com/in/rep-number{n}",
    }
    for n in range(1, 4)
]
SENDING: Json = {"mailbox": ACCOUNT, "emails": 2, "over_days": 4}
QUOTE: Json = {
    "who": "The 3 heads of sales you listed",
    "lines": [
        {"step": "work_emails", "most": 3},
        {"step": "research_and_writing", "most": 3},
    ],
    "sending": SENDING,
}


@pytest.fixture(autouse=True)
def mailbox(
    monkeypatch: pytest.MonkeyPatch,
    fake_blitz: FakeBlitz,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
) -> str:
    """The server holds Esoteria's Blitz key and its price list (a cent a find), Blitz knows each
    person's email, the rep's Gmail is connected (its connection id) and their business address
    saved; code launches what a paid quote covers."""
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list("0.01")
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(str(person["linkedin"]), f"rep{n}@fintech{n}.com")
    connection = connect_google(rpc, browser, fake_google, ACCOUNT)
    save_address(rpc)
    return connection


def after(call_id: str, then: Callable[[Json], None] = lambda _: None) -> Callable[[Json], bool]:
    """Routes a scripted reply to the run's request right after the call `call_id`, once `then`
    has read what the call gave back (as the model reads a list's or campaign's id from it)."""

    def answered(body: Json) -> bool:
        items = conversation(body) if body.get("tools") else []
        last = items[-1] if items else {}
        if last.get("call_id") != call_id or last.get("type") != "function_call_output":
            return False
        then(json.loads(last["output"]))
        return True

    return answered


SEQUENCE: list[Json] = [
    {"id": "intro", "subject": "Hello", "body": "Introduce us"},
    {"id": "follow", "subject": "Hello again", "body": "Follow up", "delay_days": 4},
]


def campaign(
    fake_openai: FakeOpenAI,
    connection: str,
    account: str = ACCOUNT,
    sequence: list[Json] = SEQUENCE,
) -> None:
    """Script the paid task: find the people's emails, plan the campaign from the rep's mailbox
    `account` (its `connection`) with `sequence`, then write each person's first email and send
    it, each call taking the ids the model read from the one before; the reply after the last
    send is the caller's."""
    plan: Json = {
        "name": "Heads of sales",
        "mode": "send",
        "audience": "The 3 heads of sales the rep listed",
        "desired_count": 3,
        "requirements": ["email", "draft", "sending"],
        "sender_connection_id": connection,
        "sender_accounts": [account],
        "schedule": "now",
        "sequence": sequence,
    }
    made: Json = {}
    fake_openai.reply(ToolCall("FindProspectEmails", {"name": "Heads", "people": PEOPLE}, "find"))
    fake_openai.reply(
        ToolCall("UpdateCampaign", {"action": "create", "plan": plan}, "plan"),
        when=after("find", lambda found: plan.update(prospect_list_id=found["list_id"])),
    )
    previous = "plan"
    for n in range(1, 4):
        send: Json = {"expected_revision": 1, "sequence_step_id": "intro"}
        draft: Json = {"action": "draft", "subject": "Hello", "body": f"Hi Rep Number{n}, an idea."}

        def fill(read: Json, send: Json = send, draft: Json = draft, n: int = n) -> None:
            made.update(read.get("campaign") or {})
            person = {"campaign_id": made["id"], "person_id": f"{plan['prospect_list_id']}:{n}"}
            send.update(person)
            draft.update(person, expected_revision=1, sequence_step_id="intro")

        fake_openai.reply(
            ToolCall("UpdateCampaignPerson", draft, f"draft-{n}"), when=after(previous, fill)
        )
        fake_openai.reply(
            ToolCall("SendCampaignMessage", send, f"send-{n}"), when=after(f"draft-{n}")
        )
        previous = f"send-{n}"


def run_campaign(fake_openai: FakeOpenAI, rpc: Rpc, connection: str) -> tuple[str, Json]:
    """The rep asks, Atlas quotes the campaign and the rep presses Pay and start: the task carries
    on finding, planning, writing and sending, then replies. The session and the Quote card once
    it has."""
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    campaign(fake_openai, connection)
    fake_openai.reply("Launched.", when=after("send-3"))
    decide(rpc, card, "approve")
    replied(rpc, session_id, "Launched.")
    return session_id, card


def running(rpc: Rpc, session_id: str) -> bool:
    """Whether the session's task is still running."""
    listed = rpc.call("task.list")["tasks"]
    return any(t["session_id"] == session_id and t["status"] == "running" for t in listed)


def propose_events(fake_openai: FakeOpenAI, rpc: Rpc, quote: Json) -> tuple[str, list[Json]]:
    """A chat run in which the model asks for `quote`: the session and its events."""
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("ProposeSalesQuote", quote, call_id="call-quote"))
    fake_openai.reply("Here's what it costs.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, ASK)


def send_args(fake_openai: FakeOpenAI, n: int) -> Json:
    """The arguments the model sent person `n`'s first email with."""
    return next(
        json.loads(item["arguments"])
        for request in fake_openai.requests
        for item in request.get("input", [])
        if item.get("type") == "function_call" and item.get("call_id") == f"send-{n}"
    )


def test_after_pay_atlas_launches_from_the_reps_gmail_with_no_other_card_and_the_footer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, mailbox: str
) -> None:
    run_campaign(fake_openai, rpc, mailbox)

    sent = fake_google.sent(ACCOUNT)
    assert [each.message["To"] for each in sent] == [
        "rep1@fintech1.com",
        "rep2@fintech2.com",
        "rep3@fintech3.com",
    ]
    assert sent[0].body() == f"Hi Rep Number1, an idea.\n\n{FOOTER}\n"
    html = sent[0].message.get_body(preferencelist=("html",))
    assert html is not None and "Acme Inc · 1 Main St, Springfield, IL 62701" in html.get_content()
    assert output_of(fake_openai, "send-1")["status"] == "completed"
    assert rpc.call("approval.list")["cards"] == []


def next_card(rpc: Rpc, after_id: str) -> Json | None:
    """The card waiting for the rep besides the one `after_id`, once there is one."""
    cards = rpc.call("approval.list")["cards"]
    return next((c for c in cards if c["id"] != after_id and c["status"] == "pending"), None)


def until[T](found: Callable[[], T | None]) -> T:
    """What `found` gives once it gives something, as the engine works on its own."""
    deadline = time.monotonic() + HANG_GUARD
    while (value := found()) is None:
        assert time.monotonic() < deadline, "it never came about"
        time.sleep(0.05)
    return value


def a_second_campaign(fake_openai: FakeOpenAI, connection: str) -> None:
    """Script the same task, once the paid campaign's last email went: it plans a second campaign
    to the first person on the same list from the same mailbox, writes their email and sends it."""
    plan: Json = {
        "name": "Heads of sales, again",
        "mode": "send",
        "audience": "The first head of sales again",
        "desired_count": 1,
        "requirements": ["email", "draft", "sending"],
        "sender_connection_id": connection,
        "sender_accounts": [ACCOUNT],
        "schedule": "now",
        "sequence": SEQUENCE[:1],
    }
    send: Json = {"expected_revision": 1, "sequence_step_id": "intro"}
    draft: Json = {**send, "action": "draft", "subject": "Hello", "body": "Hi again, an idea."}

    def listed(body: Json) -> bool:
        found = next(
            json.loads(item["output"])
            for item in conversation(body)
            if item.get("call_id") == "find" and item["type"] == "function_call_output"
        )
        plan["prospect_list_id"] = found["list_id"]
        return True

    def planned(read: Json) -> None:
        person = {
            "campaign_id": read["campaign"]["id"],
            "person_id": f"{plan['prospect_list_id']}:1",
        }
        send.update(person)
        draft.update(person)

    then = after("send-3")
    second = ToolCall("UpdateCampaign", {"action": "create", "plan": plan}, "plan-again")
    fake_openai.reply(second, when=lambda body: then(body) and listed(body))
    fake_openai.reply(
        ToolCall("UpdateCampaignPerson", draft, "draft-again"), when=after("plan-again", planned)
    )
    fake_openai.reply(
        ToolCall("SendCampaignMessage", send, "send-again"), when=after("draft-again")
    )


def test_a_paid_quote_funds_only_the_campaign_it_was_paid_for(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, mailbox: str
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    campaign(fake_openai, mailbox)
    a_second_campaign(fake_openai, mailbox)

    decide(rpc, card, "approve")
    rpc.events_until_complete(session_id=session_id)
    [waiting] = rpc.call("approval.list")["cards"]

    assert [each.message["To"] for each in fake_google.sent(ACCOUNT)] == [
        "rep1@fintech1.com",
        "rep2@fintech2.com",
        "rep3@fintech3.com",
    ]
    assert (waiting["kind"], waiting["status"], waiting["email"]["to"]) == (
        "email.send",
        "pending",
        ["rep1@fintech1.com"],
    )
    assert waiting["email"]["footer"] == ""


def test_an_outlook_campaign_email_ends_with_the_footer_too(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    outlook = "dana@acme.onmicrosoft.com"
    connection = connect_microsoft(rpc, browser, fake_microsoft, outlook)
    quote = {**QUOTE, "sending": {**SENDING, "mailbox": outlook}}
    session_id, card = propose(fake_openai, rpc, quote, ASK)
    campaign(fake_openai, connection, outlook)
    fake_openai.reply("Launched.", when=after("send-3"))

    decide(rpc, card, "approve")
    replied(rpc, session_id, "Launched.")

    sent = fake_microsoft.mailbox(outlook).sent
    assert len(sent) == 3
    content = sent[0].body["body"]["content"]
    assert "Hi Rep Number1, an idea." in content
    assert "Acme Inc · 1 Main St, Springfield, IL 62701" in content
    assert "Not interested? Reply &quot;stop&quot; and I won&#x27;t email again." in content


def test_a_campaign_quote_goes_out_over_as_many_days_as_the_rep_says(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    slow = {**QUOTE, "sending": {**SENDING, "over_days": 400}}

    _, card = propose(fake_openai, rpc, slow, ASK)

    assert card["quote"]["sending"]["over_days"] == 400


def test_job_and_enrichment_lines_never_enlarge_the_funded_recipient_count(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    mailbox: str,
) -> None:
    quote = {
        **QUOTE,
        "lines": [
            *QUOTE["lines"],
            {"step": "jobs", "most": 1000},
            {"step": "enrichment", "most": 1000},
        ],
    }
    session_id, card = propose(fake_openai, rpc, quote, ASK)
    fake_openai.reply(
        ToolCall(
            "UpdateCampaign",
            {
                "action": "create",
                "plan": {
                    "name": "Heads of sales",
                    "mode": "send",
                    "audience": "Three people",
                    "desired_count": 3,
                    "requirements": ["draft", "sending"],
                    "sender_connection_id": mailbox,
                    "sender_accounts": [ACCOUNT],
                    "schedule": "now",
                    "sequence": SEQUENCE,
                },
            },
            call_id="plan",
        )
    )
    fake_openai.reply("Planned.")
    decide(rpc, card, "approve")
    rpc.events_until_complete(session_id=session_id)
    result = output_of(fake_openai, "plan")
    assert "campaign" in result, result
    with closing(connect()) as database:
        campaign = campaigns.find(database, result["campaign"]["id"])
        assert campaign is not None
        funding = stackless_campaigns.funding(database, campaign)
        assert funding is not None
        assert funding.people == 3


def test_the_quote_names_the_sender_and_the_sequence_and_previews_the_footer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = {**QUOTE, "footer": "Reply if you like"}

    _, card = propose(fake_openai, rpc, written, ASK)

    quote = card["quote"]
    assert quote["sending"] == {
        "mailbox": ACCOUNT,
        "atlas_mailboxes": None,
        "owned": False,
        "emails": 2,
        "over_days": 4,
    }
    assert quote["footer"] == FOOTER
    assert [line["what"] for line in quote["lines"]] == ["Find work emails", "Research and writing"]
    told = output_of(fake_openai, "call-quote")
    said = f"{told['quoted']} {told['message']}"
    assert "sending 2 emails to each person over 4 days from rep@acme.com" in said


def test_change_in_words_changes_the_sequence_but_never_the_sender(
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
        **{"emails": 3, "over_days": 7},
    }
    fake_openai.reply(revised_draft(plan), when=lambda body: prompt_sent(body) == REVISING)

    words = {"approval_id": card["id"], "words": "make it 3 emails over a week"}
    revised = rpc.call("approval.revise", words)["card"]

    asked = json.loads(conversation(fake_openai.side_requests[-1])[-1]["content"])
    assert asked["draft"] == {**plan, "emails": 2, "over_days": 4}
    assert revised["quote"]["sending"] == {
        "mailbox": ACCOUNT,
        "atlas_mailboxes": None,
        "owned": False,
        "emails": 3,
        "over_days": 7,
    }
    assert revised["quote"]["footer"] == FOOTER


def test_a_quote_sends_only_from_a_mailbox_the_rep_connected(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    other = {**QUOTE, "sending": {**SENDING, "mailbox": "someone@else.com"}}

    _, events = propose_events(fake_openai, rpc, other)

    assert "rep@acme.com" in output_of(fake_openai, "call-quote")["error"]
    assert not [e for e in events if e["type"] == "approval.request"]


def test_a_campaign_beyond_its_quote_waits_on_a_card_that_shows_its_footer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, mailbox: str
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    third = {"id": "last", "subject": "Last one", "body": "Closing the loop", "delay_days": 2}
    campaign(fake_openai, mailbox, sequence=[*SEQUENCE, third])

    decide(rpc, card, "approve")
    rpc.events_until_complete(session_id=session_id)

    [waiting] = rpc.call("approval.list")["cards"]
    assert (waiting["kind"], waiting["email"]["to"]) == ("email.send", ["rep1@fintech1.com"])
    assert waiting["email"]["footer"] == FOOTER
    assert fake_google.sent(ACCOUNT) == []


def test_the_quote_settles_as_the_campaign_launches_and_a_later_lookup_needs_a_new_quote(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, mailbox: str
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    campaign(fake_openai, mailbox)
    one_more = {**PEOPLE[0], "linkedin": "https://www.linkedin.com/in/one-more"}
    more = ToolCall("FindProspectEmails", {"name": "More", "people": [one_more]}, "more")
    fake_openai.reply(more, when=after("send-3"))
    hold = Hold()
    fake_openai.reply(hold, "Launched.", when=after("more"))
    decide(rpc, card, "approve")

    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]
    hold.wait_reached()
    assert running(rpc, session_id)
    hold.release()
    replied(rpc, session_id, "Launched.")

    assert [(line["what"], line["found"], line["quoted"]) for line in receipt["lines"]] == [
        ("Find work emails", 3, 3)
    ]
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (30_000, 0)
    assert receipt["stopped"] is False
    assert "No accepted Sales quote" in output_of(fake_openai, "more")["error"]
    assert fake_blitz.looked_up == [person["linkedin"] for person in PEOPLE]


def test_a_stop_reply_leaves_the_person_out_of_every_later_campaign(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, fake_blitz: FakeBlitz, mailbox: str
) -> None:
    run_campaign(fake_openai, rpc, mailbox)
    campaign_id = output_of(fake_openai, "plan")["campaign"]["id"]
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    sent = next(e for e in checked.result["events"] if e["email"] == "rep1@fintech1.com")
    fake_google.mailbox(ACCOUNT).add(
        Mail(
            thread_id=sent["thread_id"],
            sender="Rep Number1 <rep1@fintech1.com>",
            to=f"Rep <{ACCOUNT}>",
            subject="Re: Hello",
            text="stop",
            received=2_000_000_000_000,
        )
    )
    replies = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    reply = next(e for e in replies.result["events"] if e["kind"] == "reply")
    triage = {"action": "triage", "campaign_id": campaign_id, "event_id": reply["id"]}
    opted_out = {**triage, "category": "opt_out", "quote": "stop", "reason": "Asked to stop"}
    assert run_tool(fake_openai, rpc, "UpdateCampaignReply", opted_out).result["saved"] is True

    session_id, card = propose(fake_openai, rpc, QUOTE, "Email these 3 again next quarter")
    fake_openai.reply(ToolCall("FindProspectEmails", {"name": "Again", "people": PEOPLE}, "again"))
    fake_openai.reply("Found them.")
    decide(rpc, card, "approve")
    replied(rpc, session_id, "Found them.")

    again = output_of(fake_openai, "again")
    assert (again["left_out"], again["looked_up"]) == (1, 2)
    assert [row["email"] for row in again["rows"]] == ["rep2@fintech2.com", "rep3@fintech3.com"]
    assert fake_blitz.looked_up.count(PEOPLE[0]["linkedin"]) == 1


def test_a_campaign_atlas_runs_needs_no_address_checking_unless_the_rep_asks(
    fake_openai: FakeOpenAI, rpc: Rpc, mailbox: str
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    plan = {
        "name": "Heads of sales",
        "mode": "send",
        "audience": "The 3 heads of sales the rep listed",
        "desired_count": 3,
        "sender_connection_id": mailbox,
        "sender_accounts": [ACCOUNT],
    }
    fake_openai.reply(ToolCall("UpdateCampaign", {"action": "create", "plan": plan}, "plan"))
    fake_openai.reply("Planned.")
    decide(rpc, card, "approve")
    replied(rpc, session_id, "Planned.")

    assert "verification" not in output_of(fake_openai, "plan")["campaign"]["plan"]["requirements"]


def test_without_the_business_address_a_campaign_email_never_goes_without_its_footer(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, mailbox: str
) -> None:
    session_id, card = propose(fake_openai, rpc, QUOTE, ASK)
    price_list("0.01")  # config.yaml loses the address after the quote, the price list kept
    campaign(fake_openai, mailbox)
    fake_openai.reply("Stopped.", when=after("send-3"))

    decide(rpc, card, "approve")
    replied(rpc, session_id, "Stopped.")

    for n in range(1, 4):
        assert "business address" in output_of(fake_openai, f"send-{n}")["error"]
    assert fake_google.sent(ACCOUNT) == []
    assert rpc.call("approval.list")["cards"] == []

    save_address(rpc)
    again = run_tool(fake_openai, rpc, "SendCampaignMessage", send_args(fake_openai, 1))
    assert again.result["status"] == "completed", again.result
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.body().endswith(FOOTER + "\n")
