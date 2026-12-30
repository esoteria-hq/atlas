"""FakeStripe caches the 500 error body on idempotent retries when fail_on_its_side triggers."""

import asyncio
from datetime import UTC, datetime

import httpx

from tests.fakes.fake_stripe import FakeStripe, StripeAccount


def test_idempotent_retry_after_server_500_returns_error_body() -> None:
    fake = FakeStripe(lambda: datetime(2026, 5, 1, tzinfo=UTC))
    account = StripeAccount(id="acct_1", name="Acme", email="ap@acme.com")
    fake.add_account(account)
    fake.add_key("rk_test_1", account.id)
    fake.fail_on_its_side("POST", "/v1/customers")

    async def exercise() -> tuple[httpx.Response, httpx.Response]:
        async with httpx.AsyncClient(transport=fake) as client:
            headers = {
                "Authorization": "Bearer rk_test_1",
                "Idempotency-Key": "idem-cust-1",
            }
            first = await client.post(
                "https://api.stripe.com/v1/customers",
                headers=headers,
                data={"name": "Acme Corp", "email": "billing@acme.com"},
            )
            retry = await client.post(
                "https://api.stripe.com/v1/customers",
                headers=headers,
                data={"name": "Acme Corp", "email": "billing@acme.com"},
            )
            return first, retry

    first, retry = asyncio.run(exercise())
    expected_error = {"error": {"type": "api_error", "message": "Oops"}}
    assert first.status_code == 500
    assert first.json() == expected_error
    assert retry.status_code == 500
    assert retry.json() == expected_error
