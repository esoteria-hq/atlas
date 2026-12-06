"""The floor: the effects that keep their card whatever the user's permission
level says. Read as the cards an action on Always allow may carry out with no card: a change nobody
else is told of, a calendar change telling at most `MANY_PEOPLE` people, a comment, or a change in
one of the user's apps or MCP servers that sends nothing. Everything else keeps its card: a draft
(an email, Slack message or text, which goes with no draft card only clear of `send_clear`), a
website button that pays, buys, deletes or changes access (`site_send_clear`), an input in one of
the user's own apps that deletes for good or presses a button that sends, pays or deletes
(`app_input_clear`), money, credits and purchases, deletes and cancellations (taking back a Slack
message, deleting from the Rolodex or a Vault contact: `Effects.deletes_for_good`), a share of a
file (`Effects.access_change`), a raw Google or Microsoft request's own card (an ordinary edit
through those methods is the edit policy's), a campaign (its launch, or a list put into one:
`Effects.emails_a_list`), an edit of a Slack message that tells everyone in it or links a private
file, anything reaching more people, and anything this module can't name.
Unknown stays on the card. A cloud computer command that deletes or changes access through
the user's CLI logins is refused outright (`command_clear`)."""

import re
from typing import Any, Literal, cast

from atlas.store.card_recipients import addresses, one_address, recipients, strings
from atlas.store.site_buttons import site_pays
from atlas.tool_names import current_name

# Read when a card is checked: the registry's own modules import this one.
from atlas.tools import command_words, registry

type JsonObject = dict[str, Any]
# The kind of effect that keeps a card on the floor, when one stands out: a change of who has
# access (a share of a file), a send to many people (a campaign's launch), a campaign set up to
# email a list, which sends nothing until its launch, or one that can't be undone (a delete for
# good, a replace, a cancelled event).
type KeptEffect = Literal["access_change", "many_people", "campaign_set_up", "permanent"]

# A send reaching more people than this keeps its card.
MANY_PEOPLE = 10

# A link into where people keep their own files (Google Drive and Docs, OneDrive and SharePoint,
# Dropbox, Box, Notion), which in a message hands on what the file holds: with a scheme or none,
# since mail apps, Slack and Messages show a bare domain as a link, but not an address's domain.
# A shortened link hides where it leads and can't be followed offline, so it may be one too
# (AGENTS.md: unknown effects stay conservative).
_PRIVATE_FILE_LINK = re.compile(
    r"(?<![\w.@-])(?:https?://)?(?:[\w-]+\.)*(?:docs\.google\.com|drive\.google\.com"
    r"|sharepoint\.com|onedrive\.live\.com|1drv\.ms|dropbox\.com|box\.com|notion\.so"
    r"|bit\.ly|tinyurl\.com|t\.co|goo\.gl|ow\.ly|buff\.ly|is\.gd|rebrand\.ly|cutt\.ly|tiny\.cc"
    r"|shorturl\.at|rb\.gy|lnkd\.in)\b",
    re.IGNORECASE,
)
# The words of an email Atlas writes that reach its recipients: the signature too, read from the
# user's mailbox as the email was written and sent under it as the card pinned it.
_EMAIL_TEXT = ("subject", "body", "signature")
# Slack's mentions that notify a whole conversation.
_NOTIFIES_EVERYONE = ("<!here", "<!channel", "<!everyone")


def _any_word(*words: str) -> re.Pattern[str]:
    """A whole word of any of `words`, each a space-separated list of patterns."""
    each = (word for listed in words for word in listed.split())
    return re.compile(rf"\b({'|'.join(each)})\b", re.IGNORECASE)


