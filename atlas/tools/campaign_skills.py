"""Pin effective campaign methodology and detect changed preferences before remaining work."""

from atlas.campaign_types import Campaign, Plan
from atlas.skills import catalog
from atlas.tools.registry import ToolContext

NAMES = {
    "campaign",
    "prospecting",
    "cold-outreach",
    "warm-outreach",
    "account-research",
    "lead-qualification",
    "seller-context",
    "reply-handling",
    "campaign-review",
    "crm-work",
    "proactive-sales",
}


def versions(plan: Plan, context: ToolContext) -> dict[str, str]:
    from atlas.store.connections import find_connection

    sender = find_connection(context.database, plan.sender_connection_id)
    crm = find_connection(context.database, plan.crm_connection_id)
    selected = NAMES | {"using-" + route.provider for route in plan.routes}
    if crm:
        selected.add("using-" + crm.provider)
    if sender:
        selected.add("using-" + sender.provider)
    return {
        skill.name: skill.version
        for skill in catalog.effective(
            catalog.catalog(context.catalog.offered, extra_roots=context.catalog.skill_roots)
        )
        if skill.enabled and skill.problem is None and skill.name in selected
    }


def unchanged(campaign: Campaign, context: ToolContext) -> None:
    if versions(campaign.plan, context) != campaign.skill_versions:
        raise ValueError(
            "The effective campaign workflow changed; refresh its plan and affected unsent work."
        )
