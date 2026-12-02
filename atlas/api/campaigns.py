"""Authenticated profile-local campaign inspection independent of any external CRM."""

from atlas.api.contracts.campaigns import (
    CampaignGetParams,
    CampaignGetResult,
    CampaignListParams,
    CampaignListResult,
    CampaignView,
)
from atlas.api.contracts.registry_campaigns import CAMPAIGN_GET, CAMPAIGN_LIST
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.store import campaigns


async def get(connection: Connection, params: CampaignGetParams) -> CampaignGetResult:
    found = campaigns.find(connection.database, params.campaign_id, revision=params.revision)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That campaign or revision does not exist.")
    return CampaignGetResult(campaign=CampaignView.model_validate(found))


async def listing(connection: Connection, params: CampaignListParams) -> CampaignListResult:
    return CampaignListResult(
        campaigns=[
            CampaignView.model_validate(campaign)
            for campaign in campaigns.list_campaigns(
                connection.database, session_id=params.session_id, task_id=params.task_id
            )
        ]
    )


CAMPAIGN_ANSWERS = (
    answered_by(CAMPAIGN_GET, get),
    answered_by(CAMPAIGN_LIST, listing),
)