# The words that read as paying, buying, deleting or changing who has access, on a website's
# button and on an element in one of the user's apps alike.
_FLOOR_WORDS = "pay payment buy purchase checkout subscribe donate delete grant transfer revoke"
# A send on a website that presses a button with one of these words keeps its card
# (`site_send_clear`): the shared words plus those a website's checkout and account pages use.
_SITE_FLOOR = _any_word(
    _FLOOR_WORDS,
    r"order check\s+out upgrade remove cancel deactivate close\s+account permissions? admin",
)
# A click or action on an element in one of the user's apps with one of these words keeps its
# card (`app_input_clear`): the shared words, not the website's extras an app's everyday buttons
# and menus use (Cancel, Remove, Order, Upgrade, Admin, Permissions), plus a send, an erase and a
# move to the Trash.
_APP_FLOOR = _any_word(_FLOOR_WORDS, r"send erase (move\s+to|empty)\s+(the\s+)?(trash|bin)")
# The keys that delete for good in the user's apps, as `apps.key` names them: Finder's Delete
# Immediately (cmd+option+delete), Empty Trash (shift+cmd+delete, with option never asking),
# and Windows's permanent delete (shift+forwarddelete).
_DELETES_FOR_GOOD = frozenset(
    {
        frozenset({"cmd", "alt", "delete"}),
        frozenset({"cmd", "shift", "delete"}),
        frozenset({"cmd", "shift", "alt", "delete"}),
        frozenset({"shift", "forwarddelete"}),
    }
)
# The Helper's other names for a key (`KeyCombo.swift`).
_KEY_NAMES = {
    "command": "cmd",
    "meta": "cmd",
    "super": "cmd",
    "option": "alt",
    "opt": "alt",
    "backspace": "delete",
}

# Commands that delete something or change who has access through the CLI logins the cloud
# computer keeps for the user (gh, glab, npm): the floor refuses them, whatever Auto Review, a rule
# or an Allow says.
_COMMAND_FLOOR = re.compile(
    # `delete` as a subcommand, after any `-R owner/repo` style flags.
    r"\b(?:gh|glab)\s+(?:-{1,2}[\w-]+(?:[\s=]+[^\s-]\S*)?\s+)*(?:\S+\s+)?delete\b"
    r"|\b(?:gh|glab)\s+repo\s+(?:archive|transfer)\b"
    r"|\b(?:gh|glab)\b[^\n;&|]*\bvisibility\b"
    r"|\b(?:gh|glab)\s+api\b[^\n;&|]*(?:-X\s*|--method[\s=]+)DELETE\b"
    r"|\b(?:gh|glab)\s+api\b[^\n;&|]*/(?:collaborators|member\w*|permissions|protection)\b"
    r"|\bnpm\s+unpublish\b"
    r"|\bnpm\s+(?:owner\s+(?:add|rm|remove)|team\s+(?:add|rm|destroy)"
    r"|access\s+(?:grant|revoke|set|public|restricted))\b",
    re.IGNORECASE,
)
COMMAND_REFUSED = (
    "Atlas doesn't run a command that deletes or changes who has access through the user's "
    "logins. Nothing ran. Tell the user what it would do so they can run it themselves."
)
# On the user's own computer a delete is destructive (the cloud computer's is Auto Reviewed like
# any change: Atlas's own workspace): removing files for good, erasing a disk, throwing away
# uncommitted work, and changing permissions, owners or administrator rights
# (`RunComputerCommand`), read from the commands the line runs (`command_words`). Moving a file to
# the Trash is not a delete. Code the floor can't read is refused too, and says so: it may or may
# not have deleted anything.
COMPUTER_COMMAND_REFUSED: dict[command_words.Refusal, str] = {
    "destructive": (
        "Atlas doesn't run a command that deletes files for good, erases a disk, throws away work"
        " or changes permissions or administrator rights on the user's computer. Nothing ran. Tell"
        " the user what it would do so they can run it themselves; moving files to the Trash is"
        " fine."
    ),
    "unreadable_code": (
        "Atlas can't check what this command's inline code does (python -c, node -e, perl -e"
        " beyond an in-place substitution, a command named by what another prints, an encoded"
        " PowerShell command), so it didn't run it. Nothing ran. Do the same with commands Atlas"
        " can read, or tell the user what it would do so they can run it themselves."
    ),
}

# The calendar changes that destroy nothing.
_CALENDAR_KEEPS = frozenset({"create", "update", "respond"})


