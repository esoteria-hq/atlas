"""A memory line's evidence: the HTML comment at its end (`<!-- on=2026-10-30 in=chat by=you
learning=lrn_… message=41 at=10:04:31+05:30 -->`) saying the day it was learned, where, who said
it, the stable ids of its learning (a daily file's line) and the message it came from, and the time
of day it was said with its offset (`at`, absent on a line kept before Atlas kept the time), which
orders what was said the same day; `earlier` names the learnings of the values it replaced. A line
the user kept from Heard, not yet kept is `by=heard` and names whoever said it (`from=`), so
another person's claim stays theirs: named on one bounded line, and not at all when the name
reads as an instruction to Atlas (`sender`), since an email's From name is the sender's to write.
A line the memory upkeep read from what the user said, rather
than what they said outright, is `how=inferred`: the user's own word beats it
(`atlas.memory.upkeep`). The prompt shows the day, the place and who said it in words ("you said
in chat, Oct 30, 2026", "heard from Dana in an email, Oct 29, 2026", "inferred from what you said
in chat, Oct 30, 2026"), never the ids or the time.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Literal, get_args
from urllib.parse import quote, unquote

from atlas import files_computer
from atlas.memory.threats import first_threat_message

# Where a learning was said: the user's chat, Compose, their discussion of a card, an email, a
# Slack message, another message someone sent (Teams, Google Chat, a text, a webhook), Atlas's own
# work (a round, a routine's run, a change it noticed), the user's own line on What Atlas knows, a
# file on the user's Mac, or what the user typed in a Glance (the text of a window on their Mac).
type Where = Literal[
    "chat",
    "compose",
    "card_discussion",
    "email",
    "slack",
    "message",
    "atlas_work",
    "what_atlas_knows",
    "mac_files",
    "glance",
]
# The user said it; heard from someone else and not yet kept, then kept or dismissed by the user;
# handed to the Rolodex (about another person); the user wrote it in their own mail or Slack and
# the Rolodex reading handed it to the memory upkeep, which then took it (what it kept is a line
# of its own, `atlas.memory.handover`). Only the user's Keep or Dismiss moves a heard learning on
# (`atlas.memory.heard`).
type Status = Literal[
    "you_said",
    "heard",
    "kept",
    "dismissed",
    "handed_to_rolodex",
    "handed_to_upkeep",
    "taken_by_upkeep",
]
WHERE: tuple[Where, ...] = get_args(Where.__value__)
STATUSES: tuple[Status, ...] = get_args(Status.__value__)

# The learnings of earlier values a line keeps naming, newest first.
EARLIER_KEPT = 3
# The longest a sender is named: a full name and an address fit.
SENDER_KEPT = 100

_WHERE_WORDS: dict[Where, str] = {
    "chat": "in chat",
    "compose": "in Compose",
    "card_discussion": "discussing a card",
    "email": "in an email",
    "slack": "in Slack",
    "message": "in a message",
    "atlas_work": "in Atlas's own work",
    "what_atlas_knows": "on What Atlas knows",
    "mac_files": "in your files on this Mac",
    "glance": "on your Mac",
}
_BY_WORDS = {"you": "you said", "heard": "heard"}


@dataclass(frozen=True)
class Evidence:
    on: date
    where: Where
    by: Literal["you", "heard"]
    learning: str
    message: str | None = None
    earlier: tuple[str, ...] = field(default=())
    heard_from: str | None = None
    inferred: bool = False
    # When it was said, aware; its date is `on`.
    at: datetime | None = None

    def text(self) -> str:
        """The evidence as the line's comment holds it, between `<!--` and `-->`."""
        fields = [
            f"on={self.on.isoformat()}",
            f"in={self.where}",
            f"by={self.by}",
            f"learning={quote(self.learning, safe='')}",
        ]
        if self.message is not None:
            fields.append(f"message={quote(self.message, safe='')}")
        if self.earlier:
            fields.append("earlier=" + ",".join(quote(id_, safe="") for id_ in self.earlier))
        if self.heard_from:
            fields.append(f"from={quote(self.heard_from, safe='')}")
        if self.inferred:
            fields.append("how=inferred")
        if self.at is not None:
            # The datetime's own form keeps a zone's offset, which its bare time drops.
            fields.append(f"at={self.at.isoformat(timespec='seconds').partition('T')[2]}")
        return " " + " ".join(fields) + " "

    def words(self) -> str:
        """The day, the place and who said it, as the prompt shows them."""
        said = said_words(self.by, self.where, self.heard_from, inferred=self.inferred)
        return f"{said}, {self.on:%b} {self.on.day}, {self.on.year}"


def by_of(status: Status) -> Literal["you", "heard"]:
    """Who said a learning of `status`, as a line's evidence names them: someone else's words stay
    theirs after the user keeps them."""
    return "heard" if status in ("heard", "kept", "dismissed") else "you"


def sender(heard_from: str | None) -> str | None:
    """Who said a heard line, as memory may name them: on one line, at most `SENDER_KEPT`
    characters, and nobody when the name holds a threat pattern or names no one."""
    name = " ".join((heard_from or "").split())
    if not name or first_threat_message(name):
        return None
    return name if len(name) <= SENDER_KEPT else name[: SENDER_KEPT - 1].rstrip() + "…"


def said_words(
    by: str, where: Where, heard_from: str | None = None, *, inferred: bool = False
) -> str:
    """Who said it and where, in words: "you said in chat", "heard from Dana in an email",
    "inferred from what you said in chat"; whoever said it as `sender` names them."""
    who = _BY_WORDS.get(by, "you said")
    if by == "heard" and (heard_from := sender(heard_from)):
        who = f"heard from {heard_from}"
    elif by == "you" and inferred:
        who = "inferred from what you said"
    if where == "mac_files" and files_computer.both():
        return f"{who} in your files on your computers"
    if where == "mac_files":
        return f"{who} in your files on this {files_computer.word()}"
    return f"{who} {_WHERE_WORDS[where]}"


def day_words(on: date) -> str:
    """The day in words: "Friday, October 30, 2026"."""
    return f"{on:%A}, {on:%B} {on.day}, {on.year}"


def parse(comment: str) -> Evidence | None:
    """A line's evidence read back, or None for a comment that isn't one (a hand-written note,
    evidence from before Atlas kept it)."""
    fields: dict[str, str] = {}
    for part in comment.split():
        key, equals, value = part.partition("=")
        if equals:
            fields[key] = value
    try:
        on = date.fromisoformat(fields["on"])
        where, by, learning = fields["in"], fields["by"], unquote(fields["learning"])
    except (KeyError, ValueError):
        return None
    if where not in WHERE or by not in _BY_WORDS or not learning:
        return None
    message = unquote(fields["message"]) if "message" in fields else None
    earlier = tuple(unquote(id_) for id_ in fields.get("earlier", "").split(",") if id_)
    heard_from = unquote(fields["from"]) if "from" in fields else None
    return Evidence(
        on,
        where,
        by,  # pyright: ignore[reportArgumentType] - checked against _BY_WORDS above
        learning,
        message,
        earlier,
        heard_from,
        fields.get("how") == "inferred",
        _said_at(on, fields.get("at")),
    )


def _said_at(on: date, at: str | None) -> datetime | None:
    """The time a line's evidence holds on its day, or None when it holds none it can read."""
    try:
        said = None if at is None else time.fromisoformat(at)
    except ValueError:
        return None
    return None if said is None or said.tzinfo is None else datetime.combine(on, said)
