"""Link discoverable operations to unambiguous usable provider instructions in this run, and name
the connectors whose guides and connector skills the prompt lists for what the user has
connected."""

import json
import os
import sqlite3
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from functools import cache, lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, cast

from atlas import hosted_mcp_catalog as hosted
from atlas import paths
from atlas.sales_apps import every_app
from atlas.skills import catalog
from atlas.store import custom_mcp
from atlas.store.connections import PROVIDER_NAMES, list_connections
from atlas.tools.hosted_mcp_skills import HOSTED_MCP_CONNECTOR_SKILLS

if TYPE_CHECKING:
    from atlas.tools.registry import ToolContext


ANY_APP = "any_app"


@cache
def connector_guides() -> Mapping[str, str]:
    """Each connector guide's name with the connector it is listed with: a provider's
    `using-<provider>` (the name `usage_guides` links), `using-sales-apis` with `sales_apis`, and
    each hosted MCP category's guide with `HostedPreset.connector`, `using-custom-mcp` with a custom
    MCP server and `using-connected-apps` with any app (`ANY_APP`)."""
    guides = {"using-" + provider.replace("_", "-"): provider for provider in PROVIDER_NAMES}
    guides["using-sales-apis"] = "sales_apis"
    guides["using-connected-apps"] = ANY_APP
    guides |= {preset.guide: preset.connector for preset in hosted.presets()}
    return MappingProxyType(guides)


