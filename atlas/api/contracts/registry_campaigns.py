"""Read-only inspection methods for saved campaign plans and progress."""

from atlas.api.contracts.campaigns import (
    CampaignGetParams,
    CampaignGetResult,
    CampaignListParams,
    CampaignListResult,
)
from atlas.api.contracts.registry_types import MethodContract

CAMPAIGN_GET = MethodContract(
    "campaign.get",
    CampaignGetParams,
    CampaignGetResult,
    "Read a retained campaign and its current or historical plan.",
)
CAMPAIGN_LIST = MethodContract(
    "campaign.list",
    CampaignListParams,
    CampaignListResult,
    "Read the latest 100 campaigns, optionally selected by source chat or linked task.",
)

CAMPAIGN_METHODS = (
    CAMPAIGN_GET,
    CAMPAIGN_LIST,
)
