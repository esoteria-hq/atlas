"""The daily files: what Atlas learned each day, one learning a line, in
`memories/daily/YYYY-MM-DD.jsonl` (`paths.daily_file`), the day the user's own (their time zone).

A line is the learning (the words its memory line was written with), its file and section, a
stable learning id, and what it was learned from (`Said`): the user's exact words or the message
it came from, where (chat, Compose, a card discussion, an email, Slack, What Atlas knows, a
Glance) with the message and session ids, when, and its status (you said; heard, not yet kept;
handed to the Rolodex; a heard one later kept or dismissed). A heard learning also names who said
it, one from the user's own email whom it went to and its subject, one from the user's own Slack
message the channel it was in or whom it went to, and one from what the user typed in a Glance
its app, window title and address. Only the memory writer (`atlas.memory.store`,
`atlas.memory.heard`) appends or changes a status, under its lock. Daily files are never in the
prompt: `RecallMemory` searches them (`atlas.memory.learnings.search`), and What Atlas knows'
Recently learned and Heard, not yet kept read them.
"""

import json
import logging
import os
import re
import secrets
from collections import defaultdict
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, cast

from atlas import paths
from atlas.folder_delete import delete_folder
from atlas.memory.credentials import masked
from atlas.memory.evidence import STATUSES, WHERE, Status, Where
from atlas.memory.files import append_records, records
from atlas.memory.layout import RULES, Section, Target

__all__ = ["Status", "Where"]

logger = logging.getLogger(__name__)

# A message's words are kept up to this many characters: enough to show what was said.
WORDS_KEPT = 2_000
# Where a learning came from, beside the words themselves (`Said.evidence_texts`).
_SOURCE_FIELDS = ("heard_from", "to", "subject", "channel", "app", "title", "url")
_DAY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")


@dataclass(frozen=True)
class Said:
    """What a learning was learned from. `at` is aware, in the user's time zone: its date names
    the day's file, and its time, kept in a line's evidence, orders what was said that day.
    `words` are the user's exact words, or the message the learning came from; `heard_from` who
    wrote that message, when someone else did and Atlas knows who; `inferred` when the user didn't
    say it outright and the memory upkeep read it from what they said; `to` and `subject`, for an
    email the user sent, whom it went to (names, else addresses) and its subject; `to` or
    `channel`, for a Slack message the user wrote, the people of its DM or its channel
    (`#deals`); `app`, `title` and `url`, for what the user typed in a Glance, the app, the
    window's title and the page's address; so where it came from can be shown without reading it
    again."""

    where: Where
    words: str
    message_id: str | None
    session_id: str | None
    at: datetime
    status: Status = "you_said"
    heard_from: str | None = None
    inferred: bool = False
    to: str | None = None
    subject: str | None = None
    channel: str | None = None
    app: str | None = None
    title: str | None = None
    url: str | None = None

    def evidence_texts(self) -> list[str]:
        """Every quoted or displayed source field that a daily record will retain."""
        return [
            self.words,
            self.heard_from or "",
            self.to or "",
            self.subject or "",
            self.channel or "",
            self.app or "",
            self.title or "",
            self.url or "",
        ]


@dataclass(frozen=True)
class Learned:
    """One line of a daily file: a learning, its id, the memory line it wrote, and its `Said`."""

    id: str
    learning: str
    target: Target
    section: Section
    said: Said


def learned(learning: str, target: Target, section: Section, said: Said) -> Learned:
    """A new learning with its own id, its words bounded and any service credential in them or in
    where it came from masked."""
    kept = _kept(said)
    return Learned(f"lrn_{secrets.token_hex(6)}", learning, target, section, kept)


def recorded(learning: str, target: Target, section: Section, said: Said) -> Learned | None:
    """An existing record of this exact learning and source, including an interrupted save's
    record. The caller holds the memory writer's lock."""
    kept = _kept(said)
    return next(
        (
            each
            for each in newest_first()
            if (each.learning, each.target, each.section, each.said)
            == (learning, target, section, kept)
        ),
        None,
    )


def _kept(said: Said) -> Said:
    """`said` as a daily line keeps it: its words bounded and masked, and no key in where it came
    from either (an email's subject, a window's title or address)."""
    fields = {name: masked(value) for name in _SOURCE_FIELDS if (value := getattr(said, name))}
    return replace(said, words=kept_words(said.words), **fields)


def kept_words(words: str) -> str:
    """`words` as a daily line keeps them: bounded, any service credential or key masked."""
    words = masked(words.strip())
    if len(words) > WORDS_KEPT:
        words = words[: WORDS_KEPT - 1].rstrip() + "…"
    return words


def append(learnings: Sequence[Learned]) -> None:
    """Add `learnings` to their days' files. Only the memory writer calls it, under its lock.
    Raises OSError when a file can't be written."""
    by_day: dict[date, list[Learned]] = defaultdict(list)
    for learning in learnings:
        by_day[learning.said.at.date()].append(learning)
    for day, held in by_day.items():
        lines = "".join(json.dumps(_fields(one), ensure_ascii=False) + "\n" for one in held)
        append_records(paths.daily_file(day), lines, synced=True)


def day(on: date) -> list[Learned]:
    """The day's learnings, in the order learned; a torn or unreadable line is skipped."""
    path = paths.daily_file(on)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as error:
        logger.warning("Daily file %s not read: %s", path.name, error)
        return []
    return [learning for line in records(raw) if (learning := _parsed(line))]