_CONNECTOR_SKILLS: Mapping[str, tuple[str, ...]] = {
    "notion": (
        "notion-create-database-row",
        "notion-create-page",
        "notion-create-task",
        "notion-database-query",
        "notion-find",
        "notion-knowledge-capture",
        "notion-meeting-intelligence",
        "notion-research-documentation",
        "notion-search",
        "notion-spec-to-implementation",
        "notion-tasks-build",
        "notion-tasks-explain-diff",
        "notion-tasks-plan",
        "notion-tasks-setup",
    ),
    "slack": (
        "slack-api",
        "slack-block-kit",
        "slack-cli",
        "slack-create-slack-app",
        "slack-docs",
        "slack-messaging",
        "slack-search",
        "slack-test-slack-app",
    ),
    "activecampaign": (
        "activecampaign-automation-builder",
        "activecampaign-campaign-strategist",
        "activecampaign-contact-operations",
        "activecampaign-deals-crm",
        "activecampaign-deliverability-advisor",
        "activecampaign-reporting-analyst",
    ),
    "agentmail": (
        "agentmail",
        "agentmail-agent-email-patterns",
        "agentmail-agentid",
        "agentmail-check-email",
        "agentmail-cli",
        "agentmail-manage-inboxes",
        "agentmail-mcp",
        "agentmail-send-email",
        "agentmail-toolkit",
    ),
    "airtable": (
        "airtable-agent-activity-log",
        "airtable-cli",
        "airtable-filters",
        "airtable-marketing-ops",
        "airtable-overview",
        "airtable-product-ops",
        "airtable-sales-ops",
        "airtable-show-airtable-link",
    ),
    "apify": (
        "apify-actor-development",
        "apify-actorization",
        "apify-generate-output-schema",
        "apify-sdk-integration",
        "apify-ultimate-scraper",
    ),
    "apollo": (
        "apollo-analytics",
        "apollo-enrich-lead",
        "apollo-prospect",
        "apollo-sequence-load",
    ),
    "atlassian": (
        "atlassian-capture-tasks-from-meeting-notes",
        "atlassian-forge-app-builder",
        "atlassian-forge-app-review",
        "atlassian-forge-connector",
        "atlassian-forge-cost-optimizer",
        "atlassian-forge-debugger",
        "atlassian-forge-security-review",
        "atlassian-generate-status-report",
        "atlassian-jira-sprint-dashboard",
        "atlassian-search-company-knowledge",
        "atlassian-spec-to-backlog",
        "atlassian-triage-issue",
        "atlassian-twg-setup",
    ),
    "bright_data": (
        "bright-data-bd-batch-scrape",
        "bright-data-bd-browser",
        "bright-data-bd-code",
        "bright-data-bd-scrape",
        "bright-data-bd-search",
        "bright-data-bd-structured-data",
    ),
    "canva": (
        "canva-brand-check",
        "canva-bulk-create",
        "canva-design-feedback",
        "canva-edit-design",
        "canva-implement-feedback",
        "canva-resize-for-social-media",
    ),
    "clickup": (
        "clickup-daily-standup",
        "clickup-repeat-project",
        "clickup-task-decomposition",
    ),
    "dataverse": (
        "dataverse-dv-admin",
        "dataverse-dv-connect",
        "dataverse-dv-data",
        "dataverse-dv-metadata",
        "dataverse-dv-overview",
        "dataverse-dv-query",
        "dataverse-dv-security",
        "dataverse-dv-solution",
    ),
    "dropbox": (
        "dropbox-clean-up-dropbox-content",
        "dropbox-collect-files-with-request",
        "dropbox-find-dropbox-content",
        "dropbox-inspect-dropbox-file",
        "dropbox-organize-dropbox-folder",
        "dropbox-share-dropbox-content",
    ),
    "exa": ("exa-best-practices", "exa-fetch", "exa-web-search"),
    "fullenrich": (
        "fullenrich-full-crm",
        "fullenrich-full-csv",
        "fullenrich-full-lookalike",
        "fullenrich-full-meeting",
        "fullenrich-full-org",
        "fullenrich-full-outreach",
        "fullenrich-full-prospecting",
        "fullenrich-full-sequence",
        "fullenrich-full-talent",
    ),
    "google": (
        "google-docs",
        "google-drive",
        "google-sheets",
        "google-sheets-final-check",
        "google-slides",
    ),
    "link": ("link-check-link-wallet", "link-complete-link-purchase"),
    "mercury": (
        "mercury-analyze-spend",
        "mercury-cash-reconciliation",
        "mercury-detect-anomaly",
        "mercury-mcp",
    ),
    "miro": ("miro-mcp",),
    "monday": (
        "monday-board-diagnosis",
        "monday-bulk-data-hygiene",
        "monday-forecast-dashboard",
        "monday-meeting-to-opportunity",
        "monday-morning-briefing",
        "monday-setup",
        "monday-workspace-builder",
    ),
    "x_official": (
        "build-the-x-watch-list",
        "competitor-x-watch",
        "daily-x-brief",
        "watch-on-x",
        "weekly-x-recap",
        "x-official-x-mcp-guide",
    ),
    ANY_APP: ("sync-to-notion-linear-and-slack",),
    "twilio": (
        "twilio-account-setup",
        "twilio-agent-augmentation-architect",
        "twilio-agent-connect",
        "twilio-ai-agent-architect",
        "twilio-call-recordings",
        "twilio-cli-reference",
        "twilio-compliance-onboarding",
        "twilio-compliance-traffic",
        "twilio-conference-calls",
        "twilio-content-template-builder",
        "twilio-conversation-intelligence",
        "twilio-conversation-memory",
        "twilio-conversation-orchestrator",
        "twilio-conversations-classic-api",
        "twilio-customer-support-architect",
        "twilio-debugging-observability",
        "twilio-email-deliverability-advisor",
        "twilio-email-send",
        "twilio-enterprise-knowledge",
        "twilio-iam-auth-setup",
        "twilio-identity-verification-advisor",
        "twilio-isv-sms-best-practices",
        "twilio-lookup-phone-intelligence",
        "twilio-marketing-promotions-advisor",
        "twilio-messaging-channel-advisor",
        "twilio-messaging-overview",
        "twilio-messaging-services",
        "twilio-messaging-webhooks",
        "twilio-migrate-messaging-to-verify",
        "twilio-notifications-alerts-advisor",
        "twilio-numbers-senders",
        "twilio-organizations-setup",
        "twilio-rcs-messaging",
        "twilio-regulatory-compliance-bundles",
        "twilio-reliability-patterns",
        "twilio-security-api-auth",
        "twilio-security-compliance-hipaa",
        "twilio-security-hardening",
        "twilio-send-message",
        "twilio-sendgrid-account-setup",
        "twilio-sendgrid-deliverability-advisor",
        "twilio-sendgrid-email-send",
        "twilio-sendgrid-email-settings",
        "twilio-sendgrid-engagement-quality",
        "twilio-sendgrid-inbound-parse",
        "twilio-sendgrid-suppressions",
        "twilio-sendgrid-webhooks",
        "twilio-sms-send-message",
        "twilio-studio-flows",
        "twilio-taskrouter-routing",
        "twilio-verify-send-otp",
        "twilio-voice-conversation-relay",
        "twilio-voice-outbound-calls",
        "twilio-voice-twiml",
        "twilio-webhook-architecture",
        "twilio-whatsapp-manage-senders",
        "twilio-whatsapp-send-message",
    ),
    "figma": (
        "figma-code-connect",
        "figma-create-new-file",
        "figma-design-to-code",
        "figma-generate-design",
        "figma-generate-diagram",
        "figma-generate-library",
        "figma-generative-plugins",
        "figma-implement-motion",
        "figma-shaders",
        "figma-swiftui",
        "figma-use",
        "figma-use-figjam",
        "figma-use-motion",
        "figma-use-slides",
    ),
    "firecrawl": (
        "firecrawl",
        "firecrawl-agent",
        "firecrawl-crawl",
        "firecrawl-download",
        "firecrawl-interact",
        "firecrawl-map",
        "firecrawl-monitor",
        "firecrawl-parse",
        "firecrawl-scrape",
        "firecrawl-search",
    ),
    "glean": (
        "glean-catch-up",
        "glean-code-owners",
        "glean-codebase-context",
        "glean-dev-docs-guide",
        "glean-find-examples",
        "glean-find-expert",
        "glean-gleanrun",
        "glean-meeting-prep",
        "glean-onboarding",
        "glean-plan-prep",
        "glean-project-awareness",
        "glean-project-handoff",
        "glean-search",
        "glean-similar-code",
        "glean-skill-creation-guide",
        "glean-stakeholders",
        "glean-using-glean",
        "glean-using-glean-code",
        "glean-using-glean-productivity",
        "glean-verify-rfc",
    ),
    "mailgun": (
        "mailgun-address-validation",
        "mailgun-bounce-rate-explanation",
        "mailgun-bounce-suppression-analysis",
        "mailgun-campaign-preflight",
        "mailgun-cross-domain-reporting",
        "mailgun-deliverability-triage",
        "mailgun-domain-onboarding-dns-verification",
        "mailgun-engagement-analysis",
        "mailgun-inbound-routing-troubleshooting",
        "mailgun-mcp-troubleshooting",
        "mailgun-missing-email-investigation",
        "mailgun-platform-operator",
        "mailgun-post-send-analysis",
        "mailgun-sending-health-check",
        "mailgun-sending-template-qa",
    ),
    "ramp": (
        "ramp-agentic-purchase",
        "ramp-apply-to-ramp",
        "ramp-approval-dashboard",
        "ramp-book-flight",
        "ramp-browser-automation",
        "ramp-card-management",
        "ramp-manage-bills",
        "ramp-manage-procurement",
        "ramp-payment-lookup",
        "ramp-receipt-compliance",
        "ramp-spend-analysis",
        "ramp-submit-reimbursement",
        "ramp-transaction-cleanup",
        "ramp-vendor-document-upload",
    ),
    "salesforce": (
        "salesforce-account-context",
        "salesforce-account-plan",
        "salesforce-account-tiering",
        "salesforce-assign-target-to-sdr",
        "salesforce-calendar-events",
        "salesforce-call-follow-up",
        "salesforce-call-prep",
        "salesforce-close-plan",
        "salesforce-customer-health",
        "salesforce-customer-voice",
        "salesforce-daily-briefing",
        "salesforce-deal-advance-gap",
        "salesforce-deal-review",
        "salesforce-deal-signals",
        "salesforce-deal-slip-scenario",
        "salesforce-draft-outreach",
        "salesforce-event-invite-list",
        "salesforce-executive-movement",
        "salesforce-expansion-whitespace",
        "salesforce-find-internal-answer",
        "salesforce-forecast-narrative",
        "salesforce-handle-objection",
        "salesforce-hygiene-check",
        "salesforce-inbox-sweep",
        "salesforce-lead-triage",
        "salesforce-log-activity",
        "salesforce-pipeline-review",
        "salesforce-query-activity-history",
        "salesforce-renewal-radar",
        "salesforce-rep-context",  # allow-word: rep (upstream Salesforce skill slug)
        "salesforce-research-prospect",
        "salesforce-schedule-meeting",
        "salesforce-stakeholder-map",
        "salesforce-summarize-conversation-transcript",
        "salesforce-team-pipeline",
        "salesforce-using-display-widget",
        "salesforce-voice-profile",
        "salesforce-weekly-wrap",
        "salesforce-win-loss-review",
    ),
    "stripe": (
        "stripe-apps",
        "stripe-best-practices",
        "stripe-connect-recommend",
        "stripe-connect-required-verification-information",
        "stripe-directory",
        "stripe-docs",
        "stripe-metronome",
        "stripe-pay",
        "stripe-projects",
        "stripe-upgrade-stripe",
    ),
    **HOSTED_MCP_CONNECTOR_SKILLS,
}


