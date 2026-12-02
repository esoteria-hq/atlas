"""`SubmitUserFact`, the Rolodex reading's alone: a lasting fact about the user or their business
that the user wrote themselves, in an email they sent or a Slack message, handed to the memory
upkeep as a "you said" line of the day's daily file with that message as its evidence: an email
with whom it went to and its subject, a Slack message with its channel or whom its DM is with
(`atlas.memory.handover`; .scratch/atlas-memory/spec.md, The Rolodex: the hand-over). The reading
never writes USER.md or MEMORY.md; the upkeep's next pass moves the fact in.

Code checks that the user wrote it and that the words are in the part they wrote, whatever the
model says: an email it reads again, never what it quotes or forwards; a Slack message it finds in
what the reading already read (`atlas.tools.slack_read_by_the_run`), never reading Slack's history
again, and never what it quotes or the message it shares, which Atlas doesn't read. A Glance is
never handed over: the upkeep reads Glances itself, and the reading takes from them only what
they show about other people (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md)."""

import json
from datetime import UTC, datetime
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from typing import Literal

import httpx

from atlas.config import rep_timezone
from atlas.connections import mail
from atlas.connections.reach import NotConnected, not_allowed
from atlas.connections.slack_directory import DM_WITH, GROUP_DM_WITH
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_quoted import own_words
from atlas.integrations.mail_types import MailMessage
from atlas.integrations.slack_text import moment, unquoted
from atlas.memory.daily import Said
from atlas.memory.handover import hand_over, own_words_hold
from atlas.memory.layout import Section
from atlas.store import glances, rolodex_forgotten, vault
from atlas.store import rolodex_pages as pages
from atlas.tools.arguments import text
from atlas.tools.connected import reach_from
from atlas.tools.registry import Account, JsonObject, ToolContext, register, tool_error
from atlas.tools.slack_read_by_the_run import SlackRead, read_by_the_run

type Kind = Literal["about_user", "fact", "preference"]
# Where each kind of fact waits for the upkeep, which decides where it goes in the end.
_SECTIONS: dict[Kind, Section] = {
    "about_user": "notes",
    "fact": "facts",
    "preference": "preferences",
}
_NEEDS = (
    "kind, learning and words are required (about_user, fact or preference, the fact in one"
    " line, and the user's exact words it rests on), and the message they are in: an email the"
    " user sent by its account, thread_id and message_id as ReadEmailThread gives them, or a"
    " Slack message the user wrote by its link as ReadSlackConversation or SearchSlack gave it."
)
_NOT_THEIRS = (
    "Those words aren't the user's own in that message: only what the user wrote themselves in"
    " an email they sent or a Slack message counts, never what it quotes, forwards or shares,"
    " nor what someone else wrote. Leave it out."
)
_A_GLANCE = (
    "That is a Glance, what the user saw on their Mac: it is never handed to memory, which reads"
    " Glances itself. Write what it shows about other people on their pages as seen, and"
    " nothing about the user."
)
_NOT_READ = (
    "This reading read no such Slack message: hand over only a message ReadSlackConversation or"
    " SearchSlack showed you in this reading, by the link it gave."
)


async def memory_you_said(args: JsonObject, context: ToolContext) -> str:
    learning, words, kind = (text(args, key) for key in ("learning", "words", "kind"))
    if learning is None or words is None or kind not in _SECTIONS:
        return tool_error(_NEEDS)
    named = (text(args, key) for key in ("link", "thread_id", "message_id"))
    if any(each is not None and glances.read(context.database, each) for each in named):
        return tool_error(_A_GLANCE)
    slack_link = text(args, "link")
    said = (
        _in_slack(context, slack_link, words)
        if slack_link is not None
        else await _in_email(args, context, words)
    )
    if isinstance(said, str):
        return tool_error(said)
    if _forgotten(context, f"{learning}\n{words}"):
        return tool_error("The user said to forget that: memory keeps nothing of it. Leave it out.")
    if vault.memory_refusal(context.database, [learning, *said.evidence_texts()]) is not None:
        return tool_error(
            "Memory never repeats Vault details and keeps nothing while the Vault can't be opened."
            " Hand over only a fact and source words without those details."
        )
    try:
        handed = hand_over(learning, _SECTIONS[kind], said)
    except OSError:
        return tool_error("Memory couldn't be written just now; the next reading can try again.")
    return json.dumps(
        {
            "message": (
                "Handed to memory: the memory upkeep keeps it at its next pass."
                if handed is not None
                else "Already handed to memory."
            )
        }
    )


