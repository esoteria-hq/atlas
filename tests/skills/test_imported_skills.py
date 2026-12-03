"""Imported skills follow the shared import rules (`import_rules.json`, spec
`.scratch/skills-upgrade/spec.md`), each imported plugin skill is a connector skill of
a connector Atlas has, and the eleven campaign-pinned packages stay byte-identical, since any
change to them re-plans live campaigns."""

import hashlib
import json
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.hosted_mcp_catalog import presets
from atlas.skills import catalog
from atlas.store.connections import PROVIDER_NAMES
from atlas.tools.campaign_skills import NAMES
from atlas.tools.skill_guides import connector_skills, cut_first
from tests.skills import import_checks
from tests.skills.import_checks import (
    REPLACED_BY_TEMPLATE,
    has_capability,
    imported_files,
    markers,
    problems,
    rules,
    template_skills,
)

FIRST_BATCH = {
    "add-connector",
    "no-connector-fallback",
    "sign-in",
    "in-chat-forms",
    "skill-authoring",
    "learn-from-demonstration",
    "canvas",
    "unblock-research",
    "vault",
}

ERRANDS_AND_WORK = {
    "accommodation-booking",
    "flight-booking",
    "food-ordering",
    "grocery-shopping",
    "job-search",
    "orders-and-returns",
    "purchases",
    "restaurant-booking",
    "restaurant-recommendations",
    "rideshare",
    "shopping",
    "subscription-management",
    "scheduling",
    "send-on-behalf",
}

TRAVEL_HOME_HEALTH_AND_MEDIA = {
    "trip-planning",
    "flight-tracking",
    "trip-transport",
    "event-tickets",
    "place-discovery",
    "marketplaces",
    "financial-planning",
    "mortgage-comparison",
    "home-search",
    "style-tryon",
    "fitness-tracking",
    "health-review",
    "workout-planning",
    "generate-podcast",
    "spoken-audio",
    "music-discovery",
    "media-library",
    "image-search",
}

SITE_GUIDES = {
    "site-air-canada",
    "site-airbnb",
    "site-alaska",
    "site-allegiant",
    "site-american-airlines",
    "site-bestbuy",
    "site-booking",
    "site-costco",
    "site-craigslist",
    "site-delta",
    "site-doordash",
    "site-ebay",
    "site-etsy",
    "site-expedia",
    "site-facebook-marketplace",
    "site-fedex",
    "site-frontier",
    "site-google-flights",
    "site-instacart",
    "site-jetblue",
    "site-linkedin",
    "site-luma",
    "site-marriott",
    "site-opentable",
    "site-realtor",
    "site-redfin",
    "site-resy",
    "site-southwest",
    "site-target",
    "site-united",
    "site-ups",
    "site-usps",
    "site-zillow",
}

# The imported selling and finance skills, `lifecycle-email` being the customer-outreach one.
SELLING_AND_FINANCE = {
    "business-finance",
    "advertising-campaigns",
    "social-publishing",
    "social-content-performance",
    "store-operations",
    "smb-product-shots",
    "lifecycle-email",
}

# The campaign packages on main at the rebase, preserved byte for byte by this import;
# lead-qualification's changed on purpose when leadsworth's text replaced it (template ticket 2),
# nine more when template skills were merged into them (template ticket 3), and ten when the
# tool names in them were rewritten to the names now (harness v2 ticket 13); cold-outreach's and
# seller-context's changed again when first-touch-drafts folded into cold-outreach and
# seller-context's description said what it is for (2026-11-03 verification, issue 64), and
# warm-outreach's when an Open item came to be closed, never resolved
# (docs/adr/2026-11-03-open-items-are-written-only-as-blocks.md), and nine when their
# descriptions came to say when to load them (evals/skill_picking). A running campaign notices
# a changed version through `campaign_skills.unchanged`.
PINNED_VERSIONS = {
    "account-research": "9bbb112c0a046030eeded1c9140aa34d74863c8946c3c7dbd54b6ba9ea329781",
    "campaign": "036a55ff5672151de5e2a38baf510230a665f6b906928961f1df285cf0ec3160",
    "campaign-review": "02bc317e03b678bcbbef65f7fa4f3dac0e94f9ad477edc1fbb64310a6e388c67",
    "cold-outreach": "935046ff14de010bed702aafcb92bffa827ba7fd737d2b1b0e1d3fbc12c4b223",
    "crm-work": "e20d11d15ce52e3e71ba80a094a7c0d884d4cdc574eb57cb2de4c7ac420570ff",
    "lead-qualification": "867a1189577512b4e7c4516ba7cb68b1a321cae698abde585f37d7e147f02f76",
    "proactive-sales": "abacf110b806f3d4785defcdfe45d8652512f41e456ab96b11a135f525a709f7",
    "prospecting": "5947b9b9467e28bddf88c273b7e931a252277452c07fcbad54d38de72c54f7cf",
    "reply-handling": "6e109e175c351cf03de61aa8f7053e934bffe64e0d53e6201d6da5f51e1ecf59",
    "seller-context": "3f0257ea72fe0d23a19d5e172b501d47c336df2f5cbbfc85812580868362eee7",
    "warm-outreach": "32944b40f74f5087be0f11d1c92ddf7a5defb86b6dc0e6d65fc98d49e48c0614",
}