@cache
def connector_skills() -> Mapping[str, str]:
    """Each connector skill's name with the connector that brings it: a bundled skill beyond the
    connector's guide, listed, like the guide, only while that connector is connected."""
    return MappingProxyType(
        {name: connector for connector, names in _CONNECTOR_SKILLS.items() for name in names}
    )


def _read_source_record(path: Path) -> dict[str, Any] | None:
    try:
        raw: Any = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return cast(dict[str, Any], raw) if isinstance(raw, dict) else None


def _template_category(record: dict[str, Any]) -> tuple[bool, str | None]:
    sources: Any = record.get("sources", [])
    if not isinstance(sources, list):
        return (False, None)
    is_template = False
    category: str | None = None
    for entry in cast(list[Any], sources):
        if (
            isinstance(entry, dict)
            and cast(dict[str, Any], entry).get("origin") == "template"
            and not cast(dict[str, Any], entry).get("merged")
        ):
            is_template = True
            raw_cat = cast(dict[str, Any], entry).get("category")
            if isinstance(raw_cat, str) and raw_cat.strip() and category is None:
                category = raw_cat.strip()
    return (is_template, category)


@lru_cache(maxsize=4)
def _bundled_source_index(
    root: Path,
) -> tuple[frozenset[str], Mapping[str, tuple[Path, ...]], Mapping[str, str]]:
    templates: set[str] = set()
    template_cats: dict[str, str] = {}
    replaces: dict[str, list[Path]] = {}
    if not root.is_dir():
        return frozenset(), MappingProxyType({}), MappingProxyType({})
    with os.scandir(root) as it:
        folders = sorted((Path(e.path) for e in it if e.is_dir(follow_symlinks=False)), key=str)
    for folder in folders:
        record = _read_source_record(folder / "SOURCE.json")
        if record is None:
            continue
        is_template, cat = _template_category(record)
        if is_template:
            templates.add(folder.name)
            if cat is not None:
                template_cats[folder.name] = cat
        replaced: Any = record.get("replaces", [])
        if isinstance(replaced, list):
            for old in cast(list[Any], replaced):
                if isinstance(old, str):
                    replaces.setdefault(old, []).append(folder)
    return (
        frozenset(templates),
        MappingProxyType({old: tuple(dirs) for old, dirs in replaces.items()}),
        MappingProxyType(template_cats),
    )


