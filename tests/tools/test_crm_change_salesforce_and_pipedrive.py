"""Requested Salesforce and Pipedrive changes retain each CRM's validation and read-back, over the
Rolodex pages linking their records."""

from typing import Any

import pytest

from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_people import crm_links_of, deal_by_key
from tests.api.rpc import Rpc
from tests.crm_week import pipedrive as example_week_pipedrive
from tests.crm_week import salesforce as example_week_salesforce
from tests.crm_week.salesforce import DAN_ID, PILOT_ID, PRIYA_ID
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_pipedrive import FakePipedrive
from tests.fakes.fake_salesforce import FakeSalesforce
from tests.tools.crm_cards import PILOT, PRIYA, person, run_change, tool_output, write_pages


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0}


@pytest.fixture
def salesforce_week(fake_salesforce: FakeSalesforce) -> None:
    fake_salesforce.org.add(*example_week_salesforce.MAYAS_RECORDS)
    write_pages(
        example_week_salesforce.connect_salesforce(fake_salesforce),
        priya=f"contact:{PRIYA_ID}",
        dan=f"contact:{DAN_ID}",
        pilot=f"opportunity:{PILOT_ID}",
        crm_stage="Qualification",
    )


@pytest.fixture
def pipedrive_week(fake_pipedrive: FakePipedrive) -> str:
    fake_pipedrive.crm.add(*example_week_pipedrive.MAYAS_RECORDS)
    connection_id = example_week_pipedrive.connect_pipedrive(fake_pipedrive)
    write_pages(
        connection_id, priya="person:5101", dan="person:5102", pilot="deal:2201", crm_stage="3"
    )
    return connection_id


@pytest.mark.usefixtures("salesforce_week")
def test_salesforce_moves_the_pilot_on_and_its_close_date_in_one_request_when_requested(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_salesforce: FakeSalesforce
) -> None:
    _, events = run_change(
        fake_openai,
        rpc,
        {"record": PILOT, "changes": {"stage": "negotiation/review", "close_date": "2026-11-30"}},
    )
    deal = deal_by_key(PILOT)

    assert tool_output(fake_openai)["message"] == (
        "Completed: Change Acme pilot in Salesforce: stage to Negotiation/Review, "
        "close date to 2026-11-30."
    )
    assert not any(e["type"] == "approval.request" for e in events)
    [write] = fake_salesforce.writes
    assert (write.method, write.url.path, write.body) == (
        "PATCH",
        f"/services/data/v67.0/sobjects/Opportunity/{PILOT_ID}",
        {"StageName": "Negotiation/Review", "CloseDate": "2026-11-30"},
    )
    assert deal is not None
    assert (deal.stage, deal.crm_stage, deal.close) == (
        "negotiating",
        "Negotiation/Review",
        "2026-11-30",
    )


@pytest.mark.usefixtures("salesforce_week")
def test_a_salesforce_stage_labelled_apart_from_its_api_name_is_asked_for_by_label(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_salesforce: FakeSalesforce
) -> None:
    # An admin relabelled two stages; StageName still holds each one's API name.
    fake_salesforce.org.change("OpportunityStage", "01JNW00000STG01AAA", MasterLabel="Qualifying")
    fake_salesforce.org.change("OpportunityStage", "01JNW00000STG07AAA", MasterLabel="Negotiating")

    run_change(fake_openai, rpc, {"record": PILOT, "changes": {"stage": "Negotiating"}})

    assert tool_output(fake_openai)["message"] == (
        "Completed: Change Acme pilot in Salesforce: stage to Negotiating."
    )
    [write] = fake_salesforce.writes
    assert write.body == {"StageName": "Negotiation/Review"}


@pytest.mark.usefixtures("salesforce_week")
def test_a_teammates_salesforce_contact_is_refused_naming_its_owner(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_salesforce: FakeSalesforce
) -> None:
    _, events = run_change(
        fake_openai, rpc, {"record": "dan@acme.com", "changes": {"title": "CEO"}}
    )

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {
        "error": f"Dan Okafor in Salesforce is Jordan Lee's record (contact {DAN_ID}), not the"
        " user's: Atlas changes only the user's own records in the user's CRM. Ask Jordan Lee to"
        " change it."
    }
    assert fake_salesforce.writes == []


@pytest.mark.usefixtures("pipedrive_week")
def test_pipedrive_takes_priyas_new_title_when_requested_and_the_rolodex_keeps_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    _, events = run_change(
        fake_openai, rpc, {"record": PRIYA, "changes": {"title": "VP of Operations"}}
    )

    assert tool_output(fake_openai)["message"].startswith(
        "Completed: Change Priya Shah in Pipedrive"
    )
    assert not any(e["type"] == "approval.request" for e in events)
    [write] = fake_pipedrive.writes
    assert (write.method, write.url.path, write.body) == (
        "PATCH",
        "/api/v2/persons/5101",
        {"job_title": "VP of Operations"},
    )
    (link,) = crm_links_of(PRIYA)
    assert (link.word, link.record_id, link.owner) == ("person", "5101", "user")


