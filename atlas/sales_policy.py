"""Sales-operation access shared by discovery, clients and transports; no network or model."""

import re
from typing import Literal

from atlas.apps_entry import ApiRoute, App

type Runs = Literal["never", "reads", "changes", "spends_credits", "launches"]
SALES_SHELVES = frozenset({"crm", "find_people", "research", "outreach"})
NATIVE_PROVIDERS = frozenset({"apollo", "hubspot", "salesforce", "pipedrive", "instantly", "clay"})
DENIED = (
    "This operation is outside Atlas's sales access: administration, purchasing, "
    "credentials, schema changes and permanent record deletion are excluded."
)

_READS: dict[str, frozenset[str]] = {
    "attio": frozenset({"list-workspace-members", "list-workspace-teams"}),
    "close": frozenset(
        {"org_users", "find_memberships", "fetch_membership", "find_groups", "get_ai_credit_usage"}
    ),
    "folk": frozenset({"folk_list_group_members"}),
    "affinity": frozenset({"get_users", "get_merge_task"}),
    "dayai": frozenset({"analyze_pipeline_metrics"}),
    "smartlead": frozenset({"getWarmupStats"}),
    "copper": frozenset({"listUsers", "getUser"}),
    "nutshell": frozenset({"getListOfUsers", "getUser"}),
    "rocketreach": frozenset({"account"}),
    "icypeas": frozenset({"subscriptionInformation"}),
    "blitz": frozenset({"get_key_info"}),
    "theirstack": frozenset(
        {
            "get_teams_credits_consumption",
            "get_request_facets",
            "get_datasets",
            "get_billing_credit_balance",
        }
    ),
}
_CHANGES: dict[str, frozenset[str]] = {
    "attio": frozenset({"update-list"}),
    "close": frozenset(
        {"create_call_task", "update_call_task", "create_draft_email", "update_draft_email"}
    ),
    "folk": frozenset({"folk_update_group"}),
    "dayai": frozenset(
        {
            "create_email_draft",
            "manage_campaign_member_statuses",
            "remove_campaign_member",
            "update_campaign_member",
        }
    ),
    "affinity": frozenset({"delete_list_entries"}),
    "copper": frozenset({"unrelateRecord"}),
    "nutshell": frozenset({"deleteLeadCompetitorRelationship", "deleteProductOnLead"}),
    "hunter": frozenset({"Push-Leads-To-CRM"}),
    "lusha": frozenset(
        {"export_contacts_to_crm", "export_companies_to_crm", "table_remove_entities"}
    ),
    "leadmagic": frozenset({"push_cloud_rows", "import_cloud_crm", "import_cloud_sequencer"}),
    "theirstack": frozenset({"remove_companies_from_list"}),
    "smartlead": frozenset(
        {
            "deleteLeadFromCampaign",
            "removeTagFromLead",
            "removeFromBlockList",
            "removeEmailAccountsFromCampaign",
            "removeTagsFromCampaigns",
            "removeTagsFromEmailAccounts",
            "assignCampaignTeamMember",
            "assignLeadTeamMember",
        }
    ),
}
_CREDENTIALS = frozenset(
    {
        "key",
        "keys",
        "apikey",
        "apikeys",
        "secret",
        "secrets",
        "token",
        "tokens",
        "password",
        "passwords",
        "credential",
        "credentials",
        "oauth",
    }
)
_PURCHASES = frozenset(
    {
        "purchase",
        "purchases",
        "buy",
        "checkout",
        "topup",
        "billing",
        "invoice",
        "invoices",
        "payment",
        "payments",
        "subscription",
        "subscriptions",
    }
)
_DESTRUCTION = frozenset({"delete", "destroy", "purge", "erase", "trash", "archive", "merge"})
_DIRECTORY = frozenset(
    {
        "user",
        "users",
        "member",
        "members",
        "membership",
        "memberships",
        "team",
        "teams",
        "group",
        "groups",
    }
)
_READ_VERBS = frozenset({"get", "list", "find", "search", "fetch", "read", "check", "retrieve"})
_BUSINESS = frozenset(
    {
        "lead",
        "leads",
        "contact",
        "contacts",
        "company",
        "companies",
        "person",
        "people",
        "account",
        "accounts",
        "deal",
        "deals",
        "opportunity",
        "opportunities",
        "record",
        "records",
        "note",
        "notes",
        "activity",
        "activities",
        "task",
        "tasks",
        "list",
        "lists",
        "tag",
        "tags",
        "label",
        "labels",
        "campaign",
        "campaigns",
        "sequence",
        "sequences",
        "email",
        "emails",
        "message",
        "messages",
        "reply",
        "replies",
        "search",
        "enrichment",
        "lookup",
        "lookups",
        "enrich",
        "verify",
        "balance",
        "credits",
        "usage",
        "report",
        "analytics",
        "call",
        "calls",
        "meeting",
        "meetings",
        "job",
        "jobs",
        "prospect",
        "prospects",
        "candidate",
        "candidates",
        "results",
        "status",
        "sheet",
        "rows",
        "technology",
        "technologies",
        "technographics",
        "domain",
        "domains",
        "filter",
        "filters",
    }
)


