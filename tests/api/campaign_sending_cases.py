"""What the provider campaign sending tests share (tests/api/test_campaign_provider_sending_*.py):
the provider's campaigns route and the requests the engine made to it."""

from typing import Any

from tests.api.campaign_reviews import requested_campaign_action
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

CAMPAIGNS = "/api/v2/campaigns"


def requested(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    return requested_campaign_action(
        fake_openai,
        rpc,
        name,
        arguments,
        prompt="Perform the requested campaign operation: " + name + " " + str(arguments),
        call_id="requested",
    )