def clear_of_floor(kind: str, payload: JsonObject) -> bool:
    """Whether a card of `kind` showing `payload` is clear of the floor, so Always allow may carry
    it out with no card."""
    if kind in {"crm.change", "notes.append"}:
        return True
    if kind == "calendar.change":
        guests = [*strings(payload.get("attendees")), *strings(payload.get("removed"))]
        told = {guest.casefold() for guest in addresses(guests)}
        return payload.get("action") in _CALENDAR_KEEPS and len(told) <= MANY_PEOPLE
    if kind == "tool.action":
        return _tool_clear(payload)
    return False


def kept_effect(kind: str, payload: JsonObject) -> KeptEffect | None:
    """The kind of effect that keeps a card of `kind` showing `payload` on the floor: a campaign's
    launch emails many people, and a list put into a paused campaign sets one up to. None when it
    is clear of it
    (`clear_of_floor`), and when the floor keeps it for what it is rather than for
    an effect that stands out: a move to the Trash (which gives it back), a send or a spend (its
    card says so), a message telling everyone, or an effect this module can't name."""
    if clear_of_floor(kind, payload):
        return None
    if kind == "instantly.send":
        return "many_people"
    if kind == "calendar.change":
        return "permanent" if payload.get("action") == "cancel" else None
    tool = payload.get("tool")
    if kind != "tool.action" or not isinstance(tool, str):
        return None
    declared = registry.effects(current_name(tool))
    if declared.access_change:
        return "access_change"
    if declared.emails_a_list:
        return "campaign_set_up"
    replaces = declared.review == "card" and bool(_object(payload.get("arguments")).get("replace"))
    deletes = declared.deletes(_object(payload.get("arguments")))
    return "permanent" if deletes or replaces else None


def keeps_its_card(kind: str, payload: JsonObject) -> bool:
    """Whether the floor keeps a card of `kind` showing `payload` whatever the user's settings
    say: it is clear neither of the floor (`clear_of_floor`) nor as a send (`send_clear`,
    `site_send_clear`). Money, credits and purchases, a campaign's launch, a delete, an access
    change, a send to many or with a file or a private link, and any kind this module can't name
    are; a draft clear of `send_clear`, a comment or an ordinary edit are not."""
    clear_send = send_clear(kind, payload) or (kind == "browser.send" and site_send_clear(payload))
    return not clear_of_floor(kind, payload) and not clear_send


def site_send_clear(payload: JsonObject) -> bool:
    """Whether a website send's card (`browser.send`) may go with no card: its button names
    itself and doesn't read as paying, buying, deleting, cancelling or changing who has access
    (the cloud computer parks all of those as sends). A button with no words keeps its card."""
    button = str(payload.get("button") or "").strip()
    return bool(button) and _SITE_FLOOR.search(button) is None and not site_pays(payload)


def send_clear(kind: str, payload: JsonObject) -> bool:
    """Whether the email (`email.send`), Slack message (`slack.send`) or text (`imessage.send`) a
    card shows may go with no card: it reaches at most `MANY_PEOPLE` people (a text, one person
    over iMessage), carries no attachment, file or link to a private file in any words it sends
    (an email's subject, body and signature, a message's or text's text), and isn't a campaign's
    (an email with its footer). Anything else keeps its card, whatever a rule, a permission level
    or Auto Review says."""
    if kind == "email.send":
        # Each person once, every entry one address: one holding many, or a name a mail service
        # may widen to a list, is no person the floor can count.
        return (
            _each_one_address(payload)
            and len(recipients(kind, payload)) <= MANY_PEOPLE
            and not _listed(payload, "attachments")
            and not payload.get("footer")
            and not any(
                _PRIVATE_FILE_LINK.search(str(payload.get(words) or "")) for words in _EMAIL_TEXT
            )
        )
    if kind == "slack.send":
        text = str(payload.get("text") or "")
        # Everyone in the conversation but the user; a count Slack didn't give is many.
        members = _object(payload.get("destination")).get("members")
        return (
            isinstance(members, int)
            and members - 1 <= MANY_PEOPLE
            and not _listed(payload, "files")
            and not any(mention in text for mention in _NOTIFIES_EVERYONE)
            and not _PRIVATE_FILE_LINK.search(text)
        )
    if kind == "imessage.send":
        # A card from before texts said their service keeps its card; so does a text to someone
        # with no conversation yet, which the Mac sends over SMS when iMessage can't reach them,
        # and one the Mac matched to someone other than the person asked for (`asked_for`).
        to = payload.get("to")
        return (
            not payload.get("group")
            and isinstance(to, str)
            and bool(to.strip())
            and bool(payload.get("chat_id"))
            and not payload.get("asked_for")
            and payload.get("service") == "iMessage"
            and not _listed(payload, "files")
            and not _PRIVATE_FILE_LINK.search(str(payload.get("text") or ""))
        )
    return False


