"""Requested CRM changes execute once, keep provider read-back and keep the Rolodex page in step."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from atlas.store.rolodex_people import crm_links_of, deal_by_key
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import steps
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT, run_change, tool_output

type Json = dict[str, Any]

HUBSPOT_STAGES = [
    "Appointment scheduled",
    "Qualified to buy",
    "Presentation scheduled",
    "Decision maker bought-in",
    "Contract sent",
    "Closed won",
    "Closed lost",
]


@pytest.fixture
def app_options() -> dict[str, Any]:
    # What clients hear of the Rolodex comes from the engine's own writes, never a timed look.
    return {"rolodex_check_every": 3600.0}


@pytest.fixture(autouse=True)
def week(fake_hubspot: FakeHubSpot) -> None:
    """Maya's HubSpot, and the pages linking the Acme pilot, Priya and Dan to it."""
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    crm_cards.seed_pages(fake_hubspot)


def test_a_teammates_record_is_refused_before_any_card_naming_whose_it_is(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    _, events = run_change(fake_openai, rpc, {"record": crm_cards.DAN, "changes": {"title": "CEO"}})

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {
        "error": "Dan Okafor in HubSpot is Jordan Lee's record (contact 5513), not the user's:"
        " Atlas changes only the user's own records in the user's CRM. Ask Jordan Lee to change it."
    }
    assert fake_hubspot.writes == []


def test_a_stage_the_deals_pipeline_lacks_is_refused_before_any_card_listing_its_stages(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    _, events = run_change(fake_openai, rpc, {"record": PILOT, "changes": {"stage": "Signed"}})

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {
        "error": "HubSpot has no stage 'Signed' for Acme pilot. Its stages:"
        f" {', '.join(HUBSPOT_STAGES)}."
    }
    assert fake_hubspot.writes == []


def test_a_field_atlas_doesnt_change_is_refused_in_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    _, events = run_change(fake_openai, rpc, {"record": PILOT, "changes": {"name": "Acme deal"}})

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {
        "error": "Atlas changes only a deal's stage, amount, close date and next step in the"
        " user's CRM, or adds a note to it; not its name."
    }


def test_requested_stage_executes_once_and_rolodex_reads_it_back(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_hubspot: FakeHubSpot,
) -> None:
    _, events = run_change(
        fake_openai,
        rpc,
        {
            "record": PILOT,
            "changes": {"stage": "contract sent"},
        },
    )
    assert not any(e["type"] == "approval.request" for e in events)
    assert rpc.call("approval.list")["cards"] == []
    result = tool_output(fake_openai)
    assert result["message"] == "Completed: Change Acme pilot in HubSpot: stage to Contract sent."
    assert result["status"] == "sent"
    assert "receipt_id" in result and "approval_id" not in result
    assert result["result_id"] == "18273645"
    [write] = fake_hubspot.writes
    assert (write.method, write.url.path, write.body) == (
        "PATCH",
        "/crm/v3/objects/deals/18273645",
        {"properties": {"dealstage": "contractsent"}},
    )
    pilot = deal_by_key(PILOT)
    assert pilot is not None
    assert (pilot.stage, pilot.crm_stage, pilot.amount) == ("negotiating", "Contract sent", 20000)


def test_a_change_hubspot_refuses_fails_with_hubspots_words(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_hubspot: FakeHubSpot,
) -> None:
    fake_hubspot.refuse_changes("Maya can't edit this deal.")
    _, _events = run_change(
        fake_openai,
        rpc,
        {
            "record": PILOT,
            "changes": {"stage": "Contract sent"},
        },
    )
    result = tool_output(fake_openai)
    assert result["status"] == "failed"
    assert "Maya can't edit this deal." in result["error"]


def test_a_change_hubspot_doesnt_keep_is_reported_and_rolodex_keeps_actual_value(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_hubspot: FakeHubSpot,
) -> None:
    fake_hubspot.after_writes("deals", dealstage="decisionmakerboughtin")
    _, _events = run_change(
        fake_openai,
        rpc,
        {
            "record": PILOT,
            "changes": {"stage": "Contract sent"},
        },
    )
    result = tool_output(fake_openai)
    assert result["status"] == "failed"
    assert "Decision maker bought-in, not Contract sent" in result["error"]
    pilot = deal_by_key(PILOT)
    assert pilot is not None and pilot.crm_stage == "Decision maker bought-in"


def test_a_change_that_cant_be_read_back_is_not_repeated_or_called_done(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_hubspot: FakeHubSpot,
) -> None:
    fake_hubspot.fail_reads_after_writes()
    session, events = run_change(
        fake_openai,
        rpc,
        {
            "record": PILOT,
            "changes": {"stage": "Contract sent"},
        },
    )
    [failed] = steps(session)
    assert failed["ok"] is False
    assert "couldn't read the deal back" in failed["summary"]
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "reconciliation")
    assert task["steps"][0]["status"] == "uncertain"
    assert not rpc.call("task.continue", {"task_id": task["id"]})["accepted"]
    assert not any(event["type"] == "approval.request" for event in events)
    assert len(fake_hubspot.writes) == 1


def test_requested_note_and_title_are_written_once_and_remembered(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_hubspot: FakeHubSpot,
) -> None:
    _, _events = run_change(
        fake_openai,
        rpc,
        {
            "record": "priya@acme.com",
            "changes": {"title": "VP of Operations"},
            "note": "Prefers calls.",
        },
    )
    patch, made = fake_hubspot.writes
    assert patch.body == {"properties": {"jobtitle": "VP of Operations"}}
    assert made.body["properties"]["hs_note_body"] == "Prefers calls."
    (link,) = crm_links_of(crm_cards.PRIYA)
    assert (link.word, link.record_id, link.owner) == ("contact", "5512", "user")


@pytest.mark.parametrize("decision", ["approve", "dismiss"])
def test_a_crm_change_needing_approval_waits_for_the_exact_card_decision(
    rpc: Rpc,
    fake_hubspot: FakeHubSpot,
    decision: str,
    fake_openai: FakeOpenAI,
) -> None:
    _, events = run_change(
        fake_openai,
        rpc,
        {"record": PILOT, "changes": {"stage": "Contract sent"}},
        needs_approval=True,
    )
    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == crm_cards.card_of(events)["id"]
    assert card["kind"] == "crm.change"
    assert card["crm"]["changes"] == [
        {
            "field": "stage",
            "label": "Stage",
            "old": "Presentation scheduled",
            "new": "Contract sent",
        }
    ]
    assert fake_hubspot.writes == []
    params: Json = {"approval_id": card["id"], "decision": decision}
    if decision == "approve":
        params["edits"] = {"stage": "Closed won"}
    answered = rpc.call("approval.decide", params)["card"]
    if decision == "approve":
        assert answered["status"] == "sending"
        assert crm_cards.updates_until_settled(rpc)[-1]["status"] == "sent"
        assert fake_hubspot.writes[0].body == {"properties": {"dealstage": "closedwon"}}
        with pytest.raises(RpcError, match="already approved"):
            rpc.call("approval.decide", params)
        assert len(fake_hubspot.writes) == 1
    else:
        assert answered["status"] == "dismissed" and fake_hubspot.writes == []


def _waiting_card(rpc: Rpc, fake_openai: FakeOpenAI, asked: Json) -> Json:
    """A CRM edit under Needs approval, leaving its real card pending."""
    _, events = run_change(fake_openai, rpc, asked, needs_approval=True)
    return crm_cards.card_of(events)


def test_a_value_changed_in_the_crm_since_the_card_is_never_overwritten(
    rpc: Rpc, fake_hubspot: FakeHubSpot, fake_openai: FakeOpenAI
) -> None:
    card = _waiting_card(
        rpc,
        fake_openai,
        {"record": PILOT, "changes": {"stage": "Contract sent"}},
    )
    # A teammate moves the deal on in HubSpot while the card waits.
    fake_hubspot.crm.update("deals", "18273645", {"properties": {"dealstage": "closedwon"}})

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    done = crm_cards.updates_until_settled(rpc)[-1]

    assert done["status"] == "failed"
    assert "is now Closed won" in done["problem"] and "nothing changed" in done["problem"]
    assert fake_hubspot.writes == []


def test_a_change_made_without_its_note_is_done_saying_the_note_wasnt_added(
    rpc: Rpc, fake_hubspot: FakeHubSpot, fake_openai: FakeOpenAI
) -> None:
    card = _waiting_card(
        rpc,
        fake_openai,
        {
            "record": PILOT,
            "changes": {"stage": "Contract sent"},
            "note": "Priya signs Thursday.",
        },
    )
    fake_hubspot.refuse_notes("Notes are switched off.")

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    done = crm_cards.updates_until_settled(rpc)[-1]

    assert done["status"] == "sent"
    assert done["problem"].startswith("The note wasn't added:")
    pilot = deal_by_key(PILOT)
    assert pilot is not None and pilot.crm_stage == "Contract sent"


def test_a_close_date_lands_on_its_day_in_an_account_east_of_utc_plus_twelve(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    # Tonga is UTC+13: noon UTC on the 30th is 1 a.m. on the 1st there.
    fake_hubspot.account = replace(fake_hubspot.account, time_zone="Pacific/Tongatapu")

    run_change(fake_openai, rpc, {"record": PILOT, "changes": {"close_date": "2026-11-30"}})

    assert tool_output(fake_openai)["message"] == (
        "Completed: Change Acme pilot in HubSpot: close date to 2026-11-30."
    )
    [write] = fake_hubspot.writes
    sent = datetime.fromisoformat(write.body["properties"]["closedate"])
    assert sent.astimezone(ZoneInfo("Pacific/Tongatapu")).date().isoformat() == "2026-11-30"
    assert sent.astimezone(UTC).date().isoformat() == "2026-11-30"