# The plugin skills for Notion (plugin 404-notion-workspace) and Slack (674-slack).
NOTION_PLUGIN = {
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
}
SLACK_PLUGIN = {
    "slack-api",
    "slack-block-kit",
    "slack-cli",
    "slack-create-slack-app",
    "slack-docs",
    "slack-messaging",
    "slack-search",
    "slack-test-slack-app",
}


def _bundled() -> list[catalog.Skill]:
    return [s for s in catalog.catalog() if s.origin == "bundled"]


def _imported() -> list[catalog.Skill]:
    return [s for s in _bundled() if imported_files(s.directory) is not None]


def test_every_imported_package_loads_and_follows_the_import_rules() -> None:
    imported = _imported()
    names = {s.name for s in _bundled()}

    assert FIRST_BATCH | ERRANDS_AND_WORK | SITE_GUIDES | SELLING_AND_FINANCE | {
        "using-github"
    } <= {s.name for s in imported}
    assert {s.name for s in imported} >= TRAVEL_HOME_HEALTH_AND_MEDIA
    assert {s.name: s.problem for s in imported if s.problem} == {}
    found = {s.name: problems(s.directory, names) for s in imported}
    assert {name: found[name] for name in found if found[name]} == {}


def _plugins() -> dict[str, str]:
    """Each bundled plugin skill with the plugin it came from."""
    return {
        s.name: entry["plugin"]
        for s in _imported()
        for entry in json.loads((s.directory / "SOURCE.json").read_text())["sources"]
        if entry.get("origin") == "grok-plugin"
    }


def test_every_plugin_skill_is_a_connector_skill_of_a_connector_atlas_has() -> None:
    plugins = _plugins()
    table = connector_skills()
    known = {*PROVIDER_NAMES, "sales_apis", *(preset.connector for preset in presets())}

    assert set(plugins) >= NOTION_PLUGIN | SLACK_PLUGIN
    assert {plugins[name] for name in NOTION_PLUGIN} == {"404-notion-workspace"}
    assert {plugins[name] for name in SLACK_PLUGIN} == {"674-slack"}
    # The table lists exactly the plugin packages, each with a connector Atlas has.
    assert set(table) == set(plugins)
    assert {table[name] for name in NOTION_PLUGIN} == {"notion"}
    assert {table[name] for name in SLACK_PLUGIN} == {"slack"}
    assert set(table.values()) <= known
    # A plugin's skills all come with one connector.
    connectors: dict[str, set[str]] = {}
    for name, plugin in plugins.items():
        connectors.setdefault(plugin, set()).add(table[name])
    assert {plugin: c for plugin, c in connectors.items() if len(c) > 1} == {}


def test_every_skill_of_a_built_connectors_plugin_is_imported_as_captured() -> None:
    capture = json.loads(Path(__file__).with_name("plugin_skills.json").read_text())
    expected = {
        (plugin, skill): files
        for plugin, record in capture["plugins"].items()
        for skill, files in record["skills"].items()
    }
    # A file left out (`not_copied`, over the skill scan's size) is still recorded with its hash.
    imported = {
        (entry["plugin"], entry["skill"]): (
            s.name,
            entry["sha256"]
            | {name: kept["sha256"] for name, kept in entry.get("not_copied", {}).items()},
        )
        for s in _imported()
        for entry in json.loads((s.directory / "SOURCE.json").read_text())["sources"]
        if entry.get("origin") == "grok-plugin"
    }
    table = connector_skills()

    assert sorted(set(expected) - set(imported)) == []
    assert sorted(set(imported) - set(expected)) == []
    # Each records exactly the captured files and hashes, and comes with the plugin's connector.
    assert {key: imported[key][1] for key in imported} == {key: expected[key] for key in imported}
    assert {key: table.get(imported[key][0]) for key in imported} == {
        key: capture["plugins"][key[0]]["connector"] for key in imported
    }


