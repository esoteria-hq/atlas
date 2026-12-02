"""Exact paused owned queue corrections use existing API methods without resetting lead progress."""

from typing import Any

from atlas.connections.reach import Reach
from atlas.integrations.url_parts import segment


async def call(reach: Reach, method: str, item_id: str, body: dict[str, Any]) -> dict[str, Any]:
    paths = {
        "patchLead": ("PATCH", "/leads/"),
        "deleteLead": ("DELETE", "/leads/"),
        "patchCampaign": ("PATCH", "/campaigns/"),
        "bulkAddLeads": ("POST", "/leads/add"),
    }
    verb, path = paths[method]
    return await reach.instantly().request(
        reach,
        verb,
        path if method == "bulkAddLeads" else path + segment(item_id),
        body=body if method != "deleteLead" else None,
    )
