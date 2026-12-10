"""Authenticated profile-local campaign inspection independent of any external CRM."""

from atlas.api.contracts.campaigns import (
    CampaignGetParams,
    CampaignGetResult,
    CampaignListParams,
    CampaignListResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.api.task_views import campaign_view
from atlas.store import campaigns


async def get(connection: Connection, params: CampaignGetParams) -> CampaignGetResult:
    found = campaigns.find(connection.database, params.campaign_id, revision=params.revision)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That campaign or revision does not exist.")
    return CampaignGetResult(campaign=campaign_view(connection.database, found))


async def listing(connection: Connection, params: CampaignListParams) -> CampaignListResult:
    return CampaignListResult(
        campaigns=[
            campaign_view(connection.database, campaign)
            for campaign in campaigns.list_campaigns(
                connection.database, session_id=params.session_id, task_id=params.task_id
            )
        ]
    )


CAMPAIGN_ANSWERS = (
    rpc("campaign.get", get, "Read a retained campaign and its current or historical plan."),
    rpc(
        "campaign.list",
        listing,
        ("Read the latest 100 campaigns, optionally selected by source chat or linked task."),
    ),
)
