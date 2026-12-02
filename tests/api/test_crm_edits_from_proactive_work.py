"""A CRM edit goes straight through from a routine and from work Atlas started itself, as from
chat, and shows in What Atlas did on what let it go: Auto Review, which checked it
(docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md)."""

from contextlib import closing
from typing import Any

import pytest

from atlas.store import routines
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import settled
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.tools.crm_cards import seed_pages

PRIYAS_TITLE = {"record": "priya@acme.com", "changes": {"title": "VP of Operations"}}
CONTACT_WRITE = (
    "PATCH",
    "/crm/v3/objects/contacts/5512",
    {"properties": {"jobtitle": "VP of Operations"}},
)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0}


@pytest.fixture(autouse=True)
def week(fake_hubspot: FakeHubSpot) -> None:
    """Maya's HubSpot, and the pages linking the Acme pilot, Priya and Dan to it."""
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    seed_pages(fake_hubspot)


def titles_routine(rpc: Rpc, name: str = "Titles") -> str:
    return rpc.call(
        "routine.save",
        {
            "name": name,
            "instruction": "Update my contacts' job titles in HubSpot when they change.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]


def run_it(rpc: Rpc, fake_openai: FakeOpenAI, routine_id: str) -> dict[str, object]:
    """The routine run once, its model changing Priya's title in HubSpot."""
    fake_openai.reply(ToolCall("EditCrmRecord", PRIYAS_TITLE))
    fake_openai.reply("Priya's title is current.")
    return settled(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])


def test_a_routine_that_changes_the_crm_is_saved_and_its_edit_runs_at_once(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    task = run_it(rpc, fake_openai, titles_routine(rpc))

    assert task["status"] == "completed"
    [write] = fake_hubspot.writes
    assert (write.method, write.url.path, write.body) == CONTACT_WRITE
    assert rpc.call("approval.list")["cards"] == []
    [did] = [r for r in rpc.call("trail.list")["records"] if r["id"].startswith("card:")]
    assert did["text"] == "Updated Priya Shah in HubSpot"
    # Auto Review checked the routine's edit and let it go: its receipt says so
    # (.scratch/approvals-auto-review/issues/07).
    assert did["by"] == {"kind": "auto_review", "name": None}


def test_an_edit_from_atlas_s_own_check_runs_at_once_and_shows_auto_review_let_it_go(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    routine_id = titles_routine(rpc, "Follow unfinished outcome")
    # An Open item's check Atlas scheduled from its own wake-up: work Atlas started itself,
    # which no rep request covers.
    with closing(connect()) as database:
        routines.made_by_atlas(database, routine_id, "atlas_initiated", "a-wake-up")
        database.execute(
            "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,"
            "created_at,updated_at) VALUES('priya','priya-title','Keep Priya current in HubSpot',"
            "'Her title is right','Check her title','none',1791648000,1,1)"
        )
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision) VALUES('priya',?,1)",
            (routine_id,),
        )
        database.commit()

    task = run_it(rpc, fake_openai, routine_id)

    assert task["status"] == "completed"
    [write] = fake_hubspot.writes
    assert (write.method, write.url.path, write.body) == CONTACT_WRITE
    assert rpc.call("approval.list")["cards"] == []
    [did] = [r for r in rpc.call("trail.list")["records"] if r["id"].startswith("card:")]
    assert did["text"] == "Updated Priya Shah in HubSpot"
    assert did["by"] == {"kind": "auto_review", "name": None}
    assert did["went_without_card"] is True
