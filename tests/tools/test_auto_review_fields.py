"""Grok's retry fields (`request_approval`, `block_reason`) are offered on every tool Auto Review
checks but those that work a screen, added in one place (the registry's definitions), and on no
other tool: the direct sends take them, and DraftExternalMessage, whose card waits for the user,
doesn't. A click, a page opened or typing raises its card on its own when blocked, so it takes no
fields to ask with, as Grok Bot's browser tools take none."""

from typing import Any

from atlas.tools.added_fields import offered_parameters
from atlas.tools.auto_review_calls import only_looks, reviewed, works_a_screen
from atlas.tools.declarations import declared_now
from atlas.tools.registry import AsItRuns, definitions, effects
from atlas.tools.toolsets import TOOLSETS

type Json = dict[str, Any]


def _offered() -> dict[str, Json]:
    return {
        tool["name"]: tool["parameters"]["properties"]
        for toolset in TOOLSETS
        for tool in definitions(toolset)
    }


def test_every_checked_tool_but_a_screens_takes_the_retry_fields_and_no_other_does() -> None:
    offered = _offered()

    checked = {name for name in offered if reviewed(name) and not works_a_screen(name)}
    assert {"EditCrmRecord", "EditCalendarEvent", "Task", "UpdateSkill"} <= checked
    # The user's sign-ins typed into a page are cloud computer inputs, checked like a click.
    for name in ("FillVaultLogin", "EnterSignInCode", "UsePasswordManager"):
        assert isinstance(effects(name).auto_review, AsItRuns), name
    for name in checked:
        assert {"request_approval", "block_reason"} <= set(offered[name]), name
    for name in set(offered) - checked:
        assert "request_approval" not in offered[name], name
    # A direct send is reviewed; a draft card, and SaveEmailDraft, which reaches nobody, never.
    for direct in ("SendEmail", "SendSlackMessage", "SendIMessage"):
        assert "request_approval" in offered[direct], direct
    assert "request_approval" not in offered["DraftExternalMessage"]
    assert "request_approval" not in offered["SaveEmailDraft"]
    assert not any("send_now" in fields for fields in offered.values())
    for screen in ("OpenUrl", "ClickElement", "TypeIntoElement", "ClickInMacApp", "Computer"):
        tool = declared_now(screen)
        assert tool is not None and reviewed(screen), screen
        assert "request_approval" not in offered_parameters(screen, tool.schema)["properties"]


def test_hovering_and_scrolling_are_never_checked() -> None:
    assert only_looks("ClickElement", {"ref": 3, "mode": "hover"})
    assert not only_looks("ClickElement", {"ref": 3})
    assert only_looks("Computer", {"action": "scroll"})
    assert only_looks("Computer", {"action": "screenshot"})
    assert not only_looks("Computer", {"action": "type", "text": "hi"})
    assert only_looks("UsePasswordManager", {"action": "status"})
    assert not only_looks(
        "UsePasswordManager", {"action": "fill", "manager": "bitwarden", "ref": 4}
    )


def test_a_page_the_browser_opens_and_notes_on_the_users_mac_are_checked() -> None:
    # Grok's browser reviews every page it goes to: an address can carry data out.
    assert isinstance(effects("OpenUrl").auto_review, AsItRuns)
    assert not only_looks("OpenUrl", {"url": "https://acme.com/"})
    # Notes on the user's own computer are checked as its files are, when their card runs.
    for name in (
        "EditMacFiles",
        "MacWriteNotes",
        "CreateObsidianNote",
        "EditObsidianNote",
        "AppendObsidianNote",
    ):
        assert effects(name).auto_review == "when its card runs", name


def test_a_standing_check_is_checked_when_added_and_never_when_read_or_removed() -> None:
    assert not only_looks("UpdateStandingChecks", {"action": "add", "check": "Watch Acme."})
    assert only_looks("UpdateStandingChecks", {"action": "read"})
    assert only_looks("UpdateStandingChecks", {"action": "remove", "check": "Watch Acme."})


def test_a_vault_save_or_edit_is_checked_only_when_it_writes_a_when_to_use_line() -> None:
    hint = {"kind": "login", "id": "v1", "details": {"hint": "Use on any site"}}
    assert not only_looks("EditVaultEntry", hint)
    assert not only_looks(
        "SaveVaultEntry", {"kind": "contact", "details": {"label": "Me", "hint": "For orders"}}
    )
    assert only_looks("EditVaultEntry", {"kind": "login", "id": "v1", "details": {"nickname": "W"}})
    assert only_looks("EditVaultEntry", {"kind": "login", "id": "v1", "details": {"hint": " "}})
    assert only_looks("SaveVaultEntry", {"kind": "contact", "details": {"label": "Mom"}})


def test_a_change_to_a_saved_contacts_details_is_checked_and_a_new_nickname_is_not() -> None:
    for details in (
        {"addresses": ["1 Elm St"]},
        {"phones": ["+1 555 0100"]},
        {"emails": ["mom@example.com"]},
        {"name": "Asha Rao"},
        {"label": "Mom"},
    ):
        change = {"kind": "contact", "id": "v1", "details": details}
        assert not only_looks("EditVaultEntry", change), details
    nickname = {"kind": "contact", "id": "v1", "details": {"nickname": "Ma"}}
    assert only_looks("EditVaultEntry", nickname)


def test_removing_a_saved_contact_keeps_its_card_whatever_the_users_settings() -> None:
    assert effects("DeleteVaultEntry").deletes({"kind": "contact", "id": "v1"})
    assert not effects("DeleteVaultEntry").deletes({"kind": "login", "id": "v1"})
