"""What a paid data answer keeps, reusable without another supplier call: full profiles beyond the
preview, people as a native list with their known email or phone, exclusions that block later spend,
and results still readable after the buying chat is deleted."""

import json
from contextlib import closing

import pytest

from atlas.store.atlas_lookup_exclusions import excluded
from atlas.store.db import connect
from atlas.store.left_out import leave_out
from tests.api.atlas_data_cases import AT_PERSON, DataBlitz, Json, paid
from tests.api.atlas_data_cases import configured as configured
from tests.api.atlas_data_cases import fake_blitz as fake_blitz
from tests.api.rpc import Rpc
from tests.api.sales_quotes import output_of
from tests.api.tool_runs import run_tool
from tests.fakes.fake_blitz import company, person
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.left_out_pages import left_out
from tests.left_out_pages import person as person_page


def test_full_profiles_are_retained_beyond_the_preview_without_a_second_lookup(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    profile = person("Alice Smith", "VP Sales", company("Acme"))
    profile["about_me"] = "a" * 25000
    fake_blitz.answer = {"found": True, "person": profile, "fair_usage": {"records_used": 1}}
    paid(fake_openai, rpc, "enrichment", ToolCall("ReadPartnerPerson", AT_PERSON, call_id="large"))
    result = output_of(fake_openai, "large")
    assert result["data"] is None
    first = run_tool(
        fake_openai, rpc, "ReadPartnerResult", {"result_id": result["result_id"], "limit": 20000}
    ).result
    second = run_tool(
        fake_openai,
        rpc,
        "ReadPartnerResult",
        {"result_id": result["result_id"], "start": first["next_start"], "limit": 20000},
    ).result
    assert (
        json.loads(first["content"] + second["content"])["person"]["about_me"]
        == profile["about_me"]
    )
    assert second["next_start"] is None
    assert len(fake_blitz.calls) == 1


def test_raw_people_become_a_native_list_and_known_exclusions_block_later_spend(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    paid(fake_openai, rpc, "people", ToolCall("FindPartnerPeople", {}, call_id="people"))
    result = output_of(fake_openai, "people")
    listed = run_tool(
        fake_openai, rpc, "ReadProspectList", {"list": result["prospect_list_id"]}
    ).result
    assert listed["rows"][0]["name"] == "Alice Smith"
    with closing(connect()) as database:
        leave_out(database, name="Alice Smith", company="Acme", now=1_791_558_000)
    paid(
        fake_openai,
        rpc,
        "enrichment",
        ToolCall(
            "ReadPartnerPerson",
            {"person_linkedin_url": "https://www.linkedin.com/in/alice-smith"},
            call_id="excluded",
        ),
    )
    assert "left out" in output_of(fake_openai, "excluded")["error"]
    assert len(fake_blitz.calls) == 1


@pytest.mark.parametrize(
    "name,args,handle",
    [
        ("ReadPartnerPerson", AT_PERSON, "linkedin:in/alice"),
        ("GetPartnerWorkEmail", AT_PERSON, "linkedin:https://www.linkedin.com/in/alice/"),
        ("FindPartnerPersonByPhone", {"phone": "+12025550123"}, "+1 (202) 555-0123"),
    ],
)
def test_rolodex_only_exclusions_block_linkedin_and_phone_lookups(
    name: str,
    args: Json,
    handle: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_blitz: DataBlitz,
) -> None:
    person_page("Alice Smith", handle)
    left_out(handle, by="user")
    step = "work_emails" if name == "GetPartnerWorkEmail" else "enrichment"
    paid(fake_openai, rpc, step, ToolCall(name, args, call_id="excluded"))
    assert "left out" in output_of(fake_openai, "excluded")["error"]
    assert fake_blitz.calls == []


@pytest.mark.parametrize(
    "name,args,field",
    [
        ("FindPartnerPersonByEmail", {"email": "alice@acme.com"}, "email"),
        ("FindPartnerPersonByPhone", {"phone": "+12025550123"}, "phone"),
    ],
)
def test_identified_people_retain_the_known_email_or_phone_in_the_native_list(
    name: str,
    args: Json,
    field: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    paid(fake_openai, rpc, "enrichment", ToolCall(name, args, call_id="identity"))
    result = output_of(fake_openai, "identity")
    listed = run_tool(
        fake_openai, rpc, "ReadProspectList", {"list": result["prospect_list_id"]}
    ).result
    assert listed["rows"][0][field] == args[field]


def test_paid_results_remain_readable_after_deleting_the_buying_chat(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_blitz: DataBlitz,
) -> None:
    session_id = paid(
        fake_openai, rpc, "enrichment", ToolCall("ReadPartnerPerson", AT_PERSON, call_id="profile")
    )
    result_id = output_of(fake_openai, "profile")["result_id"]
    rpc.call("session.delete", {"session_id": session_id})
    read = run_tool(fake_openai, rpc, "ReadPartnerResult", {"result_id": result_id}).result
    assert "Alice Smith" in read["content"]
    assert len(fake_blitz.calls) == 1


def test_phone_exclusions_preserve_country_codes() -> None:
    person_page("Alice Smith", "+44 2079460958")
    left_out("+44 2079460958", by="user")
    with closing(connect()) as database:
        assert not excluded(database, phone="+1 2079460958")
        assert excluded(database, phone="0044 2079460958")