def test_all_57_twilio_plugin_skills_come_with_twilio() -> None:
    twilio = {name for name, plugin in _plugins().items() if plugin == "9105-twilio-developer-kit"}

    assert len(twilio) == 57
    assert {connector_skills()[name] for name in twilio} == {"twilio"}


def test_every_site_guide_runs_its_page_scripts_with_browser_run_code() -> None:
    guides = [s for s in _bundled() if s.name in SITE_GUIDES]
    lines = [
        (s.name, line.strip())
        for s in guides
        for line in (s.directory / "SKILL.md").read_text().splitlines()
    ]
    # A line that is only a script sits in a reference block below a step naming the tool.
    steps = [
        (name, line)
        for name, line in lines
        if "async (page) =>" in line and not line.startswith("async (page)")
    ]

    assert len(guides) == len(SITE_GUIDES)
    assert len(steps) >= 10
    # browser_run_code runs them (docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md);
    # in-page JavaScript, which it refuses, stays out of them.
    assert [
        s.name for s in guides for _, said in markers(s.directory) if said == "running page scripts"
    ] == []
    assert [(name, line[:60]) for name, line in lines if "dispatchEvent(" in line] == []


def test_the_missing_capabilities_are_one_fixed_list() -> None:
    where: dict[str, list[str]] = {capability: [] for capability in rules()["capabilities"]}
    for skill in _imported():
        for _, capability in markers(skill.directory):
            # A line naming what Atlas has is a problem the import rules' test fails on.
            if not has_capability(capability):
                where.setdefault(capability, []).append(skill.name)

    print("\nWhat imported skills say Atlas can't do yet:")
    for capability, skills in where.items():
        print(f"- {capability}: {', '.join(sorted(set(skills))) or 'no skill marks it yet'}")
    assert set(where) == set(rules()["capabilities"])


# What the mapping table names for the imported canvas tools and kit, now that Atlas has its own.
CANVAS_TOOLS = (
    "WriteCanvas, EditCanvas, ReadCanvas and ListCanvases, and the atlas/canvas kit "
    "(useCanvasTheme, CanvasTheme)"
)


def test_a_package_breaking_the_rules_is_caught(tmp_path: Path) -> None:
    folder = tmp_path / "sloppy"
    (folder / "references").mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        "---\nname: sloppy\ndescription: A process\n---\n"
        "Save it with todo.write.\n"
        "Atlas can't do this step yet: teleporting\n"
        "List the tools with GetMcpTools.\n"
        "Follow the `purchases` skill, then the `pdf` skill (missing).\n"
        "Read `references/kit.md` and [the notes](references/notes.md).\n"
        "Its [setup](references/notes.md#setup) beats [the old one](references/old.md#setup).\n"
        "See https://docs.example.com/billing/scripts/prorations and .xcassets/Colors.xcassets.\n"
        "Attach [the file](sandbox://workspace/a.mp3) and [Open in Overcast]({links.overcast}).\n"
        "Take a Screenshot, Read the shop skill from your catalog, then call Task.\n"
        "Never paste a link.\n"
    )
    (folder / "references" / "notes.md").write_text("Notes.")
    (folder / "SOURCE.json").write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "origin": "grok-bot",
                        "path": "managed/sloppy/SKILL.md",
                        "files": ["SKILL.md", "references/gone.md"],
                    }
                ]
            }
        )
    )
    (folder / "CHANGES.md").write_text(
        "# Changes\n\n## Deleted\n\n- Never paste a link. False here.\n"
        '- "Never paste a link." — Atlas pastes none.\n'
    )

    assert sorted(problems(folder, {"pdf", "sloppy"})) == sorted(
        [
            "SOURCE.json lists references/gone.md, which the package lacks",
            "SOURCE.json: managed/sloppy/SKILL.md has no pr",
            "SOURCE.json: managed/sloppy/SKILL.md has no product version or capture date",
            "SOURCE.json: managed/sloppy/SKILL.md doesn't say it is a proprietary capture with no "
            "licence grant",
            "CHANGES.md: a deletion gives no quoted text and reason: '- Never paste a link. False "
            "here.'",
            "CHANGES.md: deleted text is still there: 'Never paste a link.'",
            "SKILL.md: can't-do line names unknown capability 'teleporting'",
            "SKILL.md: names 'todo.write'; Atlas's name is TodoWrite",
            "SKILL.md: names 'GetMcpTools'; Atlas's name is GetDynamicTools, CallDynamicTool, the "
            "using-<app> guide",
            "SKILL.md: skill purchases doesn't resolve and isn't marked (missing)",
            "SKILL.md: skill pdf is marked missing but exists",
            "SKILL.md: file references/kit.md doesn't resolve and isn't marked (missing)",
            "SKILL.md: file references/old.md doesn't resolve and isn't marked (missing)",
            "SKILL.md: names 'sandbox://'; Atlas's name is PublishFile, then the file on a "
            "MEDIA: line",
            "SKILL.md: names 'workspace/'; Atlas's name is the cloud computer's work folder: "
            "work/ for a file tool, ~/ or $HOME/ in a shell command (HOME is work/)",
            "SKILL.md: names 'from your catalog'; Atlas's name is Skill",
        ]
    )


