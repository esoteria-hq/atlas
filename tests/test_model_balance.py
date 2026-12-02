"""`atlas model-balance`: what is left on the account of the API the configured model runs on, read
from DeepSeek's balance endpoint (api-docs.deepseek.com/api/get-user-balance), never its key."""

import json

import httpx
import pytest

from atlas.harness.model_apis import DEEPSEEK, OPENAI
from atlas.model_balance import balance_said

KEY = "sk-secret-value"


def _answering(status: int, body: object) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://api.deepseek.com/user/balance"
        assert request.headers["Authorization"] == f"Bearer {KEY}"
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(answer))


def _balance(total: str, *, available: bool = True) -> dict[str, object]:
    return {
        "is_available": available,
        "balance_infos": [
            {
                "currency": "USD",
                "total_balance": total,
                "granted_balance": "0.00",
                "topped_up_balance": total,
            }
        ],
    }


def test_the_balance_is_said_as_deepseek_gives_it() -> None:
    said = balance_said(DEEPSEEK, KEY, floor=None, client=_answering(200, _balance("96.40")))

    assert said == (
        "DeepSeek account: available\nUSD 96.40 in all (0.00 granted, 96.40 topped up)\n"
    )


@pytest.mark.parametrize(("total", "low"), [("19.99", True), ("20.00", False)])
def test_a_balance_under_the_floor_is_said_to_be_low(total: str, low: bool) -> None:
    said = balance_said(DEEPSEEK, KEY, floor=20.0, client=_answering(200, _balance(total)))

    assert said.endswith("low: under the 20.00 floor, top up\n") is low


def test_an_account_deepseek_wont_serve_is_said_to_be_unavailable() -> None:
    said = balance_said(
        DEEPSEEK, KEY, floor=None, client=_answering(200, _balance("0.00", available=False))
    )

    assert said.startswith(
        "DeepSeek account: unavailable, calls are refused until it is topped up\n"
    )


def test_a_refused_read_says_so_without_the_key() -> None:
    said = balance_said(
        DEEPSEEK, KEY, floor=None, client=_answering(401, {"error": {"message": "bad key"}})
    )

    assert said == "DeepSeek's balance couldn't be read: HTTP 401\n"
    assert KEY not in json.dumps(said)


def test_without_its_key_it_says_which_key_is_missing() -> None:
    said = balance_said(DEEPSEEK, None, floor=None, client=_answering(200, _balance("1")))

    assert said == "DeepSeek's balance needs DEEPSEEK_API_KEY, which isn't set\n"


def test_an_api_with_no_balance_to_read_says_so() -> None:
    said = balance_said(OPENAI, KEY, floor=None, client=_answering(200, _balance("1")))

    assert said == "OpenAI has no balance Atlas can read: see its own console\n"
