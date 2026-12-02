"""Each paid data operation that looks one up, a person, a company, a work email or a phone, calls
its exact endpoint once and keeps its answer, readable without a second call (the searches:
tests/api/test_ws_atlas_data_operations.py)."""

import pytest

from tests.api.atlas_data_cases import DataBlitz, Json, operation_rows, paid_operation
from tests.api.atlas_data_cases import configured as configured
from tests.api.atlas_data_cases import fake_blitz as fake_blitz
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize("name,path,step,args", operation_rows(enrichment=True))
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
