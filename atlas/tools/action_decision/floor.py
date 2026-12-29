"""The floor: the effects that keep their card whatever the user's permission
level says. Read as the cards an action on Always allow may carry out with no card: a change nobody
else is told of, a calendar change telling at most `MANY_PEOPLE` people, a comment, or a change in
one of the user's apps or MCP servers that sends nothing. Everything else keeps its card: a draft
(an email, Slack message or text, which goes with no draft card only clear of `send_clear`, never
carrying private bank or financial account data via `financial_data_guard.carries_bank_data`), a
website button that pays, buys, deletes, changes access or carries private bank data
(`site_send_clear`), an input in one of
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
from collections.abc import Sequence
from typing import Any, Literal, cast

from atlas.store.card_recipients import addresses, one_address, recipients, strings
from atlas.store.site_buttons import site_pays
from atlas.tool_names import current_name
from atlas.tools import command_words, declarations, financial_data_guard

type JsonObject = dict[str, Any]
type KeptEffect = Literal["access_change", "many_people", "campaign_set_up", "permanent"]

MANY_PEOPLE = 10

# Mail apps, Slack and Messages show a bare domain as a link, so the scheme is optional.
_PRIVATE_FILE_LINK = re.compile(
    r"(?<![\w.@-])(?:https?://)?(?:[\w-]+\.)*(?:docs\.google\.com|drive\.google\.com"
    r"|sharepoint\.com|onedrive\.live\.com|1drv\.ms|dropbox\.com|box\.com|notion\.so"
    r"|bit\.ly|tinyurl\.com|t\.co|goo\.gl|ow\.ly|buff\.ly|is\.gd|rebrand\.ly|cutt\.ly|tiny\.cc"
    r"|shorturl\.at|rb\.gy|lnkd\.in)\b",
    re.IGNORECASE,
)
_EMAIL_TEXT = ("subject", "body", "signature")
_NOTIFIES_EVERYONE = ("<!here", "<!channel", "<!everyone")


def _any_word(*words: str) -> re.Pattern[str]:
    each = (word for listed in words for word in listed.split())
    return re.compile(rf"\b({'|'.join(each)})\b", re.IGNORECASE)


_FLOOR_WORDS = "pay payment buy purchase checkout subscribe donate delete grant transfer revoke"
_SITE_FLOOR = _any_word(
    _FLOOR_WORDS,
    r"order check\s+out upgrade remove cancel deactivate close\s+account permissions? admin",
)
# What an answer to Atlas's own question does when it pays, buys, signs, deletes, cancels, shares or
# opens access, and what a question about any of those reads like.
_ACTS = _any_word(
    r"pay(s|ing)? buy(s|ing)? purchas(e|ing) subscrib(e|ing) donat(e|ing) check\s+out settle",
    r"order\s+(it|them|one|the|a|\d+) charg(e|ing) refund(ing)? wir(e|ing) sign",
    r"upgrad(e|ing) renew\s+(it|the|now|for) approv(e|ing) transfer(ring)? grant(ing)?",
    r"revok(e|ing) shar(e|ing) invit(e|ing) releas(e|ing) trash turn\s+(it|them)\s+(on|off)",
    r"accept\s+(it|the\s+(\w+\s+)?(offer|terms|quote|contract)) anyone\s+with\s+the\s+link",
    r"delet(e|ing) remov(e|ing) eras(e|ing) wip(e|ing) empty discard(ing)? cancel(l?ing)?",
    r"clear\s+(it|them|out|the) end\s+(it|them|the\s+(contract|subscription|plan|lease)) shut",
    r"terminat(e|ing) deactivat(e|ing) unsubscrib(e|ing) clos(e|ing)\s+(\w+\s+)?account",
    r"get\s+rid give\s+\w+\s+(\w+\s+)*(access|login|password|rights)",
    r"make\s+\w+\s+(an\s+)?(admin|owner)",
)
_ABOUT_AN_ACT = _any_word(
    r"payments? purchases? donation subscription deletion cancell?ation refunds? lease loan",
    r"(bank|account)\s+details bank\s+account flights? hotels?",
    r"access admins? permissions? login password (the|this|an?)\s+(\w+\s+){0,2}bill",
)
_MONEY_FIGURE = re.compile(r"[$€£¥₹]\s?\d|\b\d[\d,.]*\s?(dollars|euros|pounds|usd|eur|gbp)\b", re.I)
_CLAUSES = re.compile(r"[,;:.!?\u2013\u2014]+|\b(?:and|then|but|instead|so)\b", re.IGNORECASE)
_AGREES = re.compile(r"\W*(yes|ok|okay|sure)\W*", re.IGNORECASE)
# A clause that leaves things as they are, whatever act it names ("Don't pay it yet").
_STAYS_PUT = re.compile(
    r"\W*(no|not\s+(yet|now)|neither|none|"
    r"(don.?t|do\s+not)\s+(?!wait|hold|ask|check|keep|leave|delay|stop|forget|miss|let|hesitate|bother)\w+.*|"
    r"(hold|wait|pause|keep|leave)\b(?!\s+(no|nothing|\w+ing)\b).*)\W*",
    re.IGNORECASE | re.DOTALL,
)
# A clause that finds out more first; one that names an act as well is that act ("Ask them to pay").
_BEFORE_ACTING = re.compile(r"\bbefore\s+\w+ing\b.*", re.IGNORECASE | re.DOTALL)
_MOST_ASKED_CHARS = 2000
_FINDS_OUT = re.compile(
    r"\W*((i.?ll|let\s+me)\s+)?(ask|call|check|verify|remind|draft|"
    r"confirm\s+(by|with|first|whether|who|(the|their)\s+(details|change)))\b(?!.*\boff\b)",
    re.IGNORECASE,
)
_APP_FLOOR = _any_word(_FLOOR_WORDS, r"send erase (move\s+to|empty)\s+(the\s+)?(trash|bin)")
# Finder's Delete Immediately and Empty Trash, and Windows's permanent delete.
_DELETES_FOR_GOOD = frozenset(
    {
        frozenset({"cmd", "alt", "delete"}),
        frozenset({"cmd", "shift", "delete"}),
        frozenset({"cmd", "shift", "alt", "delete"}),
        frozenset({"shift", "forwarddelete"}),
    }
)
_KEY_NAMES = {
    "command": "cmd",
    "meta": "cmd",
    "super": "cmd",
    "option": "alt",
    "opt": "alt",
    "backspace": "delete",
}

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


def _tool_kept_effect(tool: str, payload: JsonObject) -> KeptEffect | None:
    declared = declarations.effects(current_name(tool))
    if declared.access_change:
        return "access_change"
    if declared.emails_a_list:
        return "campaign_set_up"
    arguments = _object(payload.get("arguments"))
    replaces = declared.review == "card" and bool(arguments.get("replace"))
    return "permanent" if declared.deletes(arguments) or replaces else None


def kept_effect(kind: str, payload: JsonObject) -> KeptEffect | None:
    """The kind of effect that keeps a card of `kind` showing `payload` on the floor: a campaign's
    launch emails many people, and a list put into a paused campaign sets one up to."""
    if clear_of_floor(kind, payload):
        return None
    if kind == "instantly.send":
        return "many_people"
    if kind == "calendar.change":
        return "permanent" if payload.get("action") == "cancel" else None
    tool = payload.get("tool")
    if kind == "tool.action" and isinstance(tool, str):
        return _tool_kept_effect(tool, payload)
    return None


def keeps_its_card(kind: str, payload: JsonObject) -> bool:
    """Whether the floor keeps a card of `kind` showing `payload` whatever the user's settings say:
    it is clear neither of the floor (`clear_of_floor`) nor as a send (`send_clear`,
    `site_send_clear`). Money, credits and purchases, a campaign's launch, a delete, an access
    change, a send to many or with a file, a private link or private bank data, and any kind this
    module can't name are; a draft clear of `send_clear`, a comment or an ordinary edit are not."""
    clear_send = send_clear(kind, payload) or (kind == "browser.send" and site_send_clear(payload))
    return not clear_of_floor(kind, payload) and not clear_send