def words(name: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).lower()))


def app_runs(app: App, action: str) -> Runs:
    """Classify sales work before legacy allow/deny sheets; exclude admin even if once free."""
    if app.id == "apollo":
        return operation_runs(app.id, action) or "never"
    if app.id in NATIVE_PROVIDERS:
        return "never" if action in app.never else ("reads" if action in app.free else "changes")
    if action in _READS.get(app.id, ()):
        return "reads"
    if action in _CHANGES.get(app.id, ()):
        return "changes"
    job_role_search = app.id == "leadmagic" and action == "find_people_by_role"
    if action in app.never or (not job_role_search and _forbidden_name(action)):
        return "never"
    if isinstance(app.route, ApiRoute) and action in app.route.research_bounds:
        return "reads"
    if action in app.free:
        return "reads"
    if action in app.changes:
        return "changes"
    if any(a.action == action for a in app.launches):
        return "launches"
    if any(a.action == action for a in app.credits):
        return "spends_credits"
    if not words(action) & _BUSINESS or not words(action).isdisjoint(app.never_words):
        return "never"
    return "spends_credits" if app.shelf in {"research", "find_people"} else "changes"


def _forbidden_name(action: str) -> bool:
    named = words(action)
    if {"top", "up"} <= named:
        return True
    if named & (_CREDENTIALS | _PURCHASES | _DESTRUCTION):
        return True
    if named & {
        "permission",
        "permissions",
        "role",
        "roles",
        "invite",
        "invitations",
        "security",
        "dns",
        "warmup",
        "settings",
        "sharing",
        "visibility",
    }:
        return True
    read = bool(named & _READ_VERBS)
    if not read and named & (
        _DIRECTORY
        | {
            "schema",
            "schemas",
            "pipeline",
            "pipelines",
            "workflow",
            "workflows",
            "automation",
            "automations",
        }
    ):
        return True
    return not read and (
        bool(named & {"field", "fields", "attribute", "attributes"})
        and bool(named & {"create", "update", "configure", "definition"})
    )


def operation_runs(
    provider: str,
    action: str,
    *,
    method: str = "",
    path: str = "",
) -> Runs | None:
    """Classify a native route, or a known MCP capability; None leaves an app's sheet in charge."""
    if provider == "apollo":
        return _apollo(action)
    if not path:
        return None
    reading = reads_operation(provider, method, path)
    allowed = {
        "hubspot": _hubspot,
        "pipedrive": _pipedrive,
        "salesforce": _salesforce,
        "instantly": _instantly,
        "clay": _clay,
    }.get(provider)
    if allowed is None:
        return None
    if not allowed(method, path):
        return "never"
    return "reads" if reading else "changes"


