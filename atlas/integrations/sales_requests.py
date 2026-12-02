"""Call a catalogued sales operation on its connected vendor, with exact review for mutations."""

import base64
import json
import re
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas import sales_access
from atlas.authority import check_research
from atlas.credential_privacy import without_secrets as without_secrets
from atlas.integrations import api_apps, bounded_http, instantly, salesforce_sales
from atlas.integrations.api_catalogue import BadCall
from atlas.integrations.errors import ProviderError
from atlas.integrations.sales_catalogue import Json, Operation
from atlas.sales_arguments import check_arguments, check_route
from atlas.sales_policy import DENIED, operation_runs

_BASES = {
    "clay": "https://api.clay.com",
    "instantly": "https://api.instantly.ai",
    "hubspot": "https://api.hubapi.com",
}


def base(provider: str, address: str) -> str:
    """CRM org hosts come from the authenticated connection, never a tool argument."""
    if provider in _BASES:
        return _BASES[provider]
    pattern = (
        r"https://[a-z0-9][a-z0-9-]*\.pipedrive\.com"
        if provider == "pipedrive"
        else r"https://[a-z0-9][a-z0-9.-]*\.(?:salesforce\.com|force\.com)"
    )
    if not re.fullmatch(pattern, address):
        raise ProviderError("not_allowed", "The connected CRM has no valid API host; reconnect it.")
    return address


async def send(
    http: httpx.AsyncClient,
    provider: str,
    address: str,
    token: str,
    operation: Operation,
    arguments: Json,
) -> Json:
    """Validate before dispatch; refuse unreviewed mutations and never follow a redirect."""
    if (
        operation_runs(provider, operation.id, method=operation.method, path=operation.path)
        == "never"
    ):
        raise ProviderError("not_allowed", DENIED)
    if not operation.reads and not sales_access.reviewed():
        raise ProviderError("not_allowed", "This sales operation needs exact action review.")
    try:
        path, query, headers, body = operation.arguments(arguments)
    except BadCall as error:
        raise ProviderError("failed", str(error)) from error
    parts = urlsplit(path)
    if parts.scheme or parts.netloc or parts.query or parts.fragment or not path.startswith("/"):
        raise ProviderError("not_allowed", "The operation has no valid vendor-relative path.")
    try:
        check_route(provider, operation.method, path)
        check_arguments(provider, operation.id, arguments)
    except ValueError as error:
        raise ProviderError("not_allowed", str(error)) from error
    auth = {"clay-api-key": token} if provider == "clay" else {"Authorization": f"Bearer {token}"}
    headers = {**headers, **auth}
    try:
        content, files = _content(operation, body)
    except (ValueError, TypeError) as error:
        raise ProviderError(
            "failed", "Binary file inputs must contain valid base64 data."
        ) from error
    if provider == "instantly":
        await instantly.keep_within(token, operation.method, path.removeprefix("/api/v2"))
    if body is not None and files is None:
        headers["Content-Type"] = operation.content_type
    if provider == "salesforce":
        check_research()
        await salesforce_sales.check_job(http, base(provider, address), token, path)
    request = http.build_request(
        operation.method,
        base(provider, address) + path,
        params=api_apps.query_parameters(query),
        headers=headers,
        content=content,
        files=files,
    )
    try:
        check_research()
        response = await bounded_http.response(http, request)
    except ProviderError as error:
        if not operation.reads:
            raise ProviderError(error.kind, str(error), uncertain=True) from error
        raise
    if not response.is_success:
        if response.status_code >= 500 and not operation.reads:
            raise ProviderError(
                "failed",
                "The vendor could not confirm this change. Reconcile its outcome before retrying.",
                status=response.status_code,
                uncertain=True,
            )
        raise api_apps.refusal(provider.title(), response)
    try:
        answer: Any = response.json() if response.content else {}
    except ValueError:
        answer = {"text": response.text}
    result: Json = cast(Json, answer) if isinstance(answer, dict) else {"items": answer}
    if provider == "salesforce" and operation.id == "query_more":
        salesforce_sales.check_page(result)
    if provider == "salesforce":
        result["response_headers"] = {
            name: response.headers[name]
            for name in ("sforce-locator", "sforce-numberofrecords")
            if name in response.headers
        }
    credentials = bool(re.search(r"/(?:api-keys|keys|tokens)(?:/|$)", operation.path))
    return cast(Json, without_secrets(result, credentials=credentials))


def _content(operation: Operation, body: Any) -> tuple[bytes | None, Any]:
    content_type = operation.content_type
    if body is None:
        return None, None
    if content_type == "multipart/form-data":
        binary = operation.binary_fields()
        files = {
            name: (name, base64.b64decode(value, validate=True), "application/octet-stream")
            if name in binary
            else (None, value if isinstance(value, str) else json.dumps(value))
            for name, value in body.items()
        }
        return None, files
    if content_type == "application/x-www-form-urlencoded":
        from urllib.parse import urlencode

        return urlencode(body, doseq=True).encode(), None
    if content_type in {"application/octet-stream", "application/pdf"}:
        return base64.b64decode(body, validate=True), None
    if "json" in content_type:
        return json.dumps(body).encode(), None
    return str(body).encode(), None