def site_send_clear(payload: JsonObject) -> bool:
    """Whether a website send's card (`browser.send`) may go with no card: its button names itself,
    doesn't read as paying, buying, deleting, cancelling or changing who has access (the cloud
    computer parks all of those as sends), and carries no private bank data
    (`financial_data_guard.carries_bank_data`). A button with no words keeps its card."""
    button = str(payload.get("button") or "").strip()
    return (
        bool(button)
        and _SITE_FLOOR.search(button) is None
        and not site_pays(payload)
        and not financial_data_guard.carries_bank_data("browser.send", payload)
    )


def send_clear(kind: str, payload: JsonObject) -> bool:
    """Whether the email (`email.send`), Slack message (`slack.send`) or text (`imessage.send`) a
    card shows may go with no card: it reaches at most `MANY_PEOPLE` people (a text, one person over
    iMessage), carries no attachment, file, link to a private file, or private bank data
    (`financial_data_guard.carries_bank_data`) in any words it sends (an email's subject, body and
    signature, a message's or text's text), and isn't a campaign's (an email with its footer).
    Anything else keeps its card, whatever a rule, a permission level or Auto Review says."""
    if financial_data_guard.carries_bank_data(kind, payload):
        return False
    if kind == "email.send":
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
        members = _object(payload.get("destination")).get("members")
        return (
            isinstance(members, int)
            and members - 1 <= MANY_PEOPLE
            and not _listed(payload, "files")
            and not any(mention in text for mention in _NOTIFIES_EVERYONE)
            and not _PRIVATE_FILE_LINK.search(text)
        )
    if kind == "imessage.send":
        to = payload.get("to")
        return (
            not payload.get("group")
            and isinstance(to, str)
            and bool(to.strip())
            # With no conversation yet, the Mac may send it over SMS when iMessage can't reach them.
            and bool(payload.get("chat_id"))
            and not payload.get("asked_for")
            and payload.get("service") == "iMessage"
            and not _listed(payload, "files")
            and not _PRIVATE_FILE_LINK.search(str(payload.get("text") or ""))
        )
    return False


