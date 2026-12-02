"""An id put in a finance API's path is one segment: an empty one, or one of dots that would climb
to another endpoint, is refused before anything is sent."""

import pytest

from atlas.integrations import stripe_actions
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_api import Request, request_of

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("given", ["", ".", ".."])
def test_a_finance_path_refuses_an_id_that_isnt_one(given: str) -> None:
    with pytest.raises(ProviderError):
        request_of("GET /v1/customers/{id}", {"id": given})


def test_a_finance_path_quotes_an_id_whole() -> None:
    made = request_of("GET /v1/customers/{id}", {"id": "cus_1/../x", "limit": 3})

    assert made.path == "/v1/customers/cus_1%2F..%2Fx"
    assert made.params == {"limit": 3}


@pytest.mark.parametrize("given", ["", ".."])
async def test_a_stripe_step_refuses_an_id_that_isnt_one(given: str) -> None:
    sent: list[Request] = []

    async def send(request: Request) -> dict[str, object]:
        sent.append(request)
        return {}

    with pytest.raises(ProviderError):
        await stripe_actions.STEPS["subscription_cancel"](send, {"subscription_id": given})
    assert sent == []