def app_input_clear(name: str, arguments: JsonObject, element: JsonObject | None) -> bool:
    """Whether an input in an app on the user's computer (`toolsets.DRIVES_THE_USERS_COMPUTER`)
    may go with no card: a key that deletes for good keeps its card, and so does a click or an
    action on an element whose words read as sending, paying, deleting or changing access
    (`element`, as the app's latest state named it). An unknown or unnamed click/action/value
    target keeps its card too, as does a coordinate-only drag whose effect isn't established.
    `name` may be the tool's old name (`atlas.tool_names`)."""
    name = current_name(name)
    if name == "DragInComputerApp":
        return False
    if name == "PressKeyInComputerApp":
        parts = str(arguments.get("key") or "").lower().replace("_", "").replace("-", "")
        pressed = frozenset(_KEY_NAMES.get(part, part) for part in parts.split("+"))
        return pressed not in _DELETES_FOR_GOOD
    if name in {"ClickInComputerApp", "PerformComputerAppAction", "SetComputerAppValue"}:
        if element is None:
            return False
        words = " ".join(str(element.get(key) or "") for key in ("title", "description"))
        return bool(words.strip()) and _APP_FLOOR.search(words) is None
    return True


def _tool_clear(payload: JsonObject) -> bool:
    tool = payload.get("tool")
    # A card made before its tool was renamed names it by its old name (`atlas.tool_names`).
    name = current_name(tool) if isinstance(tool, str) else None
    arguments = _object(payload.get("arguments"))
    declared = registry.effects(name) if name is not None else registry.ONLY_READS
    if declared.access_change or declared.deletes(arguments) or declared.emails_a_list:
        return False
    if name == "EditSlackMessage":
        # New words that tell a whole conversation or hand on a private file, as a send would.
        text = str(arguments.get("text") or "")
        return not any(m in text for m in _NOTIFIES_EVERYONE) and not _PRIVATE_FILE_LINK.search(
            text
        )
    if declared.review == "card":
        trashes = name == "EditMacFiles" and arguments.get("action") == "trash"
        return not trashes and not arguments.get("replace")
    if name != "RunAppAction":
        return False
    evidence = _object(payload.get("context"))
    if evidence.get("provider") == "custom_mcp":
        return _object(evidence.get("effect")).get("kind") == "change"
    return not evidence.get("requires_exact_review")


def _each_one_address(payload: JsonObject) -> bool:
    """Whether an email's To, Cc and Bcc are lists of entries that are each one address."""
    written: list[object] = [payload.get(field) or [] for field in ("to", "cc", "bcc")]
    return all(
        isinstance(entries, list)
        and all(isinstance(each, str) and one_address(each) for each in cast(list[object], entries))
        for entries in written
    )


def _listed(payload: JsonObject, key: str) -> list[object]:
    value = payload.get(key)
    return cast(list[object], value) if isinstance(value, list) else []


def _object(value: object) -> JsonObject:
    return cast(JsonObject, value) if isinstance(value, dict) else {}


def command_clear(command: str) -> bool:
    """Whether a cloud computer command may run past the floor: it doesn't delete anything or
    change who has access through the user's CLI logins (`_COMMAND_FLOOR`)."""
    return _COMMAND_FLOOR.search(command) is None


def computer_command_refusal(command: str) -> command_words.Refusal | None:
    """Why the floor refuses a command on the user's own computer, said to the model as
    `COMPUTER_COMMAND_REFUSED` says it; None when it may run: it passes the cloud computer's floor
    (`command_clear`), deletes, erases or changes access to nothing there, and runs no code the
    floor can't read (`command_words`)."""
    return "destructive" if not command_clear(command) else command_words.refusal(command)
