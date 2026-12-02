"""Stop or correction during provider setup prevents the subsequent sales mutation."""

import json

import httpx
import pytest

from atlas import sales_access
from atlas.authority import AuthorityChanged, guarded
from atlas.integrations import mcp
from atlas.integrations.sales_catalogue import operations
from atlas.integrations.sales_requests import send


@pytest.mark.anyio
async def test_stopped_bulk_preflight_never_uploads_or_finishes_the_job() -> None:
    stopped = False
    sent: list[str] = []

    def check() -> None:
        if stopped:
            raise AuthorityChanged("Stopped")

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal stopped
        sent.append(request.method)
        stopped = True
        return httpx.Response(200, json={"object": "Contact", "operation": "update"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        with sales_access.exact_review(), guarded(check), pytest.raises(AuthorityChanged):
            await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")["bulk_ingest_upload"],
                {"parameters": {"id": "job-1"}, "body": "Id,Title\n1,Buyer"},
            )
    assert sent == ["GET"]


@pytest.mark.anyio
async def test_stopped_mcp_initialization_never_calls_the_tool() -> None:
    stopped = False
    sent: list[str] = []

    def check() -> None:
        if stopped:
            raise AuthorityChanged("Stopped")

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal stopped
        payload = json.loads(request.content)
        sent.append(payload["method"])
        stopped = True
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": payload["id"],
                "result": {"protocolVersion": mcp.PROTOCOL_VERSION},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        with guarded(check), pytest.raises(AuthorityChanged):
            await mcp.call_tool(
                http,
                "https://mcp.apollo.io/mcp",
                "key",
                "apollo_contacts_create",
                {},
                server="Apollo",
            )
    assert sent == ["initialize"]
