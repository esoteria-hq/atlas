"""Each kind's heading from its card's own fields, for a card Atlas gave none."""

from collections.abc import Callable
from email.utils import parseaddr

from atlas import files_computer
from atlas.api.contracts.approval_bodies import (
    AppActionCardBody,
    AppLaunchCardBody,
    CalendarCardBody,
    CampaignCardBody,
    CreditSpendCardBody,
    CrmCardBody,
    EmailCardBody,
    NoteCardBody,
    PurchaseCardBody,
    RequestCardBody,
    RuleCardBody,
    SlackCardBody,
    TextCardBody,
    ToolActionCardBody,
    ToolRequestCardBody,
)
from atlas.api.contracts.approval_money import AppLaunch
from atlas.api.contracts.approvals import ApprovalCard
from atlas.approvals.rule_changes import HEADINGS
from atlas.approvals.spent import people
from atlas.store import card_headings

_CALENDAR = {
    "create": "Invite {who} to {title}",
    "update": "Change {title}",
    "cancel": "Cancel {title}",
}
_ANSWER = {
    "accepted": "Accept {title}",
    "declined": "Decline {title}",
    "tentative": "Say maybe to {title}",
}


# How the user knows someone by their address: their name in the Rolodex, else the address.
type NameOf = Callable[[str], str]
# What one kind of card does, from its fields and its people by `NameOf`; None says its summary.
type Heading = Callable[[ApprovalCard, NameOf], str | None]


def no_heading(_card: ApprovalCard, _name_of: NameOf) -> str | None:
    """A card whose fields would read as ids (a page's title, a sequence's id, Atlas's name for a
    change) says its summary."""
    return None


def permission_title(card: ApprovalCard, does: str) -> str:
    """A card holding one action as a question, naming the app and the change: "Allow
    Atlas to update Acme pilot in HubSpot?". `does` is what it does from its own fields (a tool's
    declared heading, else `plain_heading`), empty when the tool declares none; a raw request,
    whose words are the model's, asks to make changes in its app."""
    body = card.body
    if isinstance(body, RequestCardBody | ToolRequestCardBody):
        return f"Allow Atlas to make changes in {body.request.app}?"
    app = _app_of(card)
    if isinstance(body, AppLaunchCardBody):
        does = _launching(body.app_launch)
    elif not does:
        does = "make changes"
    first, _, rest = does.partition(" ")
    if first[:1].isupper() and first[1:].islower():
        does = f"{first.lower()} {rest}".strip()
    computer = app in files_computer.WORDS.values()
    named = app and any(
        word in does.lower() for word in app.lower().split() if computer or len(word) > 2
    )
    return f"Allow Atlas to {does}{f' in {app}' if app and not named else ''}?"


def _app_of(card: ApprovalCard) -> str:
    match card.body:
        case ToolActionCardBody(tool_action=action):
            return action.app
        case CrmCardBody(crm=change):
            return change.crm
        case AppLaunchCardBody(app_launch=launch):
            return launch.app
        case NoteCardBody():
            return "Notes"
        case CampaignCardBody():
            return "Instantly"
        case _:
            return ""


def _launching(launch: AppLaunch) -> str:
    if launch.campaign and launch.people:
        return f"add {people(launch.people)} to “{launch.campaign}”"
    if launch.campaign:
        return f"launch “{launch.campaign}”"
    return f"launch a {launch.called}"


def request_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    if not isinstance(card.body, RequestCardBody | ToolRequestCardBody):
        return None
    sent = f"{card.body.request.url}\n{card.body.request.body}"
    return card_headings.checked(card.summary, sent) or f"Make a change in {card.account}"


def email_heading(card: ApprovalCard, name_of: NameOf) -> str | None:
    if not isinstance(card.body, EmailCardBody):
        return None
    draft = card.body.email
    reached = people_words([name_in(to, name_of) for to in draft.to])
    if getattr(draft, "forwarding", None) is not None:
        return f"Forward to {reached}"
    answered = draft.replying_to
    if answered is None:
        return f"Email {reached}"
    if answered.mine:
        return f"Reply to {reached}"
    return f"Reply to {name_in(answered.sender, name_of)}"


def calendar_heading(card: ApprovalCard, name_of: NameOf) -> str | None:
    if not isinstance(card.body, CalendarCardBody):
        return None
    change = card.body.calendar
    title = change.title or "the meeting"
    if change.declines:
        return f"Decline {title}"
    if change.action == "respond":
        return _ANSWER.get(change.response or "", "Answer {title}").format(title=title)
    if change.action == "create" and not change.attendees:
        return f"Book {title}"
    guests = [name_of(guest) for guest in change.attendees]
    return _CALENDAR[change.action].format(who=people_words(guests), title=title)


def slack_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    if not isinstance(card.body, SlackCardBody):
        return None
    slack = card.body.slack
    where = slack.destination
    if slack.thread:
        return f"Reply in {where.label}"
    if where.kind in ("dm", "group_dm"):
        return f"Message {where.label.removeprefix('DM with ')}"
    return f"Post in {where.label}"


def note_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    return (
        f"Add to the note {card.body.note.title}" if isinstance(card.body, NoteCardBody) else None
    )


def text_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    if not isinstance(card.body, TextCardBody):
        return None
    draft = card.body.text_message
    if not draft.group:
        return f"Text {draft.to}"
    unnamed = draft.to == ", ".join(draft.people)
    return (
        f"Text the group with {people_words(draft.people)}"
        if unnamed
        else f"Text the {draft.to} group"
    )


def crm_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    if not isinstance(card.body, CrmCardBody):
        return None
    return f"Update {card.body.crm.name} in {card.body.crm.crm}"


def spend_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    """A cost card's: what it spends on a prospect list, or the app action it runs."""
    match card.body:
        case CreditSpendCardBody(spend=spend):
            return f"{spend.action} for {people(spend.count, spend.unit)} in {spend.app}"
        case AppActionCardBody(app_action=action):
            return f"Run {card_headings.action_words(action.action)} in {action.app}"
        case _:
            return None


def campaign_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    if not isinstance(card.body, CampaignCardBody):
        return None
    campaign = card.body.campaign
    if campaign.action == "add_people":
        return f"Add {people(len(campaign.adding))} to “{campaign.campaign}”"
    return f"Launch “{campaign.campaign}” to {people(campaign.people)}"


def purchase_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    if not isinstance(card.body, PurchaseCardBody):
        return None
    return f"Buy {card.body.purchase.item} from {card.body.purchase.merchant}"


def rule_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    return HEADINGS[card.body.rule.action] if isinstance(card.body, RuleCardBody) else None


def name_in(sender: str, name_of: NameOf) -> str:
    """ "Priya Shah <priya@acme.com>" as "Priya Shah"; an address alone as the Rolodex names it."""
    name, address = parseaddr(sender)
    return name or (name_of(address) if address else sender)


def people_words(addresses: list[str]) -> str:
    """One person, two, or the first and how many more."""
    if not addresses:
        return "nobody yet"
    if len(addresses) == 1:
        return addresses[0]
    if len(addresses) == 2:
        return f"{addresses[0]} and {addresses[1]}"
    return f"{addresses[0]} and {len(addresses) - 1} others"