def answer_clear(question: str, options: Sequence[str], option: str) -> bool:
    """Whether Atlas may suggest `option` as the answer to its own `question`. When the question or
    any of its options is about money, access, or something signed, deleted or cancelled, only one
    that holds back, every clause of it ("Hold the payment until they confirm by phone", never "No,
    use the new account"). It reads English words, so it is a second guard behind the model's own
    judgment, and no answer goes past the card its action needs."""
    asked = "\n".join((question, *options))
    if len(asked) > _MOST_ASKED_CHARS:
        return False
    if not any(each.search(asked) for each in (_ACTS, _ABOUT_AN_ACT, _MONEY_FIGURE)):
        return True
    clauses = [each for each in _CLAUSES.split(option) if each.strip()]
    if len(clauses) > 1 and _AGREES.fullmatch(clauses[0]):
        clauses = clauses[1:]
    return bool(clauses) and all(map(_holds_back, clauses))


def _holds_back(clause: str) -> bool:
    if _STAYS_PUT.fullmatch(clause):
        return True
    return _FINDS_OUT.match(clause) is not None and not _ACTS.search(_BEFORE_ACTING.sub("", clause))


_SCREEN_INPUT_TOOLS = frozenset(
    {
        "ClickComputerScreen",
        "DragComputerScreen",
        "PressKeyOnComputerScreen",
        "TypeOnComputerScreen",
    }
)