def test_a_kit_name_joined_to_the_next_word_is_caught_and_a_missing_kit_stays_only_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A made-up kit: its names, and its live pages, which Atlas lacks.
    kit = {"imported": "the Acme kit", "atlas": CANVAS_TOOLS, "names": ["Acme", "AcmeTheme"]}
    live = {
        "imported": "Acme's live pages",
        "missing": "the live page kit",
        "names": ["acme/canvas"],
    }
    real = rules()
    monkeypatch.setattr(
        import_checks, "rules", lambda: {**real, "mapping": [*real["mapping"], kit, live]}
    )
    folder = tmp_path / "kit"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        "---\nname: kit\ndescription: A page\n---\nTake AcmeTheme from acme/canvas.\n"
    )
    (folder / "SOURCE.json").write_text(
        json.dumps(
            {
                "licence": "Proprietary capture, no licence grant.",
                "sources": [
                    {
                        "origin": "grok-bot",
                        "pr": 1,
                        "path": "kit/SKILL.md",
                        "captured": "2026-10-27",
                        "files": ["SKILL.md"],
                    }
                ],
            }
        )
    )
    (folder / "CHANGES.md").write_text("# Changes\n\n## Deleted\n\nNothing was deleted.\n")

    assert sorted(problems(folder, set())) == [
        "SKILL.md: names 'Acme'; Atlas's name is " + CANVAS_TOOLS,
        "SKILL.md: names 'AcmeTheme'; Atlas's name is " + CANVAS_TOOLS,
        "SKILL.md: names 'acme/canvas' with no can't-do line for 'the live page kit'",
    ]

    # The live page kit is still missing: marked, its name stays.
    marked = "Atlas can't do this step yet: the live page kit\nImport from acme/canvas.\n"
    (folder / "SKILL.md").write_text("---\nname: kit\ndescription: A page\n---\n" + marked)

    assert problems(folder, set()) == []


def test_a_file_link_resolves_beside_its_file_past_an_anchor_or_in_a_skill_it_names(
    tmp_path: Path,
) -> None:
    for skill in ("guide", "other"):
        (tmp_path / skill / "references").mkdir(parents=True)
        (tmp_path / skill / "references" / "notes.md").write_text("Notes.\n")
    folder = tmp_path / "guide"
    (folder / "SKILL.md").write_text(
        "---\nname: guide\ndescription: A process\n---\n"
        "See [gotchas](references/notes.md#gotchas) and the transcripts/year count.\n"
        "Read the `other` skill (`references/notes.md`) and the `other` skill's "
        "`references/gone.md`.\n"
        "Rules live in `references/`, one per `references/*.md`; cite [the page](link) or "
        "[the template](https://github.com/acme/kit/blob/main/templates/start.md).\n"
    )
    (folder / "references" / "notes.md").write_text(
        "Back to [the steps](../SKILL.md#steps); see [theirs](../../other/references/notes.md).\n"
    )
    (folder / "SOURCE.json").write_text(
        json.dumps(
            {
                "licence": "Proprietary capture, no licence grant.",
                "sources": [
                    {
                        "origin": "grok-bot",
                        "pr": 1,
                        "path": "guide/",
                        "captured": "2026-10-27",
                        "files": ["SKILL.md", "references/notes.md"],
                    }
                ],
            }
        )
    )
    (folder / "CHANGES.md").write_text("# Changes\n\n## Deleted\n\nNothing was deleted.\n")

    assert problems(folder, {"guide", "other"}) == [
        "SKILL.md: file references/gone.md doesn't resolve and isn't marked (missing)"
    ]


