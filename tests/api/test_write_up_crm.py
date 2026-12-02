"""After a call, the write-up keeps the deal in the user's CRM current
(docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md): its run is told to update the deal
the meeting was about, its edit goes through the one action decision like any other CRM edit and
shows in What Atlas did, the user's switch turns it off, and a rewrite changes nothing more. Off
and on a rewrite, the run can't change the CRM even when the model tries: it has no EditCrmRecord,
and the CRM's own create action is refused. The run is told the open deals at the attendees'
companies, so with more than one it changes nothing unless the call names one, and the people
whose add already waits on the user's card, whom it can't propose again."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import approvals, sessions
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, read, write
from tests.api.conftest import FakeMeetingTranscriber
from tests.api.rpc import Rpc
from tests.api.test_meeting_promises import PARTS, TURNS, recorded_meeting, wait_write_up
from tests.api.test_write_up_actions import wait_for
from tests.api.tool_runs import run_tool
from tests.crm_week.base import MAYA
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot, Recorded
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import proposed, reviewed
from tests.fakes.side_calls import is_write_up_parts_call
from tests.tools.crm_cards import ACME, PILOT, seed_pages

# What the write-up's run is told, by the user's switch and the edition.
UPDATES = "update the deal this meeting was about"
SWITCHED_OFF = "The user switched off CRM updates after calls"
REWRITE = "change nothing more in their CRM"
# The write-up routine's mandate while the switch is on, as Auto Review reads it.
MANDATE = "update the deal it was about in their CRM"

THE_DEAL = {
    "record": PILOT,
    "changes": {"next_step": "Maya sends the multi-year price in writing by 2026-10-16"},
    "note": "2026-10-09: CS: Acme agreed a three-year term. NS: Maya sends the price.",
}
# Sam from the call, added with HubSpot's own create action, as the skill's step 3 says.
NEW_CONTACT = {
    "app": "hubspot",
    "action": (
        "crm_contacts__post-/crm/objects/2026-09/contacts_/crm/objects/2026-09-beta/{objectType}"
    ),
    "arguments": {"properties": {"email": "sam@acme.example", "firstname": "Sam"}},
}
# What a write-up that may not change the CRM is told when it tries to.
NO_CRM_CHANGE = "changes nothing in the user's CRM"
# What the run is told of the one open deal at Acme, of two, and of someone already waiting.
ONE_DEAL = "The open deal with a CRM link at Acme: Acme pilot"
TWO_DEALS = "2 open deals with a CRM link"
NAMES_IT = "Update one of them only when the call itself names it"
ASK_WHICH = "name each of these deals and ask the user which"
SAM = "sam@acme.com"
WAITING = "already waiting on the user's card"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def tries_the_deal_update(fake_openai: FakeOpenAI, written: str) -> None:
    """The write-up's model updating the deal and adding a contact anyway, then `written`."""
    fake_openai.reply(ToolCall("EditCrmRecord", THE_DEAL, call_id="edit-deal"))
    fake_openai.reply(ToolCall("RunAppAction", NEW_CONTACT, call_id="add-contact"))
    fake_openai.reply(written)
    fake_openai.reply(PARTS, when=is_write_up_parts_call)


def told_back(fake_openai: FakeOpenAI, call_id: str) -> str:
    """What the call `call_id` gave back, as the model read it."""
    return next(
        str(item["output"])
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )


def no_deal_update_landed(rpc: Rpc, writes: list[Recorded], fake_openai: FakeOpenAI) -> None:
    """Neither try reached HubSpot (`writes`, its changes since the run began) or brought a card:
    the run had no EditCrmRecord, and the create action was refused."""
    assert writes == []
    assert "Tool 'EditCrmRecord' does not exist" in told_back(fake_openai, "edit-deal")
    assert NO_CRM_CHANGE in told_back(fake_openai, "add-contact")
    assert rpc.call("approval.list")["cards"] == []


def write_up_request(fake_openai: FakeOpenAI) -> str:
    """What the meeting's write-up run was told before its conversation."""
    return next(
        told
        for told in (prompt_sent(r) for r in fake_openai.requests)
        if "Skill meeting-write-up" in told
    )


