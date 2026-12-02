"""Recheck existing Bulk job targets before a sales API call can read, upload or finish one."""

import re
from typing import Any, cast

import httpx

from atlas.integrations import api_apps, bounded_http
from atlas.integrations.errors import ProviderError
from atlas.sales_arguments import check_arguments, check_route
from atlas.sales_policy import DENIED


async def check_job(http: httpx.AsyncClient, base: str, token: str, path: str) -> None:
    match = re.fullmatch(r"(.*/jobs/(?:ingest|query)/[^/]+)(?:/(?:batches|results))?", path)
    if match is None:
        return
    response = await bounded_http.response(
        http,
        http.build_request("GET", base + match[1], headers={"Authorization": f"Bearer {token}"}),
    )
    if not response.is_success:
        raise api_apps.refusal("Salesforce", response)
    try:
        job = response.json()
        if not isinstance(job, dict) or not cast(dict[str, Any], job).get("object"):
            raise ValueError(DENIED)
        check_arguments("salesforce", "bulk_job", {"body": job})
    except (ValueError, TypeError) as error:
        raise ProviderError("not_allowed", DENIED) from error


def check_page(value: Any) -> None:
    if isinstance(value, list):
        for item in cast(list[Any], value):
            check_page(item)
    elif isinstance(value, dict):
        data = cast(dict[str, Any], value)
        attributes: Any = data.get("attributes")
        if isinstance(attributes, dict):
            named = str(cast(dict[str, Any], attributes).get("type", ""))
            if named and named != "AggregateResult":
                try:
                    check_route("salesforce", "GET", f"/services/data/v67.0/sobjects/{named}")
                except ValueError as error:
                    raise ProviderError("not_allowed", DENIED) from error
        for item in data.values():
            check_page(item)
