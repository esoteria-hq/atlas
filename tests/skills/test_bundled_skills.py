"""What the bundled skills tell Atlas of its own service: whether a Profile is offered it is that
Profile's (its prompt and tools say), so no bundled skill or reference calls it unavailable
outright, and each that speaks of it says it runs only where it is offered. Each connector guide
is listed with a connector Atlas knows, and no guide's package changed under a running campaign."""

import hashlib
import re
from pathlib import Path

from atlas import paths
from atlas.hosted_mcp_catalog import presets
from atlas.skills import catalog
from atlas.store.connections import PROVIDER_NAMES
from atlas.tool_names import current_names
from atlas.tools.skill_guides import ANY_APP, connector_guides

# How skills said Atlas's own service was unavailable before it could be offered.
OUTRIGHT = (
    "in this release",
    "does not offer atlas-funded",
    "unavailable until implemented",
    "are deferred",
)
STACKLESS_TOOLS = {"ProposeSalesQuote", "SaveBusinessAddress", "FindProspectCompanies"}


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
    # A skill offered whatever the Profile (no tools of Atlas's own service required).
    everywhere = {s.name for s in bundled if not current_names(s.requires_tools) & STACKLESS_TOOLS}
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
    # "Use CheckDocument to recheck the published id" had Atlas draw and look at every page of a
    # file it had just written a second time (.scratch/verification-2026-11-03/issues/49).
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
    # Listed whatever is connected: Atlas's own service's, whose tools come only while it is on.
    assert shipped - set(table) == {
        "using-atlas-lookups",
        "using-atlas-mailboxes",
        "using-business-address",
        "using-sales-quotes",
    }


# Every using-* package's version, including using-github's review and persistent CLI-login rules
# and template ticket 4 (using-hosted-mcp-design took in proto-bot's media recipes; no campaign
# route names a hosted design connector). Campaigns pin the version of their providers' guides
# (`campaign_skills.versions`), so a changed guide makes each running campaign report that its
# workflow changed: change a guide only on purpose, then update this (harness v2 ticket 13
# rewrote the tool names in them to the names now; their descriptions came to say when to load
# them, evals/skill_picking; using-github lost its can't-do line for merging, coding agents
# ticket 13, and sends code work to a coding job and a quick read to source-control, ticket 07;
# its checkout and push are only for the user's explicit ask, ticket 30; 44 hosted apps' guides
# took the plain names and short lines Connectors shows, V38; using-business-address says the
# user changes the address in chat since Settings doesn't show it, a guide no campaign
# pins; using-github's and using-hosted-mcp-design's SOURCE.json kept only neutral facts, five
# hosted apps' guides linked their vendor's GitHub organisation, AirOps took the id `airops`, and
# the guides called a vendor's own skills and workflows that instead of "recovered", and the hosted
# apps' guides stopped pointing at a private evidence file, before the repository went public;
# using-google says Atlas may see only the files it made in Drive,
# docs/adr/2026-12-04-google-drive-is-the-files-atlas-makes-and-atlas-leaves-google-chat.md).
GUIDE_VERSIONS = "cb4801460e8d08e8ed428fd8f62b8e0d9d0bfd9b191bd49673c2ba9dd3bff9d9"


def test_no_connector_guide_package_changed() -> None:
    versions = sorted(f"{skill.name} {skill.version}" for skill in _guides())

    assert hashlib.sha256("\n".join(versions).encode()).hexdigest() == GUIDE_VERSIONS


def test_a_new_deck_follows_the_slides_workflow_with_the_user() -> None:
    # The slides and slides-executor skills: the main agent settles the outline and the
    # look with the user, a knowledgeWork Subagent builds the deck phase by phase by the
    # executor, and each phase's slides are checked.
    skills = {s.name: s for s in catalog.catalog() if s.origin == "bundled"}
    parent = catalog.read_member(skills["slides"].directory, "SKILL.md").decode()
    child = catalog.read_member(skills["slides-executor"].directory, "SKILL.md").decode()
    steps = ["### 4. Outline. Then stop.", "### 6. Family", "### 7. Storyboard", "### 8. Build"]

    assert [parent.index(step) for step in steps] == sorted(parent.index(step) for step in steps)
    assert "read the `slides-executor` skill and follow it" in parent
    # Atlas's default is a file in Atlas, and it leans to action: no question about the app
    # before the outline when the user named none (PR #262's review).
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
    # Asked for an EBR and a recap deck, Atlas built each in one shot: the EBR's brief told its
    # Subagent "This is a one-shot build: no outline approval", and the recap's that the user had
    # seen the slide text, though the user never asked for one shot (PR #262's run).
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
    # Seen live in PR #262's re-review: two of three outlines left out Google Slides; "use your
    # own style" skipped the storyboard's approval; every chat opened with "building the deck
    # now"; a builder reported a pass its check didn't give, and the chat said nothing of it.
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
    """The model writes a Canvas from `references/sdk-reference.md` alone, so each function the
    kit exports to a Canvas (`atlas/canvas`, desktop/src/canvas/kit/index.ts) is listed there."""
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