def recorded_with_crm(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    transcriber: FakeMeetingTranscriber,
    others: tuple[str, ...] = (),
) -> tuple[str, str]:
    """A recorded call with Priya from Acme (and `others`), and Maya's HubSpot with the Acme pilot
    linked on Acme's page: the meeting and recording ids."""
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    seed_pages(fake_hubspot)
    meeting_id, recording_id = recorded_meeting(rpc, browser, fake_google, transcriber, others)
    transcriber.turns = TURNS
    return meeting_id, recording_id


def a_second_open_deal() -> None:
    """The Acme expansion, open and linked to HubSpot, beside the pilot on Acme's page."""
    page = read(ACME)
    assert page is not None
    head, _, deals = page.text.partition("deals:\n")
    account = page.text.split("account: '", 1)[1].split("'", 1)[0]
    added = (
        "  - {name: Acme expansion, stage: meeting, amount: 45000, currency: USD,"
        f" people: [people/priya-shah], crm: {{account: '{account}', record: 'deal:18273999',"
        " owner: user}}\n"
    )
    text = head + "deals:\n" + added + deals
    write([Change(ACME, text, page.version)], by="atlas", why="reading")


def waiting_to_add(address: str) -> None:
    """An earlier write-up's card adding `address` to HubSpot, still waiting on the user."""
    with closing(connect()) as database:
        sessions.create_session(database, "earlier-write-up", source="event", model="", now=1.0)
        approvals.create_card(
            database,
            session_id="earlier-write-up",
            tool_call_id="add-earlier",
            connection_id=None,
            account="Atlas",
            kind="tool.action",
            payload={
                "tool": "RunAppAction",
                "arguments": {
                    **NEW_CONTACT,
                    "arguments": {"properties": {"email": address, "firstname": "Sam"}},
                },
                "evidence": None,
                "device_id": None,
                "context": [],
                "names": {},
            },
            summary=f"Add {address} to HubSpot",
            now=1.0,
        )


