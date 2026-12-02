"""Administrative effects cannot hide in otherwise permitted sales request bodies."""

import httpx
import pytest

from atlas import sales_access
from atlas.integrations.errors import ProviderError
from atlas.integrations.sales_catalogue import Json, operations
from atlas.integrations.sales_requests import send


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        (
            "record_update",
            {"parameters": {"object": "User", "id": "1"}, "body": {"IsActive": False}},
        ),
        (
            "composite",
            {
                "body": {
                    "compositeRequest": [
                        {
                            "method": "PATCH",
                            "url": "/services/data/v67.0/sobjects/User/1",
                            "body": {"IsActive": False},
                        }
                    ]
                }
            },
        ),
        (
            "composite_graph",
            {
                "body": {
                    "graphs": [
                        {
                            "compositeRequest": [
                                {
                                    "method": "DELETE",
                                    "url": "/services/data/v67.0/sobjects/Contact/1",
                                }
                            ]
                        }
                    ]
                }
            },
        ),
        (
            "collections_update",
            {"body": {"records": [{"attributes": {"type": "PermissionSet"}, "Id": "1"}]}},
        ),
        ("bulk_ingest_create", {"body": {"object": "Contact", "operation": "hardDelete"}}),
        ("query", {"parameters": {"q": "SELECT Id FROM ConnectedApplication"}}),
        ("collections_update", {"body": {"records": [{"Id": "005User", "IsActive": False}]}}),
    ],
)
async def test_salesforce_exclusions_apply_inside_requests(action: str, arguments: Json) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: pytest.fail("nothing sent"))
    ) as http:
        with sales_access.exact_review(), pytest.raises(ProviderError, match="sales access"):
            await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")[action],
                arguments,
            )


@pytest.mark.anyio
async def test_salesforce_composite_can_update_sales_records() -> None:
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(200, json={})
        )
    ) as http:
        with sales_access.exact_review():
            await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")["composite"],
                {
                    "body": {
                        "compositeRequest": [
                            {
                                "method": "PATCH",
                                "url": "/services/data/v67.0/sobjects/Contact/1",
                                "body": {"Title": "Buyer"},
                            }
                        ]
                    }
                },
            )
    assert len(sent) == 1


@pytest.mark.anyio
async def test_review_does_not_authorize_excluded_native_api() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: pytest.fail("nothing sent"))
    ) as http:
        with sales_access.exact_review(), pytest.raises(ProviderError, match="sales access"):
            await send(http, "instantly", "", "key", operations("instantly")["listAPIKey"], {})


@pytest.mark.anyio
@pytest.mark.parametrize(
    "query",
    [
        "FIND {Acme} RETURNING Account(Name) , ApexClass(Name)",
        "FIND {Acme} RETURNING Account(Name)\n, Contact(Name) , PermissionSet(Name)",
        "FIND {Acme} RETURNING nothing parsed here",
    ],
)
async def test_sosl_checks_every_returning_object_and_rejects_unparsed_tails(query: str) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: pytest.fail("nothing sent"))
    ) as http:
        with pytest.raises(ProviderError, match="sales access"):
            await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")["search"],
                {"parameters": {"q": query}},
            )


@pytest.mark.anyio
async def test_sosl_sales_search_accepts_spaced_multiple_objects() -> None:
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(200, json={})
        )
    ) as http:
        await send(
            http,
            "salesforce",
            "https://acme.my.salesforce.com",
            "key",
            operations("salesforce")["search"],
            {"parameters": {"q": "FIND {Acme} RETURNING Account(Name) , Contact(Name) LIMIT 50"}},
        )
    assert len(sent) == 1


@pytest.mark.anyio
async def test_existing_delete_job_is_refused_before_upload() -> None:
    sent: list[str] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: (
                sent.append(request.method)
                or httpx.Response(200, json={"object": "Contact", "operation": "delete"})
            )
        )
    ) as http:
        with sales_access.exact_review(), pytest.raises(ProviderError, match="sales access"):
            await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")["bulk_ingest_upload"],
                {"parameters": {"id": "job-1"}, "body": "Id\n1"},
            )
    assert sent == ["GET"]


@pytest.mark.anyio
@pytest.mark.parametrize("object_type", ["Contact", "PermissionSet"])
async def test_query_cursor_pages_cannot_expose_non_sales_objects(object_type: str) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200, json={"records": [{"attributes": {"type": object_type}, "Id": "1"}]}
            )
        )
    ) as http:
        if object_type == "PermissionSet":
            with pytest.raises(ProviderError, match="sales access"):
                await send(
                    http,
                    "salesforce",
                    "https://acme.my.salesforce.com",
                    "key",
                    operations("salesforce")["query_more"],
                    {"parameters": {"cursor": "page-2"}},
                )
        else:
            answer = await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")["query_more"],
                {"parameters": {"cursor": "page-2"}},
            )
            assert answer["records"][0]["Id"] == "1"