async def _in_email(args: JsonObject, context: ToolContext, words: str) -> Said | str:
    """What the words were learned from: the email the user sent, read again; else why not."""
    account, thread_id, message_id = (
        text(args, key) for key in ("account", "thread_id", "message_id")
    )
    if thread_id is None or message_id is None:
        return _NEEDS
    try:
        reach = reach_from(context, account, "mail")
        if not reach.allows("mail"):
            return not_allowed([reach], "mail")
        thread = await mail.read_thread(reach, thread_id)
    except (NotConnected, ProviderError) as error:
        return str(error)
    except httpx.HTTPError:
        return "The mail service didn't answer. Try again in a moment."
    message = next((each for each in thread.messages if each.message_id == message_id), None)
    if message is None:
        return f"Thread {thread_id} has no message {message_id}."
    sent_by_the_user = parseaddr(message.sender)[1].lower() == reach.account.lower()
    if message.draft or not sent_by_the_user or not own_words_hold(words, own_words(message)):
        return _NOT_THEIRS
    return Said(
        "email",
        words,
        message_id,
        None,
        _sent_at(message, context),
        to=_whom(message.to),
        subject=message.subject.strip() or None,
    )


def _in_slack(context: ToolContext, link: str, words: str) -> Said | str:
    """What the words were learned from: the Slack message the user wrote, as this reading read
    it; else why not. Slack is never read here."""
    read = read_by_the_run(context.database, context.session_id, link)
    if read is None:
        return _NOT_READ
    if not read.by_the_user or not own_words_hold(words, unquoted(read.text)):
        return _NOT_THEIRS
    zone = rep_timezone() or UTC
    to, channel = _where_in_slack(read)
    return Said(
        "slack", words, read.link, None, moment(read.ts).astimezone(zone), to=to, channel=channel
    )


def _where_in_slack(read: SlackRead) -> tuple[str | None, str | None]:
    """Whom a Slack message's DM is with, or its channel (`#deals`), as What Atlas knows names
    them; neither for a group DM Atlas couldn't name."""
    for prefix in (DM_WITH, GROUP_DM_WITH):
        if read.place.startswith(prefix):
            return read.place.removeprefix(prefix) or None, None
    return None, read.place if read.place.startswith("#") else None


def _sent_at(message: MailMessage, context: ToolContext) -> datetime:
    """When the user sent the email, in their time zone; now when its date can't be read."""
    zone = rep_timezone() or UTC
    try:
        return parsedate_to_datetime(message.date).astimezone(zone)
    except (TypeError, ValueError):
        return context.clock().astimezone(zone)


def _whom(to: str) -> str | None:
    """Whom an email went to, as What Atlas knows names them: "Priya Shah, Raj"."""
    named = [name.strip() or address for name, address in getaddresses([to]) if "@" in address]
    return ", ".join(named) or None


def _forgotten(context: ToolContext, words: str) -> bool:
    kept = [page.name for page in pages.listed()]
    return bool(rolodex_forgotten.named_in(context.database, words, kept))


register(
    "SubmitUserFact",
    {
        "description": (
            "Hand a lasting fact to the user's memory: one the user wrote themselves in an email"
            " they sent or in a Slack message, about themselves or their business, true from now"
            " on (their role, their pricing, what they sell, how they work), never about one deal"
            " or the task at hand. Name the message: an email by account, thread_id and"
            " message_id; a Slack message (one marked by_the_user) by its link. Quote the user's"
            " exact words; only what they wrote counts, never what the message quotes, forwards"
            " or shares. The memory upkeep keeps it at its next pass. One fact per call. Not for"
            " a fact the user tells you in the chat (UpdateMemory). Returns that it was handed to"
            " memory, or already had been."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "account": {
                    "type": "string",
                    "description": "An email's account, as ReadEmailThread names it.",
                },
                "thread_id": {"type": "string", "description": "The email's thread id."},
                "message_id": {
                    "type": "string",
                    "description": "The id of the email the user sent, from ReadEmailThread.",
                },
                "link": {
                    "type": "string",
                    "description": (
                        "A Slack message's link, as ReadSlackConversation or SearchSlack gave it in"
                        " this reading."
                    ),
                },
                "kind": {
                    "type": "string",
                    "enum": list(_SECTIONS),
                    "description": (
                        "Required. about_user (who they are), fact (about "
                        "their business) or preference (how they work)."
                    ),
                },
                "learning": {"type": "string", "description": "The fact, in one line."},
                "words": {
                    "type": "string",
                    "description": "The user's exact words it rests on, copied from that message.",
                },
            },
            "required": ["kind", "learning", "words"],
        },
    },
    memory_you_said,
    # Through the user's mail or their Slack.
    needs=Account(None),
    namespace="atlas",
    step=("keep", "what you wrote about yourself for what Atlas remembers"),
    # No action of its own: it reads the email or Slack message again (Slack never) only to
    # check whose words they are.
    row=None,
)
