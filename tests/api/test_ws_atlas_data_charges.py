"""What a data call costs: only what its quote bounds. A call with no quote or the wrong one, an
unknown field or host, or a Stop makes no request; a miss, an empty page, a supplier failure,
missing usage or an overage is never charged."""

import asyncio
import json
from contextlib import closing

import pytest

from atlas.integrations.blitz_catalogue import OPERATIONS
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.atlas_data import execute
from atlas.tools.registry import ToolContext
from tests.api.atlas_data_cases import AT_PERSON, DataBlitz, paid
from tests.api.atlas_data_cases import configured as configured
from tests.api.atlas_data_cases import fake_blitz as fake_blitz
from tests.api.rpc import Rpc
from tests.api.sales_quotes import output_of
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_the_status_needs_no_quote_and_hides_shared_account_details(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    answer = run_tool(fake_openai, rpc, "GetPartnerStatus", {}).result
    assert "error" not in answer, answer
    assert fake_blitz.calls == [("GET", "/v2/account/key-info", {})]
    assert answer["charged_micro_usd"] == 0
    assert "shared-account" not in json.dumps(answer)
    assert "999999" not in json.dumps(answer)


def test_unpaid_and_wrong_quote_calls_make_no_request(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    answer = run_tool(fake_openai, rpc, "ReadPartnerPerson", AT_PERSON).result
    assert "quote" in answer["error"].lower()
    paid(fake_openai, rpc, "people", ToolCall("ReadPartnerPerson", AT_PERSON, call_id="wrong"))
    assert "quote" in output_of(fake_openai, "wrong")["error"].lower()
    assert fake_blitz.calls == []


def test_search_clamps_to_paid_room_and_preserves_a_partial_pages_cursor(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    paid(
        fake_openai,
        rpc,
        "jobs",
        ToolCall("FindPartnerJobs", {"max_results": 50}, call_id="jobs"),
        most=2,
    )
    assert fake_blitz.calls[0][2]["max_results"] == 2
    assert output_of(fake_openai, "jobs")["data"]["cursor"] == "next-page"


def test_unknown_fields_and_arbitrary_hosts_are_refused_before_dispatch(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    paid(
        fake_openai,
        rpc,
        "enrichment",
        ToolCall(
            "ReadPartnerPerson",
            {**AT_PERSON, "base_url": "https://example.com", "api_key": "other"},
            call_id="invalid",
        ),
    )
    assert "error" in output_of(fake_openai, "invalid")
    assert fake_blitz.calls == []


def test_missing_usage_is_uncertain_and_never_charged(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    fake_blitz.answer = {"found": True, "person": {"full_name": "Alice"}}
    paid(fake_openai, rpc, "enrichment", ToolCall("ReadPartnerPerson", AT_PERSON, call_id="bad"))
    assert "error" in output_of(fake_openai, "bad")
    assert not [e for e in rpc.call("balance.read")["entries"] if e["kind"] == "charge"]
    with closing(connect()) as database:
        assert (
            database.execute("SELECT SUM(supplier_records) FROM sales_quote_lookups").fetchone()[0]
            == 2
        )


def test_a_miss_is_free_but_uses_its_one_quoted_enrichment_attempt(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    fake_blitz.answer = {"found": False, "person": None, "fair_usage": {"records_used": 0}}
    paid(
        fake_openai,
        rpc,
        "enrichment",
        ToolCall("ReadPartnerPerson", AT_PERSON, call_id="miss"),
        ToolCall("ReadPartnerPerson", AT_PERSON, call_id="extra"),
        most=1,
    )
    assert output_of(fake_openai, "miss")["charged_micro_usd"] == 0
    assert "error" in output_of(fake_openai, "extra")
    assert len(fake_blitz.calls) == 1


def test_an_empty_page_keeps_its_continuation_and_costs_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    fake_blitz.answer = {"results": [], "cursor": "keep-paging", "fair_usage": {"records_used": 0}}
    paid(fake_openai, rpc, "companies", ToolCall("FindPartnerHiringCompanies", {}, call_id="empty"))
    result = output_of(fake_openai, "empty")
    assert result["data"]["cursor"] == "keep-paging"
    assert result["charged_micro_usd"] == 0


@pytest.mark.parametrize("status,tries", [(401, 1), (402, 1), (500, 2)])
def test_supplier_failures_never_charge_or_retain_fake_success(
    status: int, tries: int, fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    fake_blitz.status = status
    paid(
        fake_openai, rpc, "enrichment", ToolCall("ReadPartnerPerson", AT_PERSON, call_id="failure")
    )
    assert "error" in output_of(fake_openai, "failure")
    assert len(fake_blitz.calls) == tries
    assert not [entry for entry in rpc.call("balance.read")["entries"] if entry["kind"] == "charge"]


def test_supplier_overage_is_uncharged_but_preserves_the_known_supplier_usage(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: DataBlitz
) -> None:
    fake_blitz.answer = {
        "found": True,
        "person": {"full_name": "Alice"},
        "fair_usage": {"records_used": 3},
    }
    paid(
        fake_openai, rpc, "enrichment", ToolCall("ReadPartnerPerson", AT_PERSON, call_id="overage")
    )
    assert "error" in output_of(fake_openai, "overage")
    assert not [entry for entry in rpc.call("balance.read")["entries"] if entry["kind"] == "charge"]
    with closing(connect()) as database:
        assert (
            database.execute("SELECT SUM(supplier_records) FROM sales_quote_lookups").fetchone()[0]
            == 6
        )


@pytest.mark.anyio
async def test_stop_fences_free_utilities_before_dispatch(fake_blitz: DataBlitz) -> None:
    stopped = asyncio.Event()
    stopped.set()
    with closing(connect()) as database:
        context = ToolContext(
            "not-started", MemoryStore(), database, blitz=fake_blitz.client(), stopped=stopped
        )
        result = json.loads(await execute(OPERATIONS["GetPartnerStatus"], {}, context))
    assert "Stop" in result["error"]
    assert fake_blitz.calls == []
