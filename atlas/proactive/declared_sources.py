"""Exact free resource capabilities and honest gaps for apps without installed native push."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Capability:
    provider: str
    name: str
    action: str
    parameter: str
    paths: tuple[str, ...]
    finance: bool = False
    completion: bool = False
    launch: str = ""
    parent_parameter: str = ""
    defaults: dict[str, object] = field(default_factory=dict[str, object])


CAPABILITIES = (
    Capability(
        "mercury",
        "mercury.account",
        "account_get",
        "account_id",
        ("id", "account.id"),
        finance=True,
    ),
    Capability(
        "mercury",
        "mercury.transaction",
        "transaction_get",
        "transaction_id",
        ("id", "transaction.id"),
        finance=True,
    ),
    Capability(
        "brex", "brex.expense", "expense_get", "expense_id", ("id", "expense.id"), finance=True
    ),
    Capability(
        "ramp",
        "ramp.transaction",
        "transaction_get",
        "transaction_id",
        ("id", "transaction.id", "data.id"),
        finance=True,
    ),
    Capability("close", "close.lead", "fetch_lead", "lead_id", ("id", "data.id")),
    Capability("folk", "folk.person", "folk_get_person", "person_id", ("id", "data.id")),
    Capability("affinity", "affinity.person", "get_person_info", "person_id", ("id", "data.id")),
    Capability("activecampaign", "activecampaign.deal", "get_deal", "id", ("id", "deal.id")),
    Capability("copper", "copper.opportunity", "getOpportunity", "id", ("id",)),
    Capability("nutshell", "nutshell.lead", "getLead", "id", ("id", "leads.0.id")),
    Capability(
        "icypeas",
        "icypeas.search",
        "readSearches",
        "id",
        ("id", "_id", "data._id", "items.0._id", "item._id"),
        completion=True,
        launch="emailSearch",
        defaults={"mode": "single", "limit": 1},
    ),
    Capability(
        "n8n",
        "n8n.execution",
        "get_workflow_execution",
        "executionId",
        ("execution.id",),
        completion=True,
        launch="execute_workflow",
        parent_parameter="workflowId",
        defaults={"includeData": True, "truncateData": 100},
    ),
    Capability(
        "fullenrich",
        "fullenrich.enrichment",
        "GetContactBulkEnrichByID",
        "enrichment_id",
        ("enrichment_id", "id", "data.enrichment_id"),
        completion=True,
        launch="postContactBulkEnrich",
    ),
)

FINANCE = {"brex", "mercury", "expensify", "navan", "ramp", "link"}
CRM = {
    "attio",
    "close",
    "folk",
    "streak",
    "dayai",
    "affinity",
    "activecampaign",
    "copper",
    "nutshell",
}
PROSPECTING = {
    "apollo",
    "hunter",
    "prospeo",
    "rocketreach",
    "anymailfinder",
    "findymail",
    "lusha",
    "leadmagic",
    "dropcontact",
    "bouncer",
    "signalhire",
    "tomba",
    "icypeas",
    "blitz",
    "fullenrich",
    "zerobounce",
}
OUTREACH = {"instantly", "smartlead", "n8n"}
RESEARCH = {
    "clay",
    "scrapecreators",
    "youtube",
    "x_official",
    "xquik",
    "reddit",
    "theirstack",
    "storeleads",
    "explorium",
    "coresignal",
}
PROVIDERS = FINANCE | CRM | PROSPECTING | OUTREACH | RESEARCH


def find(name: str) -> Capability | None:
    return next((capability for capability in CAPABILITIES if capability.name == name), None)


def gap(provider: str) -> str:
    if provider == "link":
        return (
            "Link purchase changes use existing purchase lifecycle receipts, not a second poller."
        )
    if provider in OUTREACH:
        return (
            "Owned campaign and automation receipts are observed; arbitrary "
            "account-wide event streams are unavailable."
        )
    if provider in RESEARCH:
        return (
            "Only existing authorized selected-target monitors or completed "
            "results can be observed; no new paid monitor is started."
        )
    if provider in PROSPECTING:
        return (
            "Synchronous lookup results stay with their originating task. Only "
            "owned asynchronous jobs with a declared free result read can be "
            "checked."
        )
    if provider in FINANCE:
        return (
            "Only declared exact free finance reads can be checked. Role "
            "permissions, complete history and universal money webhooks are not "
            "assumed."
        )
    return (
        "Only declared exact free CRM resources with a verified current input "
        "schema can be checked; no whole-account scan or new Rolodex "
        "ingestion."
    )