@pytest.mark.usefixtures("pipedrive_week")
def test_pipedrive_keeps_no_next_step_on_a_deal_and_a_teammates_person_is_named(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive, pipedrive_week: str
) -> None:
    fake_pipedrive.crm.add(*example_week_pipedrive.JORDANS_RECORDS)
    (priya,) = crm_links_of(PRIYA)
    nina = person(
        "Nina Ruiz", "nina@globex.com", priya.account, "person:5201", "teammate", "globex"
    )
    write([Change("people/nina-ruiz.md", nina)], by="atlas", why="reading")

    _, next_step = run_change(
        fake_openai, rpc, {"record": PILOT, "changes": {"next_step": "Send the order form"}}
    )
    said_of_next_step = tool_output(fake_openai)
    _, teammates = run_change(
        fake_openai, rpc, {"record": "nina@globex.com", "changes": {"title": "COO"}}
    )

    assert "approval.request" not in [e["type"] for e in next_step + teammates]
    assert said_of_next_step == {
        "error": "Atlas can't change a deal's next step in Pipedrive; there it changes its stage,"
        " amount and close date, or adds a note."
    }
    assert tool_output(fake_openai) == {
        "error": "Nina Ruiz in Pipedrive is Jordan Lee's record (person 5201), not the user's:"
        " Atlas changes only the user's own records in the user's CRM. Ask Jordan Lee to change it."
    }
    assert fake_pipedrive.writes == []


@pytest.mark.usefixtures("pipedrive_week")
def test_a_new_pipedrive_phone_keeps_the_persons_other_phones_as_labelled(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    others = [
        {"value": "+1 415 555 0102", "primary": False, "label": "mobile"},
        {"value": "+1 415 555 0103", "primary": False, "label": "home"},
    ]
    fake_pipedrive.crm.change(
        "persons",
        5101,
        phones=[{"value": "+1 415 555 0101", "primary": True, "label": "work"}, *others],
    )

    run_change(fake_openai, rpc, {"record": PRIYA, "changes": {"phone": "+1 415 555 0199"}})

    [write] = fake_pipedrive.writes
    assert write.body == {
        "phones": [{"value": "+1 415 555 0199", "primary": True, "label": "work"}, *others]
    }


@pytest.mark.usefixtures("pipedrive_week")
def test_a_title_in_a_pipedrive_without_contact_sync_is_refused_saying_why(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    fake_pipedrive.crm.contact_sync = False

    _, events = run_change(
        fake_openai,
        rpc,
        {"record": "priya@acme.com", "changes": {"title": "VP of Operations"}},
    )

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {
        "error": "Atlas can't change Priya Shah's title in Pipedrive: this company hasn't set up"
        " contact sync, which Pipedrive needs for a person's title. There it changes their phone,"
        " or adds a note."
    }
    assert fake_pipedrive.writes == []


@pytest.mark.usefixtures("pipedrive_week")
def test_a_deal_archived_in_pipedrive_is_refused_as_read_only(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    fake_pipedrive.crm.change("deals", 2201, is_archived=True)

    run_change(fake_openai, rpc, {"record": PILOT, "changes": {"amount": "25000"}})

    assert tool_output(fake_openai) == {
        "error": "Acme pilot is archived in Pipedrive, which keeps an archived deal as it is:"
        " restore it there first to change it."
    }
    assert fake_pipedrive.writes == []


@pytest.mark.usefixtures("pipedrive_week")
def test_a_change_pipedrive_forbids_fails_with_its_words_not_asking_to_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    fake_pipedrive.refuse_changes("You don't have permission to edit this person.", status=403)

    _, _events = run_change(
        fake_openai,
        rpc,
        {"record": "priya@acme.com", "changes": {"phone": "+1 415 555 0199"}},
    )

    result = tool_output(fake_openai)
    assert result.get("error")
    assert "You don't have permission to edit this person." in result["error"]
    assert "connect" not in result["error"].lower()
    # Pipedrive refused who is asking, not the values: not a refusal of the change's fields.
    assert "refused the change" not in result["error"]


@pytest.mark.usefixtures("pipedrive_week")
def test_a_title_pipedrive_refuses_403_fails_as_its_refusal_of_the_field(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    # The company turned contact sync off after Atlas read Priya: Pipedrive refuses her title 403.
    fake_pipedrive.refuse_changes(
        "Contact sync fields can't be set without contact sync", status=403
    )

    _, _events = run_change(
        fake_openai,
        rpc,
        {"record": "priya@acme.com", "changes": {"title": "VP of Operations"}},
    )

    result = tool_output(fake_openai)
    assert result.get("error")
    assert (
        "Pipedrive refused the change: Contact sync fields can't be set without contact sync"
        in result["error"]
    )
    assert "connect" not in result["error"].lower()


@pytest.mark.usefixtures("pipedrive_week")
def test_a_change_outside_atlass_scopes_asks_to_connect_pipedrive_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_pipedrive: FakePipedrive
) -> None:
    # Pipedrive's answer to a request its app's scopes don't cover
    # (pipedrive.readme.io/docs/marketplace-scopes-and-permissions-explanations).
    fake_pipedrive.refuse_changes("Scope and URL mismatch", status=403)

    _, _events = run_change(
        fake_openai,
        rpc,
        {"record": "priya@acme.com", "changes": {"phone": "+1 415 555 0199"}},
    )

    result = tool_output(fake_openai)
    assert result.get("error")
    assert "refused the change" not in result["error"]
    assert "connect pipedrive again" in result["error"].lower()
