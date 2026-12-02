"""A person who asks to stop is never emailed again by any campaign of the rep's that Atlas runs, at
the engine's socket with the fake Gmail, the fake Instantly and the fake Blitz: a "stop" reply to
one campaign takes them out at once of another still sending from Atlas mailboxes, in the rep's
Atlas-supplied workspace, which carries on sending to everyone else and isn't paused by its next
check; one from the rep's own mailbox skips them at its next send."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.blitz import KEY_NAME
from atlas.store.rolodex_people import left_out_of
from tests.api import test_ws_atlas_mailbox_campaigns as atlas_mailboxes
from tests.api import test_ws_atlas_run_campaigns as own_email
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.sales_quotes import Json, output_of, price_list, save_address
from tests.api.test_ws_atlas_mailbox_campaigns import ATLAS, BOUGHT, FOR_SALE, PEOPLE, launched_id
from tests.api.test_ws_atlas_mailboxes import ATLAS_KEY, give_workspace
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY, FakeBlitz
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

ACCOUNT = own_email.ACCOUNT
EVERYONE = [f"rep{n}@fintech{n}.com" for n in (1, 2, 3)]


@pytest.fixture(autouse=True)
def switched_on(
    monkeypatch: pytest.MonkeyPatch,
    fake_blitz: FakeBlitz,
    fake_instantly: FakeInstantly,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
) -> str:
    """Atlas's lookups and mailboxes are on (a cent a find), the Profile has its Atlas-supplied
    workspace with pre-warmed domains for sale, Blitz knows each person's email, the rep's
    business address is saved and their Gmail connected (its connection id), and code launches
    what a paid quote covers."""
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list("0.01", mailboxes=True)
    save_address(rpc)
    give_workspace(fake_instantly)
    for domain, prefixes in FOR_SALE.items():
        fake_instantly.orders.pre_warmed(domain, prefixes)
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(str(person["linkedin"]), f"rep{n}@fintech{n}.com")
    return connect_google(rpc, browser, fake_google, ACCOUNT)


def stop_reply(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    campaign_id: str,
    email: str = "rep1@fintech1.com",
) -> Json:
    """rep1 answers the Gmail campaign's email "stop", Atlas's check brings the reply in and the
    model triages it as an opt-out; what the triage gave back."""
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    sent = next(e for e in checked.result["events"] if e["email"] == email)
    fake_google.mailbox(ACCOUNT).add(
        Mail(
            thread_id=sent["thread_id"],
            sender=f"Rep Number1 <{email}>",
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
    return run_tool(fake_openai, rpc, "UpdateCampaignReply", opted_out).result


def test_a_stop_reply_takes_the_person_out_of_a_campaign_still_sending_from_atlas_mailboxes(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_instantly: FakeInstantly,
    switched_on: str,
) -> None:
    atlas_mailboxes.run_campaign(fake_openai, rpc)
    sending = output_of(fake_openai, "plan")["campaign"]["id"]
    external_id = launched_id(fake_instantly)
    own_email.run_campaign(fake_openai, rpc, switched_on)
    gmail = output_of(fake_openai, "plan")["campaign"]["id"]
    fake_instantly.requests.clear()

    triaged = stop_reply(fake_openai, rpc, fake_google, gmail)

    assert triaged["saved"] is True
    assert fake_instantly.leads_in(external_id) == EVERYONE[1:]
    [removed] = [r for r in fake_instantly.requests if r.method == "DELETE"]
    assert removed.key == ATLAS_KEY and removed.path.startswith("/api/v2/leads/")
    assert "Heads of sales" in triaged["message"]

    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": sending}).result
    assert checked["campaign"]["status"] == "running"
    assert fake_instantly.campaign(external_id)["status"] == 1
    assert ("optout", "rep1@fintech1.com") in {(e["kind"], e["email"]) for e in checked["events"]}


def follow_up(fake_openai: FakeOpenAI, rpc: Rpc, campaign_id: str, person: str) -> Json:
    """The Gmail campaign's second email to `person` (a row of its list), written then sent; what
    the send gave back."""
    step = {"campaign_id": campaign_id, "person_id": person, "expected_revision": 1}
    written = {**step, "action": "draft", "sequence_step_id": "follow"}
    written |= {"subject": "Hello again", "body": "Following up, an idea."}
    run_tool(fake_openai, rpc, "UpdateCampaignPerson", written)
    return run_tool(
        fake_openai, rpc, "SendCampaignMessage", {**step, "sequence_step_id": "follow"}
    ).result


def test_a_stop_reply_to_atlas_mailboxes_means_the_reps_own_mailbox_never_emails_them_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_instantly: FakeInstantly,
    clock: MovableClock,
    switched_on: str,
) -> None:
    atlas_mailboxes.run_campaign(fake_openai, rpc)
    sending = output_of(fake_openai, "plan")["campaign"]["id"]
    external_id = launched_id(fake_instantly)
    own_email.run_campaign(fake_openai, rpc, switched_on)
    gmail, listed = output_of(fake_openai, "plan")["campaign"]["id"], output_of(fake_openai, "find")
    fake_instantly.add_sent(
        ATLAS, external_id, lead="rep1@fintech1.com", at="2026-10-09T16:00:00.000Z", frm=BOUGHT[0]
    )
    fake_instantly.add_reply(
        ATLAS, external_id, lead="rep1@fintech1.com", text="stop", to=BOUGHT[0]
    )
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": sending}).result
    reply = next(event for event in checked["events"] if event["kind"] == "reply")
    triage = {"action": "triage", "campaign_id": sending, "event_id": reply["id"]}
    opted_out = {**triage, "category": "opt_out", "quote": "stop", "reason": "Asked to stop"}
    assert run_tool(fake_openai, rpc, "UpdateCampaignReply", opted_out).result["saved"] is True

    run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": gmail})
    clock.now += timedelta(days=4, seconds=1)
    refused = follow_up(fake_openai, rpc, gmail, f"{listed['list_id']}:1")
    went = follow_up(fake_openai, rpc, gmail, f"{listed['list_id']}:2")

    assert "excluded" in refused["error"]
    assert went.get("status") == "completed", went
    assert [each.message["To"] for each in fake_google.sent(ACCOUNT)][3:] == ["rep2@fintech2.com"]


def test_a_stop_reply_removes_the_person_from_a_stacked_owned_queue(
    owned_campaign: tuple[str, str],
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_blitz: FakeBlitz,
    fake_instantly: FakeInstantly,
    switched_on: str,
) -> None:
    _, external = owned_campaign
    fake_blitz.email(str(PEOPLE[0]["linkedin"]), "priya@acme.com")
    own_email.run_campaign(fake_openai, rpc, switched_on)
    gmail = output_of(fake_openai, "plan")["campaign"]["id"]

    stop_reply(fake_openai, rpc, fake_google, gmail, "priya@acme.com")

    assert fake_instantly.leads_in(external) == []


def test_provider_opt_out_immediately_removes_the_person_from_other_owned_queues(
    owned_campaign: tuple[str, str],
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_blitz: FakeBlitz,
    fake_instantly: FakeInstantly,
) -> None:
    _, external = owned_campaign
    fake_blitz.email(str(PEOPLE[0]["linkedin"]), "priya@acme.com")
    atlas_mailboxes.run_campaign(fake_openai, rpc)
    source = output_of(fake_openai, "plan")["campaign"]["id"]
    atlas_external = next(
        request.path.split("/")[-2]
        for request in fake_instantly.requests
        if request.path.endswith("/activate") and request.key == ATLAS_KEY
    )
    fake_instantly.set_lead(atlas_external, "priya@acme.com", status=-2)

    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": source})

    assert "error" not in checked.result, checked.result
    assert fake_instantly.leads_in(external) == []
    held = left_out_of(["priya@acme.com"])["priya@acme.com"]
    assert (held.by, held.why) == ("them", "Instantly reports they opted out")


def test_failed_opt_out_removal_pauses_and_retries_without_another_rep_message(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_instantly: FakeInstantly,
    switched_on: str,
) -> None:
    import time

    atlas_mailboxes.run_campaign(fake_openai, rpc)
    external = launched_id(fake_instantly)
    fake_instantly.fail("POST", "/api/v2/leads/list", 400, "Temporary refusal")
    own_email.run_campaign(fake_openai, rpc, switched_on)
    gmail = output_of(fake_openai, "plan")["campaign"]["id"]

    stop_reply(fake_openai, rpc, fake_google, gmail)

    assert fake_instantly.campaign(external)["status"] == 2
    fake_instantly.recover("POST", "/api/v2/leads/list")
    until = time.monotonic() + HANG_GUARD
    while "rep1@fintech1.com" in fake_instantly.leads_in(external) and time.monotonic() < until:
        time.sleep(0.05)
    assert fake_instantly.leads_in(external) == EVERYONE[1:]


def test_a_partial_lead_listing_retains_opt_out_retry_evidence_and_pauses(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_instantly: FakeInstantly,
    switched_on: str,
) -> None:
    from contextlib import closing

    from atlas.store import campaign_providers
    from atlas.store.db import connect

    atlas_mailboxes.run_campaign(fake_openai, rpc)
    target = output_of(fake_openai, "plan")["campaign"]["id"]
    external = launched_id(fake_instantly)
    fake_instantly.answer(
        "POST",
        "/api/v2/leads/list",
        {
            "items": [{"id": "unrelated", "email": "other@example.com"}],
            "next_starting_after": "repeated",
        },
    )
    own_email.run_campaign(fake_openai, rpc, switched_on)
    gmail = output_of(fake_openai, "plan")["campaign"]["id"]

    stop_reply(fake_openai, rpc, fake_google, gmail)

    assert fake_instantly.campaign(external)["status"] == 2
    with closing(connect()) as database:
        retained = campaign_providers.find(database, target)
        assert retained is not None
        assert any(lead["email"] == EVERYONE[0] for lead in retained["leads"].values())
