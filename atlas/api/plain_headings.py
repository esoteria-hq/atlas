"""Each kind's heading from its card's own fields, for a card Atlas gave none (one made outside a
tool call, such as a meeting offer's booking) or whose heading was refused (`store.card_headings`):
what it does, plainly ("Reply to Priya Shah", "Post in #deals"); `kind_views` gives each kind its
heading and says the summary where it has none (`kind_views.plain_heading`). A card holding one
action asks instead, naming the app and the change (`permission_title`)."""

from collections.abc import Callable
from email.utils import parseaddr

from atlas import files_computer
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


# How the rep knows someone by their address: their name in the Rolodex, else the address.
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
    if card.request is not None:
        return f"Allow Atlas to make changes in {card.request.app}?"
    app = _app_of(card)
    if card.app_launch is not None:
        does = _launching(card.app_launch)
    elif not does:
        does = "make changes"
    first, _, rest = does.partition(" ")
    # "Update Acme pilot" reads "update Acme pilot"; a name ("HubSpot", "CRM") keeps its case.
    if first[:1].isupper() and first[1:].islower():
        does = f"{first.lower()} {rest}".strip()
    # A computer's own word names it however short: "your PC" needs no "in PC".
    computer = app in files_computer.WORDS.values()
    named = app and any(
        word in does.lower() for word in app.lower().split() if computer or len(word) > 2
    )
    return f"Allow Atlas to {does}{f' in {app}' if app and not named else ''}?"


def _app_of(card: ApprovalCard) -> str:
    """The app a held action acts in, as its card names it."""
    if card.tool_action is not None:
        return card.tool_action.app
    if card.crm is not None:
        return card.crm.crm
    if card.app_launch is not None:
        return card.app_launch.app
    if card.note is not None:
        return "Notes"
    # A campaign from the user's Atlas mailboxes names no supplier.
    if card.campaign is not None and not card.campaign.atlas_mailboxes:
        return "Instantly"
    return ""


def _launching(launch: AppLaunch) -> str:
    """What a launch in an app does: adds people to a campaign, starts one by its name, or starts
    the one its call names."""
    if launch.campaign and launch.people:
        return f"add {people(launch.people)} to “{launch.campaign}”"
    if launch.campaign:
        return f"launch “{launch.campaign}”"
    return f"launch a {launch.called}"


def request_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    if not card.request:
        return None
    # A request card's summary is the model's own words: kept only as a heading would be.
    sent = f"{card.request.url}\n{card.request.body}"
    return card_headings.checked(card.summary, sent) or f"Make a change in {card.account}"


def email_heading(card: ApprovalCard, name_of: NameOf) -> str | None:
    if not card.email:
        return None
    reached = people_words([name_in(to, name_of) for to in card.email.to])
    answered = card.email.replying_to
    if answered is None:
        return f"Email {reached}"
    # A follow-up on the user's own email answers it (`email_original.answered`): it goes to
    # whom they wrote, never to them.
    if answered.mine:
        return f"Reply to {reached}"
    return f"Reply to {name_in(answered.sender, name_of)}"


def calendar_heading(card: ApprovalCard, name_of: NameOf) -> str | None:
    change = card.calendar
    if not change:
        return None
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
    if not card.slack:
        return None
    where = card.slack.destination
    if card.slack.thread:
        return f"Reply in {where.label}"
    if where.kind in ("dm", "group_dm"):
        return f"Message {where.label.removeprefix('DM with ')}"
    return f"Post in {where.label}"


def note_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    return f"Add to the note {card.note.title}" if card.note else None


def text_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    draft = card.text_message
    if not draft:
        return None
    if not draft.group:
        return f"Text {draft.to}"
    # An unnamed group's name is its people.
    unnamed = draft.to == ", ".join(draft.people)
    return (
        f"Text the group with {people_words(draft.people)}"
        if unnamed
        else f"Text the {draft.to} group"
    )


def crm_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    return f"Update {card.crm.name} in {card.crm.crm}" if card.crm else None


def spend_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    """A cost card's: what it spends on a prospect list, or the app action it runs."""
    if card.spend:
        spend = card.spend
        return f"{spend.action} for {people(spend.count, spend.unit)} in {spend.app}"
    if card.app_action:
        return f"Run {card_headings.action_words(card.app_action.action)} in {card.app_action.app}"
    return None


def campaign_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    campaign = card.campaign
    if not campaign:
        return None
    if campaign.action == "add_people":
        return f"Add {people(len(campaign.adding))} to “{campaign.campaign}”"
    return f"Launch “{campaign.campaign}” to {people(campaign.people)}"


def purchase_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    return f"Buy {card.purchase.item} from {card.purchase.merchant}" if card.purchase else None


def rule_heading(card: ApprovalCard, _name_of: NameOf) -> str | None:
    # "Add rule?": the card's body is the sentence itself.
    return HEADINGS[card.rule.action] if card.rule else None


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