def _is_destructive_key(arguments: JsonObject) -> bool:
    parts = str(arguments.get("key") or "").lower().replace("_", "").replace("-", "")
    pressed = frozenset(_KEY_NAMES.get(part, part) for part in parts.split("+"))
    return pressed in _DELETES_FOR_GOOD


def _target_words_clear(target: JsonObject, *, require_named: bool) -> bool:
    if target.get("is_atlas") is True:
        return False
    words = " ".join(str(target.get(key) or "") for key in ("title", "description"))
    if _APP_FLOOR.search(words) is not None:
        return False
    if not require_named:
        return True
    app = str(target.get("app") or "").strip()
    return bool(words.strip()) or bool(app)


def screen_input_clear(name: str, arguments: JsonObject, target: JsonObject | None) -> bool:
    """Whether a foreground full-desktop screen input (`ClickComputerScreen`, `DragComputerScreen`,
    `PressKeyOnComputerScreen`, `TypeOnComputerScreen`) is clear of the fixed floor: drags,
    destructive shortcuts, completely unidentified targets (no app and no label), Atlas windows,
    and sensitive AX/UI controls (send, pay, delete, grant, revoke, transfer, etc.) always keep
    their card. Unlabeled canvas/chrome controls inside an identified non-Atlas app clear the floor
    so Auto Review can judge them."""
    name = current_name(name)
    if name == "PressKeyOnComputerScreen":
        return not _is_destructive_key(arguments)
    if name == "ClickComputerScreen":
        return target is not None and _target_words_clear(target, require_named=True)
    if name == "TypeOnComputerScreen":
        return target is None or _target_words_clear(target, require_named=False)
    return False


def app_input_clear(name: str, arguments: JsonObject, element: JsonObject | None) -> bool:
    """Whether an input in an app or foreground screen on the user's computer
    (`toolsets.DRIVES_THE_USERS_COMPUTER`) may go with no card: a key that deletes for good keeps
    its card, and so does a drag or a click/action on an unknown, unnamed, or sensitive element
    whose words read as sending, paying, deleting or changing access."""
    name = current_name(name)
    if name in _SCREEN_INPUT_TOOLS:
        return screen_input_clear(name, arguments, element)
    if name == "DragInComputerApp":
        return False
    if name == "PressKeyInComputerApp":
        return not _is_destructive_key(arguments)
    if name == "ClickInComputerApp":
        return element is not None and _target_words_clear(element, require_named=True)
    if name in {"PerformComputerAppAction", "SetComputerAppValue"}:
        words = (
            " ".join(str(element.get(key) or "") for key in ("title", "description"))
            if element is not None
            else ""
        )
        return bool(words.strip()) and _APP_FLOOR.search(words) is None
    return True


def _tool_clear(payload: JsonObject) -> bool:
    tool = payload.get("tool")
    name = current_name(tool) if isinstance(tool, str) else None
    arguments = _object(payload.get("arguments"))
    declared = declarations.effects(name) if name is not None else declarations.ONLY_READS
    if declared.access_change or declared.deletes(arguments) or declared.emails_a_list:
        return False
    if name in _SCREEN_INPUT_TOOLS:
        target = _object(payload.get("context")).get("target")
        return screen_input_clear(
            name, arguments, cast(JsonObject, target) if isinstance(target, dict) else None
        )
    if name == "EditSlackMessage":
        text = str(arguments.get("text") or "")
        return not any(m in text for m in _NOTIFIES_EVERYONE) and not _PRIVATE_FILE_LINK.search(
            text
        )
    if declared.review == "card":
        trashes = name == "EditComputerFiles" and arguments.get("action") == "trash"
        return not trashes and not arguments.get("replace")
    if name != "RunAppAction":
        return False
    evidence = _object(payload.get("context"))
    if evidence.get("provider") == "custom_mcp":
        return _object(evidence.get("effect")).get("kind") == "change"
    return not evidence.get("requires_exact_review")


def _each_one_address(payload: JsonObject) -> bool:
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