def replaced_by_index(root: Path) -> Mapping[str, tuple[Path, ...]]:
    """Cached map from retired skill name to the bundled skill folders whose SOURCE.json replaces
    it."""
    return _bundled_source_index(root)[1]


@cache
def template_skills() -> frozenset[str]:
    """The bundled Template skills: each package whose SOURCE.json names a marketplace template as a
    source of its own."""
    return _bundled_source_index(paths.bundled_skills_dir())[0]


@cache
def template_categories() -> Mapping[str, str]:
    """Role category from SOURCE.json for each bundled Template skill."""
    return _bundled_source_index(paths.bundled_skills_dir())[2]


# Internal Atlas mechanics hidden from the user-facing Skills catalog.
INTERNAL_RUNTIME_SKILLS: frozenset[str] = frozenset(
    {
        "about-atlas",
        "add-connector",
        "atlas-app-map",
        "canvas",
        "cloud-computer-desktop",
        "custom-connector-setup",
        "forget",
        "in-chat-forms",
        "learn-from-demonstration",
        "no-connector-fallback",
        "payment-check",
        "recent-changes",
        "send-on-behalf",
        "sign-in",
        "skill-authoring",
        "slides-executor",
        "unblock-research",
        "usage-review",
        "vault",
    }
)

_DOC_BRIEF_SKILLS: frozenset[str] = frozenset(
    {
        "docx",
        "documents",
        "generate-podcast",
        "meeting-brief",
        "meeting-write-up",
        "morning-brief",
        "pdf",
        "pptx",
        "slides",
        "spoken-audio",
        "text",
        "translation",
        "writing-routines",
        "xlsx",
    }
)

