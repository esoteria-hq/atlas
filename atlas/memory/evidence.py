"""A memory line's evidence: the HTML comment at its end (`<!-- on=2026-10-30 in=chat by=you
learning=lrn_… message=41 at=10:04:31+05:30 -->`) saying when it was learned, where, who said it,
and the ids of its learning and message.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Literal, get_args
from urllib.parse import quote, unquote

from atlas import files_computer
from atlas.memory.threats import first_threat_message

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
# Only the user's Keep or Dismiss moves a heard learning on (`atlas.memory.heard`).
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
}
_BY_WORDS = {"you": "you said", "heard": "heard"}


@dataclass(frozen=True)
class TeammateAuthor:
    """The teammate that authored a shared memory line; empty for non-teammate saves."""

    id: str = ""
    name: str = ""

    def __bool__(self) -> bool:
        return bool(self.id)


NO_AUTHOR = TeammateAuthor()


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
    author: TeammateAuthor = NO_AUTHOR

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
        if self.author:
            fields.append(f"via={quote(self.author.id, safe='')}")
            if self.author.name:
                fields.append(f"teammate={quote(self.author.name, safe='')}")
        return " " + " ".join(fields) + " "

    def words(self) -> str:
        """The day, the place and who said it, as the prompt shows them."""
        said = said_words(
            self.by, self.where, self.heard_from, inferred=self.inferred, author=self.author
        )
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
    by: str,
    where: Where,
    heard_from: str | None = None,
    *,
    inferred: bool = False,
    author: TeammateAuthor = NO_AUTHOR,
) -> str:
    """Who said it and where, in words: "you said in chat", "heard from Dana in an email",
    "inferred from what you said in chat"; whoever said it as `sender` names them."""
    who = _BY_WORDS.get(by, "you said")
    if by == "heard" and (heard_from := sender(heard_from)):
        who = f"heard from {heard_from}"
    elif by == "you" and inferred:
        who = "inferred from what you said"
    if where == "mac_files":
        base = f"{who} in your files on {files_computer.said('this {computer}', 'your computers')}"
    elif where == "glance":
        base = f"{who} on your {files_computer.apps_word()}"
    else:
        base = f"{who} {_WHERE_WORDS[where]}"
    via = sender(author.name) if author else None
    return f"{base} via {via}" if via else base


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
    author = TeammateAuthor(
        unquote(fields["via"]) if "via" in fields else "",
        unquote(fields["teammate"]) if "teammate" in fields else "",
    )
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
        author,
    )


def _said_at(on: date, at: str | None) -> datetime | None:
    try:
        said = None if at is None else time.fromisoformat(at)
    except ValueError:
        return None
    return None if said is None or said.tzinfo is None else datetime.combine(on, said)