def _plugin_package(
    root: Path, name: str, skill: str, body: str, files: dict[str, str], sha256: dict[str, str]
) -> Path:
    """A plugin package in `root`: SKILL.md with `body`, the other `files` as given, and a
    SOURCE.json recording `sha256` as the capture's hashes."""
    folder = root / name
    folder.mkdir()
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: A process\n---\n{body}")
    for member, text in files.items():
        (folder / member).parent.mkdir(parents=True, exist_ok=True)
        (folder / member).write_text(text)
    (folder / "SOURCE.json").write_text(
        json.dumps(
            {
                "licence": "Proprietary capture, no licence grant.",
                "sources": [
                    {
                        "origin": "grok-plugin",
                        "plugin": "404-notion-workspace",
                        "skill": skill,
                        "pr": 166,
                        "path": f"404-notion-workspace/skills/{skill}/",
                        "captured": "2026-10-27",
                        "files": sorted({"SKILL.md", *sha256}),
                        "sha256": sha256,
                    }
                ],
            }
        )
    )
    (folder / "CHANGES.md").write_text("# Changes\n\n## Deleted\n\nNothing was deleted.\n")
    return folder


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_a_plugin_package_breaking_the_plugin_rules_is_caught(tmp_path: Path) -> None:
    _plugin_package(tmp_path, "notion-tasks-build", "tasks-build", "Build it.", {}, {})
    sloppy = _plugin_package(
        tmp_path,
        "sloppy",
        "sync",
        "Run `scripts/sync.mjs`, then `scripts/tidy.py`, then follow `tasks-build`.\n"
        "Ask with AskUserQuestion through the Notion MCP server.\n",
        {
            "scripts/sync.mjs": "console.log(1)\n",
            "scripts/tidy.py": "print(1)\n",
            "scripts/extra.sh": "echo 1\n",
        },
        {"scripts/sync.mjs": _sha("console.log(0)\n"), "scripts/tidy.py": _sha("print(1)\n")},
    )

    assert sorted(problems(sloppy, {"sloppy", "notion-tasks-build"})) == sorted(
        [
            "sloppy isn't a connector skill: skill_guides.connector_skills names no connector "
            "for it",
            "SOURCE.json gives no sha256 for SKILL.md",
            "scripts/sync.mjs isn't byte-identical to the capture",
            "scripts/extra.sh isn't in the capture SOURCE.json lists",
            "scripts/sync.mjs: RunSkillHelper doesn't run .mjs helpers and no can't-do line says"
            " so",
            "SKILL.md: names 'AskUserQuestion'; Atlas's name is SendToUser (type widget)",
            "SKILL.md: names 'Notion MCP'; Atlas's name is Atlas's Notion tools (SearchNotion, "
            "ReadNotionPage, ListNotionBlocks, FindNotionRows, CreateNotionPage, "
            "AppendNotionPage, EditNotionPage; the using-notion skill)",
            "SKILL.md: names `tasks-build`, the plugin's name for notion-tasks-build",
        ]
    )


def test_a_plugin_package_is_named_for_its_connector(tmp_path: Path) -> None:
    misnamed = _plugin_package(tmp_path, "notion-search", "find", "Find it.", {}, {})
    (misnamed / "SOURCE.json").write_text(
        (misnamed / "SOURCE.json").read_text().replace('"plugin": "404-notion-workspace", ', "")
    )

    assert sorted(problems(misnamed, {"notion-search"})) == [
        "SOURCE.json gives no sha256 for SKILL.md",
        "SOURCE.json: 404-notion-workspace/skills/find/ names no plugin",
        "notion-search is the notion plugin skill find, so its name is notion-find",
    ]


def test_a_package_importing_nothing_is_not_held_to_the_rules(tmp_path: Path) -> None:
    folder = tmp_path / "ours"
    folder.mkdir()
    (folder / "SKILL.md").write_text("---\nname: ours\ndescription: A process\n---\nAcme.")
    (folder / "SOURCE.json").write_text(json.dumps({"sources": [{"repo": "anthropic"}]}))

    assert imported_files(folder) is None