def test_a_write_up_updates_the_deal_in_the_crm_and_shows_it_in_what_atlas_did(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_with_crm(
        rpc, browser, fake_google, fake_hubspot, meeting_transcriber
    )
    fake_openai.reply(ToolCall("EditCrmRecord", THE_DEAL))
    fake_openai.reply("## Outcome\nAcme moves to a three-year term.\n**CRM**\n- Pilot updated.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)

    told = write_up_request(fake_openai)
    assert UPDATES in told
    assert ONE_DEAL in told
    assert NAMES_IT not in told
    deal_writes = [w for w in fake_hubspot.writes if "/deals/18273645" in w.url.path]
    assert deal_writes, fake_hubspot.writes
    assert any(w.url.path.endswith("/notes") for w in fake_hubspot.writes)
    # It went through the action decision with no card: a Result, not something to approve.
    assert rpc.call("approval.list")["cards"] == []
    [did] = [r for r in rpc.call("trail.list")["records"] if r["id"].startswith("card:")]
    assert did["text"] == "Updated Acme pilot in HubSpot"
    assert did["went_without_card"] is True
    # Auto Review read the update as the write-up routine's own job, not a step nobody asked for
    # (a live review held it as "the request was to prepare a brief, not to update the CRM").
    [review] = reviewed(fake_openai)
    assert MANDATE in proposed(review)["firing_routine"]["prompt"]


@pytest.mark.parametrize("named", ["address", "page"])
def test_the_deal_update_lands_when_the_model_names_the_crm_by_its_account(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
    named: str,
) -> None:
    # The live model names the CRM as it reads it: the account's address in the connections
    # list (a live run passed `crm: "maya@northwind.io"` and was refused), or the account the
    # page's CRM link names.
    meeting_id, recording_id = recorded_with_crm(
        rpc, browser, fake_google, fake_hubspot, meeting_transcriber
    )
    crm = MAYA if named == "address" else f"hubspot:{fake_hubspot.account.hub_id}"
    fake_openai.reply(ToolCall("EditCrmRecord", {**THE_DEAL, "crm": crm}, call_id="edit-deal"))
    fake_openai.reply("## Outcome\nAcme moves to a three-year term.\n**CRM**\n- Pilot updated.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)

    assert [w for w in fake_hubspot.writes if "/deals/18273645" in w.url.path], told_back(
        fake_openai, "edit-deal"
    )
    assert rpc.call("approval.list")["cards"] == []


def test_switched_off_the_write_up_is_told_to_change_nothing_in_the_crm(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    switched = run_tool(fake_openai, rpc, "UpdateBriefNotes", {"action": "set_crm", "on": False})
    assert switched.result["write_up_updates_crm"] is False
    meeting_id, recording_id = recorded_with_crm(
        rpc, browser, fake_google, fake_hubspot, meeting_transcriber
    )
    tries_the_deal_update(fake_openai, "## Outcome\nAcme moves to a three-year term.")
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)

    told = write_up_request(fake_openai)
    assert SWITCHED_OFF in told
    assert UPDATES not in told
    no_deal_update_landed(rpc, fake_hubspot.writes, fake_openai)
    [routine] = [r for r in rpc.call("routine.list")["routines"] if r["id"] == "brief:post"]
    assert MANDATE not in routine["instruction"]

    # Turned back on, the listing says so.
    again = run_tool(fake_openai, rpc, "UpdateBriefNotes", {"action": "set_crm", "on": True})
    assert again.result["write_up_updates_crm"] is True


def test_a_rewrite_changes_nothing_more_in_the_crm(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, recording_id = recorded_with_crm(
        rpc, browser, fake_google, fake_hubspot, meeting_transcriber
    )
    fake_openai.reply(ToolCall("EditCrmRecord", THE_DEAL))
    fake_openai.reply("## Outcome\nThe first write-up.\n**CRM**\n- Pilot updated.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)
    first = list(fake_hubspot.writes)
    assert first, "the first write-up updates the deal"

    tries_the_deal_update(fake_openai, "## Outcome\nThe write-up again.")
    started = rpc.call("write_up.rewrite", {"recording_id": recording_id})
    wait_for(rpc, meeting_id, lambda r: r["meeting"]["write_up_id"] == started["document_id"])

    told = [
        prompt_sent(r) for r in fake_openai.requests if "Skill meeting-write-up" in prompt_sent(r)
    ]
    assert UPDATES in told[0]
    assert REWRITE in told[-1]
    assert UPDATES not in told[-1]
    no_deal_update_landed(rpc, fake_hubspot.writes[len(first) :], fake_openai)


def test_with_two_open_deals_the_write_up_is_told_both_and_to_ask_unless_the_call_names_one(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    # Live, a check-in that named neither deal updated the pilot anyway, twice (verifier run
    # 2026-11-09-11-52-24-3472): the run must be told there are two, and what names one.
    meeting_id, recording_id = recorded_with_crm(
        rpc, browser, fake_google, fake_hubspot, meeting_transcriber
    )
    a_second_open_deal()
    fake_openai.reply("## Outcome\nLegal is still reviewing.\n**CRM**\n- Which deal?")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)

    told = write_up_request(fake_openai)
    assert TWO_DEALS in told
    assert "Acme expansion" in told and "Acme pilot" in told
    assert NAMES_IT in told
    assert ASK_WHICH in told
    assert ONE_DEAL not in told


def test_someone_whose_add_waits_on_a_card_is_not_proposed_again(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    # Live, each call with Sam proposed adding him again while the first card waited, and a
    # write-up said he was already on the deal (verifier run 2026-11-09-11-52-24-3472).
    meeting_id, recording_id = recorded_with_crm(
        rpc, browser, fake_google, fake_hubspot, meeting_transcriber, others=(SAM,)
    )
    waiting_to_add(SAM)
    again = {**NEW_CONTACT, "arguments": {"properties": {"email": SAM, "firstname": "Sam"}}}
    fake_openai.reply(ToolCall("RunAppAction", again, call_id="add-again"))
    fake_openai.reply("## Outcome\nAcme moves to a three-year term.\n**CRM**\n- Sam waits.")
    fake_openai.reply(PARTS, when=is_write_up_parts_call)
    client.put(f"/recordings/{recording_id}/audio", content=b"audio")
    wait_write_up(rpc, meeting_id)

    told = write_up_request(fake_openai)
    assert f"Adding {SAM} to the CRM is {WAITING}" in told, told
    assert WAITING in told_back(fake_openai, "add-again")
    assert SAM in told_back(fake_openai, "add-again")
    assert fake_hubspot.writes == []
    [card] = rpc.call("approval.list")["cards"]
    assert card["summary"] == f"Add {SAM} to HubSpot"
