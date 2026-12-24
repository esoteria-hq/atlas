"""The areas of the user's business Atlas's work belongs to, as the Work section shows them, and the
tables that place work in one: the starters by area (`work_area_starters.json`, each start's words
proven by the skill-picking eval, `tests/test_work_area_starters.py`) and the area of each business
category an app is of. "Area" alone means a code area in the engine (`registry_<area>.py`), so this
type is `WorkArea`; on the wire the field is `area`. A leaf, so every layer may import it."""

import json
from pathlib import Path
from typing import Literal, NotRequired, Protocol, TypedDict

type WorkArea = Literal["make", "sales", "marketing", "finance", "operations"]

# Each work area's label and focus sentence, shared with the harness Task note.
AREA_DESCRIPTIONS: dict[WorkArea, tuple[str, str]] = {
    "make": ("Make", "Decks, documents, sheets, pictures, canvases, and tools."),
    "sales": ("Sales", "Deals, outreach, prospecting, and buyer follow-ups."),
    "marketing": ("Marketing", "Plans, content, campaigns, and competitor reads."),
    "finance": ("Finance", "Cash forecast, spend tracking, invoices, and books."),
    "operations": ("Operations", "Open items, vendors, scheduling, and routines."),
}

# An app's business category, as Connectors groups apps by what they are for.
type AppCategory = Literal[
    "communication",
    "sales",
    "marketing",
    "finance",
    "productivity",
    "support",
    "operations",
    "hr",
    "research",
    "data",
    "design",
    "engineering",
    "automation",
]


class Starter(TypedDict):
    """Words that start a kind of work in an area, resting on one skill (by its name)."""

    area: WorkArea
    id: str
    skill: str
    kind: str
    title: str
    say: str
    whole: bool
    ends: NotRequired[list[str]]
    acts: bool
    needs: NotRequired[AppCategory]
    app: NotRequired[str]
    mark: NotRequired[str]
    # The day it came to Atlas (YYYY-MM-DD), so a start new to Atlas is new to every user. The
    # first 50 are dated 2026-11-13, the day the desktop's table they came from was last checked.
    added_at: str


STARTERS: tuple[Starter, ...] = tuple(
    json.loads(Path(__file__).with_name("work_area_starters.json").read_text())["starters"]
)

_SKILL_AREAS: dict[str, WorkArea] = {starter["skill"]: starter["area"] for starter in STARTERS}