def test_the_campaign_pinned_packages_are_byte_identical() -> None:
    root = paths.bundled_skills_dir()

    assert {name: catalog.package_version(root / name) for name in NAMES} == PINNED_VERSIONS


def test_the_selling_and_finance_skills_replace_atlas_own() -> None:
    bundled = {s.name: s for s in _bundled()}
    lifecycle = (bundled["lifecycle-email"].directory / "SKILL.md").read_text()
    source = json.loads((bundled["lifecycle-email"].directory / "SOURCE.json").read_text())

    assert {"reconciliation", "invoice-collections", "paid-marketing", "social-content"}.isdisjoint(
        bundled
    )
    assert source["sources"][0]["skill"].startswith("customer-outreach ")
    assert "# Customer Outreach" in lifecycle
    assert "List membership alone is not consent." in lifecycle
    # The pinned cold-outreach still points at lifecycle-email by name, and that name resolves.
    cold = (bundled["cold-outreach"].directory / "SKILL.md").read_text()
    assert "lifecycle-email for a requested nurture/customer sequence" in cold


# The plugin skills for Glean, Mailgun, Figma, Ramp, Stripe and Firecrawl: how many each
# plugin brings and the connector that lists them.
SECOND_BATCH = {
    "734-glean": ("glean", 19),
    "58732520-glean-dev-docs": ("glean", 1),
    "53566285-mailgun-cursor": ("mailgun", 15),
    "657-figma": ("figma", 14),
    "32766883-ramp": ("ramp", 14),
    "408-stripe": ("stripe", 10),
    "789-firecrawl": ("firecrawl", 10),
}


def test_the_second_batch_of_plugin_skills_comes_with_their_connectors() -> None:
    plugins = _plugins()
    table = connector_skills()
    found: dict[str, tuple[set[str], int]] = {}
    for name, plugin in plugins.items():
        if plugin in SECOND_BATCH:
            connectors, count = found.get(plugin, (set(), 0))
            found[plugin] = (connectors | {table[name]}, count + 1)

    assert found == {
        plugin: ({connector}, count) for plugin, (connector, count) in SECOND_BATCH.items()
    }
    # Ramp's capture holds its MIT licence, which its packages name and the notices carry.
    ramp = json.loads((paths.bundled_skills_dir() / "ramp-book-flight" / "SOURCE.json").read_text())
    assert ramp["sources"][0]["licence"] == "MIT"
    assert ramp["sources"][0]["licence_from"].startswith("32766883-ramp/licenses/0-LICENSE")


def _template_manifest() -> list[dict[str, Any]]:
    return json.loads(Path(__file__).with_name("template_skills.json").read_text())["skills"]


def _template_entries() -> list[tuple[str, dict[str, Any]]]:
    """Each bundled package's marketplace sources: the skill it is, or a skill merged into it."""
    return [
        (s.name, entry)
        for s in _imported()
        for entry in json.loads((s.directory / "SOURCE.json").read_text())["sources"]
        if entry.get("origin") == "grok-template"
    ]


def _template_sources() -> dict[str, dict[str, Any]]:
    """Each bundled Template skill with its marketplace source; a skill merged into another
    package (`merged`) doesn't make that package a Template skill."""
    return {name: entry for name, entry in _template_entries() if not entry.get("merged")}


def _targets(into: str | list[str] | None) -> set[str | None]:
    """The packages a merge went into: one name, or a list for a skill split between two."""
    return set(into) if isinstance(into, list) else {into}


def test_the_template_skills_are_imported_as_decided() -> None:
    decided = _template_manifest()
    sources = _template_sources()
    bundled = {s.name for s in _bundled()}
    landed = {e["name"]: (e["template"], e["skill"]) for e in decided if e["outcome"] == "import"}

    # Every skill of the 88 templates in scope has one outcome (spec.md, Solution; import-bot's
    # three memory skills wait for the memory import). Coding agents ticket 15 brought in the
    # Engineering and Product bots' skills and the Nightly Audit Engineer's routine, and merged
    # QA bot's post-merge routine.
    assert Counter(e["outcome"] for e in decided) == {
        "import": 237,
        "merge": 73,
        "wait": 12,
        "leave": 124,
    }
    assert sorted(set(landed) - bundled) == []
    # Exactly the decided imports ship, so nothing waiting or left out does.
    assert {name: (e["template"], e["skill"]) for name, e in sources.items()} == landed
    # Each merge is recorded in the package it went into (or each of them, when `into` lists
    # several), and nothing else is merged.
    merges = {
        (e["template"], e["skill"]): _targets(e["into"]) for e in decided if e["outcome"] == "merge"
    }
    merged: dict[tuple[str, str], set[str]] = {}
    for name, e in _template_entries():
        if e.get("merged"):
            merged.setdefault((e["template"], e["skill"]), set()).add(name)
    assert merged == merges


