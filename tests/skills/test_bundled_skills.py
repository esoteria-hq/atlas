"""What the bundled skills tell Atlas of its own service: it runs only where a Profile is offered
it."""

from atlas.hosted_mcp_catalog import presets
from atlas.skills import catalog
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools.skill_guides import ANY_APP, connector_guides

OUTRIGHT = (
    "in this release",
    "does not offer atlas-funded",
    "unavailable until implemented",
    "are deferred",
)


def _guides() -> list[catalog.Skill]:
    return [s for s in catalog.catalog() if s.origin == "bundled" and s.name.startswith("using-")]


def test_each_connector_guide_is_listed_with_a_connector_atlas_knows() -> None:
    table = connector_guides()
    known = {*PROVIDER_NAMES, "sales_apis", ANY_APP, *(preset.connector for preset in presets())}
    shipped = {skill.name for skill in _guides()}

    assert sorted(set(table) - shipped) == []
    assert sorted(set(table.values()) - known) == []
    assert shipped - set(table) == set()


# Every using-* package's version, including using-github's review and persistent CLI-login rules
# and using-hosted-mcp-design's media recipes from proto-bot (no campaign route names a hosted
# design connector). Campaigns pin the version of their providers' guides
# (`campaign_skills.versions`), so a changed guide makes each running campaign report that its
# workflow changed: change a guide only on purpose, then update this (the tool names
# in them are the names now; their descriptions came to say when to load
# them, evals/skill_picking; using-github lost its can't-do line for merging, and
# sends code work to a coding job and a quick read to source-control; its checkout and push are
# only for the user's explicit ask; 44 hosted apps' guides took the plain names and short lines
# Connectors shows; using-business-address says the
# user changes the address in chat since Settings doesn't show it, a guide no campaign
# pins; using-github's and using-hosted-mcp-design's SOURCE.json kept only neutral facts, five
# hosted apps' guides linked their vendor's GitHub organisation, AirOps took the id `airops`, and
# the guides called a vendor's own skills and workflows that instead of "recovered", and the hosted
# apps' guides stopped pointing at a private evidence file, before the repository went public;
# using-google says Atlas may see only the files it made in Drive,
# docs/adr/2026-12-04-google-drive-is-the-files-atlas-makes-and-atlas-leaves-google-chat.md;
# using-google says Contacts, Tasks, Meet and Forms are there only on an account that granted
# them before,
# docs/adr/2026-12-08-connect-google-asks-for-gmail-calendar-and-drive-alone.md).
# using-monid guides Monid's first-class REST API connector and supersedes hosted MCP reference;
# Stackless retired the four atlas-own-service using-* guides; using-blitz guides Blitz's user
# API-key connector; using-treg guides Treg's first-class Research MCP connector and supersedes
# hosted MCP reference; using-microsoft adds Teams Graph admin-consent and separate-grant guidance
# and removes stray bridge wording; using-okta, using-gusto, using-docusign, using-x, and
# using-linkedin-publish guide the five launch demo connectors; using-datadog, using-pagerduty,
# using-aws, and updated using-intercom guide the Wave A1 Dev/Ops & Support connectors;
# using-bigquery, using-snowflake, using-shopify, using-google-analytics, using-google-ads, and
# using-meta-ads guide the Wave A2 & B Data Warehouse, Commerce, and Growth connectors;
# using-square, using-instagram, using-plaid, using-mixpanel, using-box, using-zoom,
# using-workday, and enabled using-fireflies and using-activecampaign guide the remaining #11
# connectors; using-google tells Atlas to open a known Google Doc, Sheet or Slides ID or link
# directly before asking for a link; using-connected-apps lets ordinary searches, reads, and
# single-record edits run straight from tool schemas and checks cross-app policy updates before
# writes; using-salesforce clarifies that RunAppAction raises exact action review automatically
# and should still be called for user-requested edits; using-google-search-console guides the
# read-only Google Search Console connector; hosted MCP guides refresh Superhuman Mail and add
# Browserless, Omneky, Shop by Razorpay, and Writer).
GUIDE_VERSIONS = "d16430df425efb26f600f076ae601b5987fe398b0419f9b8730e049102079544"


def test_the_skills_the_desktop_marks_by_name_are_shipped() -> None:
    """The names desktop/tests/renderer/skill-marks.test.ts gives a mark, a title or a kind."""
    shipped = {skill.name for skill in catalog.catalog() if skill.origin == "bundled"}

    assert {"prospecting", "stakeholder-map", "morning-brief", "crm-work"} <= shipped