# Domain skills outside the starter table whose work belongs to one area. Provider-named skills
# (`using-<app>`, `<app>-*`) resolve through the app's business category in `work_area_rules`.
EXTRA_SKILL_AREAS: dict[str, WorkArea] = {
    # Sales
    "account-management": "sales",
    "account-research": "sales",
    "account-signals-refresh": "sales",
    "build-a-deal-proof-one-pager": "sales",
    "build-the-account-list": "sales",
    "build-the-lead-ledger": "sales",
    "call-scorecard": "sales",
    "campaign": "sales",
    "campaign-review": "sales",
    "contact-ranking": "sales",
    "crm-update-proposal": "sales",
    "crm-work": "sales",
    "crm-writeback": "sales",
    "deal-management": "sales",
    "dedupe-against-your-pipeline": "sales",
    "discovery-question-bank": "sales",
    "draft-outreach": "sales",
    "ebr-deck": "sales",
    "merge-duplicate-leads": "sales",
    "pipeline-health-report": "sales",
    "reply-handling": "sales",
    "sales-enablement": "sales",
    "using-blitz": "sales",
    "using-sales-apis": "sales",
    # Marketing
    "activecampaign-automation-builder": "marketing",
    "activecampaign-campaign-strategist": "marketing",
    "activecampaign-deliverability-advisor": "marketing",
    "ad-and-creative-analysis": "marketing",
    "ad-launch-gate": "marketing",
    "ad-review-sheet": "marketing",
    "ad-spend-watch": "marketing",
    "airtable-marketing-ops": "marketing",
    "build-campaign-shells": "marketing",
    "competitor-churn": "marketing",
    "competitor-feature-matrix": "marketing",
    "competitor-mail-read": "marketing",
    "competitor-newsletter-signup": "marketing",
    "competitor-product-walk": "marketing",
    "competitor-site-snapshot": "marketing",
    "competitor-teardown": "marketing",
    "competitor-x-watch": "marketing",
    "content-and-social-cadence": "marketing",
    "copy-learn-from-shipped": "marketing",
    "copy-review": "marketing",
    "delegate-a-marketing-task": "marketing",
    "draft-copy": "marketing",
    "draft-for-a-channel": "marketing",
    "keyword-and-question-research": "marketing",
    "landing-page-and-offer-watch": "marketing",
    "landing-page-from-brief": "marketing",
    "launch-check-in": "marketing",
    "launch-plan": "marketing",
    "launch-retro": "marketing",
    "lay-out-the-case-study": "marketing",
    "marketing-brief-out": "marketing",
    "marketing-strategy-read": "marketing",
    "messaging-matrix": "marketing",
    "page-audit-and-refresh-plan": "marketing",
    "read-an-ad-platform-export": "marketing",
    "run-the-case-study-pipeline": "marketing",
    "run-the-spend-and-performance-check": "marketing",
    "testimonials-and-pull-quotes": "marketing",
    "weekly-ad-review": "marketing",
    "weekly-competitor-brief": "marketing",
    "weekly-market-brief": "marketing",
    "weekly-marketing-report": "marketing",
    "weekly-search-report": "marketing",
    "weekly-visibility-brief": "marketing",
    "weekly-x-recap": "marketing",
    "write-a-case-study": "marketing",
    "writer-content-brief": "marketing",
    # Finance
    "answer-a-spend-question": "finance",
    "bids-and-budgets": "finance",
    "build-spend-inventory": "finance",
    "check-budget-pace": "finance",
    "payment-check": "finance",
    "set-spend-targets": "finance",
    "subscription-management": "finance",
    # Operations
    "build-the-event-brief": "operations",
    "build-the-hiring-tracker": "operations",
    "candidate-message-drafts": "operations",
    "contract-review": "operations",
    "customer-service": "operations",
    "day-of-checklist": "operations",
    "draft-vendor-counter": "operations",
    "interviewer-coaching": "operations",
    "interviewer-prep-packet": "operations",
    "late-shipment-follow-up": "operations",
    "new-hire-setup": "operations",
    "office-ops-ledger": "operations",
    "orders-and-returns": "operations",
    "schedule-an-interview-loop": "operations",
    "store-operations": "operations",
    "task-management": "operations",
    "vendor-and-venue-tracker": "operations",
    "weekly-facilities-digest": "operations",
    # Make
    "build-the-recap-deck": "make",
    "canvas": "make",
    "deck-brand-kit": "make",
    "documents": "make",
    "docx": "make",
    "frontend-design": "make",
    "google-docs": "make",
    "google-sheets": "make",
    "google-slides": "make",
    "html-report": "make",
    "pdf": "make",
    "pitch-deck-coach": "make",
    "pptx": "make",
    "slides-executor": "make",
    "spoken-audio": "make",
    "update-one-slide": "make",
    "video-cut-and-render": "make",
    "video-delivery-check": "make",
    "video-edit-plan": "make",
    "video-tools": "make",
    "xlsx": "make",
}

# Starter skills that set work up rather than do it, so loading one says nothing of the work's
# area: every chat that makes a routine loads writing-routines (Operations' start), and the
# routine's runs take that chat's area.
_SETS_UP_WORK = frozenset({"writing-routines"})

_HOSTED_MCP_SKILL_PREFIX = "using-hosted-mcp-"


def area_of_skill(name: str) -> WorkArea | None:
    """The area `name` belongs to from starters, domain skills, or hosted MCP category skills;
    None when no static rule matches."""
    if name in _SETS_UP_WORK:
        return None
    if area := _SKILL_AREAS.get(name) or EXTRA_SKILL_AREAS.get(name):
        return area
    if name.startswith(_HOSTED_MCP_SKILL_PREFIX):
        hosted_cat = HOSTED_CATALOG_CATEGORIES.get(name.removeprefix(_HOSTED_MCP_SKILL_PREFIX))
        return CATEGORY_AREAS.get(hosted_cat) if hosted_cat else None
    return None


# The category of the apps on each shelf of Connectors.
SHELF_CATEGORIES: dict[str, AppCategory] = {
    "mail_and_calendar": "communication",
    "chat": "communication",
    "crm": "sales",
    "find_people": "sales",
    "outreach": "marketing",
    "finance": "finance",
    "docs": "productivity",
    "projects": "productivity",
    "code": "engineering",
    "research": "research",
    "automation": "automation",
}

