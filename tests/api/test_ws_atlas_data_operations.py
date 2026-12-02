"""Atlas's data operations are discoverable with their exact schemas, the partner's own clock and
changelog are never offered in chat, and each paid operation calls its exact endpoint and keeps its
answer."""

import pytest

from atlas.integrations.blitz_catalogue import OPERATIONS
from tests.api.atlas_data_cases import CASES, DataBlitz, Json, operation_rows, paid_operation
from tests.api.atlas_data_cases import configured as configured
from tests.api.atlas_data_cases import fake_blitz as fake_blitz
from tests.api.rpc import Rpc
from tests.api.tool_runs import describe_tools, permitted_capabilities, run_tool
from tests.fakes.fake_openai import FakeOpenAI


def test_all_operations_are_discoverable_with_exact_schemas(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    names = {name for name, _, _, _ in CASES} | {
        "GetPartnerStatus",
        "ReadPartnerResult",
    }
    assert names <= set(permitted_capabilities(fake_openai, rpc))
    described = describe_tools(fake_openai, rpc, "FindPartnerDecisionMaker", "FindPartnerJobs")
    assert described["FindPartnerDecisionMaker"]["usage_guide"] == "using-atlas-lookups"
    assert "cascade" in described["FindPartnerDecisionMaker"]["parameters"]["properties"]
    found = run_tool(
        fake_openai, rpc, "GetDynamicTools", {"namespace": "atlas-data", "pattern": "byemail"}
    ).result
    assert "FindPartnerPersonByEmail" in {tool["name"] for tool in found["tools"]}


def test_the_partners_clock_and_changelog_are_not_offered_in_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    offered = set(permitted_capabilities(fake_openai, rpc))

    assert not {"GetPartnerTime", "ListPartnerUpdates", "atlas_data_time"} & offered
    assert not {"time", "updates"} & {operation.result for operation in OPERATIONS.values()}


@pytest.mark.parametrize("name,path,step,args", operation_rows(enrichment=False))
def test_each_paid_operation_uses_the_exact_endpoint_and_retains_its_answer(
    name: str,
    path: str,
    step: str,
    args: Json,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_blitz: DataBlitz,
) -> None:
    paid_operation(name, path, step, args, fake_openai, rpc, fake_blitz)
