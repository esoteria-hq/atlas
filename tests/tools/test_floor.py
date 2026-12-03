"""The floor under the cards Always allow may carry out with no card (`floor.clear_of_floor`): a
change nobody else is told of, a calendar change telling few people and a plain change in one of
the user's apps are clear; deletes and cancellations, a raw Google request, an app change marked
for exact review and anything the floor can't name keep their card, and so does every card of a
tool that always asks (a purchase, a change in a money app), whose row offers no level."""

from typing import Any

from atlas.tools.action_decision.floor import clear_of_floor, kept_effect
from atlas.tools.registry import tools_where

type Json = dict[str, Any]


def _tool(name: str, arguments: Json | None = None, context: Json | None = None) -> Json:
    return {"tool": name, "arguments": arguments or {}, "context": context or {}}


def _custom_mcp(effect: str) -> Json:
    context = {"provider": "custom_mcp", "effect": {"kind": effect}, "requires_exact_review": True}
    return _tool("apps_api_call", {"action": "remove_lead"}, context)


def _meeting(action: str, attendees: list[str]) -> Json:
    return {"action": action, "title": "Acme pricing", "attendees": attendees}


def test_a_tool_that_always_asks_proposes_only_cards_the_floor_keeps() -> None:
    card_of = {"RequestCardPurchase": "finance.buy", "ProposeFinanceChange": "finance.write"}
    assert tools_where(lambda tool: tool.effects.always_asks) == set(card_of)
    assert not any(clear_of_floor(kind, {"amount": "1.00"}) for kind in card_of.values())


def test_a_change_nobody_else_is_told_of_is_clear() -> None:
    assert clear_of_floor("crm.change", {"record": "deal-1", "changes": {"stage": "Won"}})
    assert clear_of_floor("notes.append", {"note_id": "n1", "text": "Call back Friday"})


def test_a_calendar_change_telling_few_people_is_clear() -> None:
    assert clear_of_floor("calendar.change", _meeting("create", ["priya@acme.com"]))


def test_a_calendar_change_telling_many_people_keeps_its_card() -> None:
    guests = [f"guest{n}@acme.com" for n in range(11)]
    assert not clear_of_floor("calendar.change", _meeting("create", guests))


def test_cancelling_a_meeting_keeps_its_card() -> None:
    assert not clear_of_floor("calendar.change", _meeting("cancel", ["priya@acme.com"]))


def test_trashing_or_replacing_a_mac_file_keeps_its_card() -> None:
    assert clear_of_floor("tool.action", _tool("mac_file_change", {"action": "rename"}))
    assert not clear_of_floor("tool.action", _tool("mac_file_change", {"action": "trash"}))
    replaces = {"action": "move", "replace": True}
    assert not clear_of_floor("tool.action", _tool("mac_file_change", replaces))


def test_a_plain_app_change_that_sends_nothing_is_clear() -> None:
    plain = _tool("apps_api_call", {"action": "update_deal"}, {"provider": "pipedrive"})
    assert clear_of_floor("tool.action", plain)


def test_an_app_change_marked_for_exact_review_keeps_its_card() -> None:
    marked = {"provider": "hubspot", "requires_exact_review": True}
    assert not clear_of_floor("tool.action", _tool("apps_api_call", {}, marked))


def test_a_custom_mcp_tool_is_clear_only_when_its_effect_is_a_change() -> None:
    assert clear_of_floor("tool.action", _custom_mcp("change"))
    assert not clear_of_floor("tool.action", _custom_mcp("delete"))


def test_a_raw_google_request_keeps_its_card() -> None:
    assert not clear_of_floor("google.request", {"method": "tasks.tasks.insert", "body": {}})


def test_a_card_kind_or_tool_the_floor_cant_name_keeps_its_card() -> None:
    assert not clear_of_floor("something.new", {})
    assert not clear_of_floor("tool.action", _tool("made_up_tool"))


def test_taking_back_a_slack_message_keeps_its_card() -> None:
    assert not clear_of_floor("tool.action", _tool("DeleteSlackMessage", {"link": "https://x"}))


def test_a_slack_edit_keeps_its_card_when_it_tells_everyone_or_links_a_private_file() -> None:
    def edit(words: str) -> Json:
        return _tool("EditSlackMessage", {"link": "https://x", "text": words})

    assert clear_of_floor("tool.action", edit("Acme signs Thursday."))
    assert not clear_of_floor("tool.action", edit("<!here> Acme signs Thursday."))
    assert not clear_of_floor("tool.action", edit("Notes: https://docs.google.com/document/d/1"))


def test_a_slack_reaction_or_status_is_clear() -> None:
    assert clear_of_floor("tool.action", _tool("ReactToSlackMessage", {"emoji": "eyes"}))
    assert clear_of_floor("tool.action", _tool("SetSlackStatus", {"text": "Out"}))


def test_the_floor_names_the_kind_of_effect_that_keeps_a_card() -> None:
    assert kept_effect("tool.action", _tool("file_share", {"people": ["dana@acme.com"]})) == (
        "access_change"
    )
    assert kept_effect("instantly.send", {"people": 400}) == "many_people"
    deleted = _tool("DeleteSlackMessage", {"link": "https://acme.slack.com/archives/C1/p1"})
    assert kept_effect("tool.action", deleted) == "permanent"
    replaced = _tool("mac_file_change", {"action": "write", "path": "~/Acme.md", "replace": True})
    assert kept_effect("tool.action", replaced) == "permanent"
    assert kept_effect("calendar.change", {"action": "cancel"}) == "permanent"
    assert kept_effect("crm.change", {}) is None


def test_an_instantly_campaign_held_on_a_tool_card_is_kept_as_set_up_not_sent() -> None:
    """A list put into a paused campaign on a general tool card is kept as a campaign set up to
    email everyone, which its Launch card sends (.scratch/small-decisions/spec.md)."""
    made = _tool("CreateInstantlyCampaign", {"list": "pl_1", "name": "Germany"})

    assert not clear_of_floor("tool.action", made)
    assert kept_effect("tool.action", made) == "campaign_set_up"
    assert kept_effect("instantly.send", {"people": 400}) == "many_people"


def test_what_the_floor_keeps_for_another_reason_is_not_called_permanent() -> None:
    """A move to the Trash can be put back, and a send, a spend, a message telling everyone or an
    effect the floor can't name keeps its card for what it is, not because it can't be undone."""
    trash = _tool("mac_file_change", {"action": "trash", "path": "~/Acme.pdf"})
    assert kept_effect("tool.action", trash) is None
    assert kept_effect("email.send", {"to": [f"p{n}@acme.com" for n in range(12)]}) is None
    assert kept_effect("credits.spend", {"credits": 40}) is None
    told = _tool("EditSlackMessage", {"link": "https://x", "text": "<!here> Acme signs."})
    assert kept_effect("tool.action", told) is None
    assert kept_effect("tool.action", _custom_mcp("send")) is None
    assert kept_effect("tool.action", _tool("unknown_tool")) is None