def _apollo(action: str) -> Runs:
    named = action.removeprefix("apollo_")
    if named == "users_api_profile":
        return "reads"
    if _forbidden_name(named) and named not in {
        "emailer_campaigns_remove_or_stop_contact_ids",
        "lists_remove_entities",
    }:
        return "never"
    if named.startswith(
        ("custom_fields_", "custom_objects_", "email_accounts_", "domain_authentication_")
    ):
        return (
            "reads"
            if named
            in {
                "custom_fields_list",
                "custom_objects_read",
                "custom_objects_list",
                "custom_objects_show",
                "email_accounts_list",
                "domain_authentication_status",
            }
            else "never"
        )
    if named.startswith(
        (
            "agent_",
            "context_center_",
            "website_visitor_domain_tracker_",
            "custom_objects_create",
            "custom_objects_write",
            "custom_field_write",
        )
    ):
        return "never"
    prefixes = (
        "mixed_people_",
        "mixed_companies_",
        "people_",
        "organizations_",
        "contacts_",
        "contact_",
        "accounts_",
        "account_",
        "opportunit",
        "tasks_",
        "tags_",
        "lists_",
        "emailer_",
        "email_accounts_",
        "usage_stats_",
        "credit_usage_",
        "api_usage_",
        "users_",
        "custom_fields_",
        "custom_objects_",
        "phone_call_",
        "conversation_intelligence_",
        "domain_authentication_",
        "waterfall_",
        "webhook_result_",
        "website_visitors_",
        "report_sync",
    )
    if not named.startswith(prefixes):
        return "never"
    free = named in {
        "mixed_people_api_search",
        "contacts_search",
        "users_api_profile",
        "users_search",
        "usage_stats_credit_usage_stats",
        "usage_stats_api_usage_stats",
    }
    free = free or (
        not any(w in named for w in ("enrich", "match", "mixed_companies", "organizations"))
        and bool(
            words(named)
            & {"get", "read", "list", "search", "show", "stats", "status", "profile", "activity"}
        )
    )
    return "reads" if free else "changes"


def _hubspot(method: str, path: str) -> bool:
    read = reads_operation("hubspot", method, path)
    parts = words(path)
    if parts & (_CREDENTIALS | {"roles", "seats"}):
        return False
    if not read and parts & {"spend", "budget"}:
        return False
    if not read and "associations" in parts and "labels" in parts:
        return False
    if parts & {"oauth", "security", "payments", "contracts", "invoices", "subscriptions"}:
        return False
    if path.startswith(("/settings/users/", "/settings/teams/", "/account-info/")):
        return read
    object_path = re.search(r"/crm/(?:v[34]/)?objects/([^/]+)(?:/([^/]+))?", path)
    if object_path:
        name = object_path[1]
        if re.fullmatch(r"\d{4}-\d{2}(?:-beta)?", name):
            name = object_path[2] or ""
        if not name.startswith("{") and not hubspot_object(name):
            return False
    if path.startswith(
        (
            "/crm/properties/",
            "/crm/pipelines/",
            "/crm-object-schemas/",
            "/crm/owners/",
            "/crm/pipelines-rules/",
            "/crm/property-validations/",
        )
    ):
        return read
    allowed = path.startswith(
        (
            "/crm/objects/",
            "/crm/v3/objects/",
            "/crm/v4/objects/",
            "/crm/associations/",
            "/crm/v3/associations/",
            "/crm/v4/associations/",
            "/crm/lists/",
            "/crm/object-tags/",
            "/crm/imports/",
            "/crm/exports/",
            "/crm/task-series/",
            "/marketing/campaigns/",
            "/marketing/emails/",
            "/marketing/email-campaigns/",
            "/marketing/transactional/",
            "/conversations/conversations/",
            "/automation/sequences/",
            "/automation/email-templates/",
            "/communication-preferences/",
            "/analytics/reporting/",
            "/events/event-occurrences/",
            "/files/",
            "/integrators/timeline/",
            "/notetaker/",
        )
    )
    if not allowed:
        return False
    if parts & {"archive", "merge", "purge", "restore", "delete"}:
        return False
    if method == "DELETE":
        return bool(parts & {"associations", "memberships", "enrollments"})
    return True


def _pipedrive(method: str, path: str) -> bool:
    parts = path.strip("/").split("/")
    resource = parts[2] if len(parts) > 2 else ""
    read = method in {"GET", "HEAD", "OPTIONS"}
    if words(path) & {"permissions", "role", "roles"}:
        return False
    if not read and (
        resource == "goals" or set(parts) & {"boards", "phases", "projectTemplates", "groups"}
    ):
        return False
    metadata = {
        "users",
        "teams",
        "roles",
        "permissionSets",
        "pipelines",
        "stages",
        "dealFields",
        "personFields",
        "organizationFields",
        "activityFields",
        "activityTypes",
        "leadFields",
        "noteFields",
        "productFields",
        "projectFields",
        "currencies",
    }
    if resource in metadata:
        return read and resource not in {"roles", "permissionSets"}
    if resource not in {
        "persons",
        "organizations",
        "deals",
        "activities",
        "notes",
        "leads",
        "leadLabels",
        "leadSources",
        "itemSearch",
        "mailbox",
        "files",
        "filters",
        "recents",
        "products",
        "projects",
        "goals",
        "callLogs",
        "leadNotes",
        "tasks",
        "organizationRelationships",
        "legacyTeams",
    }:
        return False
    if words(path) & {"archive", "merge", "delete", "duplicate"}:
        return False
    if method == "DELETE":
        return "participants" in parts or resource == "organizationRelationships"
    if resource == "legacyTeams":
        return read
    return not (not read and words(path) & {"permissions", "followers"})