def test_template_skills_replace_nine_atlas_skills() -> None:
    bundled = {s.name: s for s in _bundled()}
    sources = _template_sources()

    assert set(REPLACED_BY_TEMPLATE).isdisjoint(bundled)
    assert {
        name: json.loads((bundled[name].directory / "SOURCE.json").read_text()).get("replaces")
        for name in REPLACED_BY_TEMPLATE.values()
    } == {new: [old] for old, new in REPLACED_BY_TEMPLATE.items()}
    # lead-qualification keeps its name, which campaigns select it by, with leadsworth's text.
    qualification = bundled["lead-qualification"].directory
    assert (sources["lead-qualification"]["template"], sources["lead-qualification"]["skill"]) == (
        "leadsworth",
        "Score and qualify leads",
    )
    assert "A is worth a same-day reply" in (qualification / "SKILL.md").read_text()
    assert sorted(path.name for path in qualification.iterdir()) == [
        "CHANGES.md",
        "SKILL.md",
        "SOURCE.json",
    ]
    # No bundled skill sends the model to a removed one ("the <name> skill", "the `<name>` skill").
    named = [
        (skill.name, old)
        for skill in bundled.values()
        for file in skill.directory.rglob("*.md")
        if file.name != "CHANGES.md"
        for old in REPLACED_BY_TEMPLATE
        if re.search(rf"(?<![\w-])`?{old}`? skill", file.read_text())
    ]
    assert named == []


def test_flora_helpers_match_the_captured_code_and_use_run_skill_helper() -> None:
    helpers = {
        "houseplant-care-card": (
            "scripts/render.py",
            "fe5e12ac70cdf41f031e3c86ccebc31011fbcfe0526622b851ac3afba127f48c",
        ),
        "private-houseplant-journal": (
            "scripts/generate_journal.py",
            "80dc11319ced2955ae68bdc477498cf31911a72b2d2370a7a989082cf8d2148a",
        ),
    }
    for name, (script, digest) in helpers.items():
        folder = Path(__file__).parents[2] / "skills" / name
        assert hashlib.sha256((folder / script).read_bytes()).hexdigest() == digest, name
        instructions = (folder / "SKILL.md").read_text()
        assert f"`{script}` with RunSkillHelper" in instructions, name
        assert "```python" not in instructions, name


def test_a_template_script_changed_from_its_code_block_is_caught(tmp_path: Path) -> None:
    folder = tmp_path / "houseplant-care-card"
    shutil.copytree(paths.bundled_skills_dir() / "houseplant-care-card", folder)
    (folder / "scripts" / "render.py").write_text("print('edited')\n")

    assert "scripts/render.py isn't byte-identical to the template's code block" in problems(
        folder, {"houseplant-care-card"}
    )


def test_a_template_package_without_its_creator_or_category_is_caught(tmp_path: Path) -> None:
    folder = tmp_path / "call-scorecard"
    shutil.copytree(paths.bundled_skills_dir() / "call-scorecard", folder)
    record = json.loads((folder / "SOURCE.json").read_text())
    del record["sources"][0]["creator"]
    record["sources"][0]["category"] = "Gaming"
    (folder / "SOURCE.json").write_text(json.dumps(record))

    found = problems(folder, {"call-scorecard"})

    assert any("has no creator" in p for p in found)
    assert any("names no Template skill category" in p for p in found)


def test_an_over_budget_list_cuts_first_every_template_skill_and_connector_skill() -> None:
    # `instruction_parts.skill_list` keeps every other skill's description whole the longest.
    assert cut_first() == frozenset(template_skills()) | frozenset(connector_skills())
    assert {"account-tiering", "notion-tasks-build"} <= cut_first()
    assert (
        not {"business-finance", "scheduling", "using-hubspot", "account-management"} & cut_first()
    )