_EVERYDAY_SKILLS: frozenset[str] = frozenset(
    {
        "accommodation-booking",
        "event-tickets",
        "fitness-tracking",
        "flight-booking",
        "flight-tracking",
        "food-ordering",
        "grocery-shopping",
        "health-review",
        "home-search",
        "job-search",
        "mortgage-comparison",
        "music-discovery",
        "orders-and-returns",
        "place-discovery",
        "purchases",
        "restaurant-booking",
        "restaurant-recommendations",
        "rideshare",
        "scheduling",
        "shopping",
        "style-tryon",
        "subscription-management",
        "trip-planning",
        "trip-transport",
        "workout-planning",
    }
)


def _builtin_category(name: str) -> str:
    if name.startswith("playbook-"):
        return "Playbooks"
    if name in _DOC_BRIEF_SKILLS:
        return "Documents & Briefs"
    if name in _EVERYDAY_SKILLS:
        return "Everyday"
    return "Business & Research"


def skill_classification(
    name: str, *, origin: str, subagent_only: bool = False
) -> tuple[str, str | None]:
    """Classify a catalog skill for the Plugins > Skills UI."""
    if origin == "personal":
        return ("personal", None)
    if name in _connector_belongs():
        return ("connector", None)
    if subagent_only or name.startswith("site-") or name in INTERNAL_RUNTIME_SKILLS:
        return ("internal", None)
    if name in template_skills():
        return ("template", template_categories().get(name))
    return ("builtin", _builtin_category(name))


# Built-in core skills retained on Turn 1 even in compact semantic mode: every Grok Bot built-in
# core skill present in Atlas plus Atlas's own core runtime, file, and brief skills.
GROK_CORE_SKILLS: frozenset[str] = frozenset(
    {
        "accommodation-booking",
        "add-connector",
        "code-changes",
        "flight-booking",
        "food-ordering",
        "grocery-shopping",
        "in-chat-forms",
        "job-search",
        "learn-from-demonstration",
        "no-connector-fallback",
        "orders-and-returns",
        "purchases",
        "recent-changes",
        "restaurant-booking",
        "restaurant-recommendations",
        "rideshare",
        "scheduling",
        "send-on-behalf",
        "shopping",
        "sign-in",
        "skill-authoring",
        "slides",
        "source-control",
        "subscription-management",
        "usage-review",
        "voice",
    }
)

ATLAS_CORE_SKILLS: frozenset[str] = frozenset(
    {
        "about-atlas",
        "atlas-app-map",
        "canvas",
        "cloud-computer-desktop",
        "docx",
        "meeting-brief",
        "meeting-write-up",
        "morning-brief",
        "payment-check",
        "pdf",
        "pptx",
        "text",
        "unblock-research",
        "writing-routines",
        "xlsx",
    }
)


