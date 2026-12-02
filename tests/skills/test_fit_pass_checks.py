"""The import checks the fit pass leans on (`.scratch/skills-fit-atlas/spec.md`): CHANGES.md
records additions and replacements, a can't-do line never names something Atlas has, Grok's
`installed` answers read `connected`, and two copies of one Grok skill never ship together."""

import json
from pathlib import Path

from atlas.skills import catalog
from atlas.tool_names import current_names
from atlas.tools.registry import registered_names
from tests.skills.import_checks import bundle_problems, has_capability, problems, rules


def _package(root: Path, body: str, changes: str = "") -> Path:
    """A Grok Bot package in `root` that follows every rule but what `body` and `changes` add."""
    folder = root / "fit"
    folder.mkdir()
    (folder / "SKILL.md").write_text(f"---\nname: fit\ndescription: A process\n---\n{body}")
    (folder / "SOURCE.json").write_text(
        json.dumps(
            {
                "licence": "Proprietary capture, no licence grant.",
                "sources": [
                    {
                        "origin": "grok-bot",
                        "pr": 1,
                        "path": "fit/SKILL.md",
                        "captured": "2026-10-29",
                        "files": ["SKILL.md"],
                    }
                ],
            }
        )
    )
    (folder / "CHANGES.md").write_text(
        "# Changes\n\n## Deleted\n\nNothing was deleted.\n" + changes
    )
    return folder


def test_changes_records_additions_and_replacements_that_hold(tmp_path: Path) -> None:
    folder = _package(
        tmp_path,
        "Keep the mail.\nArchive it with RunGoogleMethod.\nUse the new route.\n",
        "\n## Added\n\n"
        "- Atlas frontmatter (`name`, `description`).\n"
        '- "Archive it with RunGoogleMethod." — Atlas archives through the connector.\n'
        '- "Ring the user first." — Atlas says what it will do.\n'
        '- "Ring them."\n'
        "\n## Replaced\n\n"
        '- "Delete the mail." → "Keep the mail." — Atlas never deletes mail.\n'
        '- "Use the old route." → "Use the newer route." — Atlas has the newer one.\n'
        '- "Use the new route." → "Keep the mail." — Atlas keeps mail.\n'
        "- Swapped the route for Atlas's.\n",
    )

    assert sorted(problems(folder, {"fit"})) == sorted(
        [
            "CHANGES.md: added text isn't there: 'Ring the user first.'",
            "CHANGES.md: an addition gives no quoted text and reason: '- \"Ring them.\"'",
            "CHANGES.md: replacement text isn't there: 'Use the newer route.'",
            "CHANGES.md: replaced text is still there: 'Use the new route.'",
            "CHANGES.md: a replacement gives no quoted old and new text and reason: "
            '"- Swapped the route for Atlas\'s."',
        ]
    )


def test_a_cant_do_line_naming_what_atlas_has_names_its_route(tmp_path: Path) -> None:
    folder = _package(
        tmp_path,
        "Atlas can't do this step yet: webhook triggers\nWake on a post.\n"
        "Atlas can't do this step yet: sending an iMessage\nText them.\n"
        "Atlas can't do this step yet: sign-ins\nSign in.\n"
        "Atlas can't do this step yet: the password vault\nFill the saved login.\n"
        "Atlas can't do this step yet: Microsoft Teams chats\nPost in Teams.\n"
        "Atlas can't do this step yet: CLI sign-ins on the cloud computer\nRun gh auth login.\n",
    )

    assert sorted(problems(folder, {"fit"})) == sorted(
        [
            "SKILL.md: can't-do line names 'webhook triggers', which Atlas has: a routine on "
            "the custom.webhook source (`UpdateRoutine` action create with an event trigger of "
            "source custom.webhook); the user sets up and verifies its signed delivery in the "
            "routine's sheet",
            "SKILL.md: can't-do line names 'sending an iMessage', which Atlas has: "
            "DraftExternalMessage, on its card (SearchIMessages and ReadIMessageConversation "
            "read the "
            "conversation first)",
            "SKILL.md: can't-do line names 'sign-ins', which Atlas has: the sign-in order "
            "(atlas/tools/sign_in_order.py): already signed in, a Vault login "
            "(ListVaultEntries, then "
            "FillVaultLogin with its fill references), a connected password manager "
            "(UsePasswordManager), an emailed code or link (EnterSignInCode), the Secure Form "
            "(RequestUserForm), and Take over (RequestTakeOver) last, resuming after the "
            "user's Hand back",
            "SKILL.md: can't-do line names 'the password vault', which Atlas has: "
            "ListVaultEntries, "
            "SaveVaultEntry and EditVaultEntry for the user's saved logins and contact details; "
            "FillVaultLogin types a login by its fill references, never seen; "
            "UsePasswordManager for "
            "1Password or Bitwarden; the Secure Form (RequestUserForm, "
            "RemapSecureFormFields) for a "
            "value no saved login has",
            "SKILL.md: can't-do line names 'Microsoft Teams chats', which Atlas has: "
            "SearchMicrosoftMethods, then RunMicrosoftMethod (the using-microsoft skill)",
            "SKILL.md: can't-do line names 'CLI sign-ins on the cloud computer', which Atlas "
            "has: the CLI's own login in the terminal, started in the background, with "
            "RequestTakeOver handing the user its code, password or approval; any CLI stays "
            "signed in for every later task",
        ]
    )


