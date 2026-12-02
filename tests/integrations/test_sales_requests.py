"""Native sales dispatch validates nested inputs and exact review before touching the vendor."""

from dataclasses import replace

import httpx
import pytest

from atlas import sales_access
from atlas.integrations.errors import ProviderError
from atlas.integrations.sales_catalogue import Json, operations
from atlas.integrations.sales_requests import send, without_secrets


@pytest.mark.anyio
async def test_mutation_never_dispatches_without_server_review_context() -> None:
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(200, json={})
        )
    ) as http:
        with pytest.raises(ProviderError, match="exact action review"):
            await send(
                http,
                "instantly",
                "",
                "test-key",
                operations("instantly")["createCustomTag"],
                {"body": {"label": "Acme"}, "reviewed": True},
            )
    assert sent == []


@pytest.mark.anyio
async def test_reviewed_new_operation_sends_exact_nested_body_and_withholds_secrets() -> None:
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: (
                sent.append(request)
                or httpx.Response(
                    200,
                    json={"id": "tag-1", "nested": {"access_token": "private", "label": "Acme"}},
                )
            )
        )
    ) as http:
        with sales_access.exact_review():
            result = await send(
                http,
                "instantly",
                "",
                "test-key",
                operations("instantly")["createCustomTag"],
                {"body": {"label": "Acme"}},
            )
    assert result == {"id": "tag-1", "nested": {"label": "Acme"}}
    assert len(sent) == 1
    assert sent[0].url == "https://api.instantly.ai/api/v2/custom-tags"
    assert sent[0].headers["Authorization"] == "Bearer test-key"
    assert sent[0].content == b'{"label": "Acme"}'


@pytest.mark.anyio
@pytest.mark.parametrize(
    "arguments",
    [
        {"body": {"description": "Missing required label"}},
        {"body": {"label": "Acme", "not_a_field": True}},
        {"body": {"label": 123}},
        {"body": {"label": "Acme"}, "parameters": {"host": "evil.example"}},
    ],
)
async def test_nested_schema_failures_send_nothing(arguments: Json) -> None:
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(200, json={})
        )
    ) as http:
        with sales_access.exact_review(), pytest.raises(ProviderError):
            await send(
                http, "instantly", "", "key", operations("instantly")["createCustomTag"], arguments
            )
    assert not sent


@pytest.mark.anyio
async def test_relative_path_and_authenticated_crm_host_cannot_be_replaced() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: pytest.fail("No request may leave"))
    ) as http:
        operation = operations("salesforce")["resources"]
        for host in ("https://evil.example", "https://real.my.salesforce.com@evil.example"):
            with pytest.raises(ProviderError, match="valid API host"):
                await send(http, "salesforce", host, "key", operation, {})
        with pytest.raises(ProviderError, match="sales access"):
            await send(
                http,
                "salesforce",
                "https://real.my.salesforce.com",
                "key",
                replace(operation, path="https://evil.example"),
                {},
            )


@pytest.mark.anyio
async def test_salesforce_custom_record_uses_catalogued_route_after_review() -> None:
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: sent.append(request) or httpx.Response(204))
    ) as http:
        with sales_access.exact_review():
            await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")["record_update"],
                {
                    "parameters": {"object": "Custom_Buyer__c", "id": "001ABC"},
                    "body": {"Requested_Field__c": "Buyer"},
                },
            )
    assert sent[0].method == "PATCH"
    assert sent[0].url.path.endswith("/sobjects/Custom_Buyer__c/001ABC")


def test_real_vendor_credential_field_names_are_withheld_at_every_depth() -> None:
    assert without_secrets(
        {
            "items": [
                {
                    "id": "key-id",
                    "key": "private",
                    "id_token": "private",
                    "signed_access_token": "private",
                    "accountToken": "private",
                    "clientSecret": "private",
                    "nested": {"smtpPassword": "private", "label": "Acme"},
                }
            ]
        }
    ) == {"items": [{"id": "key-id", "nested": {"label": "Acme"}}]}


def test_workflow_property_keys_and_pagination_tokens_survive_filtering() -> None:
    public = {
        "key": "property-id",
        "propertyToken": "property-1",
        "actionOutputPropertyToken": "output-1",
        "enrollmentDatasetColumnToken": "column-1",
        "enrollmentEventPropertyToken": "event-1",
        "coordinatesToken": "point-1",
        "nextPageToken": "page-2",
    }
    assert without_secrets({**public, "accountToken": "private"}, credentials=False) == public


@pytest.mark.anyio
async def test_instantly_api_key_read_is_excluded_before_network() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: pytest.fail("nothing sent"))
    ) as http:
        with pytest.raises(ProviderError, match="sales access"):
            await send(http, "instantly", "", "test-key", operations("instantly")["listAPIKey"], {})


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("action", "arguments", "expected"),
    [
        (
            "searchLeads",
            {"parameters": {"term": "Acme", "fields": ["title", "notes"]}},
            {"term": "Acme", "fields": "title,notes"},
        ),
    ],
)
async def test_pipedrive_array_parameters_use_the_published_csv_style(
    action: str,
    arguments: Json,
    expected: dict[str, str],
) -> None:
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(200, json={})
        )
    ) as http:
        with sales_access.exact_review():
            await send(
                http,
                "pipedrive",
                "https://acme.pipedrive.com",
                "key",
                operations("pipedrive")[action],
                arguments,
            )
    assert dict(sent[0].url.params) == expected


@pytest.mark.anyio
async def test_hubspot_upload_sends_a_binary_file_part() -> None:
    operation = next(o for o in operations("hubspot").values() if o.binary_fields())
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(200, json={"id": "file-1"})
        )
    ) as http:
        with sales_access.exact_review():
            await send(
                http,
                "hubspot",
                "",
                "key",
                operation,
                {"body": {"file": "aGVsbG8=", "fileName": "hello.txt"}},
            )
    assert 'filename="file"' in sent[0].content.decode()
    assert b"hello" in sent[0].content
    assert b"aGVsbG8=" not in sent[0].content


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("action", "arguments", "expected"),
    [
        (
            "collections_get",
            {"parameters": {"object": "Contact", "ids": ["a", "b"], "fields": ["Id", "Name"]}},
            {"ids": "a,b", "fields": "Id,Name"},
        ),
        (
            "bulk_query_results",
            {"parameters": {"id": "job-1", "locator": "next", "maxRecords": 50}},
            {"locator": "next", "maxRecords": "50"},
        ),
    ],
)
async def test_salesforce_required_collection_inputs_and_bulk_pagination(
    action: str,
    arguments: Json,
    expected: dict[str, str],
) -> None:
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: (
                sent.append(request)
                or httpx.Response(
                    200,
                    json={"object": "Contact", "operation": "query"},
                    headers={"Sforce-Locator": "more"},
                )
            )
        )
    ) as http:
        with sales_access.exact_review():
            answer = await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")[action],
                arguments,
            )
    assert dict(sent[-1].url.params) == expected
    if action == "bulk_query_results":
        assert len(sent) == 2
        assert sent[0].url.path.endswith("/jobs/query/job-1")
    assert answer["response_headers"]["sforce-locator"] == "more"


@pytest.mark.anyio
async def test_oversized_success_after_a_write_is_uncertain() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b"x" * (10 * 1024 * 1024 + 1))
        )
    ) as http:
        with sales_access.exact_review(), pytest.raises(ProviderError) as caught:
            await send(
                http,
                "instantly",
                "",
                "key",
                operations("instantly")["createCustomTag"],
                {"body": {"label": "Acme"}},
            )
    assert caught.value.uncertain