def _instantly(method: str, path: str) -> bool:
    parts = path.removeprefix("/api/v2/").split("/")
    resource = parts[0]
    read = method in {"GET", "HEAD", "OPTIONS"}
    if resource in {"accounts", "account-campaign-mappings"}:
        return read or (
            resource == "accounts" and len(parts) > 1 and parts[1] == "warmup-analytics"
        )
    if resource == "workspaces":
        return read and parts == ["workspaces", "current"]
    if resource not in {
        "campaigns",
        "subsequences",
        "leads",
        "lead-lists",
        "lead-labels",
        "emails",
        "custom-tags",
        "custom-tag-mappings",
        "block-lists-entries",
        "email-verification",
        "supersearch-enrichment",
        "background-jobs",
        "inbox-placement-tests",
        "inbox-placement-analytics",
        "inbox-placement-reports",
    }:
        return False
    if method == "DELETE":
        return resource in {"block-lists-entries", "custom-tag-mappings"} and len(parts) > 1
    return not bool(words(path) & {"purchase", "buy", "delete", "billing", "subscription"})


def _salesforce(method: str, path: str) -> bool:
    read = method in {"GET", "HEAD", "OPTIONS"}
    if not re.match(r"^/services/data/v\d+\.\d+(?:/|$)", path):
        return False
    parts = path.split("?", 1)[0].split("/")
    if "sobjects" in parts:
        i = parts.index("sobjects")
        if len(parts) > i + 1:
            name = parts[i + 1]
            if name in {
                "User",
                "Group",
                "UserRole",
                "AccountTeamMember",
                "OpportunityStage",
                "CampaignMemberStatus",
                "Attachment",
            }:
                return read
            if not (
                name
                in {
                    "Account",
                    "Contact",
                    "Lead",
                    "Opportunity",
                    "Case",
                    "Contract",
                    "Task",
                    "Event",
                    "Note",
                    "ContentNote",
                    "ContentDocumentLink",
                    "EmailMessage",
                    "Campaign",
                    "CampaignMember",
                    "AccountContactRelation",
                    "OpportunityContactRole",
                    "Product2",
                    "OpportunityLineItem",
                }
                or name.endswith("__c")
                or name.startswith("{")
            ):
                return False
    if any(
        part in {"actions", "tooling", "metadata", "connect", "chatter", "process"}
        for part in parts
    ):
        return read and "tooling" not in parts
    return method != "DELETE"


def hubspot_object(name: str) -> bool:
    return name in {
        "contacts",
        "companies",
        "deals",
        "leads",
        "tickets",
        "tasks",
        "notes",
        "calls",
        "emails",
        "meetings",
        "communications",
        "products",
        "line_items",
        "quotes",
        "0-1",
        "0-2",
        "0-3",
        "0-5",
        "0-7",
        "0-8",
        "0-14",
        "0-15",
        "0-18",
        "0-27",
        "0-46",
        "0-48",
        "0-49",
        "0-136",
    } or bool(re.fullmatch(r"2-\d+", name))


def reads_operation(provider: str, method: str, path: str) -> bool:
    return method in {"GET", "HEAD", "OPTIONS"} or (
        provider == "hubspot" and method == "POST" and (path.endswith(("/search", "/batch/read")))
    )


def _clay(method: str, path: str) -> bool:
    return (
        path.startswith(
            (
                "/public/v0/search/",
                "/public/v0/routines/",
                "/public/v0/tables/query",
                "/public/v0/workflows/runs/",
                "/public/v0/credits/balance",
                "/public/v0/me",
            )
        )
        and method != "DELETE"
    )