def test_what_atlas_has_never_overlaps_the_fixed_list_and_names_real_routes() -> None:
    has = rules()["capabilities_atlas_has"]
    skills = {s.name for s in catalog.catalog() if s.origin == "bundled"}

    assert set(has) >= {
        "webhook routines",
        "iMessage",
        "seeing made files",
        "Google Tasks, Forms and Slides",
        "Microsoft To Do, OneNote, Teams and mail folders",
        "Apple Notes",
        "Jira and Confluence",
        "Slack file sharing",
        "Outlook attachments",
        "sign-ins",
        "the Vault",
        "Pay cards",
        "deleting a skill the user made",
    }
    # Every capability still in the fixed list is one Atlas really lacks.
    assert {c: has_capability(c) for c in rules()["capabilities"] if has_capability(c)} == {}
    assert {name: has_capability(name) for name in has} == {name: name for name in has}
    assert {
        name: sorted(current_names(entry.get("tools", [])) - registered_names())
        for name, entry in has.items()
        if current_names(entry.get("tools", [])) - registered_names()
    } == {}
    assert {
        name: sorted(set(entry.get("skills", [])) - skills)
        for name, entry in has.items()
        if set(entry.get("skills", [])) - skills
    } == {}


def test_the_fixed_list_holds_the_gaps_the_audits_found() -> None:
    assert {
        "unsubscribing from mail",
        "revising a saved draft",
        "changing a repeating calendar series from one occurrence on",
        "personal WhatsApp sends",
        "deleting an Open item",
        "a flight-status feed",
        "Shopify admin",
        "helpers that start helpers",
        "saved cards",
    } <= set(rules()["capabilities"])
    assert "webhook triggers" not in rules()["capabilities"]
    # Voice memos and connected voice apps shipped (2026-11-03 verification, issue 72).
    assert "text-to-speech" in rules()["capabilities_atlas_has"]
    # The Vault shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md);
    # only its cards, which it never holds, stay a gap.
    assert "the password vault" not in rules()["capabilities"]


def test_grok_installed_answers_read_connected(tmp_path: Path) -> None:
    folder = _package(
        tmp_path, "- **`installed=yes`**: don't reinstall.\n- **`installed=no`**: connect it.\n"
    )

    assert sorted(problems(folder, {"fit"})) == [
        "SKILL.md: names 'installed=no'; Atlas's name is connected=no (AskToConnect's search mode)",
        "SKILL.md: names 'installed=yes'; Atlas's name is connected=yes (AskToConnect's "
        "search mode)",
    ]


def test_routines_and_writing_routines_never_ship_together() -> None:
    bundled = {s.name for s in catalog.catalog() if s.origin == "bundled"}

    assert bundle_problems({"routines", "writing-routines", "sign-in"}) == [
        "routines and writing-routines both ship; Atlas keeps one copy of Grok's routines "
        "skill, writing-routines"
    ]
    assert bundle_problems({"routines", "sign-in"}) == []
    assert bundle_problems(bundled) == []