@cache
def core_skills() -> frozenset[str]:
    """Always-listed core skills: Grok Bot's built-in core, Atlas's own core runtime/file/brief
    skills, and the non-template `site-*` website playbooks."""
    templates = template_skills()
    site_playbooks = {
        folder.name
        for folder in paths.bundled_skills_dir().iterdir()
        if folder.is_dir() and folder.name.startswith("site-") and folder.name not in templates
    }
    return GROK_CORE_SKILLS | ATLAS_CORE_SKILLS | frozenset(site_playbooks)


@cache
def cut_first() -> frozenset[str]:
    """The skills whose descriptions an over-budget list cuts before any other's: Template skills
    and connector skills."""
    return template_skills() | frozenset(connector_skills())


@cache
def _connector_belongs() -> Mapping[str, str]:
    return MappingProxyType({**connector_guides(), **connector_skills()})


def listed(
    skills: list[catalog.Skill],
    connected: Collection[str],
    *,
    include_templates: bool = False,
) -> list[catalog.Skill]:
    """The skills a prompt lists: a connector guide (`connector_guides`) or connector skill
    (`connector_skills`) only while its connector is among `connected` (`connected_connectors`),
    and bundled role-template skills (`template_skills`) omitted by default so Turn 1 stays lean
    while every skill still loads by name, is found by `Skill(query=...)`, and is searched by
    per-turn semantic retrieval (`include_templates=True`)."""
    belongs = _connector_belongs()
    templates: frozenset[str] = frozenset() if include_templates else template_skills()
    return [
        s
        for s in skills
        if (s.name not in belongs or belongs[s.name] in connected)
        and (s.origin != "bundled" or s.name not in templates)
    ]


def connected_connectors(database: sqlite3.Connection) -> frozenset[str]:
    """The connectors the user has connected, as `connector_guides` and `connector_skills` name
    them: the provider of each of their connections (in any state, Atlas's own never), `sales_apis`
    once one of them is an app the shared app tools reach, both the category
    (`HostedPreset.connector`) and service id (`HostedPreset.service_id`) of each hosted MCP
    server they connected from the catalog, and `ANY_APP` once there is any of these."""
    providers = {connection.provider for connection in list_connections(database)}
    shared = {app.id for app in every_app()}
    presets = {preset.id: preset for preset in hosted.presets()}
    hosted_connected = {
        key
        for saved in custom_mcp.listing(database)
        if saved.preset_id in presets
        for key in (presets[saved.preset_id].connector, presets[saved.preset_id].service_id)
    }
    connected: set[str] = (
        providers | hosted_connected | ({"sales_apis"} if providers & shared else set())
    )
    return frozenset(connected | ({ANY_APP} if connected else set()))


def usage_guides(context: "ToolContext", providers: Iterable[str]) -> dict[str, str]:
    """Return logical guide names only when the effective package can actually be loaded."""
    providers = tuple(providers)
    if not providers or "Skill" not in context.catalog.offered:
        return {}
    skills = catalog.effective(
        catalog.catalog(context.catalog.offered, extra_roots=context.catalog.skill_roots)
    )
    counts = Counter(skill.name for skill in skills)
    available = {
        skill.name
        for skill in skills
        if skill.enabled and not skill.problem and counts[skill.name] == 1
    }
    return {
        provider: name
        for provider in providers
        if (name := "using-" + provider.replace("_", "-")) in available
    }


def usage_reference(context: "ToolContext", name: str, file_path: str) -> dict[str, str] | None:
    """Link an on-demand member only when the effective usable package actually contains it."""
    if "Skill" not in context.catalog.offered:
        return None
    try:
        skill = catalog.resolve(
            name, context.catalog.offered, extra_roots=context.catalog.skill_roots
        )
        catalog.safe_file(skill.directory, file_path)
    except ValueError:
        return None
    return {"name": name, "file_path": file_path}