# An app whose category isn't its shelf's, or that is on no shelf (Messages on the user's Mac),
# by its id.
APP_CATEGORIES: dict[str, AppCategory] = {
    "imessage": "communication",
    "figma": "design",
    "canva": "design",
    "gamma": "design",
    "miro": "design",
    "clay": "sales",
    "theirstack": "sales",
    "storeleads": "sales",
    "coresignal": "sales",
    "linear": "productivity",
    "zoho_desk": "support",
    "twilio": "communication",
    "whatsapp_business": "communication",
    "agentmail": "communication",
    "okta": "operations",
    "gusto": "hr",
    "docusign": "operations",
    "x": "marketing",
    "linkedin_publish": "marketing",
    "datadog": "engineering",
    "pagerduty": "engineering",
    "aws": "engineering",
    "intercom": "support",
    "bigquery": "data",
    "snowflake": "data",
    "google_analytics": "data",
    "google_search_console": "data",
    "shopify": "marketing",
    "google_ads": "marketing",
    "meta_ads": "marketing",
    "square": "finance",
    "instagram": "marketing",
    "plaid": "finance",
    "mixpanel": "data",
    "box": "productivity",
    "zoom": "communication",
    "workday": "hr",
}

# A hosted app's category (`hosted_mcp_catalog.json`): its own, by its preset's or service's id,
# else its catalog category's (`hosted_category`).
HOSTED_APP_CATEGORIES: dict[str, AppCategory] = {
    "airops": "marketing",
    "athenahq": "marketing",
    "profound": "marketing",
    "ryze-ai": "marketing",
    "migma": "marketing",
    "nitrosend": "marketing",
    "omneky": "marketing",
    "qrstuff-mcp-server": "marketing",
    "fast-io": "productivity",
    "allo": "communication",
    "speko": "communication",
    "listen-labs": "research",
    "usertesting": "research",
    "tubealfred-youtube": "research",
    "pi-security": "engineering",
    "githits": "engineering",
    "readme": "engineering",
    "tinyfish": "automation",
    "atlan": "data",
    "flexport": "operations",
    "freightright": "operations",
    "envoy": "operations",
    "raisely": "finance",
    "aleph": "finance",
    "daloopa": "finance",
    "monid": "research",
    "sp-global": "finance",
    "you--you-finance": "finance",
    "revenuecat": "finance",
    "beehiiv": "marketing",
    "brevo": "marketing",
    "buffer": "marketing",
    "clickfunnels": "marketing",
    "customer-io": "marketing",
    "kit": "marketing",
    "klaviyo": "marketing",
    "mailerlite": "marketing",
    "postiz": "marketing",
    "zernio": "marketing",
    "ahrefs": "marketing",
    "semrush": "marketing",
    "webflow": "marketing",
    "wix": "marketing",
    "wordpress-com": "marketing",
    "plain": "support",
    "kapa": "support",
    "ashby": "hr",
    "greenhouse": "hr",
    "workable": "hr",
    "windmill-hr": "hr",
    "upwork": "hr",
    "feishu": "communication",
    "lark": "communication",
    "basecamp": "productivity",
    "smartsheet": "productivity",
    "excalidraw": "design",
    "cloudinary--cloudinary-asset-mgmt": "design",
    "cloudinary--cloudinary-env-config": "design",
    "cloudinary--cloudinary-smd": "design",
    "context7": "engineering",
    "context-dev": "engineering",
    "postman": "engineering",
    "prisma": "engineering",
}
HOSTED_CATALOG_CATEGORIES: dict[str, AppCategory] = {
    "communications": "communication",
    "sales": "sales",
    "research": "research",
    "productivity": "productivity",
    "data": "data",
    "design": "design",
    "engineering": "engineering",
    "automation": "automation",
}


class HostedApp(Protocol):
    """A hosted app as the catalog lists it (`hosted_mcp_catalog.HostedPreset`)."""

    @property
    def id(self) -> str: ...
    @property
    def service_id(self) -> str: ...
    @property
    def category(self) -> str: ...


def hosted_category(app: HostedApp) -> AppCategory:
    """The business category of a hosted app: the one place both its cards' area and Connectors'
    shelf for it are read from (`mcp.catalog` sends it as each preset's `business`)."""
    return (
        HOSTED_APP_CATEGORIES.get(app.id)
        or HOSTED_APP_CATEGORIES.get(app.service_id)
        or HOSTED_CATALOG_CATEGORIES.get(app.category)
        or "productivity"
    )


# The area whose apps are of each category. Communication is no area's: work in mail, calendar
# and chat finds its area by the person it is with.
CATEGORY_AREAS: dict[AppCategory, WorkArea] = {
    "design": "make",
    "engineering": "operations",
    "sales": "sales",
    "marketing": "marketing",
    "finance": "finance",
    "productivity": "operations",
    "operations": "operations",
    "support": "operations",
    "hr": "operations",
}

# The area of work with a person, by their Rolodex relationship.
RELATIONSHIP_AREAS: dict[str, WorkArea] = {
    "client": "sales",
    "prospect": "sales",
    "vendor": "operations",
}