def days() -> list[date]:
    """Every day with a daily file, newest first."""
    try:
        names = [entry.name for entry in paths.daily_dir().iterdir()]
    except OSError:
        return []
    found: list[date] = []
    for name in names:
        if match := _DAY_FILE.match(name):
            with suppress(ValueError):
                found.append(date.fromisoformat(match.group(1)))
    return sorted(found, reverse=True)


def newest_first() -> Iterator[Learned]:
    """Every learning, newest first."""
    for on in days():
        yield from reversed(day(on))


def recent(limit: int, *, statuses: Collection[Status] = STATUSES) -> list[Learned]:
    """The newest `limit` learnings with one of `statuses`, newest first."""
    out: list[Learned] = []
    for learning in newest_first():
        if len(out) == limit:
            break
        if learning.said.status in statuses:
            out.append(learning)
    return out


def find(ids: Collection[str]) -> dict[str, Learned]:
    """The learnings with these ids, by id; one no daily file holds is left out."""
    wanted, found = set(ids), dict[str, Learned]()
    for learning in newest_first():
        if learning.id in wanted:
            found[learning.id] = learning
            if len(found) == len(wanted):
                break
    return found


def set_status(learning: Learned, status: Status) -> None:
    """Rewrite `learning`'s line in its day's file with `status`, every other line as it was.
    Only the memory writer calls it, under its lock. Raises OSError when the file can't be
    rewritten."""
    path = paths.daily_file(learning.said.at.date())
    lines = records(path.read_text(encoding="utf-8"))
    changed = replace(learning, said=replace(learning.said, status=status))
    rewritten = [
        json.dumps(_fields(changed), ensure_ascii=False)
        if (held := _parsed(line)) is not None and held.id == learning.id
        else line
        for line in lines
    ]
    _replace(path, rewritten)


def forget_holding(forgotten: Callable[[str], bool], learnings: Collection[str]) -> None:
    """Take out of every daily file each learning whose words or the words it was learned from
    are `forgotten`, and the `learnings` named (a forgotten line's own): the user's Forget. A
    learning that stays keeps nothing `forgotten` of where it came from (who said it, an email's
    subject, a window's title; `_SOURCE_FIELDS`): that field is emptied. A line that can't be read
    stays. Only the memory writer calls it, under its lock. Raises OSError when a file can't be
    rewritten."""
    for on in days():
        path = paths.daily_file(on)
        lines = records(path.read_text(encoding="utf-8"))
        kept = [left for line in lines if (left := _forgotten(line, forgotten, learnings))]
        if kept != lines:
            _replace(path, kept)


def holding(forgotten: Callable[[str], bool]) -> bool:
    """Whether any daily file's learning, the words it was learned from, or where it came from
    is `forgotten`."""
    return any(
        forgotten(learning.learning) or any(map(forgotten, learning.said.evidence_texts()))
        for learning in newest_first()
    )


def _forgotten(
    line: str, forgotten: Callable[[str], bool], learnings: Collection[str]
) -> str | None:
    """The record `line` as a Forget leaves it: None when its learning goes, its source fields
    that are `forgotten` emptied when it stays, as it is when it holds nothing forgotten."""
    held = _parsed(line)
    if held is None:
        return line
    if held.id in learnings or forgotten(held.learning) or forgotten(held.said.words):
        return None
    emptied = {name: None for name in _SOURCE_FIELDS if forgotten(getattr(held.said, name) or "")}
    if not emptied:
        return line
    return json.dumps(
        _fields(replace(held, said=replace(held.said, **emptied))), ensure_ascii=False
    )


def _replace(path: Path, lines: Sequence[str]) -> None:
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    try:
        with temporary.open("w", encoding="utf-8") as file:
            file.write("".join(line + "\n" for line in lines))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def forget_all() -> None:
    """Delete every daily file (the user's Forget everything). Called under the writer's lock."""
    delete_folder(paths.daily_dir())


def _fields(learning: Learned) -> dict[str, Any]:
    said = learning.said
    return {
        "id": learning.id,
        "learning": learning.learning,
        "target": learning.target,
        "section": learning.section,
        "words": said.words,
        "where": said.where,
        "message_id": said.message_id,
        "session_id": said.session_id,
        "at": said.at.isoformat(),
        "status": said.status,
        "heard_from": said.heard_from,
        "inferred": said.inferred,
        "to": said.to,
        "subject": said.subject,
        "channel": said.channel,
        "app": said.app,
        "title": said.title,
        "url": said.url,
    }


def _parsed(line: str) -> Learned | None:
    try:
        fields = cast(dict[str, Any], json.loads(line))
        rule = RULES.get(fields["section"])
        valid = (
            isinstance(fields["id"], str)
            and isinstance(fields["learning"], str)
            and isinstance(fields["words"], str)
            and rule is not None
            and rule.target == fields["target"]
            and fields["where"] in WHERE
            and fields["status"] in STATUSES
            and all(isinstance(fields[k], str | None) for k in ("message_id", "session_id"))
            and isinstance(fields.get("heard_from"), str | None)
            and isinstance(fields.get("inferred", False), bool)
            and all(
                isinstance(fields.get(k), str | None)
                for k in ("to", "subject", "channel", "app", "title", "url")
            )
        )
        at = datetime.fromisoformat(fields["at"])
        if not valid or at.tzinfo is None:
            return None
        said = Said(
            fields["where"],
            fields["words"],
            fields["message_id"],
            fields["session_id"],
            at,
            fields["status"],
            fields.get("heard_from"),
            fields.get("inferred", False),
            fields.get("to"),
            fields.get("subject"),
            fields.get("channel"),
            fields.get("app"),
            fields.get("title"),
            fields.get("url"),
        )
        return Learned(fields["id"], fields["learning"], fields["target"], fields["section"], said)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
