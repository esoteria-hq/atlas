"""Research HTTP error responses without JSON keep their HTTP status classification."""

import httpx
import pytest

from atlas.integrations.errors import ProviderError
from atlas.integrations.research_http import read_json

pytestmark = pytest.mark.anyio

REFUSALS = {
    "quotaExceeded": ProviderError("rate_limited", "YouTube quota exceeded.", status=403),
}


@pytest.mark.parametrize(
    ("status", "body", "headers", "expected_kind", "expected_retry_after"),
    [
        (401, b"", {}, "needs_reconnect", None),
        (401, b"<html>Unauthorized</html>", {"content-type": "text/html"}, "needs_reconnect", None),
        (
            429,
            b"<html>Too Many Requests</html>",
            {"content-type": "text/html", "Retry-After": "42"},
            "rate_limited",
            42.0,
        ),
        (502, b"Bad Gateway", {"content-type": "text/plain"}, "failed", None),
    ],
)
async def test_read_json_preserves_http_status_when_error_body_is_not_json(
    status: int,
    body: bytes,
    headers: dict[str, str],
    expected_kind: str,
    expected_retry_after: float | None,
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(status, content=body, headers=headers)
        )
    ) as http:
        with pytest.raises(ProviderError) as caught:
            await read_json(http, "https://www.googleapis.com/youtube/v3/search", refusals=REFUSALS)

    assert caught.value.kind == expected_kind
    assert caught.value.status == status
    assert caught.value.retry_after == expected_retry_after


async def test_read_json_maps_known_json_refusal_reason() -> None:
    payload = {"error": {"errors": [{"reason": "quotaExceeded"}]}}
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(403, json=payload))
    ) as http:
        with pytest.raises(ProviderError) as caught:
            await read_json(http, "https://www.googleapis.com/youtube/v3/search", refusals=REFUSALS)

    assert caught.value is REFUSALS["quotaExceeded"]
