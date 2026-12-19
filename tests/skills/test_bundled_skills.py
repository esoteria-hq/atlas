"""What the bundled skills tell Atlas of its own service: it runs only where a Profile is offered
it."""

import hashlib
import re
from pathlib import Path

from atlas import paths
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


def test_no_bundled_skill_calls_atlas_own_service_unavailable_outright() -> None:
    bundled = [s for s in catalog.catalog() if s.origin == "bundled"]
    said = {
        (skill.name, member): catalog.read_member(skill.directory, member).decode().lower()
        for skill in bundled
        for member in catalog.members(skill.directory)
        if member.endswith(".md")
    }
    said["README", "README.md"] = (paths.bundled_skills_dir() / "README.md").read_text().lower()

    outright = sorted(name for name, text in said.items() if any(o in text for o in OUTRIGHT))
    assert outright == []
    everywhere = {s.name for s in bundled}
    speaking = [
        name
        for name, text in said.items()
        if name[0] in everywhere and "atlas's own service" in text
    ]
    assert speaking
    assert [n for n in speaking if "where it is offered for this user" not in said[n]] == []


def test_the_office_skills_say_once_that_the_file_stays_in_atlas_unless_asked() -> None:
    skills = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}
    said = {
        name: catalog.read_member(skills[name].directory, "SKILL.md").decode()
        for name in ("xlsx", "docx", "pptx")
    }

    assert {name: text.count("stays in Atlas") for name, text in said.items()} == {
        "xlsx": 1,
        "docx": 1,
        "pptx": 1,
    }
    assert all("save_to_drive" in text and "edits that same file" in text for text in said.values())


def test_the_file_skills_say_writedocuments_result_is_its_files_check() -> None:
    pairing = [
        s
        for s in catalog.catalog()
        if s.origin == "bundled" and "CheckDocument" in s.requires_tools
    ]
    said = {s.name: catalog.read_member(s.directory, "SKILL.md").decode() for s in pairing}

    assert {"docx", "pdf", "pptx", "text", "xlsx"} <= said.keys()
    assert [name for name, text in said.items() if "recheck" in text] == []
    assert [
        name for name, text in said.items() if "its result is that file's check" not in text
    ] == []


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
# and should still be called for user-requested edits).
GUIDE_VERSIONS = "35129076f803e95979963ad10f332b6ed87ea0ac45defcbf540adea394b6cb0b"


def test_no_connector_guide_package_changed() -> None:
    versions = sorted(f"{skill.name} {skill.version}" for skill in _guides())

    assert hashlib.sha256("\n".join(versions).encode()).hexdigest() == GUIDE_VERSIONS, (
        "a connector guide changed: each running campaign that pins it (campaign_skills.versions)"
        " will report that its workflow changed. Change a guide only on purpose, then update"
        " GUIDE_VERSIONS"
    )


def test_a_new_deck_follows_the_slides_workflow_with_the_user() -> None:
    skills = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}
    parent = catalog.read_member(skills["slides"].directory, "SKILL.md").decode()
    child = catalog.read_member(skills["slides-executor"].directory, "SKILL.md").decode()
    steps = ["### 4. Outline. Then stop.", "### 6. Family", "### 7. Storyboard", "### 8. Build"]

    assert [parent.index(step) for step in steps] == sorted(parent.index(step) for step in steps)
    assert "read the `slides-executor` skill and follow it" in parent
    assert skills["slides"].description.endswith(
        "If they did not name a platform, build it in Atlas."
    )
    assert "ask which one before you outline" not in parent
    assert skills["slides-executor"].subagent_only and not skills["slides"].subagent_only
    assert "Task" in skills["slides"].requires_tools
    for phase in ("family", "storyboard", "build", "fix", "finish"):
        assert f"## The `{phase}` phase" in child
    assert "## Layout variety" in child and "## Render and check" in child
    deck = skills["pptx"]
    for template in ("templates/light.pptx", "templates/dark.pptx"):
        assert template in child
        assert catalog.read_member(deck.directory, template)[:2] == b"PK"


def test_a_skill_that_builds_a_deck_by_slides_keeps_its_stops() -> None:
    skills = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}
    builders = {
        name: catalog.read_member(skill.directory, "SKILL.md").decode()
        for name, skill in skills.items()
        if "by the `slides` skill" in catalog.read_member(skill.directory, "SKILL.md").decode()
    }
    parent = catalog.read_member(skills["slides"].directory, "SKILL.md").decode()

    assert {"ebr-deck", "three-whys", "build-the-recap-deck"} <= set(builders)
    for name, said in builders.items():
        assert "Only their own words" in said and "stop" in said, name
        assert f"`{name}`" in parent.partition("## Just make it")[2].partition("## ")[0], name


def test_the_deck_skills_keep_the_user_told_and_the_stops_held() -> None:
    skills = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}
    parent = catalog.read_member(skills["slides"].directory, "SKILL.md").decode()
    child = catalog.read_member(skills["slides-executor"].directory, "SKILL.md").decode()
    outline = parent.partition("### 4. Outline. Then stop.")[2].partition("### ")[0]
    storyboard = child.partition("## The `storyboard` phase")[2].partition("## ")[0]

    assert "Google Slides" in outline
    assert "An answer to one stop is not one shot" in parent.partition("## Just make it")[2]
    assert "never say that you are building the deck" in parent
    assert "Never say that the deck passed its checks when they failed" in parent
    assert "Never report a pass that the check did not give" in child
    assert "leaves the placeholder that it will fill `[]`" in storyboard


def test_the_canvas_kit_reference_lists_every_block_the_kit_exports() -> None:
    kit = Path(__file__).resolve().parents[2] / "desktop" / "src" / "canvas" / "kit"
    index = (kit / "index.ts").read_text()
    modules = re.findall(r'^export \* from "\./(\w+)";', index, re.MULTILINE)
    named = re.findall(r"^export \{ (\w+) \} from", index, re.MULTILINE)
    exported = {
        name
        for module in modules
        for name in re.findall(
            r"^export function (\w+)", (kit / f"{module}.tsx").read_text(), re.MULTILINE
        )
    } | set(named)
    reference = (paths.bundled_skills_dir() / "canvas/references/sdk-reference.md").read_text()

    unlisted = [
        name
        for name in sorted(exported)
        if not re.search(rf"<{name}(?:[>< ]|$)|\b{name}(?:<[^>]*>)?\(", reference, re.MULTILINE)
    ]

    assert len(exported) > 50 and unlisted == []
